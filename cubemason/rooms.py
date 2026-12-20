"""Room types: what furnishes a room and where it goes. A room type is data, a list of items:

    (where, block)             or     (where, block, {options})

where:
    wall         the next free cell along the walls (they fill the walls in order, so they line up)
    corner       a free inside corner
    bed          a bed against a wall, its head at the wall
    table        a small table in the middle with a chair either side
    long_table   a table down the middle of the room, chairs along both sides
    counter      a counter across the room, two blocks from the wall farthest from the way in
    rug          carpet over the free floor in the middle (put it last)
options:
    stack: n     blocks high (bookshelves, hay)
    on: block    a block on top (a cake on a counter)
    count: n     the item n times

Blocks can use {in} (the direction from the wall into the room, for furnaces, chests...), {wood} (the
style's wood: oak, spruce...), and mixes like "barrel*2,chest*1". Projects can add room types to ROOMS.
"""
from __future__ import annotations

from .core import DIRS, OPPOSITE, Canvas
from .styles import Style

SIDES = ("north", "east", "south", "west")
BARREL = "barrel[facing=up,open=false]"
ROOMS: dict[str, dict] = {
    "living": {"description": "furnace, workbench, barrels, a table with chairs, a plant, a rug", "items": [
        ("wall", "furnace[facing={in},lit=false]"), ("wall", "crafting_table"),
        ("wall", BARREL, {"count": 2}), ("table", ""), ("corner", "potted_fern"),
        ("rug", "brown_carpet")]},
    "bedroom": {"description": "a bed, a chest, a bookshelf, a plant, a rug", "items": [
        ("bed", "red_bed"), ("wall", "chest[facing={in},type=single,waterlogged=false]"),
        ("wall", "bookshelf"), ("wall", BARREL), ("corner", "potted_red_tulip"), ("rug", "red_carpet")]},
    "kitchen": {"description": "smoker, furnace, a water cauldron, barrels, a workbench, a table, compost",
                "items": [
        ("wall", "smoker[facing={in},lit=false]"), ("wall", "furnace[facing={in},lit=false]"),
        ("wall", "water_cauldron[level=3]"), ("wall", BARREL, {"count": 2}), ("wall", "crafting_table"),
        ("corner", "composter[level=0]"), ("table", "")]},
    "bakery": {"description": "ovens (smokers), sacks of wheat (hay), flour barrels, a workbench, cakes",
               "items": [
        ("wall", "smoker[facing={in},lit=true]", {"count": 2}), ("wall", "hay_block[axis=y]", {"stack": 2}),
        ("wall", "hay_block[axis=y]"), ("wall", BARREL, {"count": 2}), ("wall", "crafting_table"),
        ("wall", "{wood}_planks", {"on": "cake[bites=0]", "count": 2}), ("corner", "composter[level=0]")]},
    "shop": {"description": "a counter, barrels and chests of goods along the walls, a lectern for accounts",
             "items": [
        ("counter", "{wood}_planks*2," + BARREL), ("wall", BARREL, {"count": 3}),
        ("wall", "chest[facing={in},type=single,waterlogged=false]"),
        ("wall", "lectern[facing={in},has_book=false,powered=false]"), ("corner", "potted_oak_sapling")]},
    "storage": {"description": "barrels and chests along every wall, stacked", "items": [
        ("corner", "hay_block[axis=y]", {"stack": 2}), ("wall", BARREL, {"stack": 2, "count": 6}),
        ("wall", "chest[facing={in},type=single,waterlogged=false]", {"count": 2})]},
    "workshop": {"description": "a smithy: anvil, smithing table, grindstone, blast furnace, quench tub",
                 "items": [
        ("wall", "blast_furnace[facing={in},lit=true]"), ("wall", "anvil[facing=north]"),
        ("wall", "smithing_table"), ("wall", "grindstone[face=floor,facing=north]"),
        ("wall", "chest[facing={in},type=single,waterlogged=false]"), ("corner", "water_cauldron[level=3]"),
        ("corner", BARREL)]},
    "library": {"description": "bookshelves two high round the walls, a lectern, a reading table, a rug",
                "items": [
        ("wall", "lectern[facing={in},has_book=false,powered=false]"), ("table", ""),
        ("wall", "bookshelf", {"stack": 2, "count": 12}), ("rug", "green_carpet")]},
    "dining": {"description": "a long table with chairs, barrels, a plant", "items": [
        ("long_table", ""), ("wall", BARREL, {"count": 2}), ("corner", "potted_fern")]},
    "tavern": {"description": "a bar counter, kegs (barrels) stacked along the walls, a long table", "items": [
        ("counter", "{wood}_planks"), ("long_table", ""), ("wall", BARREL, {"stack": 2, "count": 4})]},
    "barn": {"description": "hay piled in the corners, compost, a water tub, barrels", "items": [
        ("corner", "hay_block[axis=y]", {"stack": 2, "count": 4}), ("wall", "hay_block[axis=y]", {"count": 2}),
        ("wall", "composter[level=0]"), ("wall", "water_cauldron[level=3]"), ("wall", BARREL)]},
    "stable": {"description": "hay and water tubs along the walls for animals", "items": [
        ("wall", "hay_block[axis=y]"), ("wall", "water_cauldron[level=3]"), ("wall", "hay_block[axis=y]"),
        ("wall", "water_cauldron[level=3]"), ("corner", "composter[level=0]", {"count": 2})]},
}
ROOM_NAMES = ("none", *ROOMS)


