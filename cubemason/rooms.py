"""Room types: which furniture pieces (furniture.PIECES) a room gets and where they go. A room type is data, a
list of items:

    (where, piece)             or     (where, piece, {"count": n})

where:
    wall         the next free cell along the walls, facing into the room (they fill the walls in order, so
                 they line up)
    corner       a free inside corner
    bed          a bed against a wall, its head at the wall
    table        a small table in the middle with a chair either side
    long_table   tables down the middle of the room, chairs along both sides
    counter      a row of the piece across the room, two cells from the wall farthest from the way in
    rug          a rug over the free floor in the middle (put it last); the piece is the colour

arrange() lays a room out as pieces ({"type", "x", "z", "facing"}) without placing a block: that is what goes
into a blueprint. furnish() arranges and places the blocks at once (for `house` and the `furnish` tool).
Projects can add room types to ROOMS.
"""
from __future__ import annotations

import random

from . import furniture
from .core import OPPOSITE, Canvas
from .styles import Style

SIDES = ("north", "east", "south", "west")
ROOMS: dict[str, dict] = {
    "living": {"description": "furnace, workbench, barrels, a table with chairs, a plant, a rug", "items": [
        ("wall", "furnace"), ("wall", "workbench"), ("wall", "barrel", {"count": 2}), ("table", "table"),
        ("corner", "plant"), ("rug", "brown")]},
    "bedroom": {"description": "a bed, a chest, a bookshelf, a plant, a rug", "items": [
        ("bed", "bed"), ("wall", "chest"), ("wall", "bookshelf"), ("wall", "barrel"), ("corner", "flowers"),
        ("rug", "red")]},
    "kitchen": {"description": "smoker, furnace, a water tub, barrels, a workbench, a table, compost", "items": [
        ("wall", "smoker"), ("wall", "furnace"), ("wall", "tub"), ("wall", "barrel", {"count": 2}),
        ("wall", "workbench"), ("corner", "compost"), ("table", "table")]},
    "bakery": {"description": "ovens, sacks of wheat (hay), flour barrels, a workbench, cakes on counters",
               "items": [
        ("wall", "oven", {"count": 2}), ("wall", "hay_stack"), ("wall", "hay"), ("wall", "barrel", {"count": 2}),
        ("wall", "workbench"), ("wall", "cake_counter", {"count": 2}), ("corner", "compost")]},
    "shop": {"description": "a counter, barrels and a chest of goods along the walls, a lectern for accounts",
             "items": [
        ("counter", "counter"), ("wall", "barrel", {"count": 3}), ("wall", "chest"), ("wall", "lectern"),
        ("corner", "sapling")]},
    "storage": {"description": "barrels and chests along every wall, stacked", "items": [
        ("corner", "hay_stack"), ("wall", "barrels", {"count": 6}), ("wall", "chest", {"count": 2})]},
    "workshop": {"description": "a smithy: anvil, smithing table, grindstone, blast furnace, quench tub", "items": [
        ("wall", "blast_furnace"), ("wall", "anvil"), ("wall", "smithing_table"), ("wall", "grindstone"),
        ("wall", "chest"), ("corner", "tub"), ("corner", "barrel")]},
    "library": {"description": "bookshelves two high round the walls, a lectern, a reading table, a rug", "items": [
        ("wall", "lectern"), ("table", "table"), ("wall", "bookshelf", {"count": 12}), ("rug", "green")]},
    "dining": {"description": "a long table with chairs, barrels, a plant", "items": [
        ("long_table", "table"), ("wall", "barrel", {"count": 2}), ("corner", "plant")]},
    "tavern": {"description": "a bar counter, kegs (barrels) stacked along the walls, a long table", "items": [
        ("counter", "counter"), ("long_table", "table"), ("wall", "barrels", {"count": 4})]},
    "barn": {"description": "hay piled in the corners, compost, a water tub, barrels", "items": [
        ("corner", "hay_stack", {"count": 4}), ("wall", "hay", {"count": 2}), ("wall", "compost"),
        ("wall", "tub"), ("wall", "barrel")]},
    "stable": {"description": "hay and water tubs along the walls for animals", "items": [
        ("wall", "hay"), ("wall", "tub"), ("wall", "hay"), ("wall", "tub"), ("corner", "compost", {"count": 2})]},
}
ROOM_NAMES = ("none", *ROOMS)


