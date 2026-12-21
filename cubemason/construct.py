"""Blueprint to 3D. construct() builds exactly what a blueprint says and decides nothing itself: every wall,
door, window, partition, piece of furniture, roof and yard feature is where the blueprint puts it, drawn in
its building's style. What can't be built as given (a window that isn't on a wall, furniture outside a
building) is left out with a note, so a blueprint edited by hand never fails to build.

A blueprint (made by plan.plan_to_blueprint, changed by hand or by the AI):

    {"style": "spruce", "seed": 0, "notes": [...],
     "buildings": [{"id", "style", "box": [x1, z1, x2, z2], "storeys", "walls": [kind per storey],
                    "jetty": [sides], "roof": {"shape", "ridge" | "slope"},
                    "chimney": {"side", "x", "z"} | null, "ladder": {"x", "z", "facing"} | null,
                    # optional:
                    "shape": "box" | "hex" | "octagon" | "round",   # fitted into box (footprint.py)
                    "points": "ew" | "ns", "cut": n,                 # a hexagon's corners, an octagon's cut
                    "storey_height": 4,                              # floor to floor; 4 = 3 blocks of room
                    "setback": {"east": n, ...},                     # upper storeys pulled in: terraces
                    "terraces": "plain" | "garden", "plinth": 0-3, "fins": bool,
                    # a flat roof also takes "parapet" (default true), "garden", "spire" 0-2
                    }],
     "floors": [{"index", "openings": [{"kind": door | window | doorway, "building", "x", "z",
                                        "width", "height", "leaf": false (an open entrance, up to 5 wide),
                                        "glass" (a window's own glass), "path"}],
                 "partitions": [{"building", "x1", "z1", "x2", "z2"}],
                 "rooms": [{"building", "type", "x", "z"}],          # a room is the space round its marker
                 "furniture": [{"building", "type", "x", "z", "facing"}],
                 "balconies": [{"building", "x", "z", "width", "depth", "open"}],   # upper floors, on a wall
                 "voids": [{"building", "x", "z", "r"}]}],                         # an atrium in this floor
     "yard": [{"id", "type", "box": [x1, z1, x2, z2], "crop" | "gate"}]}

Coordinates are free (they may be negative); everything is moved to start at 0 in the structure. A shaped
building's walls follow the faces of its outline (footprint.Walls): a slanted face steps like a staircase and
still takes windows; doors and balconies go on straight faces. Only a box takes a gable, hipped or lean-to
roof; any other shape gets a flat one, with a note.
"""
from __future__ import annotations

from collections import deque

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from . import footprint, ornament, parts, rooms, streets, yard
from .core import ALONG_RIGHT, DIRS, Canvas, axis_of, wall_cells
from .footprint import SHAPES, shape_cells
from .geometry import rect_cells
from .house import STOREY_HEIGHT
from .styles import ROOF_SHAPES, WALL_KINDS, Style, get_street_style, get_style

SIDES = ("north", "east", "south", "west")
#: ground roles: the street style's blocks a ground cell can be
STREET_ROLES = ("border", "channel", "channel_light", "paving", "inlay", "ring", "centre", "centre_light", "lamp_foot")
MARGIN = 4              # room round the walls: eaves, jetty, shutters, chimney
PATH = 4                # path length in front of a door


