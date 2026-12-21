"""Plugins: a project adds its own building generators, styles and AI instructions to Cubemason without
changing Cubemason. They live in the project, not here.

A plugin is a Python module or package with a `register(cm)` function:

    # my_project/cubemason_plugin.py
    def register(cm):
        cm.styles("my_styles.json")                       # relative to the plugin's own folder
        cm.tool(watchtower)                               # a new tool for the AI (MCP and Studio)
        cm.kind("watchtower", watchtower, {"height": int, "seed": int}, group="My project")
        cm.instructions("For a watchtower use `watchtower`.")

    def watchtower(name: str, height: int = 12, seed: int = 0) -> str:
        '''A watchtower as a new structure ... (the docstring is what the AI reads)'''
        s = Structure((9, height + 4, 9), DATA_VERSIONS["26.3"])
        ...
        return piece(name, s, {"size": list(s.size)})   # from cubemason.plugins import piece

Cubemason finds plugins in these places (each names a .py file, a package folder, or an importable module):
- the command line: `cubemason --plugin PATH` / `cubemason-studio --plugin PATH` (repeatable);
- Cubemason Studio's settings (saved in ~/.cubemason/studio.json, "plugins");
- CUBEMASON_PLUGINS: several separated by os.pathsep (";" on Windows, ":" elsewhere);
- installed packages that declare an entry point in the group "cubemason.plugins".

Tools take the structure name first and return JSON text, like Cubemason's own: `piece()` makes a built
structure the open one under that name and returns its summary.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Callable

from mcstructure_mcp import server as base
from mcstructure_mcp.structure import Structure

ENV = "CUBEMASON_PLUGINS"
GROUP = "cubemason.plugins"


@dataclass
class Kind:
    """A kind the Studio Build panel can make: the tool that makes it and the form fields it takes.
    fields: name -> type (int, float, str, bool), or -> (type, default, choices or None, help)."""
    name: str
    tool: Callable[..., str]
    fields: dict
    label: str = ""
    group: str = "Plugins"
    plugin: str = ""
    blueprint: Callable[..., dict] | None = None     # lays the kind out as a blueprint (Studio's blueprint mode)

    def casts(self) -> dict[str, type]:
        return {k: (v[0] if isinstance(v, tuple) else v) for k, v in self.fields.items()}

    def describe(self) -> dict:
        """For the Build panel: the fields with their type, default, choices and help."""
        out = []
        for k, v in self.fields.items():
            tp, default, choices, help_ = (tuple(v) + (None, None, None))[:4] if isinstance(v, tuple) else (v, None, None, None)
            out.append({"name": k, "type": tp.__name__, "default": default,
                        "choices": list(choices) if choices else None, "help": help_ or ""})
        return {"kind": self.name, "label": self.label or self.name.replace("_", " "), "group": self.group,
                "plugin": self.plugin, "fields": out, "blueprint": self.blueprint is not None}


@dataclass
class Plugin:
    name: str
    source: str
    folder: Path | None
    tools: list[Callable[..., str]] = field(default_factory=list)
    mutating: set[str] = field(default_factory=set)
    kinds: dict[str, Kind] = field(default_factory=dict)
    instructions: list[str] = field(default_factory=list)
    styles: list[str] = field(default_factory=list)
    furniture: list[str] = field(default_factory=list)
    via: str = ""                      # where it was named: CUBEMASON_PLUGINS, an argument, settings, installed


class Context:
    """What a plugin's register(cm) gets: ways to add to Cubemason."""

    def __init__(self, plugin: Plugin):
        self._p = plugin

    @property
    def folder(self) -> Path | None:
        """The plugin's own folder (for its data files)."""
        return self._p.folder

    def styles(self, path: str | Path) -> list[str]:
        """Load house and street styles from a JSON file (format: cubemason.styles.load_styles); a relative
        path is taken from the plugin's folder. Returns the names added."""
        from .styles import load_styles
        p = Path(path)
        if not p.is_absolute() and self._p.folder:
            p = self._p.folder / p
        names = load_styles(p)
        self._p.styles += names
        return names

    def tool(self, fn: Callable[..., str], mutating: bool = True) -> Callable[..., str]:
        """Offer a function to the AI as a tool (in the MCP server and in Studio). Its name, type hints and
        docstring become the tool's schema and description. mutating: it changes blocks."""
        if not fn.__doc__:
            raise ValueError(f"plugin {self._p.name}: tool {fn.__name__} needs a docstring (the AI reads it)")
        self._p.tools.append(fn)
        if mutating:
            self._p.mutating.add(fn.__name__)
        return fn

    def kind(self, name: str, tool: Callable[..., str], fields: dict, label: str = "",
             group: str = "", blueprint: Callable[..., dict] | None = None) -> None:
        """Add a kind to the Studio Build panel, made by `tool` (called as tool(structure_name, **fields)).
        fields: name -> type, or -> (type, default, choices, help). blueprint: a function taking the same
        fields that returns the kind's blueprint (see construct.py) without building it; with it the kind
        works in Studio's blueprint mode: laid out, edited, then built by construct()."""
        self._p.kinds[name] = Kind(name, tool, dict(fields), label, group or self._p.name, self._p.name, blueprint)

    def furniture(self, type_: str, description: str, blocks: list[tuple[int, int, int, str]],
                  hangs: bool = False) -> None:
        """Add a furniture piece blueprints can place: blocks (forward, right, up, block) from its anchor cell,
        up 0 standing on the floor, -1 in the floor (replacing it), 1+ above. Blocks may use {f} (its
        facing), {b} (the opposite), {wood} and {light} (the building's style). hangs: it hangs from the
        ceiling (up 2 = right under it, whatever the storey height)."""
        from . import furniture
        furniture.register(type_, description, blocks, hangs)
        self._p.furniture.append(type_)

    def instructions(self, text: str) -> None:
        """Add to what the AI is told (Studio's system prompt and the MCP server's instructions)."""
        self._p.instructions.append(text.strip())


