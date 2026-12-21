"""A design session: the steering program that leads a designer (an AI, a person, or nobody) through the
stages and stops at the approvals (docs/design-staged-building.md).

Every tool returns the same shape: {"stage", "changed", "issues", "summary", "next"} (+ "error" and "options"
when a call was refused). Only the current stage's tools work; while an approval waits, only looking does.
Every call is logged, so a session can be saved, resumed and replayed.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..footprint import SHAPES
from ..styles import ROOF_SHAPES, STYLES
from ..rooms import ROOMS
from .floors import ROOM_MIN, VERTICAL_KINDS, auto_splits
from .model import APPROVALS, STAGES, Derived, clone, derive, new_design, stair_width, summary, usable
from .rules import ARCHES, SIDES4, SYSTEMS, WALL_KINDS, get_ruleset

#: stages the current milestone has tools for; the others are passed through with a note
READY = {0, 1, 2, 3, 4, 9}
UI_TOOLS = {"approve", "send_back", "edit_massing", "set_autopilot"}       # the person's, not the AI's
LOOK_TOOLS = {"status", "plan", "render"}


class Refused(Exception):
    def __init__(self, why: str, options: list[str] | None = None):
        super().__init__(why)
        self.options = options or []


def _approval_of(stage: int) -> str | None:
    return next((a for a, (lo, hi) in APPROVALS.items() if lo <= stage <= hi), None)


class Session:
    def __init__(self, name: str, ruleset: str = "generic", seed: int = 0, budget: int = 25):
        self.name = name
        self.rules = get_ruleset(ruleset)
        self.design = new_design(ruleset, seed)
        self.stage = 0
        self.waiting: str | None = None
        self.approved: list[str] = []
        self.comment: str | None = None
        self.autopilot: set[str] = set()
        self.budget, self.calls, self.fails = budget, 0, 0
        self.log: list[dict] = []
        self.rev = 0
        self.notes: list[str] = []
        self._derived: Derived | None = None
        self._derived_rev = -1

    # ------------------------------------------------------------------ state
    @property
    def derived(self) -> Derived | None:
        if self._derived_rev != self.rev:
            self._derived = derive(self.design, self.rules) if self.design.get("core") else None
            self._derived_rev = self.rev
            if self._derived is not None and self.stage >= 4:
                self._reach(self._derived)
        return self._derived

    def _reach(self, d: Derived) -> None:
        """Stage 4's check on the blocks: every walker gets from the ground storey to every storey (through
        the rooms as if they had doors: those come at stage 6)."""
        if len(d.storeys) < 2 or any(i["stage"] == 4 and i.get("about", "").startswith("storey") for i in d.issues):
            return
        from .build import build
        from .reach import reachable
        s = build(self.design, d, partitions=False)
        for w in self.rules.walkers:
            starts = [(x, 1, z) for x, z in d.storeys[0].inner]
            seen = reachable(s, w, starts)
            for st in d.storeys[1:]:
                if not any((x, st.y + 1, z) in seen for x, z in st.inner):
                    d.issues.append({"id": f"I{len(d.issues) + 1}", "stage": 4, "about": f"reach{st.index}",
                                     "what": f"the {w.name} cannot get up to storey {st.index + 1} (too low, too "
                                             f"narrow or too steep on the way)",
                                     "fix": ["another stair kind", "a wider stair (width)", "another wall",
                                             "taller storeys"]})

    def stage_name(self, i: int | None = None) -> str:
        i = self.stage if i is None else i
        return f"{i} {STAGES[i]}"

    def open_issues(self) -> list[dict]:
        """The issues of the stages reached so far (a later stage's checks wait until it comes)."""
        d = self.derived
        return [i for i in (d.issues if d else []) if i.get("stage", 1) <= self.stage]

    def _changed(self) -> None:
        self.rev += 1

    def _next_hint(self) -> str:
        if self.waiting:
            lo, hi = APPROVALS[self.waiting]
            return (f"Waiting for the person to approve {self.waiting} (stages {lo}-{hi}). Stop here and say in a "
                    f"line or two what you propose.")
        hints = {
            0: "set_brief (what, for whom, rooms, style), or accept_suggestion. Then next_stage.",
            1: "set_massing (shape, size, storeys, storey height, front), set_setback for upper storeys; or "
               "accept_suggestion. Then next_stage.",
            2: "Wings, towers and the plot come in a later version: next_stage.",
            3: "set_supports (system), set_wall per segment (solid, arcade with an arch, open, glazed), add_pier, "
               "set_roof; or accept_suggestion. Fix the issues, then next_stage.",
            4: "set_rooms per storey (or add_partition / set_room), then a way up from every storey but the top: "
               "add_stairs (room, wall, kind), add_ladder or add_atrium; add_chimney for a fireplace; or "
               "accept_suggestion. Fix the issues, then next_stage.",
            9: "finish builds it.",
        }
        return hints.get(self.stage, "next_stage.")

    def answer(self, changed: list[str] | None = None, error: Refused | None = None) -> dict:
        d = self.derived
        out = {"stage": self.stage_name(), "changed": changed or [],
               "issues": self.open_issues(), "summary": summary(self.design, d), "next": self._next_hint()}
        if d and d.dropped:
            out["changed"] = out["changed"] + [f"dropped: {x}" for x in d.dropped]
        if self.comment and not self.waiting:
            out["person_said"] = self.comment
        if self.notes:
            out["notes"], self.notes = self.notes, []
        if error:
            out["error"] = str(error)
            if error.options:
                out["options"] = error.options
        return out

    # ------------------------------------------------------------------ calling tools
    def call(self, tool: str, args: dict | None = None, by: str = "ai") -> dict:
        """Run a tool by name, log it, keep the budget. by: "ai" or "person"."""
        args = dict(args or {})
        fn = getattr(self, "t_" + tool, None)
        if fn is None:
            return self.answer(error=Refused(f"no tool {tool!r}", sorted(n[2:] for n in dir(self) if n.startswith("t_"))))
        if tool in UI_TOOLS and by == "ai":
            return self.answer(error=Refused(f"{tool} is the person's to do"))
        if self.waiting and tool not in LOOK_TOOLS and tool not in UI_TOOLS:
            return self.answer(error=Refused(f"approval {self.waiting} is waiting for the person; stop here"))
        try:
            changed = fn(**args) or []
        except Refused as e:
            if by == "ai":
                self.fails += 1
                self._budget()
            return self.answer(error=e)
        except TypeError as e:
            self.fails += by == "ai"
            return self.answer(error=Refused(f"bad arguments for {tool}: {e}"))
        if tool not in LOOK_TOOLS:
            self.log.append({"tool": tool, "args": args, "by": by})
        if by == "ai":
            self.calls += 1
            self.fails = 0
            self._budget()
        return self.answer(changed)

    def _budget(self) -> None:
        """Out of calls, or several failed in a row: take the suggestions up to the next approval."""
        if self.waiting or (self.calls < self.budget and self.fails < 3):
            return
        self.notes.append("The call budget for this approval is used up: took the suggestions for what was open.")
        self.autopilot_to_approval()

    def autopilot_to_approval(self) -> None:
        guard = 0
        while not self.waiting and self.stage < 9 and guard < 20:
            guard += 1
            for s in self.suggestions():
                self.call(s["call"]["tool"], s["call"]["args"], by="auto")
            before = (self.stage, self.waiting)
            self.call("next_stage", by="auto")
            if (self.stage, self.waiting) == before:
                break

    # ------------------------------------------------------------------ any stage
    def t_status(self) -> list[str]:
        return []

    def t_suggest(self) -> list[str]:
        sug = self.suggestions()
        self.notes.append("suggestions: " + json.dumps([{"id": s["id"], "what": s["what"]} for s in sug])
                          if sug else "no suggestions at this stage")
        return []

    def t_accept_suggestion(self, id: str = "all") -> list[str]:
        sug = self.suggestions()
        chosen = sug if id == "all" else [s for s in sug if s["id"] == id]
        if not chosen:
            raise Refused(f"no suggestion {id!r}", [s["id"] for s in sug] + ["all"])
        out = []
        for s in chosen:
            fn = getattr(self, "t_" + s["call"]["tool"])
            out += fn(**s["call"]["args"]) or []
        return out

    def t_next_stage(self) -> list[str]:
        if self.stage == 9:
            raise Refused("this is the last stage: finish builds it")
        need = {0: ("brief", "set_brief"), 1: ("core", "set_massing")}
        if self.stage in need and not self.design.get(need[self.stage][0]):
            raise Refused(f"stage {self.stage} is not done yet", [need[self.stage][1], "accept_suggestion"])
        if self.stage == 3 and not (self.design["structure"].get("system") and self.design["structure"].get("roof")):
            raise Refused("choose the support system and the roof first", ["set_supports", "set_roof", "accept_suggestion"])
        issues = self.open_issues()
        if issues:
            raise Refused(f"{len(issues)} issues to fix first", [i["id"] + ": " + "; ".join(i["fix"]) for i in issues])
        here = _approval_of(self.stage)
        nxt = self.stage + 1
        while nxt < 9 and nxt not in READY:
            nxt += 1
        if here and APPROVALS[here][1] < nxt and here not in self.approved:
            if here in self.autopilot:
                self.approved.append(here)
                self.notes.append(f"approval {here} on autopilot: approved")
            else:
                self.waiting = here
                self.calls = 0
                return [f"stages {APPROVALS[here][0]}-{APPROVALS[here][1]} done: approval {here} is waiting"]
        skipped = [STAGES[k] for k in range(self.stage + 1, nxt)]
        self.stage = nxt
        return [f"now stage {self.stage_name()}"] + ([f"skipped (later versions): {', '.join(skipped)}"] if skipped else [])

    def t_back_to(self, stage: int) -> list[str]:
        stage = int(stage)
        if not 0 <= stage <= self.stage:
            raise Refused(f"go back to an earlier stage (0-{self.stage})")
        self.stage = stage
        self.approved = [a for a in self.approved if APPROVALS[a][1] < stage]
        return [f"back at stage {self.stage_name()}; later approvals will be asked again"]

    def t_pin(self, id: str) -> list[str]:
        if id not in self.design["pins"]:
            self.design["pins"].append(id)
        return [f"pinned {id}"]

    def t_unpin(self, id: str) -> list[str]:
        self.design["pins"] = [p for p in self.design["pins"] if p != id]
        return [f"unpinned {id}"]

    def t_plan(self, storey: int = 0) -> list[str]:
        return []

    def t_render(self, view: str = "se") -> list[str]:
        return []

    # ------------------------------------------------------------------ stage tools
    def _at(self, *stages: int) -> None:
        if self.stage not in stages:
            raise Refused(f"that belongs to stage {' or '.join(map(str, stages))}; this is stage {self.stage_name()}",
                          [f"back_to({stages[0]})"] if stages[0] < self.stage else ["next_stage"])

    def t_set_brief(self, kind: str = "house", programme: list[str] | None = None, style: str = "",
                    people: str = "", plot_width: int = 0, plot_depth: int = 0, max_height: int = 0) -> list[str]:
        self._at(0)
        if kind not in self.rules.programmes:
            raise Refused(f"unknown kind {kind!r}", list(self.rules.programmes))
        style = style or self.rules.style
        if style not in STYLES or (self.rules.styles and style not in self.rules.styles):
            raise Refused(f"unknown style {style!r}", list(self.rules.styles or STYLES))
        self.design["brief"] = {"kind": kind, "programme": list(programme or self.rules.programmes[kind]),
                                "style": style, "for": people or "its people"}
        site = {}
        if plot_width or plot_depth:
            if not (plot_width and plot_depth):
                raise Refused("give both plot_width and plot_depth, or neither")
            site["plot"] = [int(plot_width), int(plot_depth)]
        if max_height:
            site["max_height"] = int(max_height)
        self.design["site"] = site
        self._changed()
        return [f"brief: {kind}, rooms {', '.join(self.design['brief']['programme'])}, style {style}"]

    def t_set_massing(self, shape: str = "box", width: int = 9, depth: int = 7, storeys: int = 2,
                      storey_height: int = 0, front: str = "S") -> list[str]:
        self._at(1)
        r = self.rules
        if shape not in r.shapes:
            raise Refused(f"shape {shape!r} is not allowed", list(r.shapes))
        if front not in SIDES4:
            raise Refused("front is the side toward the street", list(SIDES4))
        lo, hi = r.sizes
        if not (lo <= int(width) <= hi and lo <= int(depth) <= hi):
            raise Refused(f"width and depth must be {lo}-{hi}")
        if not 1 <= int(storeys) <= r.max_storeys:
            raise Refused(f"storeys 1-{r.max_storeys}")
        h = int(storey_height) or r.storey_height
        if not r.storey_heights[0] <= h <= r.storey_heights[1]:
            raise Refused(f"storey height {r.storey_heights[0]}-{r.storey_heights[1]} (4 = 3 blocks of room)")
        old = self.design.get("core") or {}
        self.design["core"] = {"shape": shape, "width": int(width), "depth": int(depth), "storeys": int(storeys),
                               "storey_height": h, "front": front,
                               "setback": {k: v for k, v in (old.get("setback") or {}).items() if int(k) < int(storeys)}}
        self._changed()
        return [f"core: {shape} {width} x {depth}, {storeys} storeys of {h}, front {front}"]

    def t_set_setback(self, storey: int, side: str, by: int) -> list[str]:
        """Pull storey `storey` (1 = the second) in from `side` by `by` blocks; negative stands out over the one
        below (as far as the ruleset's cantilever allows)."""
        self._at(1)
        core = self.design.get("core")
        if not core:
            raise Refused("set the massing first", ["set_massing"])
        if not 1 <= int(storey) < core["storeys"]:
            raise Refused(f"storey 1-{core['storeys'] - 1} (0 is the ground storey, which cannot be set back)")
        if side not in SIDES4:
            raise Refused("side", list(SIDES4))
        sb = core.setdefault("setback", {}).setdefault(str(int(storey)), {})
        sb[side] = int(by)
        if not sb[side]:
            del sb[side]
        self._changed()
        return [f"storey {int(storey) + 1}: {'set back' if int(by) > 0 else 'out'} {abs(int(by))} on {side}"]

    def t_set_supports(self, system: str, spacing: int = 0) -> list[str]:
        self._at(3)
        if system not in self.rules.systems:
            raise Refused(f"unknown system {system!r}", [f"{s}: {SYSTEMS[s]}" for s in self.rules.systems])
        self.design["structure"]["system"] = system
        self.design["structure"]["spacing"] = int(spacing) or None
        self._changed()
        return [f"supports: {system}" + (f" every {spacing}" if spacing else "")]

    def _segment(self, segment: str):
        d = self.derived
        s = d.segment(segment) if d else None
        if not s:
            ids = [x.id for x in d.segments()] if d else []
            raise Refused(f"no segment {segment!r}", ids[:40])
        return s

    def t_set_wall(self, segment: str, kind: str, arch: str = "") -> list[str]:
        self._at(3)
        s = self._segment(segment)
        if kind not in WALL_KINDS:
            raise Refused(f"unknown wall kind {kind!r}", [f"{k}: {v}" for k, v in WALL_KINDS.items()])
        if kind == "arcade":
            arch = arch or "round"
            if arch not in self.rules.arches:
                raise Refused(f"unknown arch {arch!r}", [f"{a} (up to {m} wide)" for a, m in self.rules.arches.items()])
        walls = self.design["structure"]["walls"]
        d = self.derived
        # one decision per segment: drop those that land on this one
        keep = []
        for w in walls:
            sts = d.storeys[w["storey"]].segments if w["storey"] < len(d.storeys) else []
            cands = [x for x in sts if x.face == w["face"]]
            hit = min(cands, key=lambda x: (abs(x.t - w["t"]), x.index)) if cands else None
            if not (hit and hit.id == s.id):
                keep.append(w)
        keep.append({"storey": s.storey, "face": s.face, "t": round(s.t, 4), "kind": kind,
                     **({"arch": arch} if kind == "arcade" else {})})
        self.design["structure"]["walls"] = keep
        self._changed()
        return [f"{s.id}: {kind}" + (f" ({arch} arch)" if kind == "arcade" else "")]

    def t_add_pier(self, segment: str, at: float = 0.5) -> list[str]:
        """A support inside a segment (at 0..1 along it, as seen from outside), splitting it in two."""
        self._at(3)
        s = self._segment(segment)
        d = self.derived
        face = d.storeys[s.storey].faces[s.face]
        cell = s.cells[max(0, min(len(s.cells) - 1, round(float(at) * (len(s.cells) - 1))))]
        n = len(face.cells)
        t = face.cells.index(cell) / max(1, n - 1)
        self.design["structure"]["piers"].append({"face": s.face, "t": round(t, 4)})
        self._changed()
        return [f"a pier in {s.id} (on every storey of face {s.face})"]

    def t_set_roof(self, shape: str, ridge: str = "", slope: str = "") -> list[str]:
        self._at(3)
        if shape not in ROOF_SHAPES:
            raise Refused(f"unknown roof {shape!r}", list(ROOF_SHAPES))
        core = self.design.get("core") or {}
        if core.get("shape", "box") != "box" and shape != "flat":
            raise Refused(f"a {core.get('shape')} core takes a flat roof", ["flat"])
        roof = {"shape": shape}
        if shape == "gable":
            roof["ridge"] = ridge if ridge in ("x", "z") else ("x" if core.get("width", 0) >= core.get("depth", 0)
                                                               and core.get("front") in ("N", "S") else "z")
        if shape == "lean_to":
            roof["slope"] = slope if slope in SIDES4 else "S"
        self.design["structure"]["roof"] = roof
        self._changed()
        return [f"roof: {shape}" + (f", ridge along {roof['ridge']}" if "ridge" in roof else "")]

    # ---- stage 4: rooms and vertical elements
    def _room(self, rid: str):
        d = self.derived
        r = d.room(rid) if d else None
        if r is None:
            ids = [f"{x.id} ({x.type}, storey {x.storey + 1})" for rs in (d.rooms.values() if d else []) for x in rs.values()]
            raise Refused(f"no room {rid!r}", ids)
        return r

    def _floor(self, storey: int) -> dict:
        return self.design.setdefault("floors", {}).setdefault(str(int(storey)), {"splits": [], "types": {}})

    def t_set_rooms(self, storey: int, rooms: list[str]) -> list[str]:
        """Split a storey into rooms of these types (the program draws the partitions)."""
        self._at(4)
        d = self.derived
        if not 0 <= int(storey) < len(d.storeys):
            raise Refused(f"storey 0-{len(d.storeys) - 1} (0 = the ground storey)")
        bad = [r for r in rooms if r not in ROOM_TYPES]
        if bad or not rooms:
            raise Refused(f"unknown room types {bad}" if bad else "name at least one room", sorted(ROOM_TYPES))
        st = d.storeys[int(storey)]
        splits = auto_splits(st.index, st.inner, list(rooms))
        f = self._floor(storey)
        f["splits"] = splits
        self._changed()
        ids = sorted(self.derived.rooms[st.index])
        f["types"] = dict(zip(ids, rooms)) if len(ids) == len(rooms) else {ids[0]: rooms[0]}
        self._changed()
        return [f"storey {int(storey) + 1}: " + ", ".join(f"{i} {t}" for i, t in f["types"].items())]

    def t_add_partition(self, room: str, axis: str, at: float = 0.5) -> list[str]:
        """Split a room with a wall: axis z runs north-south (rooms west and east of it), axis x east-west
        (rooms north and south); at 0..1 across the room."""
        self._at(4)
        r = self._room(room)
        if axis not in ("x", "z"):
            raise Refused("axis x (a wall running east-west) or z (north-south)", ["x", "z"])
        f = self._floor(r.storey)
        f["splits"].append({"room": r.id, "axis": axis, "at": round(float(at), 3)})
        self._changed()
        d = self.derived
        if d.room(r.id + "a") is None:
            f["splits"].pop()
            self._changed()
            raise Refused(f"{r.id} is too small to split that way", [f"add_partition({r.id}, {'x' if axis == 'z' else 'z'})"])
        if r.type != "none":
            f["types"].pop(r.id, None)
            f["types"][r.id + "a"] = r.type
        self._changed()
        return [f"{r.id} split into {r.id}a ({'west' if axis == 'z' else 'north'}) and {r.id}b"]

    def t_remove_partition(self, room: str) -> list[str]:
        """Take away the partition that split `room` (and the ones inside its parts)."""
        self._at(4)
        storey = int(room[1]) if len(room) > 1 and room[1].isdigit() else -1
        f = self._floor(storey)
        before = len(f["splits"])
        f["splits"] = [s for s in f["splits"] if not s["room"].startswith(room)]
        f["types"] = {k: v for k, v in f["types"].items() if not (k.startswith(room) and k != room)}
        if len(f["splits"]) == before:
            raise Refused(f"no partition splits {room}", sorted({s["room"] for s in f["splits"]}))
        self._changed()
        return [f"{room} is one room again"]

    def t_set_room(self, room: str, type: str) -> list[str]:
        self._at(4)
        r = self._room(room)
        if type not in ROOM_TYPES:
            raise Refused(f"unknown room type {type!r}", sorted(ROOM_TYPES))
        self._floor(r.storey)["types"][r.id] = type
        self._changed()
        return [f"{r.id}: {type}"]

    def _add_vertical(self, kind: str, room: str, wall: str = "N", **extra) -> list[str]:
        self._at(4)
        r = self._room(room)
        if wall not in SIDES4:
            raise Refused("wall: the room's side", list(SIDES4))
        if kind not in self.rules.verticals:
            raise Refused(f"this ruleset has no {kind}", list(self.rules.verticals))
        prefix = {"atrium": "AT", "ladder": "LD", "chimney": "CH"}.get(kind, "ST")
        n = 1 + sum(1 for v in self.design["vertical"] if v["id"].startswith(prefix))
        spec = {"id": f"{prefix}{n}", "kind": kind, "room": r.id, "wall": wall, **{k: v for k, v in extra.items() if v}}
        self.design["vertical"].append(spec)
        self._changed()
        v = next(x for x in self.derived.verticals if x.id == spec["id"])
        if v.error:
            self.design["vertical"].pop()
            self._changed()
            raise Refused(v.error, self._fits(r.storey, kind, extra.get("width") or 0))
        what = {"atrium": "an atrium", "ladder": "a ladder", "chimney": "a chimney"}.get(kind, f"a {kind} stair")
        return [f"{spec['id']}: {what} in {r.id} against its {wall} wall" +
                ("" if kind == "chimney" else f", storey {r.storey + 1} to {r.storey + 2}")]

    def _fits(self, storey: int, kind: str, width: int = 0) -> list[str]:
        """Where a vertical element of this kind (or another) would fit on a storey: the options to offer."""
        d = self.derived
        out = []
        for k in [kind] + [x for x in ("straight", "L", "U", "spiral", "ladder") if x != kind]:
            if k not in self.rules.verticals:
                continue
            for r in sorted(d.rooms.get(storey, {}).values(), key=lambda r: -r.area):
                for wall in SIDES4:
                    trial = clone(self.design)
                    trial["vertical"].append({"id": "TRY", "kind": k, "room": r.id, "wall": wall,
                                              **({"width": width} if width else {})})
                    v = next(x for x in derive(trial, self.rules).verticals if x.id == "TRY")
                    if not v.error:
                        out.append(f"add_{'stairs' if k not in ('ladder', 'atrium', 'chimney') else k}"
                                   f"(room={r.id}, wall={wall}" + (f", kind={k}" if k not in ('ladder', 'atrium', 'chimney') else "") + ")")
                    if len(out) >= 6:
                        return out
        return out

    def t_add_stairs(self, room: str, wall: str, kind: str = "straight", width: int = 0) -> list[str]:
        """Stairs up from `room`'s storey to the next, against one of the room's walls: straight, L, U or
        spiral; width 0 = as wide as the ruleset's walkers need."""
        if kind not in ("straight", "L", "U", "spiral"):
            raise Refused("stair kinds", ["straight", "L", "U", "spiral"])
        return self._add_vertical(kind, room, wall, width=int(width))

    def t_add_ladder(self, room: str, wall: str) -> list[str]:
        return self._add_vertical("ladder", room, wall)

    def t_add_atrium(self, room: str, r: float = 2.0) -> list[str]:
        return self._add_vertical("atrium", room, "N", r=float(r))

    def t_add_chimney(self, room: str, wall: str) -> list[str]:
        return self._add_vertical("chimney", room, wall)

    def t_remove_vertical(self, id: str) -> list[str]:
        self._at(4)
        before = len(self.design["vertical"])
        self.design["vertical"] = [v for v in self.design["vertical"] if v["id"] != id]
        if len(self.design["vertical"]) == before:
            raise Refused(f"no {id!r}", [v["id"] for v in self.design["vertical"]])
        self._changed()
        return [f"removed {id}"]

    def t_finish(self) -> list[str]:
        self._at(9)
        from mcstructure_mcp import server as base
        from .build import build
        d = self.derived
        s = build(self.design, d)
        base.STRUCTURES[self.name] = s
        return [f"built '{self.name}': {' x '.join(map(str, s.size))}, {len(s.blocks)} blocks"]

    # ------------------------------------------------------------------ the person's tools
    def t_approve(self, approval: str) -> list[str]:
        if self.waiting != approval:
            raise Refused(f"approval {approval} is not waiting")
        self.approved.append(approval)
        self.waiting, self.comment, self.calls, self.fails = None, None, 0, 0
        nxt = APPROVALS[approval][1] + 1
        while nxt < 9 and nxt not in READY:
            nxt += 1
        self.stage = nxt
        return [f"approval {approval} given; now stage {self.stage_name()}"]

    def t_send_back(self, approval: str, comment: str) -> list[str]:
        if self.waiting != approval:
            raise Refused(f"approval {approval} is not waiting")
        self.waiting, self.comment, self.calls, self.fails = None, comment.strip(), 0, 0
        self.stage = max(1, APPROVALS[approval][0])
        return [f"approval {approval} sent back: {self.comment}"]

    def t_edit_massing(self, **changes) -> list[str]:
        """The person changes the massing while approval A waits: the change is pinned."""
        if self.waiting != "A":
            raise Refused("the massing is edited while approval A waits")
        core = dict(self.design.get("core") or {})
        stage, waiting = self.stage, self.waiting
        self.stage, self.waiting = 1, None
        try:
            out = self.t_set_massing(**{k: core.get(k) for k in ("shape", "width", "depth", "storeys",
                                                                   "storey_height", "front")} | changes)
            for sk, sides in (changes.get("setback") or {}).items():
                for side, by in sides.items():
                    out += self.t_set_setback(int(sk), side, int(by))
        finally:
            self.stage, self.waiting = stage, waiting
        self.t_pin("massing")
        return out + ["pinned the massing"]

    def t_set_autopilot(self, approval: str, on: bool = True) -> list[str]:
        (self.autopilot.add if on else self.autopilot.discard)(approval)
        return [f"autopilot for {approval}: {'on' if on else 'off'}"]

    # ------------------------------------------------------------------ suggestions
    def suggestions(self) -> list[dict]:
        r, b = self.rules, self.design.get("brief") or {}
        pins = set(self.design.get("pins") or [])
        out = []

        def add(what: str, tool: str, **args) -> None:
            out.append({"id": f"G{len(out) + 1}", "what": what, "call": {"tool": tool, "args": args}})

        if self.stage == 0 and not b:
            add(f"a house in {r.style}", "set_brief", kind="house", style=r.style)
        elif self.stage == 1 and not self.design.get("core") and "massing" not in pins:
            w, dpt, n = r.footprints.get(b.get("kind", "house"), (9, 7, 2))
            add(f"a box {w} x {dpt}, {n} storeys of {r.storey_height}, front S", "set_massing", shape="box",
                width=w, depth=dpt, storeys=n, storey_height=r.storey_height, front="S")
        elif self.stage == 4:
            d = self.derived
            floors = self.design.get("floors") or {}
            plan = _programme(b.get("programme") or r.programmes.get(b.get("kind", "house"), ["living"]), len(d.storeys))
            for st in d.storeys:
                if str(st.index) not in floors and f"rooms{st.index}" not in pins:
                    add(f"storey {st.index + 1}: {', '.join(plan[st.index])}", "set_rooms", storey=st.index,
                        rooms=plan[st.index])
            if not out:
                for i in range(len(d.storeys) - 1):
                    ways = [v for v in d.verticals if v.storey == i and not v.error and v.kind != "chimney"]
                    if any(all(usable(v.kind, getattr(v, "width", 1), w) for w in r.walkers) for v in ways):
                        continue
                    for opt in self._fits(i, "straight"):
                        kind = "straight"
                        args = dict(kv.split("=") for kv in opt[opt.index("(") + 1:-1].split(", "))
                        tool = opt[:opt.index("(")]
                        k = args.pop("kind", None)
                        if tool == "add_stairs":
                            kind = k or "straight"
                            if not all(usable(kind, stair_width(r), w) for w in r.walkers):
                                continue
                            add(f"a {kind} stair in {args['room']} against its {args['wall']} wall", "add_stairs",
                                room=args["room"], wall=args["wall"], kind=kind)
                        elif tool == "add_ladder" and all(usable("ladder", 1, w) for w in r.walkers):
                            add(f"a ladder in {args['room']}", "add_ladder", room=args["room"], wall=args["wall"])
                        else:
                            continue
                        break
        elif self.stage == 3:
            st = self.design["structure"]
            if not st.get("system") and "supports" not in pins:
                add(f"{r.system}: {SYSTEMS[r.system]}", "set_supports", system=r.system)
            if not st.get("roof") and "roof" not in pins:
                core = self.design.get("core") or {}
                shape = "flat" if core.get("shape", "box") != "box" else STYLES[b.get("style", r.style)].roof_shape
                add(f"a {shape} roof", "set_roof", shape=shape)
        return out

    # ------------------------------------------------------------------ saving and replaying
    def to_json(self) -> dict:
        return {"name": self.name, "ruleset": self.rules.name, "budget": self.budget, "design": clone(self.design),
                "stage": self.stage, "waiting": self.waiting, "approved": list(self.approved),
                "comment": self.comment, "autopilot": sorted(self.autopilot), "log": list(self.log)}

    def save(self, folder: str | Path) -> Path:
        p = Path(folder) / f"{self.name}.design.json"
        p.write_text(json.dumps(self.to_json(), indent=1), encoding="utf-8")
        return p

    @classmethod
    def from_json(cls, data: dict) -> "Session":
        s = cls(data["name"], data.get("ruleset", "generic"), data["design"].get("seed", 0), data.get("budget", 25))
        s.design = clone(data["design"])
        s.stage, s.waiting = data.get("stage", 0), data.get("waiting")
        s.approved, s.comment = list(data.get("approved") or []), data.get("comment")
        s.autopilot, s.log = set(data.get("autopilot") or []), list(data.get("log") or [])
        s._changed()
        return s

    @classmethod
    def replay(cls, name: str, log: list[dict], ruleset: str = "generic", seed: int = 0) -> "Session":
        """A new session with the same calls made again: the same design."""
        s = cls(name, ruleset, seed)
        for entry in log:
            s.call(entry["tool"], entry["args"], by=entry.get("by", "ai") if entry["tool"] not in UI_TOOLS else "person")
        return s


ROOM_TYPES = set(ROOMS) | set(ROOM_MIN) - {"none"}
GROUND = ("living", "kitchen", "dining", "shop", "workshop", "tavern", "bakery", "hall", "barn", "stable")


def _programme(rooms: list[str], storeys: int) -> list[list[str]]:
    """Share a building's rooms out over its storeys: the public rooms below, the private ones above, at
    least one room each."""
    ground = [r for r in rooms if r in GROUND] or rooms[:1]
    rest = [r for r in rooms if r not in ground]
    out = [ground] + [[] for _ in range(storeys - 1)]
    for k, r in enumerate(rest):
        out[1 + k % max(1, storeys - 1) if storeys > 1 else 0].append(r)
    for i in range(1, storeys):
        out[i] = out[i] or ["bedroom" if i == 1 else "storage"]
    return out
