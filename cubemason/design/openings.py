"""Stages 6 and 7: doors and windows (docs/design-staged-building.md).

Doors: the entrance (in a segment of the front), doors between rooms (in the partition they share) and doors
from a room to the outside. Whether a door has leaves or is an open doorway follows from the walkers: a door
leaf is at most 2 high and 2 wide, so taller or wider walkers get open doorways.

Windows: a rule fills the bays of the solid wall segments (every bay, every other bay, none); single windows
are added or skipped by bay (S.1@0.b2: face S, its first segment, the ground storey, its second bay). A
window keeps off doors, off cells behind a stair, ladder or chimney, and off the ends of partitions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .floors import VEC

SIDE_WORD = {"N": "north", "E": "east", "S": "south", "W": "west"}
RULES = ("every_bay", "every_other", "none")


@dataclass
class Door:
    id: str
    kind: str                       # entrance | door | outside
    storey: int
    cells: list[tuple[int, int]]    # wall or partition cells, left to right
    side: str                       # N/E/S/W: the way out (for an inner door, from the first room to the second)
    leaf: bool
    height: int
    rooms: tuple[str, ...] = ()
    error: str | None = None


@dataclass
class Window:
    id: str                         # its bay: S.1@0.b2
    storey: int
    cells: list[tuple[int, int]]
    side: str
    straight: bool
    height: int
    glass: str | None = None


def door_size(rules) -> tuple[int, int, bool]:
    """(width, height, leaf) for the ruleset's walkers."""
    w = max(1, max(math.ceil(x.width - 1e-9) for x in rules.walkers))
    h = max(2, max(math.ceil(x.height - 1e-9) for x in rules.walkers))
    return w, h, w <= 2 and h <= 2


def _segment_by_anchor(d, anchor: dict):
    st = d.storeys[anchor["storey"]] if anchor.get("storey", 99) < len(d.storeys) else None
    cands = [s for s in (st.segments if st else []) if s.face == anchor.get("face")]
    if not cands:
        return None
    return min(cands, key=lambda s: (abs(s.t - float(anchor.get("t", .5))), s.index))


def anchor_of(seg) -> dict:
    return {"storey": seg.storey, "face": seg.face, "t": round(seg.t, 4)}


def _blocked_inside(d, storey: int) -> set:
    """Floor cells that a stair, ladder or chimney takes, and where the floor is cut for one (no window or door
    beside them: a door must open onto floor)."""
    out = set()
    floor_y = d.storeys[storey].y if storey < len(d.storeys) else None
    for v in d.verticals:
        if v.error:
            continue
        out |= {(x, z) for x, y, z in v.holes if y == floor_y}
        if v.storey == storey:
            out |= v.keep
        if v.storey + 1 == storey:
            out |= v.keep_above
    return out


def derive_openings(design: dict, rules, d, issue) -> None:
    w_need, h_need, leaf_ok = door_size(rules)
    d.doors, d.windows = [], []
    # ---- the entrance
    ent = design.get("entrance")
    if ent:
        seg = _segment_by_anchor(d, ent)
        if seg is None:
            d.dropped.append("the entrance: its wall is gone")
        else:
            width = max(w_need, int(ent.get("width") or w_need))
            height = max(h_need, int(ent.get("height") or h_need))
            st = d.storeys[seg.storey]
            if seg.kind in ("arcade", "open"):
                d.doors.append(Door("entrance", "entrance", seg.storey, list(seg.cells), seg.side, False, height))
            else:
                # it opens into a room: not where a partition or a stair meets the wall
                inside = _blocked_inside(d, seg.storey) | d.partitions.get(seg.storey, set())
                ok = {c for c in seg.cells if not _behind(c, seg.side, inside)}
                cells = _run_in(seg.cells, ok, width)
                leaf = leaf_ok and width <= 2 and height <= 2
                door = Door("entrance", "entrance", seg.storey, cells, seg.side, leaf, height)
                if cells is None:
                    door.cells = []
                    door.error = (f"{seg.id} is {seg.width} wide: too narrow for an entrance {width} wide"
                                  if seg.width < width else
                                  f"{seg.id}: a partition or a stair is behind it where an entrance {width} wide would go")
                elif height > st.height - 1:
                    door.error = f"an entrance {height} high does not fit a storey of {st.height}"
                d.doors.append(door)
                if door.error:
                    issue(f"the entrance: {door.error}", ["set_entrance on a wider segment", "a narrower entrance",
                                                          "taller storeys"], "entrance", 6)
    # ---- doors between rooms and to the outside
    for spec in design.get("doors") or []:
        a = d.room(spec.get("room", ""))
        if a is None:
            d.dropped.append(f"{spec['id']}: room {spec.get('room')} is gone")
            continue
        st = d.storeys[a.storey]
        width = max(w_need, int(spec.get("width") or w_need))
        height = min(st.height - 1, h_need)
        leaf = leaf_ok and width <= 2
        blocked = _blocked_inside(d, a.storey)
        if spec.get("to") == "outside":
            door = _outside_door(spec["id"], a, st, width, height, leaf, blocked)
        else:
            b = d.room(spec.get("to", ""))
            if b is None or b.storey != a.storey:
                d.dropped.append(f"{spec['id']}: room {spec.get('to')} is gone or on another storey")
                continue
            door = _inner_door(spec["id"], a, b, d.partitions.get(a.storey, set()), width, height, leaf, blocked)
        d.doors.append(door)
        if door.error:
            issue(f"{spec['id']}: {door.error}", [f"remove_door({spec['id']})", "another pair of rooms",
                                                 "a narrower door"], spec["id"], 6)
    # ---- windows
    win = design.get("windows") or {}
    rule = win.get("rule")
    door_cells = {(dr.storey, c) for dr in d.doors for c in dr.cells}
    items = {}
    for it in win.get("items") or []:
        seg = _segment_by_anchor(d, it)
        if seg is None:
            continue
        k = int(it.get("bay", 1))
        if 1 <= k <= len(seg.bays):
            items[f"{seg.id}.b{k}"] = it
    for st in d.storeys:
        blocked = _blocked_inside(d, st.index)
        part = d.partitions.get(st.index, set())
        default_h = max(1, min(3, st.height - 2))
        n = 0
        for seg in st.segments:
            if seg.kind != "solid":
                continue
            face = st.faces[seg.face]
            for k, bay in enumerate(seg.bays, start=1):
                bid = f"{seg.id}.b{k}"
                it = items.get(bid)
                n += 1
                wanted = (rule == "every_bay" or (rule == "every_other" and n % 2 == 1))
                if it and it.get("action") == "skip":
                    continue
                if not wanted and not (it and it.get("action") == "add"):
                    continue
                ok = {c for c in bay if (st.index, c) not in door_cells and not _behind(c, seg.side, blocked | part)}
                width = int((it or {}).get("width") or (1 if len(bay) <= 3 else 2))   # a narrow bay, a narrow window
                cells = next((r for w in range(width, 0, -1) if (r := _run_in(bay, ok, w))), None)
                if not cells:
                    if it and it.get("action") == "add":
                        issue(f"window {bid}: the bay is taken by a door, a stair or a partition", [f"remove_window({bid})"],
                              bid, 7)
                    continue
                height = max(1, min(st.height - 2, int((it or {}).get("height") or win.get("height") or default_h)))
                d.windows.append(Window(bid, st.index, cells, seg.side, face.straight, height,
                                        (it or {}).get("glass") or win.get("glass")))
    # ---- light: every room has daylight
    if rule is not None:
        for st in d.storeys:
            lit = set()
            for w in d.windows:
                if w.storey == st.index:
                    for x, z in w.cells:
                        dx, dz = VEC[w.side]
                        lit.add((x - dx, z - dz))
            for seg in st.segments:
                if seg.kind in ("arcade", "open", "glazed"):
                    dx, dz = VEC[seg.side]
                    lit |= {(x - dx, z - dz) for x, z in seg.cells}
            for r in d.rooms.get(st.index, {}).values():
                if r.type in ("storage", "none") or r.cells & lit:
                    continue
                issue(f"{r.id} ({r.type}) has no window", [f"add_window on a bay of {r.id}'s outer wall",
                                                          "fill_windows(every_bay)"], r.id, 7)