#: Loaded plugins by name.
PLUGINS: dict[str, Plugin] = {}
#: Plugins that failed to load in a lenient load: spec -> the error.
ERRORS: dict[str, str] = {}
_loaded = False


def piece(name: str, s: Structure, info: dict | None = None) -> str:
    """Make `s` the open structure `name` (replacing one of that name) and return its summary as JSON, with
    name, size and block count filled in: what a plugin tool returns."""
    info = dict(info or {})
    notes = list(info.get("notes", []))
    if name in base.STRUCTURES:
        notes.append(f"replaced the previous structure '{name}' (not undoable)")
    base.STRUCTURES[name] = s
    info.update(name=name, size=list(s.size), blocks=len(s.blocks), notes=notes)
    return json.dumps(info)


def build_blueprint(name: str, bp: dict, minecraft_version: str = "26.3") -> str:
    """Build a blueprint with construct() as the open structure `name` and return its summary as JSON: what a
    plugin tool whose kind has a blueprint returns. The blueprint is kept with the structure, so Studio can
    show it and the AI can change and rebuild it."""
    from .construct import construct
    from . import tools
    s, info = construct(bp, name, minecraft_version)
    tools.BLUEPRINTS[name] = bp
    return piece(name, s, info)


def _import_path(spec: str) -> tuple[object, Path | None]:
    p = Path(spec).expanduser()
    if p.exists():
        p = p.resolve()
        if p.is_dir():
            init = p / "__init__.py"
            if not init.exists():
                raise ImportError(f"{p} is a folder without __init__.py")
            modname, file, search = p.name, init, [str(p)]
        else:
            modname, file, search = p.stem, p, None
        modname = f"cubemason_plugin_{modname}"
        cached = sys.modules.get(modname)
        if cached is not None and Path(getattr(cached, "__file__", "") or "").resolve() == file.resolve():
            return cached, p if p.is_dir() else p.parent
        spec_ = importlib.util.spec_from_file_location(modname, file, submodule_search_locations=search)
        mod = importlib.util.module_from_spec(spec_)
        sys.modules[modname] = mod
        try:
            spec_.loader.exec_module(mod)
        except BaseException:
            del sys.modules[modname]
            raise
        return mod, p if p.is_dir() else p.parent
    mod = importlib.import_module(spec)
    f = getattr(mod, "__file__", None)
    return mod, Path(f).parent if f else None


def _register(mod, name: str, source: str, folder: Path | None) -> Plugin:
    reg = getattr(mod, "register", None)
    if not callable(reg):
        raise ImportError(f"Cubemason plugin {source}: it has no register(cm) function")
    plugin = Plugin(getattr(mod, "PLUGIN_NAME", name), source, folder)
    reg(Context(plugin))
    PLUGINS[plugin.name] = plugin
    return plugin


def env_specs() -> list[str]:
    """The plugins named in CUBEMASON_PLUGINS."""
    return [s.strip() for s in os.environ.get(ENV, "").split(os.pathsep) if s.strip()]