def _dist(side: str, box: tuple, ex: float, ez: float) -> float:
    x1, z1, x2, z2 = box
    return {"north": abs(ez - z1), "south": abs(ez - z2), "west": abs(ex - x1), "east": abs(ex - x2)}[side]


def arrange(box: tuple[int, int, int, int], room: str, rng: random.Random,
            taken: set[tuple[int, int]] = frozenset(), keep_clear: set[tuple[int, int]] = frozenset()) -> list[dict]:
    """Lay out a room: box = (x1, z1, x2, z2), the free floor inside its walls. Never uses a cell in taken (a
    ladder, a partition, furniture already there) or keep_clear (the ways in). Returns the pieces, a lamp in
    the middle last."""
    if room == "none":
        return []
    if room not in ROOMS:
        raise ValueError(f"Unknown room {room!r}. Rooms: {', '.join(ROOMS)}")
    x1, z1, x2, z2 = box
    used: set[tuple[int, int]] = set()
    pieces: list[dict] = []

    def free(x: int, z: int) -> bool:
        return x1 <= x <= x2 and z1 <= z <= z2 and (x, z) not in keep_clear and (x, z) not in taken \
            and (x, z) not in used

    def add(kind: str, x: int, z: int, facing: str, **extra) -> bool:
        p = {"type": kind, "x": x, "z": z, "facing": facing, **extra}
        cs = furniture.cells(p)
        if not all(free(*c) for c in cs):
            return False
        used.update(cs)
        pieces.append(p)
        return True

    # the cells along the walls, walking round from a corner the seed picks; each knows which way is in
    ring: list[tuple[int, int, str]] = []
    ring += [(x, z1, "south") for x in range(x1 + 1, x2)]
    ring += [(x2, z, "west") for z in range(z1 + 1, z2)]
    ring += [(x, z2, "north") for x in range(x2 - 1, x1, -1)]
    ring += [(x1, z, "east") for z in range(z2 - 1, z1, -1)]
    if ring:
        k = rng.randrange(len(ring))
        ring = ring[k:] + ring[:k]
    corners = [(x1, z1, "south"), (x2, z1, "west"), (x2, z2, "north"), (x1, z2, "east")]
    rng.shuffle(corners)
    ins = [p for p in keep_clear if x1 - 1 <= p[0] <= x2 + 1 and z1 - 1 <= p[1] <= z2 + 1]
    ex = sum(p[0] for p in ins) / len(ins) if ins else (x1 + x2) / 2
    ez = sum(p[1] for p in ins) / len(ins) if ins else z2 + 1
    cx, cz = (x1 + x2) // 2, (z1 + z2) // 2
    long_x = x2 - x1 >= z2 - z1

    for item in ROOMS[room]["items"]:
        where, kind = item[0], item[1]
        for _ in range(item[2].get("count", 1) if len(item) > 2 else 1):
            if where == "wall":
                any(add(kind, x, z, d) for x, z, d in ring if free(x, z))
            elif where == "corner":
                any(add(kind, x, z, d) for x, z, d in corners if free(x, z))
            elif where == "bed":                         # head at the wall: facing towards it
                any(add("bed", x, z, OPPOSITE[d]) for x, z, d in ring)
            elif where == "table":
                ax, az = (1, 0) if long_x else (0, 1)
                for tx, tz in ((cx, cz), (cx + az, cz + ax), (cx - az, cz - ax)):
                    if free(tx, tz) and free(tx - ax, tz - az) and free(tx + ax, tz + az):
                        add("table", tx, tz, "south")
                        towards = ("east", "west") if long_x else ("south", "north")
                        add("chair", tx - ax, tz - az, towards[0])
                        add("chair", tx + ax, tz + az, towards[1])
                        break
            elif where == "long_table":
                if long_x and z2 - z1 >= 2:
                    line, sides = [(x, cz) for x in range(x1 + 2, x2 - 1)], ((0, -1, "south"), (0, 1, "north"))
                elif not long_x and x2 - x1 >= 2:
                    line, sides = [(cx, z) for z in range(z1 + 2, z2 - 1)], ((-1, 0, "east"), (1, 0, "west"))
                else:
                    line, sides = [], ()
                for tx, tz in line:
                    if add("table", tx, tz, "south"):
                        for dx, dz, looking in sides:
                            add("chair", tx + dx, tz + dz, looking)
            elif where == "counter":
                # parallel to the wall farthest from the way in, with a one-cell aisle behind it
                far = max(SIDES, key=lambda s: _dist(s, box, ex, ez))
                if far in ("north", "south"):
                    zz = z1 + 1 if far == "north" else z2 - 1
                    line = [(x, zz) for x in range(x1, x2)]          # the last cell is the way through
                else:
                    xx = x1 + 1 if far == "west" else x2 - 1
                    line = [(xx, z) for z in range(z1, z2)]
                for x, z in line:
                    add(kind, x, z, OPPOSITE[far])
            elif where == "rug":
                # the largest free rectangle round the middle, at least 2 x 2
                best = None
                for w in range(x2 - x1 - 1, 1, -1):
                    for d in range(z2 - z1 - 1, 1, -1):
                        rx, rz = cx - (w - 1) // 2, cz - (d - 1) // 2
                        if (not best or w * d > best[2] * best[3]) and \
                                all(free(rx + i, rz + j) for i in range(w) for j in range(d)):
                            best = (rx, rz, w, d)
                if best:
                    add("rug", best[0], best[1], "south", w=best[2], d=best[3], color=kind)
            else:
                raise ValueError(f"room {room!r}: unknown placement {where!r}")
    pieces.append({"type": "lamp", "x": cx, "z": cz, "facing": "south"})
    return pieces