class Building:
    def __init__(self, spec: dict, default_style: str):
        self.id = str(spec["id"])
        self.style: Style = get_style(spec.get("style") or default_style)
        self.box = tuple(int(v) for v in spec["box"])
        x1, z1, x2, z2 = self.box
        if x2 - x1 < 2 or z2 - z1 < 2:
            raise ValueError(f"building {self.id!r}: a box of at least 3 x 3 (x1 <= x2, z1 <= z2)")
        self.notes: list[str] = []
        self.storeys = max(1, min(4, int(spec.get("storeys", 1))))
        self.h = max(3, min(8, int(spec.get("storey_height") or STOREY_HEIGHT)))
        self.shape = spec.get("shape") or "box"
        if self.shape not in SHAPES:
            raise ValueError(f"building {self.id!r}: shape must be one of {', '.join(SHAPES)}")
        self.points, self.cut = spec.get("points"), spec.get("cut")
        walls = list(spec.get("walls") or [self.style.ground_walls] + [self.style.upper_walls] * 3)
        walls += [walls[-1]] * (self.storeys - len(walls))
        self.walls = walls[:self.storeys]
        for k in self.walls:
            if k not in WALL_KINDS:
                raise ValueError(f"building {self.id!r}: wall kind {k!r} is not one of {', '.join(WALL_KINDS)}")
        self.jetty = [s for s in spec.get("jetty") or [] if s in SIDES] if self.storeys > 1 else []
        if self.jetty and self.shape != "box":
            self.notes.append(f"{self.id}: a jetty needs a box shape; left out")
            self.jetty = []
        roof = dict(spec.get("roof") or {"shape": self.style.roof_shape})
        if roof.get("shape") not in ROOF_SHAPES:
            raise ValueError(f"building {self.id!r}: roof shape must be one of {', '.join(ROOF_SHAPES)}")
        if self.shape != "box" and roof["shape"] not in ornament.ANY_SHAPE_ROOFS:
            self.notes.append(f"{self.id}: a {self.shape} building takes a "
                              f"{', '.join(ornament.ANY_SHAPE_ROOFS)} roof, not {roof['shape']}: it gets a flat roof")
            roof = {k: v for k, v in roof.items() if k not in ("ridge", "slope")} | {"shape": "flat"}
        self.roof = roof
        self.detail = spec.get("detail") or self.style.detail
        if self.detail not in ornament.DETAILS:
            raise ValueError(f"building {self.id!r}: detail must be one of {', '.join(ornament.DETAILS)}")
        self.chimney = spec.get("chimney")
        self.ladder = spec.get("ladder")
        self.fins = bool(spec.get("fins"))
        self.plinth = max(0, min(3, int(spec.get("plinth") or 0)))
        self.terraces = spec.get("terraces") or "plain"
        self.attached_to, self.side = spec.get("attached_to"), spec.get("side")
        # upper storeys: out over a jetty, or in from a setback ({"east": 3, ...}); the roof left open by a
        # setback is a terrace
        setback = {s: max(0, int(n)) for s, n in (spec.get("setback") or {}).items() if s in SIDES}
        self.setback = setback if self.storeys > 1 else {}
        upper = (x1 - ("west" in self.jetty) + setback.get("west", 0), z1 - ("north" in self.jetty) + setback.get("north", 0),
                 x2 + ("east" in self.jetty) - setback.get("east", 0), z2 + ("south" in self.jetty) - setback.get("south", 0))
        if upper[2] - upper[0] < 2 or upper[3] - upper[1] < 2:
            self.notes.append(f"{self.id}: the setback leaves no room upstairs; left out")
            upper, self.setback = self.box, {}
        self.boxes = [self.box] + [upper] * (self.storeys - 1)
        whole = shape_cells(self.box, self.shape, self.points, self.cut)
        self._cells = [whole if i == 0 and not self.jetty else
                       (rect_cells(*box) if self.shape == "box" else
                        {c for c in whole if box[0] <= c[0] <= box[2] and box[1] <= c[1] <= box[3]})
                       for i, box in enumerate(self.boxes)]
        self._walls = [footprint.Walls.of(cells, self.box if not (i and self.jetty) else box, self.shape if not
                                          (i and self.jetty) else "box", self.points, self.cut, clip=box)
                       for i, (cells, box) in enumerate(zip(self._cells, self.boxes))]
        self.top_y = self._roof_top()

    def walls_of(self, i: int) -> footprint.Walls:
        """Storey i's walls: faces, corners, where openings go."""
        return self._walls[i]

    @property
    def is_box(self) -> bool:
        return self.shape == "box"

    @property
    def plate(self) -> int:
        return self.storeys * self.h

    def floor_y(self, i: int) -> int:
        return i * self.h

    def cells(self, i: int) -> set:
        """The floor cells of storey i, walls included."""
        return self._cells[i]

    def inner(self, i: int) -> set:
        """The free floor of storey i (inside the walls)."""
        return self._cells[i] - footprint.edge(self._cells[i])

    def _roof_top(self) -> int:
        tx1, tz1, tx2, tz2 = self.boxes[-1]
        w, d = tx2 - tx1 + 1, tz2 - tz1 + 1
        shape = self.roof["shape"]
        extra = {0: 0, 1: 2, 2: 7}.get(int(self.roof.get("spire") or 0), 0)
        if shape == "gable":
            return self.plate + ((d if self.roof.get("ridge", "x") == "x" else w) + 1) // 2 + 1
        if shape == "hipped":
            return self.plate + (min(w, d) + 1) // 2 + 1
        if shape == "flat":
            return self.plate + 2 + extra + (1 if self.roof.get("garden") else 0)
        if shape in ornament.PROFILE_ROOFS:
            return ornament.roof_top(self._cells[-1], shape, self.plate, self.roof.get("ridge", "x"))
        slope = self.roof.get("slope", "south")
        return self.plate + ((w if axis_of(slope) == "x" else d) + 1) // 2

    def inside(self, i: int) -> tuple[int, int, int, int]:
        x1, z1, x2, z2 = self.boxes[i]
        return x1 + 1, z1 + 1, x2 - 1, z2 - 1

    def wall_side(self, i: int, x: int, z: int) -> str | None:
        """The side of storey i's walls the cell (x, z) is on, corners excluded."""
        if i >= self.storeys:
            return None
        return self._walls[i].side(x, z)


