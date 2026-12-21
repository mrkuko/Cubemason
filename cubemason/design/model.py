"""The staged design model (blueprint v2): the decisions, and everything derived from them.

A design is a dict of decisions (saved as JSON, "version": 2). derive() works out the geometry and checks it:
the plot, the core's storeys and outlines, its faces (named by compass direction), supports, wall segments
between them and their bays, slabs, beams, roof, and the issues (docs/design-staged-building.md).

Decisions are anchored to the structure, not to cells: a wall decision names its storey, its face and where
along the face it is (t, 0..1), so it finds its segment again when the building changes size.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

from ..core import bay_posts
from ..footprint import Walls, edge, shape_cells
from ..geometry import rect_cells
from ..ornament import ANY_SHAPE_ROOFS, PROFILE_ROOFS, roof_top
from ..styles import ROOF_SHAPES
from ..styles import get_style
from . import arches
from .floors import ROOM_MIN, Room, Vertical, place, split_rooms
from .rules import ARCHES, SIDES4, WALL_KINDS, Ruleset

STAGES = ("brief", "massing", "parts", "structure", "floors", "outside", "doors", "windows", "furniture", "finish")
#: approval -> (first stage, last stage) it covers
APPROVALS = {"A": (0, 2), "B": (3, 4), "C": (5, 7), "D": (8, 8)}
COMPASS = ("E", "SE", "S", "SW", "W", "NW", "N", "NE")


def new_design(ruleset: str = "generic", seed: int = 0) -> dict:
    return {"version": 2, "ruleset": ruleset, "seed": seed, "brief": {}, "site": {}, "core": {},
            "structure": {"system": None, "spacing": None, "walls": [], "piers": [], "roof": None},
            "floors": {}, "vertical": [], "entrance": None, "doors": [], "windows": {}, "furniture": {},
            "pins": []}


# ------------------------------------------------------------------ derived geometry
@dataclass
class Segment:
    id: str
    face: str
    index: int
    storey: int
    cells: list[tuple[int, int]]           # the wall cells between its two supports, left to right
    t: float                               # where its middle is along the face, 0..1
    side: str                              # the compass side its cells face (N/E/S/W)
    kind: str = "solid"
    arch: str | None = None
    bays: list[list[tuple[int, int]]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return len(self.cells)


@dataclass
class Storey:
    index: int
    y: int                                 # the floor level (the slab under it)
    height: int
    box: tuple[int, int, int, int]
    cells: set
    walls: Walls
    faces: dict[str, object]               # name -> footprint.Face
    supports: dict[tuple[int, int], str]   # cell -> kind (corner, post, pier)
    segments: list[Segment]

    @property
    def inner(self) -> set:
        return self.cells - self.walls.rim


@dataclass
class Derived:
    plot: tuple[int, int]
    box: tuple[int, int, int, int]
    shape: str
    front: str
    storeys: list[Storey]
    beams: dict[int, list[tuple[int, int]]]     # storey -> cells of beams under its walls (at its floor)
    overhangs: dict[int, list[tuple[int, int]]]
    roof: dict
    top_y: int
    issues: list[dict]
    dropped: list[str]
    rooms: dict[int, dict[str, Room]] = field(default_factory=dict)
    partitions: dict[int, set] = field(default_factory=dict)
    verticals: list[Vertical] = field(default_factory=list)
    doors: list = field(default_factory=list)
    windows: list = field(default_factory=list)
    furniture: list = field(default_factory=list)        # interior.Placed
    dark: dict = field(default_factory=dict)             # room id -> floor cells left dark

    def room(self, rid: str) -> Room | None:
        for rooms in self.rooms.values():
            if rid in rooms:
                return rooms[rid]
        return None

    def segment(self, sid: str) -> Segment | None:
        for st in self.storeys:
            for s in st.segments:
                if s.id == sid:
                    return s
        return None

    def segments(self) -> list[Segment]:
        return [s for st in self.storeys for s in st.segments]


def compass(nx: float, nz: float) -> str:
    a = math.degrees(math.atan2(nz, nx))
    return COMPASS[round(a / 45) % 8]


def face_names(faces: list) -> list[str]:
    """Compass names for the faces of an outline; numbered (F1, F2…) when two would share a name."""
    names = [compass(*f.normal) for f in faces]
    if len(set(names)) == len(names):
        return names
    start = min(range(len(faces)), key=lambda i: (abs(math.atan2(faces[i].normal[1], faces[i].normal[0]) + math.pi / 2), i))
    return [f"F{(i - start) % len(faces) + 1}" for i in range(len(faces))]


def _placement(core: dict, rules: Ruleset, site: dict) -> tuple[tuple[int, int], tuple[int, int, int, int]]:
    """The plot and the core's box on it: the front faces the street with the front yard before it."""
    w, d, front = int(core["width"]), int(core["depth"]), core.get("front", "S")
    m, fy = rules.margin, rules.front_yard
    bx, bz = (w, d) if front in ("N", "S") else (d, w)         # width runs along the front
    need = {"S": (bx + 2 * m, bz + m + fy), "N": (bx + 2 * m, bz + m + fy),
            "E": (bx + m + fy, bz + 2 * m), "W": (bx + m + fy, bz + 2 * m)}[front]
    px, pz = site.get("plot") or need
    px, pz = max(px, need[0]), max(pz, need[1])
    cx, cz = (px - bx) // 2, (pz - bz) // 2
    x1, z1 = {"S": (cx, pz - fy - bz), "N": (cx, fy), "E": (px - fy - bx, cz), "W": (fy, cz)}[front]
    return (px, pz), (x1, z1, x1 + bx - 1, z1 + bz - 1)


