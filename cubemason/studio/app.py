"""Cubemason Studio: a local web app for building Minecraft structures with Cubemason's parts.

Two ways to build, side by side:
- Build panel: pick size, storeys, style... and get a finished house at once, no AI involved;
- AI chat: describe what you want; a model (a local one through llama.cpp, or Claude) uses the parts.
Then look at it from four corners or cut through a floor, and save it into the project's folder.

Listens on 127.0.0.1 only. Every POST needs the per-launch token embedded in the page, so other websites
cannot drive it through your browser. Settings live in ~/.cubemason/studio.json.

    cubemason-studio [--port 8790] [--no-browser]
"""
from __future__ import annotations

import argparse
import inspect
import gzip
import io
import json
import os
import secrets
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from mcstructure_mcp import server
from mcstructure_mcp.export import to_mcfunction, to_schem

from .. import __version__, tools
from .. import streets, yard
from ..house import house_blueprint
from ..construct import construct, furnish_room
from .. import furniture
from ..design import plan as design_plan, tools as design_tools
from ..footprint import SHAPES
from ..plan import FEATURE_FIELDS, MASS_FIELDS, plan_to_blueprint
from .. import plugins
from ..plugins import plugin_kinds, summary as plugin_summary
from ..presets import PRESETS
from ..rooms import ROOMS
from ..styles import ROOF_SHAPES, STREET_STYLES, STYLES, WALL_KINDS
from .agent import CubemasonAgent, install

CONFIG_DIR = Path.home() / ".cubemason"
CONFIG = CONFIG_DIR / "studio.json"
OLD_CONFIG = Path.home() / ".minecraft-structure-studio" / "config.json"   # carried over once
STATIC = Path(__file__).parent / "static"
DEFAULTS = {"provider": "openai", "preset": "local", "model": "local", "base_url": "http://127.0.0.1:8080/v1",
            "api_key": "", "effort": "high", "vision": True, "max_steps": 60}
TOKEN = secrets.token_urlsafe(24)
AGENT = CubemasonAgent()
_render_lock = threading.Lock()
_render_cache: dict = {}
#: What the Build panel can make: kind -> (tool, the form fields it takes and their types)
KINDS = {
    "house": (tools.house, {"width": int, "depth": int, "storeys": int, "style": str, "ridge": str,
                            "jetty": bool, "chimney": str, "seed": int, "plot_width": int, "plot_depth": int,
                            "anchor": str}),
    "building": (tools.building, {"masses": list, "features": list, "style": str, "seed": int, "chimney": bool}),
    "street": (tools.street, {"length": int, "width": int, "style": str, "seed": int}),
    "junction": (tools.junction, {"exits": str, "radius": int, "shape": str, "width": int, "style": str,
                                  "seed": int}),
    "street_end": (tools.street_end, {"feature": str, "width": int, "style": str, "seed": int}),
    "lamp": (tools.lamp, {"style": str, "seed": int}),
    "planter": (tools.planter, {"radius": float, "style": str, "seed": int}),
}


