"""The design session as tools for an AI (Studio's staged design mode, or the MCP server).

They work on the current session (design_start makes one). Each returns the session's answer as JSON text:
the stage, what changed, the issues with their fixes, a summary, and what to do next. design_plan and
design_render return a picture. Sessions are saved next to the structures (<workspace>/designs/).
"""
from __future__ import annotations

import json
from typing import Literal

from mcstructure_mcp import server as base

from ..footprint import SHAPES
from ..styles import ROOF_SHAPES
from .build import build, massing
from .rules import ARCHES, SYSTEMS, WALL_KINDS
from .session import Session

SESSIONS: dict[str, Session] = {}
CURRENT: dict[str, str | None] = {"name": None}

Shape = Literal[tuple(SHAPES)]  # type: ignore[valid-type]
Side = Literal["N", "E", "S", "W"]
System = Literal[tuple(SYSTEMS)]  # type: ignore[valid-type]
WallKind = Literal[tuple(WALL_KINDS)]  # type: ignore[valid-type]
Arch = Literal[tuple(ARCHES)]  # type: ignore[valid-type]
Roof = Literal[tuple(ROOF_SHAPES)]  # type: ignore[valid-type]


def designs_folder():
    folder = base.WORKSPACE / "designs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def current() -> Session:
    s = SESSIONS.get(CURRENT["name"] or "")
    if s is None:
        raise ValueError("No design session: call design_start first.")
    return s


def show(s: Session) -> None:
    """Put the design as it stands into the open structure of its name, so a preview shows it."""
    d = s.derived
    if d is not None and tool_built(s) is None:
        base.STRUCTURES[s.name] = build(s.design, d) if s.design["structure"].get("system") else massing(s.design, d)


def tool_built(s: Session):
    """The finished build, if finish made one (kept as it is)."""
    return s.log and s.log[-1]["tool"] == "finish" or None


def _do(tool: str, **args) -> str:
    s = current()
    out = s.call(tool, args)
    try:
        s.save(designs_folder())
    except OSError:
        pass
    if tool not in ("status", "suggest", "plan", "render", "finish") and not out.get("error"):
        try:
            show(s)
        except Exception as e:  # noqa: BLE001 — a preview must never break the session
            out.setdefault("notes", []).append(f"(no preview: {type(e).__name__}: {e})")
    return json.dumps(out, ensure_ascii=False)


def start_session(name: str, ruleset: str = "generic", seed: int = 0, resume: bool = True) -> Session:
    """Start a session (or pick up the saved one of that name)."""
    saved = designs_folder() / f"{name}.design.json"
    if resume and name in SESSIONS:
        s = SESSIONS[name]
    elif resume and saved.exists():
        s = Session.from_json(json.loads(saved.read_text(encoding="utf-8")))
    else:
        s = Session(name, ruleset, seed)
    SESSIONS[name] = s
    CURRENT["name"] = name
    return s


# ------------------------------------------------------------------ the tools
def design_start(name: str, ruleset: str = "generic", new: bool = False) -> str:
    """Start designing a building in stages (or continue the saved design of that name; new=true starts
    over). The session leads you: brief, massing, parts, structure… Call design_status any time; every answer
    says what to do next."""
    s = start_session(name, ruleset, resume=not new)
    try:
        show(s)
    except Exception:  # noqa: BLE001
        pass
    return json.dumps(s.answer([f"design '{name}' ({s.rules.name} rules) at stage {s.stage_name()}"]), ensure_ascii=False)


def design_status() -> str:
    """Where the design is: stage, issues with their fixes, a summary, what to do next."""
    return _do("status")


def design_suggest() -> str:
    """The ruleset's suggestions for this stage (each with an id)."""
    return _do("suggest")


def design_accept_suggestion(id: str = "all") -> str:
    """Take a suggestion of this stage by its id, or all of them."""
    return _do("accept_suggestion", id=id)


def design_next_stage() -> str:
    """Finish this stage and go on (refused, with the reason, while issues are open). At the end of an
    approval's stages it stops for the person."""
    return _do("next_stage")


def design_back_to(stage: int) -> str:
    """Go back to an earlier stage to change it; later stages are derived again."""
    return _do("back_to", stage=stage)


