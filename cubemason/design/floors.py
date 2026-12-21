"""Stage 4: rooms and the vertical elements that join storeys (docs/design-staged-building.md).

Rooms are a split tree per storey: the storey's free floor is room R<storey>; a partition splits a room in
two along an axis at a fraction of its extent, giving <room>a (west or north) and <room>b (east or south).
The ids stay put when the building changes size, because the splits are fractions.

Vertical elements are placed by the program against a wall of a room the designer names: stairs (straight,
L, U, spiral), ladders, atria and chimneys. Each knows its blocks, the holes it needs in the slab above, and
the cells it keeps free (landings), so the checks and the build share one geometry.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..core import DIRS
from ..geometry import circle_cells

SIDE = {"N": "north", "E": "east", "S": "south", "W": "west"}
VEC = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
LEFT_OF = {"N": "W", "E": "N", "S": "E", "W": "S"}      # turning left while walking toward the key
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
#: smallest floor area and width per room type (generic; a ruleset can have its own)
ROOM_MIN = {"living": (12, 3), "kitchen": (8, 2), "bedroom": (8, 2), "storage": (4, 2), "workshop": (12, 3),
            "shop": (12, 3), "library": (8, 2), "dining": (12, 3), "tavern": (20, 4), "bakery": (12, 3),
            "barn": (20, 4), "stable": (16, 3), "hall": (20, 4), "none": (1, 1)}
VERTICAL_KINDS = ("straight", "L", "U", "spiral", "ladder", "atrium", "chimney")


# ------------------------------------------------------------------ rooms
@dataclass
class Room:
    id: str
    storey: int
    cells: set
    type: str = "none"

    @property
    def area(self) -> int:
        return len(self.cells)

    def extent(self) -> tuple[int, int, int, int]:
        xs, zs = [x for x, _ in self.cells], [z for _, z in self.cells]
        return min(xs), min(zs), max(xs), max(zs)

    def side_cells(self, side: str) -> list[tuple[int, int]]:
        """Cells of the room along one of its walls (an outer wall or a partition)."""
        dx, dz = VEC[side]
        return [c for c in self.cells if (c[0] + dx, c[1] + dz) not in self.cells]


def split_rooms(storey: int, inner: set, splits: list[dict], types: dict[str, str]) -> tuple[dict[str, Room], set]:
    """Apply a storey's splits ({room, axis, at}) to its free floor. Returns the rooms (leaves) by id and the
    partition cells."""
    rooms = {f"R{storey}": Room(f"R{storey}", storey, set(inner))}
    walls: set = set()
    for sp in splits:
        r = rooms.get(sp["room"])
        if r is None or len(r.cells) < 3:
            continue
        x1, z1, x2, z2 = r.extent()
        at = max(0.0, min(1.0, float(sp.get("at", .5))))
        if sp["axis"] == "z":                       # a wall running north-south: constant x
            cut = round(x1 + 1 + at * max(0, x2 - x1 - 2))
            line = {c for c in r.cells if c[0] == cut}
            a = {c for c in r.cells if c[0] < cut}
            b = {c for c in r.cells if c[0] > cut}
        else:                                       # a wall running east-west: constant z
            cut = round(z1 + 1 + at * max(0, z2 - z1 - 2))
            line = {c for c in r.cells if c[1] == cut}
            a = {c for c in r.cells if c[1] < cut}
            b = {c for c in r.cells if c[1] > cut}
        if not a or not b:
            continue
        del rooms[r.id]
        walls |= line
        rooms[r.id + "a"] = Room(r.id + "a", storey, a)
        rooms[r.id + "b"] = Room(r.id + "b", storey, b)
    for rid, t in types.items():
        if rid in rooms:
            rooms[rid].type = t
    return rooms, walls


def auto_splits(storey: int, inner: set, types: list[str]) -> list[dict]:
    """Splits that give len(types) rooms with areas in proportion to the types' smallest areas: the larger
    room first, each split across the longer side."""
    def split(rid: str, cells: set, want: list[str], out: list[dict]) -> None:
        if len(want) <= 1 or len(cells) < 6:
            return
        xs, zs = [x for x, _ in cells], [z for _, z in cells]
        axis = "z" if max(xs) - min(xs) >= max(zs) - min(zs) else "x"
        half = len(want) // 2
        wa = sum(ROOM_MIN.get(t, (8, 2))[0] for t in want[:half])
        wb = sum(ROOM_MIN.get(t, (8, 2))[0] for t in want[half:])
        at = round(wa / (wa + wb), 3)
        out.append({"room": rid, "axis": axis, "at": at})
        rooms, _ = split_rooms(storey, cells, [{"room": rid, "axis": axis, "at": at}], {})
        a, b = rooms.get(rid + "a"), rooms.get(rid + "b")
        if a and b:
            split(rid + "a", a.cells, want[:half], out)
            split(rid + "b", b.cells, want[half:], out)
    out: list[dict] = []
    split(f"R{storey}", inner, list(types), out)
    return out


# ------------------------------------------------------------------ vertical elements
@dataclass
class Vertical:
    id: str
    kind: str
    room: str
    wall: str
    storey: int                    # from this storey to the next (a chimney: up through the roof)
    blocks: list[tuple[int, int, int, str]] = field(default_factory=list)   # (x, y, z, block)
    holes: list[tuple[int, int, int]] = field(default_factory=list)          # cells to cut (x, y, z)
    keep: set = field(default_factory=set)       # (x, z) floor cells it takes or keeps clear on its storey
    keep_above: set = field(default_factory=set)  # … on the storey above
    lo: tuple | None = None                       # where you step on, on its storey
    hi: tuple | None = None                       # where you step off, on the storey above
    arrive: list = field(default_factory=list)    # cells on the storey above that must stay clear (top step, landing)
    error: str | None = None


def _lanes(room: Room, wall: str) -> list[list[tuple[int, int]]]:
    """Straight runs of cells along a wall of the room, each in walking order along the wall."""
    cells = room.side_cells(wall)
    if wall in ("E", "W"):
        by = {}
        for x, z in cells:
            by.setdefault(x, []).append(z)
        lanes = []
        for x, zs in by.items():
            zs.sort()
            run = [zs[0]]
            for z in zs[1:]:
                if z == run[-1] + 1:
                    run.append(z)
                else:
                    lanes.append([(x, q) for q in run])
                    run = [z]
            lanes.append([(x, q) for q in run])
        return sorted(lanes, key=len, reverse=True)
    by = {}
    for x, z in cells:
        by.setdefault(z, []).append(x)
    lanes = []
    for z, xs in by.items():
        xs.sort()
        run = [xs[0]]
        for x in xs[1:]:
            if x == run[-1] + 1:
                run.append(x)
            else:
                lanes.append([(q, z) for q in run])
                run = [x]
        lanes.append([(q, z) for q in run])
    return sorted(lanes, key=len, reverse=True)


def _stair(block: str, facing: str) -> str:
    return f"{block}_stairs[facing={SIDE[facing]},half=bottom,shape=straight,waterlogged=false]"


def place(kind: str, vid: str, room: Room, wall: str, y: int, h: int, width: int, upper_cells: set,
          upper_inner: set, taken: set, material: str, solid: str, top_y: int = 0, r: float = 2.0) -> Vertical:
    """Work out a vertical element's blocks against `wall` of `room` (its storey's floor at y, storey height
    h). taken: floor cells already used on this storey. Sets .error if it does not fit."""
    v = Vertical(vid, kind, room.id, wall, room.storey)
    inward = VEC[OPP[wall]]
    if kind == "atrium":
        x1, z1, x2, z2 = room.extent()
        hole = circle_cells((x1 + x2) / 2, (z1 + z2) / 2, r) & room.cells & upper_inner
        if not hole:
            v.error = f"no room for an atrium in {room.id} under the floor above"
            return v
        v.holes = [(x, y + h, z) for x, z in hole]
        v.keep_above = set(hole)
        return v
    if kind in ("ladder", "chimney"):
        for lane in _lanes(room, wall):
            order = sorted(lane, key=lambda c: abs(c[0] - sum(p[0] for p in lane) / len(lane)) +
                           abs(c[1] - sum(p[1] for p in lane) / len(lane)))
            for x, z in order:
                if (x, z) in taken:
                    continue
                if kind == "ladder":
                    if (x, z) not in upper_inner:
                        continue
                    front = (x + inward[0], z + inward[1])
                    if front not in room.cells or front in taken:
                        continue
                    face = SIDE[OPP[wall]]
                    v.blocks = [(x, yy, z, f"ladder[facing={face},waterlogged=false]") for yy in range(y + 1, y + h + 1)]
                    v.holes = [(x, y + h, z)]
                    v.keep, v.keep_above = {(x, z), front}, {(x, z)} | ({front} if front in upper_inner else set())
                    v.lo, v.hi = front, front
                    return v
                # a chimney: a fireplace at the foot, the flue up through everything above
                face = SIDE[OPP[wall]]
                v.blocks = [(x, y + 1, z, f"campfire[facing={face},lit=true,signal_fire=false,waterlogged=false]")]
                v.blocks += [(x, yy, z, solid) for yy in range(y + 2, top_y + 3)]
                v.holes = [(x, yy, z) for yy in range(y + 2, top_y + 3)]
                v.keep = {(x, z), (x + inward[0], z + inward[1])}
                return v
        v.error = f"no free place for a {kind} along the {wall} wall of {room.id}"
        return v

    rise = h                                        # steps from this floor up to the next
    if kind == "spiral":
        x1, z1, x2, z2 = room.extent()
        ring = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
        toward = VEC[wall]
        cands = sorted(room.cells, key=lambda c: -(c[0] * toward[0] + c[1] * toward[1]))
        for cx, cz in cands:
            square = {(cx + a, cz + b) for a in (-1, 0, 1) for b in (-1, 0, 1)}
            if not square <= room.cells or square & taken:
                continue
            land = ring[(rise + 1) % 8]
            if (cx + land[0], cz + land[1]) not in upper_inner or not all(
                    (cx + a, cz + b) in upper_cells for a, b in ring):
                continue
            blocks = [(cx, yy, cz, solid) for yy in range(y + 1, y + h + 1)]
            holes = []
            for k in range(1, rise + 1):
                a, b = ring[k % 8]
                nxt = ring[(k + 1) % 8]
                facing = min(VEC, key=lambda s: (VEC[s][0] - (nxt[0] - a)) ** 2 + (VEC[s][1] - (nxt[1] - b)) ** 2)
                blocks.append((cx + a, y + k, cz + b, _stair(material, facing)))
                if k < rise:
                    holes.append((cx + a, y + h, cz + b))
            v.blocks, v.holes = blocks, holes
            v.keep = square
            v.keep_above = {(cx + a, cz + b) for a, b in ring[1:]} | {(cx, cz)}
            v.lo, v.hi = (cx + ring[0][0], cz + ring[0][1]), (cx + land[0], cz + land[1])
            top = ring[rise % 8]
            v.arrive = [(cx + top[0], cz + top[1]), v.hi]
            return v
        v.error = f"no 3 x 3 space in {room.id} for a spiral stair (by its {wall} side)"
        return v

    # straight, L and U: flights along the wall's lanes
    for lane in _lanes(room, wall):
        for forward in (lane, lane[::-1]):
            path = _flights(kind, forward, room, wall, rise, width)
            if path is None:
                continue
            steps, landing_lo, landing_hi, platforms = path
            cells = {c for c, _ in steps} | {c for c, _ in platforms}
            if cells & taken or {landing_lo} & taken:
                continue
            if landing_hi not in upper_inner or any(c not in upper_cells for c, _ in steps):
                continue
            blocks, holes = [], []
            for (x, z), (k, facing) in steps:
                blocks.append((x, y + k, z, _stair(material, facing)))
                for yy in range(y + 1, y + k):
                    blocks.append((x, yy, z, solid))
                if k < rise:
                    holes.append((x, y + h, z))
            for (x, z), k in platforms:
                for yy in range(y + 1, y + k + 1):
                    blocks.append((x, yy, z, solid))
                holes.append((x, y + h, z))
            v.blocks, v.holes = blocks, holes
            v.keep = cells | {landing_lo}
            v.keep_above = {landing_hi} | {c for c, (k, _) in steps if k == rise}
            v.lo, v.hi = landing_lo, landing_hi
            v.arrive = [c for c, (k, _) in steps if k == rise] + [landing_hi]
            return v
    v.error = (f"a {kind} stair needs about {_length(kind, rise)} blocks along the {wall} wall of {room.id} "
               f"(and room for the landing above); it does not fit")
    return v


def _length(kind: str, rise: int) -> int:
    return {"straight": rise + 2, "L": rise // 2 + 3, "U": (rise + 1) // 2 + 3}.get(kind, rise + 2)


def _flights(kind: str, lane: list, room: Room, wall: str, rise: int, width: int):
    """The steps of a stair starting at lane[0] and climbing along the lane. Returns
    ([((x, z), (k, facing))], bottom landing, top landing, [platform ((x, z), k)]) or None."""
    if len(lane) < 2:
        return None
    d = (lane[1][0] - lane[0][0], lane[1][1] - lane[0][1])
    facing = next(s for s, v in VEC.items() if v == d)
    inward = VEC[OPP[wall]]
    cells = room.cells

    def cols(c, k=width):
        return [(c[0] + inward[0] * j, c[1] + inward[1] * j) for j in range(k)]

    start = lane[0]
    if kind == "straight":
        need = rise + 2
        if len(lane) < need:
            return None
        steps = []
        for k in range(1, rise + 1):
            for c in cols(lane[k]):
                steps.append((c, (k, facing)))
        lo, hi = lane[0], lane[rise + 1]
        if not all(c in cells for c, _ in steps) or lo not in cells:
            return None
        return steps, lo, hi, []
    if kind == "L":
        k1 = rise // 2
        if len(lane) < k1 + 2:
            return None
        corner = lane[k1 + 1]
        # turn away from the wall: the second flight runs inward
        steps = [(c, (k, facing)) for k in range(1, k1 + 1) for c in cols(lane[k])]
        platforms = [(c, k1) for c in cols(corner)]
        turn = next(s for s, v in VEC.items() if v == inward)
        p = corner
        for j in range(1, width + 1):
            p = (corner[0] + inward[0] * j, corner[1] + inward[1] * j)
        steps2, cur = [], (corner[0] + inward[0] * width, corner[1] + inward[1] * width)
        for k in range(k1 + 1, rise + 1):
            for w in range(width):
                steps2.append(((cur[0] - d[0] * w, cur[1] - d[1] * w), (k, turn)))
            cur = (cur[0] + inward[0], cur[1] + inward[1])
        hi = cur
        allc = [c for c, _ in steps + steps2] + [c for c, _ in platforms]
        if not all(c in cells for c in allc) or start not in cells:
            return None
        return steps + steps2, start, hi, platforms
    if kind == "U":
        k1 = (rise + 1) // 2
        if len(lane) < k1 + 2:
            return None
        steps = [(c, (k, facing)) for k in range(1, k1 + 1) for c in cols(lane[k])]
        end = lane[k1 + 1]
        platforms = [(c, k1) for c in cols(end, 2 * width + 1)]
        back = next(s for s, v in VEC.items() if v == (-d[0], -d[1]))
        steps2 = []
        j = k1
        for k in range(k1 + 1, rise + 1):
            pos = lane[j]
            for w in range(width):
                steps2.append(((pos[0] + inward[0] * (width + 1 + w), pos[1] + inward[1] * (width + 1 + w)), (k, back)))
            j -= 1
        if j < 0:
            return None
        hi_base = lane[j]
        hi = (hi_base[0] + inward[0] * (width + 1), hi_base[1] + inward[1] * (width + 1))
        allc = [c for c, _ in steps + steps2] + [c for c, _ in platforms]
        if not all(c in cells for c in allc) or start not in cells:
            return None
        return steps + steps2, start, hi, platforms
    return None