def _partition_cells(p: dict) -> list[tuple[int, int]]:
    x1, z1, x2, z2 = int(p["x1"]), int(p["z1"]), int(p["x2"]), int(p["z2"])
    return [(x, z) for x in range(min(x1, x2), max(x1, x2) + 1) for z in range(min(z1, z2), max(z1, z2) + 1)]


def room_regions(b: Building, i: int, floor: dict) -> list[tuple[str, set]]:
    """The rooms of storey i of b: the free floor split by its partitions into regions, each named by the
    room marker inside it ("none" without one)."""
    # partition cells split the floor, doorways in them too: a doorway is a passage, not part of a room
    walls = {c for p in floor.get("partitions", []) if p.get("building") == b.id for c in _partition_cells(p)}
    todo = b.inner(i) - walls
    markers = [r for r in floor.get("rooms", []) if r.get("building") == b.id]
    out = []
    while todo:
        start = min(todo)
        region, q = {start}, deque([start])
        todo.discard(start)
        while q:
            x, z = q.popleft()
            for dx, dz in DIRS.values():
                n = (x + dx, z + dz)
                if n in todo:
                    todo.discard(n)
                    region.add(n)
                    q.append(n)
        name = next((r["type"] for r in markers if (int(r["x"]), int(r["z"])) in region), "none")
        out.append((name, region))
    return out


def furnish_room(bp: dict, floor: int, building: str, x: int, z: int) -> dict:
    """Lay out again the room of a blueprint that holds (x, z), for the type its marker gives, the way
    plan_to_blueprint does: the room type's pieces along its walls, the ways in (doors, doorways, the ladder)
    kept clear, off the cells of other rooms' furniture. Returns {"type", "cells", "furniture"}; the editor
    replaces the furniture standing in those cells with it."""
    import random

    from . import furniture as pieces_mod
    spec = next((s for s in bp.get("buildings") or [] if str(s.get("id")) == str(building)), None)
    if spec is None:
        raise ValueError(f"No building {building!r} in the blueprint.")
    b = Building(spec, bp.get("style") or "spruce")
    i = int(floor)
    if not 0 <= i < b.storeys:
        raise ValueError(f"{b.id} has storeys 0-{b.storeys - 1}.")
    f = next((fl for fl in bp.get("floors") or [] if int(fl.get("index", 0)) == i), {})
    region = next(((n, cells) for n, cells in room_regions(b, i, f) if (int(x), int(z)) in cells), None)
    if region is None:
        raise ValueError(f"{x}, {z} is not inside a room of {b.id} on floor {i}.")
    kind, cells = region
    xs, zs = [c[0] for c in cells], [c[1] for c in cells]
    box = (min(xs), min(zs), max(xs), max(zs))
    taken = {(cx, cz) for cx in range(box[0], box[2] + 1) for cz in range(box[1], box[3] + 1)} - cells
    keep: set = set()
    walls = b.walls_of(i)
    for o in f.get("openings", []):
        if o.get("kind") not in ("door", "doorway"):
            continue
        ox, oz = int(o["x"]), int(o["z"])
        run = (walls.run(ox, oz, max(1, int(o.get("width", 1)))) if o.get("building") == b.id and
               walls.side(ox, oz) else None) or [(ox, oz)]
        for cx, cz in run:
            keep |= {(cx + dx, cz + dz) for dx, dz in DIRS.values()} & cells
    if b.ladder and b.storeys > 1:
        lx, lz = int(b.ladder["x"]), int(b.ladder["z"])
        taken.add((lx, lz))
        keep |= {(lx + dx, lz + dz) for dx, dz in DIRS.values()} & cells
    for p in f.get("furniture", []):
        if p.get("building") == b.id and (int(p["x"]), int(p["z"])) not in cells:
            try:
                taken |= set(pieces_mod.cells(p))
            except (KeyError, ValueError):
                pass
    rng = random.Random(f"{bp.get('seed', 0)}:{b.id}:{i}:{min(cells)}:{kind}")
    laid = rooms.arrange(box, kind, rng, taken, keep) if kind in rooms.ROOMS else []
    laid = [p for p in laid if (int(p["x"]), int(p["z"])) in cells]
    return {"type": kind, "cells": sorted(cells), "furniture": [{"building": b.id, **p} for p in laid]}