def _wood(style: Style) -> str:
    return style.door.removesuffix("_door")


def furnish(c: Canvas, x1: int, z1: int, x2: int, z2: int, floor_y: int, style: Style, room: str,
            keep_clear: set[tuple[int, int]] = frozenset()) -> list[str]:
    """Furnish a room: x1..x2 / z1..z2 = the free floor inside its walls, floor at floor_y. Never uses a cell
    in keep_clear (the ways in, a ladder) or one already taken. Returns what was placed."""
    if room == "none":
        return []
    if room not in ROOMS:
        raise ValueError(f"Unknown room {room!r}. Rooms: {', '.join(ROOMS)}")
    y = floor_y + 1
    wood = _wood(style)
    placed: list[str] = []

    def free(x: int, z: int) -> bool:
        return (x1 <= x <= x2 and z1 <= z <= z2 and (x, z) not in keep_clear
                and c.get(x, y, z) in (None, "minecraft:air"))

    def fmt(state: str, into: str = "south") -> str:
        return c.pick(state.replace("{wood}", wood)).replace("{in}", into)

    def what(state: str) -> str:
        return state.split("[", 1)[0].split(",", 1)[0].split("*", 1)[0].replace("{wood}_", "")

    # the cells along the walls, walking round from a corner the seed picks; each knows which way is in
    ring: list[tuple[int, int, str]] = []
    ring += [(x, z1, "south") for x in range(x1 + 1, x2)]
    ring += [(x2, z, "west") for z in range(z1 + 1, z2)]
    ring += [(x, z2, "north") for x in range(x2 - 1, x1, -1)]
    ring += [(x1, z, "east") for z in range(z2 - 1, z1, -1)]
    if ring:
        k = c.rng.randrange(len(ring))
        ring = ring[k:] + ring[:k]
    corners = [(x1, z1), (x2, z1), (x2, z2), (x1, z2)]
    c.rng.shuffle(corners)

    # the way in, for the counter: the middle of the kept-clear cells in or next to this room
    ins = [p for p in keep_clear if x1 - 1 <= p[0] <= x2 + 1 and z1 - 1 <= p[1] <= z2 + 1]
    if ins:
        ex, ez = sum(p[0] for p in ins) / len(ins), sum(p[1] for p in ins) / len(ins)
    else:
        ex, ez = (x1 + x2) / 2, z2 + 1

    def put_stack(x: int, z: int, state: str, opts: dict, into: str) -> None:
        for k in range(opts.get("stack", 1)):
            c.put(x, y + k, z, fmt(state, into))
        if "on" in opts:
            c.put(x, y + opts.get("stack", 1), z, fmt(opts["on"], into))

    cx, cz = (x1 + x2) // 2, (z1 + z2) // 2
    long_x = x2 - x1 >= z2 - z1
    for item in ROOMS[room]["items"]:
        where, state = item[0], item[1]
        opts = item[2] if len(item) > 2 else {}
        for _ in range(opts.get("count", 1)):
            if where == "wall":
                spot = next(((x, z, d) for x, z, d in ring if free(x, z)), None)
                if spot:
                    put_stack(spot[0], spot[1], state, opts, spot[2])
                    placed.append(what(state))
            elif where == "corner":
                spot = next(((x, z) for x, z in corners if free(x, z)), None)
                if spot:
                    put_stack(*spot, state, opts, "south")
                    placed.append(what(state))
            elif where == "bed":
                for x, z, d in ring:
                    dx, dz = DIRS[d]
                    if free(x, z) and free(x + dx, z + dz):
                        c.put(x, y, z, f"{state}[facing={OPPOSITE[d]},part=head,occupied=false]")
                        c.put(x + dx, y, z + dz, f"{state}[facing={OPPOSITE[d]},part=foot,occupied=false]")
                        placed.append("bed")
                        break
            elif where == "table":
                ax, az = (1, 0) if long_x else (0, 1)
                for tx, tz in ((cx, cz), (cx + az, cz + ax), (cx - az, cz - ax)):
                    if free(tx, tz) and free(tx - ax, tz - az) and free(tx + ax, tz + az):
                        c.put(tx, y, tz, f"{wood}_fence")
                        c.put(tx, y + 1, tz, f"{wood}_pressure_plate[powered=false]")
                        back = ("west", "east") if long_x else ("north", "south")
                        c.put(tx - ax, y, tz - az, f"{wood}_stairs[facing={back[0]},half=bottom,shape=straight]")
                        c.put(tx + ax, y, tz + az, f"{wood}_stairs[facing={back[1]},half=bottom,shape=straight]")
                        placed += ["table", "chair", "chair"]
                        break
            elif where == "long_table":
                if long_x and z2 - z1 >= 2:
                    cells = [(x, cz) for x in range(x1 + 2, x2 - 1)]
                    sides = ((0, -1, "north"), (0, 1, "south"))
                elif not long_x and x2 - x1 >= 2:
                    cells = [(cx, z) for z in range(z1 + 2, z2 - 1)]
                    sides = ((-1, 0, "west"), (1, 0, "east"))
                else:
                    cells = []
                cells = [p for p in cells if free(*p)]
                for tx, tz in cells:
                    c.put(tx, y, tz, f"{wood}_fence")
                    c.put(tx, y + 1, tz, f"{wood}_pressure_plate[powered=false]")
                    for dx, dz, back in sides:
                        if free(tx + dx, tz + dz):
                            c.put(tx + dx, y, tz + dz, f"{wood}_stairs[facing={back},half=bottom,shape=straight]")
                if cells:
                    placed.append("long table")
            elif where == "counter":
                # parallel to the wall farthest from the way in, with a one-block aisle behind it
                far = max(SIDES, key=lambda s: _dist(s, x1, z1, x2, z2, ex, ez))
                if far in ("north", "south"):
                    zz = z1 + 1 if far == "north" else z2 - 1
                    line = [(x, zz) for x in range(x1, x2)]          # the last cell is the way through
                else:
                    xx = x1 + 1 if far == "west" else x2 - 1
                    line = [(xx, z) for z in range(z1, z2)]
                line = [p for p in line if free(*p)]
                for x, z in line:
                    put_stack(x, z, state, opts, OPPOSITE[far])
                if line:
                    placed.append("counter")
            elif where == "rug":
                for x in range(x1 + 1, x2):
                    for z in range(z1 + 1, z2):
                        if free(x, z):
                            c.put(x, y, z, fmt(state))
                placed.append("rug")
            else:
                raise ValueError(f"room {room!r}: unknown placement {where!r}")
    c.put(cx, floor_y + 3, cz, f"{style.light}[hanging=true]")
    return placed


def _dist(side: str, x1: int, z1: int, x2: int, z2: int, ex: float, ez: float) -> float:
    """How far the wall on `side` of the room is from the point (ex, ez)."""
    return {"north": abs(ez - z1), "south": abs(ez - z2), "west": abs(ex - x1), "east": abs(ex - x2)}[side]