# ------------------------------------------------------------------ settings
def load_config() -> dict:
    cfg = dict(DEFAULTS)
    source = CONFIG if CONFIG.exists() else OLD_CONFIG
    try:
        cfg.update(json.loads(source.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    if not cfg.get("api_key") and cfg.get("provider") == "anthropic":
        cfg["api_key"] = os.environ.get("ANTHROPIC_API_KEY", "")
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG, 0o600)
    except OSError:
        pass


# ------------------------------------------------------------------ staged design (docs/design-staged-building.md)
def design_state(storey=None) -> dict:
    """The current design session for the panel: stage, approval waiting, issues, summary, the plan."""
    name = design_tools.CURRENT["name"]
    s = design_tools.SESSIONS.get(name or "")
    if s is None:
        return {"session": None}
    d = s.derived
    st = int(storey) if storey not in (None, "", "site") else None
    out = {"session": s.name, "stage": s.stage_name(), "stage_index": s.stage, "waiting": s.waiting,
           "approved": s.approved, "autopilot": sorted(s.autopilot), "rev": s.rev, "log": len(s.log),
           "answer": s.answer(), "core": s.design.get("core") or {}, "storeys": len(d.storeys) if d else 0}
    if d is not None:
        out["svg"] = design_plan.svg(d, st if st is None or st < len(d.storeys) else None,
                                     f"{s.name} · {s.stage_name()}")
    return out


def design_act(body: dict) -> dict:
    """The person's side of a session: approve, send back with a comment, edit the massing, autopilot. After
    an approval or a send-back the AI is asked to carry on."""
    s = design_tools.current()
    act = body.get("act")
    if act == "approve":
        out = s.call("approve", {"approval": body.get("approval") or s.waiting}, by="person")
        follow = f"(The person approved {body.get('approval') or 'it'}.) Continue with the next stage."
    elif act == "send_back":
        comment = (body.get("comment") or "").strip()
        if not comment:
            raise ValueError("Say what to change.")
        out = s.call("send_back", {"approval": body.get("approval") or s.waiting, "comment": comment}, by="person")
        follow = f"(The person sent it back.) {comment}"
    elif act == "edit":
        out = s.call("edit_massing", {k: v for k, v in (body.get("changes") or {}).items()
                                      if k in ("shape", "width", "depth", "storeys", "storey_height", "front", "setback")},
                     by="person")
        follow = None
    elif act == "autopilot":
        out = s.call("set_autopilot", {"approval": body.get("approval"), "on": bool(body.get("on", True))}, by="person")
        follow = None
    else:
        raise ValueError(f"Unknown act {act!r}")
    if out.get("error"):
        raise ValueError(out["error"])
    s.save(design_tools.designs_folder())
    design_tools.show(s)
    changed(s.name)
    if follow and not AGENT.running:
        try:
            AGENT.start(follow, load_config(), design=True)
        except RuntimeError:
            pass
    return {"ok": True, "answer": out}


# ------------------------------------------------------------------ plugins
#: The plugin paths that were asked for when Studio started: from --plugin and from the settings. Plugins
#: register tools, so ones added or removed in Settings take effect at the next start.
STARTED_WITH: dict[str, list[str]] = {"args": [], "settings": []}


def start_plugins(args: list[str] = ()) -> None:
    """Load the plugins from the command line, the settings, CUBEMASON_PLUGINS and installed packages. A
    plugin that fails is reported (console and Settings), not fatal."""
    saved = list(load_config().get("plugins") or [])
    STARTED_WITH.update(args=list(args), settings=saved)
    plugins.load_plugins(extra=[(p, "--plugin") for p in args] + [(p, "settings") for p in saved], strict=False)


def plugin_state() -> dict:
    """What Settings shows: what is loaded and from where, what failed, the saved paths, and whether a
    restart is needed for the saved list to take effect."""
    saved = list(load_config().get("plugins") or [])
    return {"plugins": plugin_summary(), "kinds": [k.describe() for k in plugin_kinds().values()],
            "errors": dict(plugins.ERRORS), "saved": saved, "args": STARTED_WITH["args"],
            "env": plugins.env_specs(), "restart": saved != STARTED_WITH["settings"]}


def change_plugins(body: dict) -> dict:
    """Add a plugin path to the settings ({"add": path}) or remove one ({"remove": path})."""
    cfg = load_config()
    saved = list(cfg.get("plugins") or [])
    if body.get("add") is not None:
        spec = str(body["add"]).strip().strip('"')
        problem = plugins.check_spec(spec)
        if problem:
            raise ValueError(f"Not a plugin: {problem}")
        if spec not in saved:
            saved.append(spec)
    elif body.get("remove") is not None:
        saved = [s for s in saved if s != body["remove"]]
    else:
        raise ValueError("Say what to do: add or remove.")
    cfg["plugins"] = saved
    save_config(cfg)
    return plugin_state()


def public_config(cfg: dict) -> dict:
    out = {k: v for k, v in cfg.items() if k != "api_key"}
    key = cfg.get("api_key") or ""
    out["api_key_set"] = bool(key)
    out["api_key_hint"] = ("…" + key[-4:]) if len(key) > 8 else ""
    return out


# ------------------------------------------------------------------ the open structure
def current():
    name = AGENT.current
    return (name, server.STRUCTURES[name]) if name and name in server.STRUCTURES else (None, None)


def changed(name: str) -> None:
    AGENT.current = name
    AGENT.version += 1


def preview_png(view: str, cut_y: int | None) -> bytes | None:
    name, s = current()
    if s is None:
        return None
    key = (name, AGENT.version, view, cut_y)
    with _render_lock:
        if _render_cache.get("key") == key:
            return _render_cache["png"]
        scale = max(4, min(24, 1400 // max(1, max(s.size))))
        yaw = {"se": 0, "sw": 90, "nw": 180, "ne": 270}.get(view, 0)
        img = server.renderer().iso(s, scale=scale, cut_y=cut_y, yaw=yaw)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "PNG", optimize=True)
        _render_cache.update(key=key, png=buf.getvalue())
        return _render_cache["png"]


def safe_name(text: str) -> str:
    name = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in (text or "").strip().lower())
    if not name:
        raise ValueError("Give the structure a name (letters, digits, _ and -).")
    return name[:64]


def build(body: dict) -> dict:
    """The Build panel: a finished piece from the form, at once (no AI)."""
    if AGENT.running:
        raise RuntimeError("The AI is building — wait or press Stop first.")
    kind = body.get("kind", "house")
    extra = plugin_kinds()
    if kind not in KINDS and kind not in extra:
        raise ValueError(f"Unknown kind {kind!r}. Kinds: {', '.join([*KINDS, *extra])}")
    tool, fields = KINDS[kind] if kind in KINDS else (extra[kind].tool, extra[kind].casts())
    name = safe_name(body.get("name", ""))
    args = {k: cast(body[k]) for k, cast in fields.items() if k in body}
    t0 = time.perf_counter()
    info = json.loads(tool(name, **args))
    ms = (time.perf_counter() - t0) * 1000
    changed(name)
    blocks = len(server.STRUCTURES[name].blocks)
    info.setdefault("blocks", blocks)
    if kind == "house":
        w = info["walls"]
        what = (f"house, {info['storeys']} storeys, {w['x2'] - w['x1'] + 1} × {w['z2'] - w['z1'] + 1}, "
                f"{info['style']} style")
        AGENT.context = (f"the open structure '{name}' was built with house({json.dumps(args)}); "
                         f"walls x {w['x1']}-{w['x2']}, z {w['z1']}-{w['z2']}, floors at y {info['floors_y']}, "
                         f"roof plate y {info['roof_plate_y']}, ridge along {info['ridge_axis']} at y "
                         f"{info['ridge_y']}, door at {info['door']}, chimney on the {info['chimney']} side")
    elif kind == "building":
        masses = info["masses"]
        what = (f"building, {len(masses)} mass{'es' if len(masses) > 1 else ''}"
                f"{', ' + str(len(info['features'])) + ' features' if info['features'] else ''}, "
                f"{' × '.join(map(str, info['size']))}")
        AGENT.context = (f"the open structure '{name}' was built in the plan editor with building({json.dumps(args)}); "
                         f"masses: {json.dumps([{k: m[k] for k in ('id', 'walls', 'floors_y', 'top_y')} for m in masses])}; "
                         "to change it, edit this plan and call building again with the same name")
    else:
        what = f"{kind.replace('_', ' ')}, {' × '.join(map(str, info['size']))}"
        AGENT.context = (f"the open structure '{name}' was built with {kind}({json.dumps(args)}); "
                         f"size {info['size']}, openings {json.dumps(info.get('openings', []))}")
    AGENT.emit("build", f"{name}: {what}, seed {args.get('seed', 0)} — {blocks:,} blocks in {ms:.0f} ms")
    return {"ok": True, "kind": kind, "info": info, "ms": round(ms)}


def layout(body: dict) -> dict:
    """Blueprint mode: what the Build panel would build, laid out as a blueprint and not built (nothing is
    opened or changed): a plan, a house, or a street piece."""
    kind = body.get("kind", "building")
    extra = plugin_kinds()
    if kind in extra:
        k = extra[kind]
        if not k.blueprint:
            raise ValueError(f"'{kind}' comes from the {k.plugin} plugin, which gives it no blueprint: build it "
                             "straight away (Blueprint mode off).")
        args = {f: cast(body[f]) for f, cast in k.casts().items() if f in body}
        allowed = inspect.signature(k.blueprint).parameters
        return {"ok": True, "blueprint": k.blueprint(**{f: v for f, v in args.items() if f in allowed})}
    if kind not in KINDS:
        raise ValueError(f"Unknown kind {kind!r}. Kinds: {', '.join(KINDS)}")
    args = {k: cast(body[k]) for k, cast in KINDS[kind][1].items() if k in body}
    if kind == "building":
        if not args.get("masses"):
            raise ValueError("A plan needs at least one mass.")
        bp = plan_to_blueprint(args["masses"], args.get("style") or "spruce", args.get("chimney", True),
                               args.get("seed", 0), args.get("features") or [])
    elif kind == "house":
        pw, pd = args.pop("plot_width", 0), args.pop("plot_depth", 0)
        if bool(pw) != bool(pd):
            raise ValueError("Give both plot_width and plot_depth, or neither.")
        args["width"] = max(5, min(15, args.get("width", 9)))
        args["depth"] = max(5, min(15, args.get("depth", 7)))
        bp = house_blueprint(plot=(pw, pd) if pw else None, **args)
    else:
        fn = streets.BLUEPRINTS[kind]
        allowed = inspect.signature(fn).parameters
        bp = fn(**{k: v for k, v in args.items() if k in allowed})
    return {"ok": True, "blueprint": bp}


def construct_blueprint(body: dict) -> dict:
    """Blueprint mode: build an approved (maybe hand-edited) blueprint as the open structure."""
    if AGENT.running:
        raise RuntimeError("The AI is building — wait or press Stop first.")
    bp = body.get("blueprint")
    if not isinstance(bp, dict):
        raise ValueError("No blueprint to build.")
    name = safe_name(body.get("name", ""))
    t0 = time.perf_counter()
    s, info = construct(bp, name)
    ms = (time.perf_counter() - t0) * 1000
    server.STRUCTURES[name] = s
    tools.BLUEPRINTS[name] = bp
    changed(name)
    AGENT.context = (f"the open structure '{name}' was built from a blueprint the user approved in blueprint "
                     f"mode ({len(bp['buildings'])} buildings, {len(bp.get('floors', []))} floors); its notes: "
                     f"{info['notes']}")
    AGENT.emit("build", f"{name}: built from the blueprint — {len(s.blocks):,} blocks in {ms:.0f} ms")
    return {"ok": True, "info": info, "ms": round(ms)}


def catalog() -> dict:
    """What the plan editor offers: presets with their plans, styles, wall kinds, roofs, room types, features,
    and the fields of a mass and of a feature with their defaults and what they mean."""
    return {
        "presets": PRESETS,
        "styles": [{"name": n, "description": st.description, "walls": [st.ground_walls, st.upper_walls],
                    "roof": st.roof_shape} for n, st in STYLES.items()],
        "wall_kinds": WALL_KINDS, "roofs": list(ROOF_SHAPES), "shapes": list(SHAPES),
        "furniture": {n: {"description": d, "cells": furniture.floor_cells(n),
                          "hangs": n in furniture.CEILING} for n, (d, _) in furniture.PIECES.items()},
        "rooms": {n: r["description"] for n, r in ROOMS.items()},
        "features": {n: {"width": f[0], "depth": f[1], "description": f[2]} for n, f in yard.FEATURES.items()},
        "crops": list(yard.CROPS),
        "mass_fields": {k: v[1] for k, v in MASS_FIELDS.items()},
        "feature_fields": {k: v[1] for k, v in FEATURE_FIELDS.items()},
    }


def save_current() -> dict:
    name, s = current()
    if s is None:
        raise ValueError("Nothing to save yet.")
    nbt = server.save_structure(name)
    schem = server.export_schem(name)
    AGENT.emit("build", f"Saved {name}.nbt and {name}.schem into {server.WORKSPACE}")
    return {"ok": True, "messages": [nbt, schem], "folder": str(server.WORKSPACE)}


def files() -> list[dict]:
    folder = server.WORKSPACE
    if not folder.is_dir():
        return []
    out = [{"name": p.stem, "modified": p.stat().st_mtime} for p in folder.glob("*.nbt")]
    return sorted(out, key=lambda f: -f["modified"])


def open_file(name: str) -> dict:
    name = safe_name(name)
    path = server.WORKSPACE / f"{name}.nbt"
    if not path.is_file():
        raise ValueError(f"No {name}.nbt in {server.WORKSPACE}")
    msg = server.open_structure(str(path), name)
    changed(name)
    AGENT.context = f"the open structure '{name}' was loaded from {name}.nbt"
    AGENT.emit("build", f"Opened {name}.nbt")
    return {"ok": True, "message": msg}


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = f"CubemasonStudio/{__version__}"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str = "application/json", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj).encode())

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in ("/", "/index.html"):
            html = (STATIC / "index.html").read_text(encoding="utf-8")
            html = html.replace("__STUDIO_TOKEN__", TOKEN).replace("__VERSION__", __version__)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if url.path == "/api/state":
            name, s = current()
            return self._json({
                "events": AGENT.since(int(q.get("since", 0))),
                "running": AGENT.running, "version": AGENT.version, "structure": name,
                "size": list(s.size) if s else None, "blocks": len(s.blocks) if s else 0,
                "tokens_in": AGENT.tokens_in, "tokens_out": AGENT.tokens_out, "proposal": tools.PROPOSAL["id"],
            })
        if url.path == "/api/config":
            return self._json(public_config(load_config()))
        if url.path == "/api/styles":
            return self._json({
                "house": [{"name": n, "description": st.description} for n, st in STYLES.items()],
                "street": [{"name": n, "description": st.description} for n, st in STREET_STYLES.items()],
            })
        if url.path == "/api/plugins":
            return self._json(plugin_state())
        if url.path == "/api/blueprint":
            name = q.get("name") or AGENT.current or ""
            bp = tools.BLUEPRINTS.get(name)
            return self._json({"name": name, "blueprint": bp}) if bp else self._send(204, b"")
        if url.path == "/api/proposal":
            return self._json(tools.PROPOSAL)
        if url.path == "/api/catalog":
            return self._json(catalog())
        if url.path == "/api/plan":
            name = q.get("name") or AGENT.current or ""
            plan = tools.PLANS.get(name)
            return self._json({"name": name, "plan": plan}) if plan else self._send(204, b"")
        if url.path == "/api/files":
            return self._json({"folder": str(server.WORKSPACE), "files": files()})
        if url.path == "/api/design":
            return self._json(design_state(q.get("storey")))
        if url.path == "/api/preview":
            cut = q.get("cut_y")
            png = preview_png(q.get("view", "se"), int(cut) if cut not in (None, "") else None)
            return self._send(200, png, "image/png") if png else self._send(204, b"")
        if url.path == "/api/download":
            return self._download(q.get("fmt", "nbt"))
        self._send(404, b"not found", "text/plain")

    def _download(self, fmt: str):
        name, s = current()
        if s is None:
            return self._send(404, b"no structure yet", "text/plain")
        if fmt == "mcfunction":
            body, ext = to_mcfunction(s).encode(), "mcfunction"
        else:
            raw = io.BytesIO()
            (to_schem(s) if fmt == "schem" else s.to_nbt()).write(raw)
            body, ext = gzip.compress(raw.getvalue()), "schem" if fmt == "schem" else "nbt"
        self._send(200, body, "application/octet-stream",
                   {"Content-Disposition": f'attachment; filename="{name}.{ext}"'})

    def do_POST(self):
        if self.headers.get("X-Studio-Token") != TOKEN:
            return self._json({"error": "bad token"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json({"error": "bad json"}, 400)
        path = urlparse(self.path).path
        try:
            if path == "/api/build":
                return self._json(build(body))
            if path == "/api/layout":
                return self._json(layout(body))
            if path == "/api/construct":
                return self._json(construct_blueprint(body))
            if path == "/api/save":
                return self._json(save_current())
            if path == "/api/open":
                return self._json(open_file(body.get("name", "")))
            if path == "/api/plugins":
                return self._json(change_plugins(body))
            if path == "/api/config":
                cfg = load_config()
                for k in ("provider", "preset", "model", "base_url", "effort", "vision", "max_steps"):
                    if k in body:
                        cfg[k] = body[k]
                if body.get("api_key"):            # empty = keep the stored key
                    cfg["api_key"] = body["api_key"].strip()
                if body.get("clear_key"):
                    cfg["api_key"] = ""
                save_config(cfg)
                return self._json(public_config(cfg))
            if path == "/api/chat":
                text = (body.get("message") or "").strip()
                if not text:
                    return self._json({"error": "empty message"}, 400)
                cfg = load_config()
                if not cfg.get("api_key") and cfg.get("provider") == "anthropic":
                    return self._json({"error": "Add your API key in Settings first."}, 400)
                if body.get("design"):
                    AGENT.start(text, cfg, design=True)
                    return self._json({"ok": True})
                if body.get("blueprint"):
                    text = "(Blueprint first) " + text
                AGENT.start(text, cfg)
                return self._json({"ok": True})
            if path == "/api/design/act":
                return self._json(design_act(body))
            if path == "/api/blueprint/furnish":
                return self._json(furnish_room(body["blueprint"], int(body["floor"]), str(body["building"]),
                                              int(body["x"]), int(body["z"])))
            if path == "/api/stop":
                AGENT.stop()
                return self._json({"ok": True})
            if path == "/api/reset":
                AGENT.reset()
                return self._json({"ok": True})
        except Exception as e:  # noqa: BLE001 — shown to the user in the page
            return self._json({"error": str(e)}, 400)
        self._json({"error": "not found"}, 404)


class StudioServer(ThreadingHTTPServer):
    """Owns its port: on Windows a second program could otherwise listen on the same port and quietly take
    over the page (an old Studio left running kept answering instead of a new one)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> None:
    ap = argparse.ArgumentParser(description="Cubemason Studio: build Minecraft structures from Cubemason's parts.")
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--plugin", action="append", default=[], metavar="PATH",
                    help="a plugin to load: a package folder, a .py file or a module name (repeatable); "
                         "plugins can also be added in Settings")
    a = ap.parse_args()
    start_plugins(a.plugin)
    install()
    try:
        httpd = StudioServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        raise SystemExit(f"Port {a.port} is taken ({e.strerror}): is a Studio already running? "
                         f"Close it or use --port.") from None
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Cubemason Studio {__version__} at {url}  (Ctrl+C to stop)")
    print(f"Saves into {server.WORKSPACE}")
    for p in plugin_summary():
        print(f"Plugin {p['name']} ({p['via']}): {', '.join(p['kinds'] or p['tools']) or 'styles only'}")
    for spec, err in plugins.ERRORS.items():
        print(f"Plugin not loaded: {err}")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