def _centre(cells: list, width: int) -> list | None:
    if width <= 0 or len(cells) < width:
        return None
    start = (len(cells) - width) // 2
    return cells[start:start + width]


def _run_in(cells: list, ok: set, width: int) -> list | None:
    """`width` neighbouring cells of `cells` (in order along the wall), all of them ok, nearest the middle."""
    if width <= 0:
        return None
    n, best = len(cells), None
    for s in range(n - width + 1):
        if all(c in ok for c in cells[s:s + width]):
            off = abs(s + (width - 1) / 2 - (n - 1) / 2)
            if best is None or off < best[0]:
                best = (off, s)
    return None if best is None else cells[best[1]:best[1] + width]


def _behind(cell, side: str, inside: set) -> bool:
    dx, dz = VEC[side]
    return (cell[0] - dx, cell[1] - dz) in inside


def _inner_door(did, a, b, partition: set, width, height, leaf, blocked) -> Door:
    """A door in the partition the two rooms share, in the middle of the stretch they share."""
    shared = []
    for (x, z) in sorted(partition):
        for side, (dx, dz) in VEC.items():
            if (x - dx, z - dz) in a.cells and (x + dx, z + dz) in b.cells:
                if (x - dx, z - dz) not in blocked and (x + dx, z + dz) not in blocked:
                    shared.append(((x, z), side))
    door = Door(did, "door", a.storey, [], "N", leaf, height, (a.id, b.id))
    if not shared:
        door.error = f"{a.id} and {b.id} do not share a partition (with room for a door)"
        return door
    side = shared[0][1]
    run = sorted((c for c, s in shared if s == side), key=lambda c: (c[0], c[1]))
    cells = _centre(run, width)
    if cells is None:
        door.error = f"the wall between {a.id} and {b.id} has room for a door {len(run)} wide, not {width}"
        return door
    door.cells, door.side = cells, side
    return door


def _outside_door(did, room, st, width, height, leaf, blocked) -> Door:
    """A door from a room through its outer wall, on a straight face, in the middle of the longest stretch."""
    best = None
    for name, face in st.faces.items():
        if not face.straight:
            continue
        run = [c for c in face.cells if c not in st.walls.corners and st.walls.side(*c) and
               any((c[0] - dx, c[1] - dz) in room.cells and (c[0] - dx, c[1] - dz) not in blocked
                   for dx, dz in [VEC[{"north": "N", "east": "E", "south": "S", "west": "W"}[face.side]]])]
        if len(run) >= width and (best is None or len(run) > len(best[1])):
            best = (face, run)
    door = Door(did, "outside", room.storey, [], "S", leaf, height, (room.id,))
    if best is None:
        door.error = f"{room.id} has no outer wall with room for a door {width} wide"
        return door
    face, run = best
    door.cells = _centre(run, width)
    door.side = {"north": "N", "east": "E", "south": "S", "west": "W"}[face.side]
    return door