def construct(bp: dict, name: str, minecraft_version: str = "26.3") -> tuple[Structure, dict]:
    """Build a blueprint as a new structure. Returns the structure and where everything went, with notes on
    what was left out."""
    if minecraft_version not in DATA_VERSIONS:
        raise ValueError(f"Unknown Minecraft version {minecraft_version!r}. Known: {', '.join(DATA_VERSIONS)}")
    notes = list(bp.get("notes") or [])
    default_style = bp.get("style") or "spruce"
    specs = bp.get("buildings") or []
    ground = [(int(x), int(z), str(role)) for x, z, role in bp.get("ground") or []]
    objects = bp.get("objects") or []
    if not specs and not ground and not objects:
        raise ValueError("A blueprint needs at least one building, some ground or an object.")
    street = get_street_style(bp.get("street_style") or "quartz_copper")
    bs = [Building(s, default_style) for s in specs]
    by_id = {b.id: b for b in bs}
    if len(by_id) < len(bs):
        raise ValueError("Every building needs its own id.")
    floors = sorted(bp.get("floors") or [], key=lambda f: int(f.get("index", 0)))
    yard_specs = bp.get("yard") or []
    doors = [o for f in floors if int(f.get("index", 0)) == 0 for o in f.get("openings", []) if o.get("kind") == "door"]

    # the site: everything with room round it, moved to start at 0
    xs, zs = [], []
    for b in bs:
        for x1, z1, x2, z2 in b.boxes:
            xs += [x1 - MARGIN, x2 + MARGIN]
            zs += [z1 - MARGIN, z2 + MARGIN]
    for o in doors:
        b = by_id.get(o.get("building"))
        side = b and b.wall_side(0, int(o["x"]), int(o["z"]))
        if side:
            ox, oz = DIRS[side]
            xs.append(int(o["x"]) + ox * (int(o.get("path", PATH)) + 1))
            zs.append(int(o["z"]) + oz * (int(o.get("path", PATH)) + 1))
    for f in yard_specs:
        x1, z1, x2, z2 = (int(v) for v in f["box"])
        xs += [x1 - 1, x2 + 1]
        zs += [z1 - 1, z2 + 1]
    for x, z, _ in ground:
        xs.append(x)
        zs.append(z)
    for o in objects:
        r = int(-(-float(o.get("r", 1)) // 1))
        xs += [int(o["x"]) - r, int(o["x"]) + r]
        zs += [int(o["z"]) - r, int(o["z"]) + r]
    tops = [b.top_y + 5 for b in bs] + [1 if ground else 0] + \
           [len(street.lamp_shaft) + 5 if o.get("type") == "lamp" else 4 for o in objects]
    site = bp.get("site") or {}
    if site.get("box"):                     # a fixed site (a house's plot, a street piece): exactly that
        x1, z1, x2, z2 = (int(v) for v in site["box"])
        # what is actually built (walls with their eaves, chimneys, door paths, yard, ground), not the margins
        hx, hz = [], []
        for b in bs:
            for bx1, bz1, bx2, bz2 in b.boxes:
                hx += [bx1 - 1, bx2 + 1]
                hz += [bz1 - 1, bz2 + 1]
            if b.chimney:
                hx += [int(b.chimney["x"]) - 1, int(b.chimney["x"]) + 1]
                hz += [int(b.chimney["z"]) - 1, int(b.chimney["z"]) + 1]
        for o in doors:
            b = by_id.get(o.get("building"))
            side = b and b.wall_side(0, int(o["x"]), int(o["z"]))
            if side:
                ox, oz = DIRS[side]
                hx.append(int(o["x"]) + ox * int(o.get("path", PATH)))
                hz.append(int(o["z"]) + oz * int(o.get("path", PATH)))
        for f in yard_specs:
            hx += [int(f["box"][0]), int(f["box"][-2])]
            hz += [int(f["box"][1]), int(f["box"][-1])]
        hx += [x for x, _, _ in ground]
        hz += [z for _, z, _ in ground]
        if hx and (min(hx) < x1 or min(hz) < z1 or max(hx) > x2 or max(hz) > z2):
            notes.append("some of it reaches past the site's edges and is cut off there")
        sx, sz = -x1, -z1
        # the footprint is fixed (pieces join by it); the height grows to fit what was added on it
        size = (x2 - x1 + 1, max(int(site.get("height") or 0), max(tops)), z2 - z1 + 1)
    else:
        sx, sz = -min(xs), -min(zs)
        size = (max(xs) + sx + 1, max(tops), max(zs) + sz + 1)
    s = Structure(size, DATA_VERSIONS[minecraft_version])
    c = Canvas(s, int(bp.get("seed", 0)))

    def at(x, z):
        return int(x) + sx, int(z) + sz

    def shifted(box):
        return box[0] + sx, box[1] + sz, box[2] + sx, box[3] + sz

    # the ground of streets and squares: each cell's role is a block of the street style
    fallback = {"channel_light": "channel", "inlay": "paving", "ring": "centre", "centre_light": "centre"}
    for x, z, role in ground:
        block = getattr(street, role, None) if role in STREET_ROLES else None
        if block is None and role in fallback:
            block = getattr(street, fallback[role])
        if block is None:
            notes.append(f"ground: unknown role {role!r} at {x}, {z} left out")
            continue
        c.put(*_xyz(at(x, z), 0), block)

    # the yard first, so the paths to the doors are laid over it
    features = []
    for f in yard_specs:
        if f.get("type") not in yard.FEATURES:
            notes.append(f"yard: unknown feature {f.get('type')!r} left out")
            continue
        opts = {k: f[k] for k in ("crop", "gate") if k in f}
        if f["type"] == "well":
            x1, z1 = int(f["box"][0]), int(f["box"][1])
            box = (x1, z1, x1 + 2, z1 + 2)
        else:
            box = tuple(int(v) for v in f["box"])
        info = yard.build(c, f["type"], *shifted(box), bs[0].style, **opts)
        x1, z1, x2, z2 = shifted(box)
        features.append({"id": f.get("id"), "type": f["type"], "x1": x1, "z1": z1, "x2": x2, "z2": z2, **info})

    # the buildings, lowest first: a taller one built later closes the join over a lower one's roof
    posts = {}
    rails: list = []                        # railings, joined to their neighbours at the end
    for b in sorted(bs, key=lambda b: (b.top_y, -bs.index(b))):
        st, h = b.style, b.h
        notes += b.notes
        cells = [{at(x, z) for x, z in b.cells(i)} for i in range(b.storeys)]
        if b.is_box:
            if b.plinth:
                parts.cell_foundation(c, cells[0], 0, st, b.plinth)
            else:
                parts.foundation(c, *shifted(b.box), 0, st)
            for i, box in enumerate(b.boxes):
                posts[(b.id, i)] = parts.storey(c, *shifted(box), i * h, h, st, kind=b.walls[i],
                                                own_floor=i > 0)["posts"]
        else:
            parts.cell_foundation(c, cells[0], 0, st, b.plinth)
            for i in range(b.storeys):
                walls = b.walls_of(i).shifted(sx, sz)
                framed = b.walls[i] in ("timber", "panel")
                posts[(b.id, i)] = parts.cell_storey(
                    c, cells[i], i * h, h, st, kind=b.walls[i], own_floor=i > 0,
                    posts=walls.posts(3 if b.walls[i] == "panel" else 4) if framed else walls.corners)["posts"]
        for i in range(1, b.storeys):       # what a smaller storey leaves of the roof below: a terrace
            if cells[i] < cells[i - 1]:
                rails += parts.terrace(c, cells[i - 1], cells[i], i * h, st, garden=b.terraces == "garden")
        for side in b.jetty:
            wc = [at(x, z) for x, z in wall_cells(*b.box, side)]
            parts.corbels(c, wc[::2] if len(wc) % 2 else wc[::3], side, h - 1, st)
        tx1, tz1, tx2, tz2 = shifted(b.boxes[-1])
        shape = b.roof["shape"]
        if shape == "gable":
            b.top_y = parts.roof(c, tx1, tz1, tx2, tz2, b.plate, b.roof.get("ridge", "x"), st)["ridge_y"] + 1
        elif shape == "hipped":
            b.top_y = parts.hipped(c, tx1, tz1, tx2, tz2, b.plate, st)["top_y"]
        elif shape in ornament.PROFILE_ROOFS:
            b.top_y = ornament.profile_roof(c, cells[-1], b.plate, shape, st, b.roof.get("ridge", "x"))["top_y"]
        elif shape == "flat" and _parapet(b.roof) not in ("solid", "none"):
            extras = dict(garden=bool(b.roof.get("garden")), spire=max(0, min(2, int(b.roof.get("spire") or 0))))
            b.top_y = ornament.parapet(c, cells[-1], b.plate, st, _parapet(b.roof), b.detail == "rich")
            if any(extras.values()):
                b.top_y = max(b.top_y, parts.cell_flat(c, cells[-1], b.plate, st, parapet=False, **extras)["top_y"])
        elif shape == "flat":
            extras = dict(garden=bool(b.roof.get("garden")), spire=max(0, min(2, int(b.roof.get("spire") or 0))))
            if b.is_box and b.roof.get("parapet", True):
                b.top_y = parts.flat(c, tx1, tz1, tx2, tz2, b.plate, st)["top_y"]
                if any(extras.values()):
                    top = parts.cell_flat(c, cells[-1], b.plate, st, parapet=False, **extras)["top_y"]
                    b.top_y = max(b.top_y, top)
            else:
                b.top_y = parts.cell_flat(c, cells[-1], b.plate, st, parapet=b.roof.get("parapet", True),
                                          **extras)["top_y"]
        else:
            b.top_y = parts.lean_to(c, tx1, tz1, tx2, tz2, b.plate, b.roof.get("slope", "south"), st)["top_y"]
        if b.fins:
            parts.fins(c, cells[0], b.plate + 2, [k * h for k in range(1, b.storeys + 1)], st)   # above the roof

    # every floor: partitions, then openings, balconies and voids, then furniture. Each building has its own
    # storey height, so a floor's height is its building's.
    door_info, doorways, windows, furniture = [], [], 0, {b.id: {} for b in bs}
    balconies, voids = [], []
    for f in floors:
        i = int(f.get("index", 0))
        part_cells: dict[tuple, Building] = {}
        for p in f.get("partitions", []):
            b = by_id.get(p.get("building"))
            if not b or b.storeys <= i:
                notes.append(f"floor {i}: a partition of an unknown building left out")
                continue
            inner = b.inner(i)
            for x, z in _partition_cells(p):
                if (x, z) in inner:
                    part_cells[(x, z)] = b
        openings = f.get("openings", [])
        holes = {(int(o["x"]), int(o["z"])) for o in openings if o.get("kind") in ("doorway", "door")}
        for (x, z), b in part_cells.items():
            if (x, z) not in holes:
                y = b.floor_y(i)
                for yy in range(y + 1, y + b.h):
                    c.put(*_xyz(at(x, z), yy), b.style.gable)
        for o in openings:
            b = by_id.get(o.get("building"))
            kind, x, z = o.get("kind"), int(o["x"]), int(o["z"])
            if not b or b.storeys <= i:
                notes.append(f"floor {i}: a {kind} of an unknown building at {x}, {z} left out")
                continue
            y = b.floor_y(i)
            side = b.wall_side(i, x, z)
            if kind == "doorway":
                other = by_id.get(o.get("with"))
                if side or (x, z) in part_cells or (other and other.wall_side(i, x, z)):
                    for yy in (y + 1, y + 2):
                        c.put(*_xyz(at(x, z), yy), "air")
                    if o.get("with"):
                        ax, az = at(x, z)
                        doorways.append({"between": [b.id, o["with"]], "x": ax, "y": y + 1, "z": az})
                else:
                    notes.append(f"floor {i}: the doorway at {x}, {z} isn't in a wall of {b.id}; left out")
                continue
            if not side:
                notes.append(f"floor {i}: the {kind} at {x}, {z} isn't on a wall of {b.id}; left out")
                continue
            open_door = kind == "door" and o.get("leaf") is False
            most = 5 if open_door or kind == "window" else 2
            width = max(1, min(most, int(o.get("width", 1))))
            walls = b.walls_of(i)
            while width > 1 and not walls.run(x, z, width):
                width -= 1
            straight = walls.face(x, z).straight
            if kind == "door" and not straight:
                notes.append(f"floor {i}: a door goes on a straight wall; the one at {x}, {z} (on a slanted "
                             f"face) left out")
                continue
            ax, az = at(x, z)
            if kind == "door":
                path = int(o.get("path", PATH)) if i == 0 else 0
                if open_door:
                    height = max(2, min(b.h - 1, int(o.get("height") or min(4, b.h - 1))))
                    parts.entrance(c, ax, y + 1, az, side, b.style, width=width, height=height, path=path)
                    door_info.append({"mass": b.id, "side": side, "x": ax, "y": y + 1, "z": az, "width": width,
                                      "height": height, "open": True})
                else:
                    parts.door(c, ax, y + 1, az, side, b.style, path=path, width=width)
                    door_info.append({"mass": b.id, "side": side, "x": ax, "y": y + 1, "z": az, "width": width})
            elif kind == "window":
                # up to the top of this storey, or (a tall feature window) on through the storeys above
                room = (b.storeys - i) * b.h - 3
                height = max(1, min(room, int(o.get("height", 2))))
                if straight:
                    parts.window(c, ax, y + 2, az, side, b.style, width=width, height=height, glass=o.get("glass"))
                else:                               # a slanted face steps: glass in each of its cells
                    for wx, wz in walls.run(x, z, width) or [(x, z)]:
                        parts.window(c, *_xyz(at(wx, wz), y + 2), walls.side(wx, wz), b.style, height=height,
                                     shutters=False, sill=False, glass=o.get("glass"))
                windows += 1
            else:
                notes.append(f"floor {i}: unknown opening {kind!r} left out")
        for o in f.get("balconies", []):
            b = by_id.get(o.get("building"))
            x, z = int(o["x"]), int(o["z"])
            side = b and i >= 1 and b.wall_side(i, x, z)
            if side and not b.walls_of(i).face(x, z).straight:
                side = None
            if not side:
                notes.append(f"floor {i}: a balcony goes on a straight wall of an upper floor; the one at {x}, {z} "
                             f"left out")
                continue
            ax, az = at(x, z)
            width, depth = max(3, min(11, int(o.get("width", 5)))), max(2, min(7, int(o.get("depth", 3))))
            rails += parts.balcony(c, ax, az, side, b.floor_y(i), b.style, width, depth, bool(o.get("open")))
            balconies.append({"mass": b.id, "floor": i, "side": side, "x": ax, "z": az, "width": width, "depth": depth})
        for o in f.get("voids", []):
            b = by_id.get(o.get("building"))
            x, z = int(o["x"]), int(o["z"])
            if not b or i < 1 or b.storeys <= i or (x, z) not in b.inner(i):
                notes.append(f"floor {i}: a void goes inside an upper floor; the one at {x}, {z} left out")
                continue
            ax, az = at(x, z)
            r = max(1.0, min(6.0, float(o.get("r", 2))))
            inner = {at(*cell) for cell in b.inner(i) & b.inner(i - 1)}
            rails += parts.void(c, inner, ax, az, r, b.floor_y(i), b.style)
            voids.append({"mass": b.id, "floor": i, "x": ax, "z": az, "r": r})
        for b in bs:
            if b.storeys <= i:
                continue
            regions = room_regions(b, i, f)
            inner = {at(*cell) for cell in b.inner(i)}
            placed: dict[str, list] = {}
            for p in f.get("furniture", []):
                if p.get("building") != b.id:
                    continue
                try:
                    got = rooms.place(c, [dict(p, x=int(p["x"]) + sx, z=int(p["z"]) + sz)], b.floor_y(i), b.style,
                                      inner, ceiling_y=b.floor_y(i) + b.h)
                except (KeyError, ValueError) as e:
                    notes.append(f"floor {i}: furniture left out ({e})")
                    continue
                if not got:
                    notes.append(f"floor {i}: the {p.get('type')} at {p.get('x')}, {p.get('z')} has no room "
                                 f"there in {b.id}; left out")
                    continue
                room = next((n for n, cells in regions if (int(p["x"]), int(p["z"])) in cells), "none")
                placed.setdefault(room, []).append(p["type"])
            furniture[b.id][i] = placed
        unknown = {p.get("building") for p in f.get("furniture", [])} - set(by_id)
        if unknown:
            notes.append(f"floor {i}: furniture of unknown buildings {sorted(map(str, unknown))} left out")

    # ladders and chimneys
    chimneys = []
    for b in bs:
        if b.ladder and b.storeys > 1:
            lx, lz = at(b.ladder["x"], b.ladder["z"])
            for k in range(1, b.storeys):
                parts.ladder(c, lx, lz, b.ladder.get("facing", "south"), (k - 1) * b.h + 1, k * b.h)
        if b.chimney:
            ch = b.chimney
            if ch.get("side") not in SIDES:
                notes.append(f"{b.id}: chimney without a side left out")
                continue
            cx, cz = at(ch["x"], ch["z"])
            parts.chimney(c, cx, cz, ch["side"], 0, b.h, b.top_y + 1, b.style)
            chimneys.append({"mass": b.id, "side": ch["side"], "x": cx, "z": cz, "top_y": b.top_y + 1})

    # what stands out of the walls: plinths, ledges, sills and hoods, cornices (pilasters and piers when rich)
    every = {at(x, z) for b in bs for i in range(b.storeys) for x, z in b.cells(i)}
    for b in bs:
        ornament.dress(c, [(b.floor_y(i), b.h, {at(x, z) for x, z in b.cells(i)}, b.walls_of(i).shifted(sx, sz),
                            b.walls[i]) for i in range(b.storeys)], b.style, b.detail, every)

    # street furniture
    for o in objects:
        ox, oz = at(o["x"], o["z"])
        if o.get("type") == "lamp":
            streets.lamp(c, ox, oz, street)
        elif o.get("type") == "planter":
            streets.planter(c, ox, oz, max(2.0, min(5.0, float(o.get("r", 2.6)))), street)
        else:
            notes.append(f"unknown object {o.get('type')!r} left out")

    parts.connect(c, rails)

    summary = {
        "name": name, "size": size, "style": bs[0].style.name if bs else street.name,
        "masses": [{
            "id": b.id, "attached_to": b.attached_to, "side": b.side, "style": b.style.name,
            "walls": dict(zip(("x1", "z1", "x2", "z2"), shifted(b.box))), "storeys": b.storeys,
            "shape": b.shape, "storey_height": b.h,
            "wall_kinds": b.walls, "floors_y": [i * b.h for i in range(b.storeys)],
            "roof": b.roof["shape"], **{k: v for k, v in b.roof.items() if k != "shape"},
            "roof_plate_y": b.plate, "top_y": b.top_y, "jetty": b.jetty,
            "rooms": [[r["type"] for r in f.get("rooms", []) if r.get("building") == b.id] for f in floors
                      if int(f.get("index", 0)) < b.storeys],
        } for b in bs],
        "features": features, "doors": door_info, "doorways": doorways, "chimneys": chimneys,
        "balconies": balconies, "voids": voids,
        "windows": windows, "furniture": furniture, "notes": notes, "blocks": len(s.blocks),
    }
    return s, summary


def _parapet(roof: dict) -> str:
    p = roof.get("parapet", True)
    return "solid" if p is True else "none" if p is False else str(p)


def _xyz(xz: tuple[int, int], y: int) -> tuple[int, int, int]:
    return xz[0], y, xz[1]