def design_set_brief(kind: str = "house", programme: list[str] | None = None, style: str = "", people: str = "",
                     plot_width: int = 0, plot_depth: int = 0, max_height: int = 0) -> str:
    """Stage 0. What it is (house, cottage, workshop, shop, hall, tower), the rooms wanted, the style, who
    lives there; optionally the plot size and the highest it may be."""
    return _do("set_brief", kind=kind, programme=programme, style=style, people=people, plot_width=plot_width,
               plot_depth=plot_depth, max_height=max_height)


def design_set_massing(shape: Shape = "box", width: int = 9, depth: int = 7, storeys: int = 2,
                       storey_height: int = 0, front: Side = "S") -> str:
    """Stage 1. The core: footprint shape, width (along the front) and depth, storeys, storey height (floor to
    floor; 4 = 3 blocks of room; 0 = the ruleset's), and the front: the side toward the street."""
    return _do("set_massing", shape=shape, width=width, depth=depth, storeys=storeys, storey_height=storey_height,
               front=front)


def design_set_setback(storey: int, side: Side, by: int) -> str:
    """Stage 1. Pull storey `storey` (1 = the second storey) in from a side by `by` blocks; a negative `by`
    makes it stand out over the storey below (a jetty)."""
    return _do("set_setback", storey=storey, side=side, by=by)


def design_set_supports(system: System, spacing: int = 0) -> str:
    """Stage 3. How the building carries itself: walls (supports at the corners), frame (posts every few
    blocks) or piers (piers every few blocks, for arcades). spacing: blocks between supports (0 = ruleset)."""
    return _do("set_supports", system=system, spacing=spacing)


def design_set_wall(segment: str, kind: WallKind, arch: Arch | None = None) -> str:
    """Stage 3. What one wall segment (an id like S.1@0: face S, first segment, ground storey) is: solid,
    arcade (an arch between its supports: round, pointed, segmental or flat), open (posts only) or glazed."""
    return _do("set_wall", segment=segment, kind=kind, arch=arch or "")


def design_add_pier(segment: str, at: float = 0.5) -> str:
    """Stage 3. A support inside a segment (at 0..1 along it), splitting it: for a span too wide for its arch."""
    return _do("add_pier", segment=segment, at=at)


def design_set_roof(shape: Roof, ridge: Literal["x", "z"] | None = None, slope: Side | None = None) -> str:
    """Stage 3. The roof: gable (ridge along x or z), hipped, flat or lean_to (slope: the side it runs down
    to). Shaped cores take a flat roof."""
    return _do("set_roof", shape=shape, ridge=ridge or "", slope=slope or "")


def design_finish() -> str:
    """The last stage: build it as the open structure (then render or save it)."""
    return _do("finish")


def _picture(storey: int | None, view: str):
    s = current()
    d = s.derived
    if d is None:
        raise ValueError("Nothing to show yet: set the massing first.")
    struct = build(s.design, d) if s.design["structure"].get("system") else massing(s.design, d)
    if storey is None:
        yaw = {"se": 0, "sw": 90, "nw": 180, "ne": 270}.get(view, 0)
        return base._image(base.renderer().iso(struct, scale=14, yaw=yaw), f"{s.name}-design-{view}", 800)
    st = d.storeys[max(0, min(len(d.storeys) - 1, int(storey)))]
    return base._image(base.renderer().layer(struct, st.y + 2, cell=16), f"{s.name}-design-plan{storey}", 800)


def design_plan(storey: int = 0):
    """A top-down plan of a storey (0 = ground), as it stands now."""
    return _picture(int(storey), "se")


def design_render(view: Literal["se", "sw", "nw", "ne"] = "se"):
    """A 3D view as it stands now: plain volumes before the structure, the structure after."""
    return _picture(None, view)


TOOLS = [design_start, design_status, design_suggest, design_accept_suggestion, design_next_stage, design_back_to,
         design_set_brief, design_set_massing, design_set_setback, design_set_supports, design_set_wall,
         design_add_pier, design_set_roof, design_finish, design_plan, design_render]
MUTATING = {f.__name__ for f in TOOLS} - {"design_status", "design_suggest", "design_plan", "design_render"}