def check_spec(spec: str) -> str | None:
    """Why `spec` can't be a plugin (no such file or folder, a folder without __init__.py, no such module),
    or None if it looks loadable. Nothing is imported."""
    spec = spec.strip()
    if not spec:
        return "empty"
    p = Path(spec).expanduser()
    if p.exists():
        if p.is_dir() and not (p / "__init__.py").exists():
            return f"{p} is a folder without __init__.py"
        if p.is_file() and p.suffix != ".py":
            return f"{p} is not a .py file"
        return None
    if any(ch in spec for ch in "/\\:") or spec.endswith(".py"):       # a path, not a module name
        return f"{spec} does not exist"
    try:
        found = importlib.util.find_spec(spec)
    except (ImportError, ValueError):
        found = None
    return None if found else f"no file, folder or installed module {spec!r}"


def _load_one(spec: str, via: str) -> None:
    if any(p.source == spec for p in PLUGINS.values()):
        return
    before = set(sys.modules)
    try:
        mod, folder = _import_path(spec)
        plugin = _register(mod, Path(spec).stem if Path(spec).exists() else spec.rsplit(".", 1)[-1], spec, folder)
        plugin.via = via
    except Exception as e:
        for m in set(sys.modules) - before:       # so a fixed plugin is read again next time
            if m.startswith("cubemason_plugin_"):
                del sys.modules[m]
        raise RuntimeError(f"Cubemason plugin {spec!r} failed to load: {type(e).__name__}: {e}") from e


def load_plugins(specs: list[str] | None = None, entry_points_too: bool = True, *,
                 extra: list[tuple[str, str]] = (), strict: bool = True) -> list[str]:
    """Load plugins, once each. With `specs`: just those. Without: CUBEMASON_PLUGINS, then `extra`
    ([(spec, where it came from)], e.g. a command-line argument or Studio's settings), then the installed
    ones (entry points). Returns the names of all loaded plugins.

    strict: a plugin that fails stops with an error naming it; otherwise the error is kept in ERRORS (spec ->
    message) and the rest still load, so a bad saved path can't stop an app from starting."""
    global _loaded
    if specs is not None:
        todo = [(s, "script") for s in specs]
        entry_points_too = False
    elif _loaded and not extra:
        return list(PLUGINS)
    else:
        todo = [(s, ENV) for s in env_specs()] + list(extra)
    for spec, via in todo:
        try:
            _load_one(spec, via)
            ERRORS.pop(spec, None)
        except RuntimeError as e:
            if strict:
                raise
            ERRORS[spec] = str(e)
    if entry_points_too:
        for ep in entry_points(group=GROUP):
            source = f"entry point {ep.value}"
            if any(p.source == source for p in PLUGINS.values()):
                continue
            try:
                mod = ep.load()
                f = getattr(mod, "__file__", None)
                _register(mod, ep.name, source, Path(f).parent if f else None).via = "installed"
            except Exception as e:
                msg = f"Cubemason plugin {ep.name!r} failed to load: {type(e).__name__}: {e}"
                if strict:
                    raise RuntimeError(msg) from e
                ERRORS[source] = msg
    _loaded = True
    from . import tools
    tools.refresh_types()            # styles a plugin added show up in the tools' style choices
    return list(PLUGINS)


def plugin_tools() -> list[Callable[..., str]]:
    return [fn for p in PLUGINS.values() for fn in p.tools]


def plugin_mutating() -> set[str]:
    return {n for p in PLUGINS.values() for n in p.mutating}


def plugin_kinds() -> dict[str, Kind]:
    return {k: v for p in PLUGINS.values() for k, v in p.kinds.items()}


def plugin_instructions() -> str:
    parts = [f"From the {p.name} plugin:\n" + "\n".join(p.instructions) for p in PLUGINS.values() if p.instructions]
    return "\n\n".join(parts)


def summary() -> list[dict]:
    """What each loaded plugin added, for list_plugins and Studio."""
    return [{"name": p.name, "source": p.source, "via": p.via, "tools": [f.__name__ for f in p.tools],
             "kinds": list(p.kinds), "styles": p.styles, "furniture": p.furniture} for p in PLUGINS.values()]


def _reset_for_tests() -> None:
    global _loaded
    for mod in [m for m in sys.modules if m.startswith("cubemason_plugin_")]:
        sys.modules.pop(mod, None)
    PLUGINS.clear()
    ERRORS.clear()
    _loaded = False