def place(c: Canvas, pieces: list[dict], floor_y: int, style: Style, inside=None,
          ceiling_y: int | None = None) -> list[str]:
    """Place pieces' blocks on the floor at floor_y, only into free space, and only within `inside` (a
    building's free floor: a box (x1, z1, x2, z2) or a set of cells) if given. A block below the floor
    (up < 0, e.g. a sunken bed) replaces the floor. Pieces that hang from the ceiling hang just under
    ceiling_y (default: a storey of 4). Returns the types placed."""
    wood, light = style.door.removesuffix("_door"), style.light
    ceiling = floor_y + 4 if ceiling_y is None else ceiling_y

    def within(x, z):
        if inside is None:
            return True
        if isinstance(inside, (set, frozenset)):
            return (x, z) in inside
        return inside[0] <= x <= inside[2] and inside[1] <= z <= inside[3]

    done = []
    for p in pieces:
        ok = False
        hangs = p.get("type") in furniture.CEILING
        for x, up, z, block in furniture.blocks(p, wood, light):
            if not within(x, z):
                continue
            y = ceiling - 1 - (2 - up) if hangs else floor_y + 1 + up
            if up < 0 and not hangs:
                c.put(x, y, z, block)
                ok = True
            elif c.get(x, y, z) in (None, "minecraft:air"):
                c.put(x, y, z, block)
                ok = True
        if ok:
            done.append(p["type"])
    return done


def furnish(c: Canvas, x1: int, z1: int, x2: int, z2: int, floor_y: int, style: Style, room: str,
            keep_clear: set[tuple[int, int]] = frozenset()) -> list[str]:
    """Arrange a room and place it at once: x1..x2 / z1..z2 = the free floor inside its walls, floor at
    floor_y. Cells already holding a block count as taken. Returns what was placed."""
    y = floor_y + 1
    taken = {(x, z) for x in range(x1, x2 + 1) for z in range(z1, z2 + 1)
             if c.get(x, y, z) not in (None, "minecraft:air")}
    pieces = arrange((x1, z1, x2, z2), room, c.rng, taken, keep_clear)
    return place(c, pieces, floor_y, style)