def _storey_boxes(core: dict, box: tuple[int, int, int, int]) -> list[tuple[int, int, int, int]]:
    boxes, cur = [box], box
    for i in range(1, int(core["storeys"])):
        sb = (core.get("setback") or {}).get(str(i), {})
        x1, z1, x2, z2 = cur
        cur = (x1 + sb.get("W", 0), z1 + sb.get("N", 0), x2 - sb.get("E", 0), z2 - sb.get("S", 0))
        boxes.append(cur)
    return boxes


def derive(design: dict, rules: Ruleset) -> Derived:
    core, st_dec = design.get("core") or {}, design.get("structure") or {}
    if not core:
        raise ValueError("No massing yet (stage 1).")
    issues: list[dict] = []

    def issue(what: str, fix: list[str], about: str = "", stage: int = 1) -> None:
        """An issue for the stage that can fix it (only stages reached count)."""
        issues.append({"id": f"I{len(issues) + 1}", "what": what, "fix": fix, "stage": stage,
                       **({"about": about} if about else {})})

    shape = core.get("shape", "box")
    plot, box = _placement(core, rules, design.get("site") or {})
    h = int(core.get("storey_height") or rules.storey_height)
    boxes = _storey_boxes(core, box)
    whole = shape_cells(box, shape)
    system = st_dec.get("system") or rules.system
    spacing = int(st_dec.get("spacing") or rules.spacing)

    storeys: list[Storey] = []
    for i, sbox in enumerate(boxes):
        if sbox[2] - sbox[0] < 2 or sbox[3] - sbox[1] < 2:
            issue(f"storey {i + 1} is set back to nothing", [f"set_setback({i}, …) smaller"])
            sbox = boxes[i - 1] if i else box
        grows = sbox[0] < box[0] or sbox[1] < box[1] or sbox[2] > box[2] or sbox[3] > box[3]
        if shape == "box":
            cells, walls = rect_cells(*sbox), None
            walls = Walls.of(cells, sbox)
        elif grows:
            issue(f"storey {i + 1}: only a box shape can stand out over the storey below", ["use a setback ≥ 0"])
            sbox, cells = box, whole
            walls = Walls.of(cells, box, shape)
        else:
            cells = {c for c in whole if sbox[0] <= c[0] <= sbox[2] and sbox[1] <= c[1] <= sbox[3]}
            walls = Walls.of(cells, box, shape, clip=sbox)
        inner = cells - walls.rim
        if inner:
            xs, zs = [x for x, _ in inner], [z for _, z in inner]
            if min(max(xs) - min(xs), max(zs) - min(zs)) + 1 < 2:
                issue(f"storey {i + 1} is too narrow inside", ["set back less", "make the core wider"])
        names = face_names(walls.faces)
        faces = dict(zip(names, walls.faces))
        supports: dict[tuple[int, int], str] = {}
        segs: list[Segment] = []
        piers = [p for p in st_dec.get("piers") or []]
        for name, f in faces.items():
            n = len(f.cells)
            if n == 0:
                continue
            idx = {0, n - 1} if system == "walls" else set(bay_posts(n, spacing))
            for p in piers:
                if p["face"] == name:
                    idx.add(max(0, min(n - 1, round(float(p["t"]) * (n - 1)))))
            idx = sorted(idx)
            for k in idx:
                c = f.cells[k]
                supports.setdefault(c, "corner" if c in walls.corners else ("post" if system == "frame" else "pier"))
            for j, (a, b) in enumerate(zip(idx, idx[1:])):
                run = [c for c in f.cells[a + 1:b] if c not in walls.corners]
                if not run:
                    continue
                side = walls.side(*run[0]) or f.side
                segs.append(Segment(f"{name}.{len([s for s in segs if s.face == name]) + 1}@{i}", name, j, i, run,
                                    ((a + b) / 2) / max(1, n - 1), {"north": "N", "east": "E", "south": "S",
                                                                     "west": "W"}[side]))
        storeys.append(Storey(i, i * h, h, sbox, cells, walls, faces, supports, segs))

    # wall decisions: each finds the nearest segment on its storey and face
    dropped = []
    for dec in st_dec.get("walls") or []:
        st = storeys[dec["storey"]] if dec.get("storey", 99) < len(storeys) else None
        cands = [s for s in (st.segments if st else []) if s.face == dec.get("face")]
        if not cands:
            dropped.append(f"wall {dec.get('face')} on storey {int(dec.get('storey', 0)) + 1} ({dec.get('kind')}): that face is gone")
            continue
        s = min(cands, key=lambda s: (abs(s.t - float(dec.get("t", .5))), s.index))
        s.kind = dec.get("kind", "solid")
        s.arch = dec.get("arch") if s.kind == "arcade" else None
    for s in (s for st in storeys for s in st.segments):
        if s.kind == "arcade":
            s.arch = s.arch or "round"
            s.bays = [list(s.cells)]
        else:
            n = max(1, math.ceil(s.width / 3))
            cuts = [round(k * s.width / n) for k in range(n + 1)]
            s.bays = [s.cells[cuts[k]:cuts[k + 1]] for k in range(n) if cuts[k + 1] > cuts[k]]

    # spans and arches
    tallest = max(w.height for w in rules.walkers)
    for s in (s for st in storeys for s in st.segments):
        if s.kind == "arcade":
            most = rules.arches.get(s.arch, 0)
            if s.arch not in rules.arches:
                issue(f"{s.id}: this ruleset has no {s.arch} arch", [f"set_wall({s.id}, arcade, {a})" for a in rules.arches], s.id, stage=3)
            elif s.width > most:
                better = [a for a, m in rules.arches.items() if m >= s.width]
                issue(f"{s.id} is {s.width} wide: too wide for a {s.arch} arch (at most {most})",
                      [f"add_pier({s.id})"] + [f"set_wall({s.id}, arcade, {a})" for a in better], s.id, stage=3)
            elif arches.clear_height(s.arch, s.width, h - 1) < math.ceil(tallest):
                issue(f"{s.id}: a {s.arch} arch {s.width} wide leaves only "
                      f"{arches.clear_height(s.arch, s.width, h - 1)} blocks to walk under in a storey of {h}",
                      [f"set_wall({s.id}, arcade, segmental)", f"set_wall({s.id}, arcade, flat)", "a taller storey"], s.id, stage=3)

    # the load path: every wall of a storey stands on something
    beams: dict[int, list] = {}
    overhangs: dict[int, list] = {}
    for i in range(1, len(storeys)):
        lower, upper = storeys[i - 1], storeys[i]
        below_seg = {c: s for s in lower.segments for c in s.cells}
        weak: set[str] = set()
        out_by_face: dict[str, int] = {}
        for name, f in upper.faces.items():
            run_beam = []
            for c in f.cells + [None]:
                if c is not None and c in lower.inner:
                    run_beam.append(c)
                    continue
                if run_beam:
                    beams.setdefault(i, []).extend(run_beam)
                    if len(run_beam) > rules.beam_span:
                        issue(f"the {name} wall of storey {i + 1} stands on a beam {len(run_beam)} long "
                              f"(at most {rules.beam_span})", [f"set back less on storey {i + 1}",
                                                                  "add a wall below it (a later stage)"], f"{name}@{i}")
                    run_beam = []
                if c is None:
                    break
                if c in lower.supports:
                    continue
                if c in below_seg:
                    s = below_seg[c]
                    if s.kind in ("open", "glazed") and s.width > rules.open_span and s.id not in weak:
                        weak.add(s.id)
                        issue(f"{s.id} is {s.kind} and {s.width} wide, under the wall of storey {i + 1} "
                              f"(nothing carries more than {rules.open_span})",
                              [f"add_pier({s.id})", f"set_wall({s.id}, arcade, round)", f"set_wall({s.id}, solid)"], s.id, stage=3)
                    continue
                if c not in lower.cells:
                    out = min(abs(c[0] - x) + abs(c[1] - z) for x, z in lower.walls.rim)
                    out_by_face[name] = max(out_by_face.get(name, 0), out)
                    if out <= rules.cantilever:
                        overhangs.setdefault(i, []).append(c)
        for name, out in out_by_face.items():
            if out > rules.cantilever:
                issue(f"the {name} wall of storey {i + 1} stands on nothing: up to {out} blocks out over the storey "
                      f"below (at most {rules.cantilever})",
                      [f"set_setback(storey={i}, side={name}, by=-{rules.cantilever})" if name in SIDES4 else
                       f"set_setback(storey={i}) on the side that stands out, by -{rules.cantilever} or more"],
                      f"{name}@{i}")

    # the site
    top_storey = storeys[-1]
    roof = dict(st_dec.get("roof") or {"shape": "flat" if shape != "box" else "gable"})
    if roof.get("shape") not in ROOF_SHAPES:
        roof = {"shape": "flat"}
    if shape != "box" and roof["shape"] not in ANY_SHAPE_ROOFS:
        issue(f"a {shape} core takes a {', '.join(ANY_SHAPE_ROOFS)} roof", [f"set_roof({r})" for r in ANY_SHAPE_ROOFS],
              stage=3)
        roof = {"shape": "flat"}
    tx1, tz1, tx2, tz2 = top_storey.box
    w, d = tx2 - tx1 + 1, tz2 - tz1 + 1
    plate = len(storeys) * h
    if roof["shape"] in PROFILE_ROOFS:
        top = roof_top(top_storey.cells, roof["shape"], plate, roof.get("ridge", "x"))
    else:
        top = plate + {"gable": ((d if roof.get("ridge", "x") == "x" else w) + 1) // 2 + 1,
                       "hipped": (min(w, d) + 1) // 2 + 1, "flat": 2,
                       "lean_to": ((w if roof.get("slope", "S") in ("E", "W") else d) + 1) // 2}[roof["shape"]]
    limit = (design.get("site") or {}).get("max_height")
    if limit and top + 1 > int(limit):
        issue(f"the building is {top + 1} high; the site allows {limit}", ["fewer storeys", "lower storeys",
                                                                           "a flatter roof"])
    d = Derived(plot, box, shape, core.get("front", "S"), storeys, beams, overhangs, roof, top, issues, dropped)
    _floors(design, rules, d, issue)
    from .openings import derive_openings
    derive_openings(design, rules, d, issue)
    if not design.get("entrance"):
        issue("no entrance yet", ["set_entrance(a segment of the front)"], "entrance", 6)
    from .interior import derive_furniture
    derive_furniture(design, rules, d, issue, get_style((design.get("brief") or {}).get("style") or rules.style))
    return d


def stair_width(rules: Ruleset) -> int:
    walkers = [w for w in rules.walkers if not w.flies] or list(rules.walkers)
    return max(1, max(math.ceil(w.width - 1e-9) for w in walkers))


def usable(kind: str, width: int, walker) -> bool:
    """Can this walker use a vertical element of this kind and width?"""
    k = math.ceil(walker.width - 1e-9)
    if kind == "atrium":
        return walker.flies
    if kind == "ladder":
        return walker.climbs and k <= 1 or walker.flies
    if kind == "spiral":
        return k <= 1 or walker.flies
    if kind == "chimney":
        return False
    return width >= k or walker.flies


def _floors(design: dict, rules: Ruleset, d: Derived, issue) -> None:
    """Stage 4: rooms, partitions and vertical elements from their decisions, and their checks."""
    floors = design.get("floors") or {}
    for st in d.storeys:
        f = floors.get(str(st.index)) or {}
        rooms, walls = split_rooms(st.index, st.inner, f.get("splits") or [], f.get("types") or {})
        d.rooms[st.index], d.partitions[st.index] = rooms, walls
        for r in rooms.values():
            if r.type == "none":
                continue
            area, narrow = ROOM_MIN.get(r.type, (6, 2))
            x1, z1, x2, z2 = r.extent()
            if r.area < area or min(x2 - x1, z2 - z1) + 1 < narrow:
                issue(f"{r.id} is too small for a {r.type} ({r.area} blocks, {x2 - x1 + 1} x {z2 - z1 + 1}; it needs "
                      f"{area}, at least {narrow} wide)", [f"set_room({r.id}, …) to a smaller type",
                                                          "move or remove a partition", "a bigger storey"], r.id, 4)
    style = get_style((design.get("brief") or {}).get("style") or rules.style)
    taken = {st.index: set(d.partitions[st.index]) for st in d.storeys}
    floor_plan = _Walkable(d, max(math.ceil(w.height - 1e-9) for w in rules.walkers))
    for spec in design.get("vertical") or []:
        room = d.room(spec.get("room", ""))
        if room is None:
            d.dropped.append(f"{spec['id']} ({spec['kind']}): room {spec.get('room')} is gone")
            continue
        i = room.storey
        st = d.storeys[i]
        above = d.storeys[i + 1] if i + 1 < len(d.storeys) else None
        if spec["kind"] != "chimney" and above is None:
            issue(f"{spec['id']}: {room.id} is on the top storey; a {spec['kind']} goes up from a lower one",
                  [f"remove_vertical({spec['id']})"], spec["id"], 4)
            continue
        width = int(spec.get("width") or stair_width(rules))
        walls_above = d.partitions.get(i + 1, set())       # it must not arrive inside a wall upstairs
        v = place(spec["kind"], spec["id"], room, spec["wall"], st.y, st.height, width,
                  (above.cells - walls_above) if above else set(), (above.inner - walls_above) if above else set(),
                  taken[i],
                  style.roof_trim, style.chimney if spec["kind"] == "chimney" else style.floor, d.top_y,
                  float(spec.get("r", 2)))
        v.width = width
        if not v.error:
            problem = floor_plan.add(v)
            if problem:
                v.error = problem
        d.verticals.append(v)
        if v.error:
            issue(f"{spec['id']}: {v.error}", [f"another wall of {room.id}", "another kind", "a bigger room",
                                              f"remove_vertical({spec['id']})"], spec["id"], 4)
            continue
        taken[i] |= v.keep
        if above is not None:
            taken[i + 1] |= v.keep_above
    # every storey above the ground has a way up that every walker can use
    for i in range(1, len(d.storeys)):
        ways = [v for v in d.verticals if v.storey == i - 1 and not v.error and v.kind != "chimney"]
        for w in rules.walkers:
            if not any(usable(v.kind, getattr(v, "width", 1), w) for v in ways):
                kinds = ", ".join(v.kind for v in ways) or "nothing"
                issue(f"storey {i + 1} has no way up from storey {i} for the {w.name} ({kinds})",
                      [f"add_stairs(room on storey {i}, wall)"] + (["add_ladder"] if w.climbs else []) +
                      (["add_atrium"] if w.flies else []), f"storey{i}", 4)


def summary(design: dict, d: Derived | None) -> str:
    """The state in a few lines, by ids and relations."""
    b, c, s = design.get("brief") or {}, design.get("core") or {}, design.get("structure") or {}
    parts = []
    if b:
        parts.append(f"brief: {b.get('kind', '?')} for {b.get('for', 'its people')}, rooms "
                     f"{', '.join(b.get('programme') or []) or '-'}, style {b.get('style', '?')}")
    if c and d:
        sb = {k: v for k, v in (c.get("setback") or {}).items() if v}
        parts.append(f"core: {c.get('shape', 'box')} {c['width']} x {c['depth']}, {c['storeys']} storeys of "
                     f"{d.storeys[0].height}, front {c.get('front', 'S')}"
                     + (f", setbacks {sb}" if sb else "") + f"; plot {d.plot[0]} x {d.plot[1]}")
    if d and s.get("system"):
        for st in d.storeys:
            kinds = {}
            for seg in st.segments:
                kinds.setdefault(seg.kind + (f" {seg.arch}" if seg.arch else ""), []).append(seg.id)
            parts.append(f"storey {st.index + 1}: faces {', '.join(st.faces)}; " + "; ".join(
                f"{k}: {', '.join(v) if len(v) <= 8 else str(len(v)) + ' segments'}" for k, v in kinds.items()))
        parts.append(f"system {s['system']}, roof {d.roof['shape']}")
    if d and (design.get("floors") or design.get("vertical")):
        for st in d.storeys:
            rooms = d.rooms.get(st.index, {})
            if str(st.index) in (design.get("floors") or {}) or len(rooms) > 1:
                parts.append(f"storey {st.index + 1} rooms: " + ", ".join(
                    f"{r.id} {r.type} {r.extent()[2] - r.extent()[0] + 1}x{r.extent()[3] - r.extent()[1] + 1}"
                    for r in sorted(rooms.values(), key=lambda r: r.id)))
        for dr in d.doors:
            parts.append(f"{dr.id}: " + (f"entrance in {dr.side} wall" if dr.kind == "entrance" else
                         f"door {' to '.join(dr.rooms)}" + (" to the outside" if dr.kind == "outside" else ""))
                         + (f", {len(dr.cells)} wide" if dr.cells else "") + (" (open)" if not dr.leaf else "")
                         + (" (does not fit)" if dr.error else ""))
        if d.windows:
            per = {}
            for w in d.windows:
                per[w.storey] = per.get(w.storey, 0) + 1
            parts.append("windows: " + ", ".join(f"storey {k + 1}: {v}" for k, v in sorted(per.items())))
        for v in d.verticals:
            where = f"{v.room} {v.wall} wall"
            parts.append(f"{v.id}: {v.kind} in {where}" + (" (does not fit)" if v.error else
                         "" if v.kind == "chimney" else f", storey {v.storey + 1} to {v.storey + 2}"))
    if d and d.furniture:
        by_room: dict[str, list] = {}
        for p in d.furniture:
            by_room.setdefault(p.room, []).append(p)
        for rid, ps in sorted(by_room.items()):
            shown = [f"{p.id} {p.piece}" + (f" {p.wall}" if p.wall else f" {p.at}" if p.at != "wall" else "")
                     for p in ps if not p.error and not p.id.startswith(rid + ".L")]
            left = [f"{p.id} {p.piece}" for p in ps if p.error]
            lamps = sum(1 for p in ps if p.id.startswith(rid + ".L"))
            parts.append(f"{rid} furniture: " + (", ".join(shown) or "none") +
                         (f"; left out (no place): {', '.join(left)}" if left else "") +
                         (f"; {lamps} lamp{'s' * (lamps > 1)}" if lamps else ""))
    return "\n".join(parts) or "nothing decided yet"


def clone(design: dict) -> dict:
    return copy.deepcopy(design)


def _connected(cells: set) -> bool:
    """Whether a set of floor cells is one piece (neighbours sideways)."""
    start = next(iter(cells))
    seen, todo = {start}, [start]
    while todo:
        x, z = todo.pop()
        for n in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
            if n in cells and n not in seen:
                seen.add(n)
                todo.append(n)
    return len(seen) == len(cells)


class _Walkable:
    """The floor that stays walkable on each storey as stairs, ladders and chimneys are added: every room must
    stay one piece and keep every landing on it (a stair must not wall off another's landing)."""

    def __init__(self, d: Derived, headroom: int = 2):
        self.d = d
        self.headroom = headroom
        self.solid: dict[tuple, str] = {}                  # blocks placed so far -> whose
        self.clear: dict[tuple, str] = {}                  # the room each needs to walk through -> whose
        self.blocked = {st.index: set() for st in d.storeys}     # something at foot or head height
        self.no_floor = {st.index: set() for st in d.storeys}    # its floor is cut away
        self.landings: dict[int, list] = {st.index: [] for st in d.storeys}

    def _effects(self, v: Vertical):
        blocked = {i: set() for i in self.blocked}
        no_floor = {i: set() for i in self.no_floor}
        for x, y, z, _ in v.blocks:
            for st in self.d.storeys:
                if y in (st.y + 1, st.y + 2):
                    blocked[st.index].add((x, z))
        for x, y, z in v.holes:
            for st in self.d.storeys:
                if y == st.y:
                    no_floor[st.index].add((x, z))
        lands = {i: [] for i in self.landings}
        if v.lo is not None:
            lands[v.storey].append((v.lo, v.id))
        if v.storey + 1 in lands:
            for c in (v.arrive or ([v.hi] if v.hi is not None else [])):
                lands[v.storey + 1].append((c, v.id))
        return blocked, no_floor, lands

    def _volumes(self, v: Vertical) -> tuple[set, set]:
        """Its blocks, and the space above its steps, platforms and landings a walker needs."""
        if v.kind in ("atrium",):
            return set(), set()
        solid = {(x, y, z) for x, y, z, b in v.blocks if not b.startswith("ladder")}
        clear = set()
        if v.kind == "chimney":
            return solid, clear
        H = self.headroom
        st = self.d.storeys[v.storey]
        tops: dict = {}
        for x, y, z, b in v.blocks:
            if b.startswith("ladder"):
                clear |= {(x, yy, z) for yy in range(y, y + H + 1)}
                continue
            if v.kind == "spiral" and "stairs" not in b:
                continue                                    # the column in the middle
            tops[(x, z)] = max(tops.get((x, z), -1), y)
        for (x, z), top in tops.items():
            clear |= {(x, yy, z) for yy in range(top + 1, top + 1 + H)}
        if v.lo is not None:
            clear |= {(v.lo[0], yy, v.lo[1]) for yy in range(st.y + 1, st.y + 1 + H)}
        if v.hi is not None and v.storey + 1 < len(self.d.storeys):
            up = self.d.storeys[v.storey + 1]
            clear |= {(v.hi[0], yy, v.hi[1]) for yy in range(up.y + 1, up.y + 1 + H)}
        return solid, clear - solid

    def add(self, v: Vertical) -> str | None:
        solid, clear = self._volumes(v)
        hit = next((self.clear[p] for p in solid if p in self.clear), None)
        if hit:
            return f"it would stand in the way of {hit} (no headroom over its steps); another wall or kind"
        hit = next((self.solid[p] for p in clear if p in self.solid), None)
        if hit:
            return f"{hit} stands in its way (no headroom over its steps); another wall or kind"
        blocked, no_floor, lands = self._effects(v)
        for st in self.d.storeys:
            i = st.index
            b, nf = self.blocked[i] | blocked[i], self.no_floor[i] | no_floor[i]
            ls = self.landings[i] + lands[i]
            walls = self.d.partitions.get(i, set())
            for r in self.d.rooms.get(i, {}).values():
                walk = r.cells - walls - b - nf
                here = [(c, vid) for c, vid in ls if c in r.cells]
                for c, vid in here:
                    if c not in walk:
                        return (f"it would block {'its own' if vid == v.id else vid + chr(39) + 's'} landing in {r.id}"
                                f" (storey {i + 1}); another wall or kind")
                if walk and not _connected(walk):
                    return f"it would cut {r.id} (storey {i + 1}) in two; another wall, a more compact kind or a bigger room"
        for p in solid:
            self.solid[p] = v.id
        for p in clear:
            self.clear[p] = v.id
        for i in self.blocked:
            self.blocked[i] |= blocked[i]
            self.no_floor[i] |= no_floor[i]
            self.landings[i] += lands[i]
        return None
