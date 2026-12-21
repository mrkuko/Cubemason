"""Furniture pieces: what a blueprint places in a room. A piece is {"type", "x", "z", "facing"}: its anchor cell
on the floor and the way its front faces (into the room for a furnace or a chest, towards the head end for a
bed, the way the sitter looks for a chair). Moving or turning a piece is changing those three values.

PIECES: type -> (what it is, [(forward, right, up, block)]). Offsets are from the anchor: forward = along
`facing`, right = to its right, up = above the floor (0 = standing on it, 2 = hanging from the ceiling).
Blocks may use {f} (facing), {b} (the opposite), {wood} (the style's wood) and {light} (its lantern).
A rug is the one piece with a size: {"type": "rug", "x", "z", "w", "d", "color"} covers w x d cells.
"""
from __future__ import annotations

from .core import DIRS, OPPOSITE

RIGHT = {"north": "east", "east": "south", "south": "west", "west": "north"}
BARREL = "barrel[facing=up,open=false]"
FENCE = "{wood}_fence[east=false,north=false,south=false,waterlogged=false,west=false]"

PIECES: dict[str, tuple[str, list[tuple[int, int, int, str]]]] = {
    "bed": ("a bed, head end forward", [(0, 0, 0, "red_bed[facing={f},part=head,occupied=false]"),
                                        (-1, 0, 0, "red_bed[facing={f},part=foot,occupied=false]")]),
    "table": ("a small table", [(0, 0, 0, FENCE), (0, 0, 1, "{wood}_pressure_plate[powered=false]")]),
    "chair": ("a chair; facing = the way the sitter looks",
              [(0, 0, 0, "{wood}_stairs[facing={b},half=bottom,shape=straight]")]),
    "counter": ("a counter block", [(0, 0, 0, "{wood}_planks")]),
    "cake_counter": ("a counter with a cake on it", [(0, 0, 0, "{wood}_planks"), (0, 0, 1, "cake[bites=0]")]),
    "furnace": ("a furnace", [(0, 0, 0, "furnace[facing={f},lit=false]")]),
    "oven": ("a baker's oven (a lit smoker)", [(0, 0, 0, "smoker[facing={f},lit=true]")]),
    "smoker": ("a smoker", [(0, 0, 0, "smoker[facing={f},lit=false]")]),
    "blast_furnace": ("a blast furnace", [(0, 0, 0, "blast_furnace[facing={f},lit=true]")]),
    "workbench": ("a crafting table", [(0, 0, 0, "crafting_table")]),
    "barrel": ("a barrel", [(0, 0, 0, BARREL)]),
    "barrels": ("two barrels stacked", [(0, 0, 0, BARREL), (0, 0, 1, BARREL)]),
    "chest": ("a chest", [(0, 0, 0, "chest[facing={f},type=single,waterlogged=false]")]),
    "bookshelf": ("bookshelves two high", [(0, 0, 0, "bookshelf"), (0, 0, 1, "bookshelf")]),
    "lectern": ("a lectern", [(0, 0, 0, "lectern[facing={f},has_book=false,powered=false]")]),
    "anvil": ("an anvil", [(0, 0, 0, "anvil[facing={f}]")]),
    "grindstone": ("a grindstone", [(0, 0, 0, "grindstone[face=floor,facing={f}]")]),
    "smithing_table": ("a smithing table", [(0, 0, 0, "smithing_table")]),
    "tub": ("a water tub (cauldron)", [(0, 0, 0, "water_cauldron[level=3]")]),
    "compost": ("a composter", [(0, 0, 0, "composter[level=0]")]),
    "hay": ("a hay bale", [(0, 0, 0, "hay_block[axis=y]")]),
    "hay_stack": ("hay bales two high", [(0, 0, 0, "hay_block[axis=y]"), (0, 0, 1, "hay_block[axis=y]")]),
    "plant": ("a potted fern", [(0, 0, 0, "potted_fern")]),
    "flowers": ("potted tulips", [(0, 0, 0, "potted_red_tulip")]),
    "sapling": ("a potted sapling", [(0, 0, 0, "potted_oak_sapling")]),
    "lamp": ("a lantern hanging from the ceiling", [(0, 0, 2, "{light}[hanging=true]")]),
    "rug": ("a rug of w x d carpet", []),
}
CEILING = {"lamp"}
RUG_COLORS = ("red", "brown", "green", "blue", "gray", "white", "yellow", "orange", "cyan", "purple")


def register(type_: str, description: str, blocks: list[tuple[int, int, int, str]], hangs: bool = False) -> None:
    """Add a piece (a plugin's): blocks as in PIECES, (forward, right, up, block) from the anchor; up -1 is in
    the floor (replacing it). hangs: it hangs from the ceiling (up 2 = right under it)."""
    if not type_ or not type_.replace("_", "").isalnum():
        raise ValueError(f"a piece needs a plain name (letters, digits, _), not {type_!r}")
    PIECES[type_] = (description, [tuple(b) for b in blocks])
    if hangs:
        CEILING.add(type_)


def floor_cells(type_: str) -> list[tuple[int, int]]:
    """The (forward, right) offsets of the cells a piece takes on the floor (for drawing it)."""
    if type_ in CEILING or type_ == "rug":
        return [(0, 0)]
    return sorted({(f, r) for f, r, up, _ in PIECES[type_][1] if up <= 0}) or [(0, 0)]


def _check(piece: dict) -> None:
    if piece.get("type") not in PIECES:
        raise ValueError(f"Unknown furniture {piece.get('type')!r}. Pieces: {', '.join(PIECES)}")
    if piece.get("facing", "south") not in DIRS:
        raise ValueError(f"furniture facing must be north, east, south or west, not {piece.get('facing')!r}")


def cells(piece: dict) -> list[tuple[int, int]]:
    """The floor cells a piece takes (a lamp takes none: it hangs from the ceiling)."""
    _check(piece)
    x, z = int(piece["x"]), int(piece["z"])
    if piece["type"] == "rug":
        return [(x + i, z + j) for i in range(int(piece.get("w", 1))) for j in range(int(piece.get("d", 1)))]
    return [(px, pz) for px, py, pz, _ in blocks(piece, "oak", "lantern") if py <= 0]


def blocks(piece: dict, wood: str, light: str) -> list[tuple[int, int, int, str]]:
    """The blocks of a piece: (x, up, z, block), up from the floor."""
    _check(piece)
    x, z = int(piece["x"]), int(piece["z"])
    if piece["type"] == "rug":
        color = piece.get("color", "red")
        color = color if color in RUG_COLORS else "red"
        return [(cx, 0, cz, f"{color}_carpet") for cx, cz in cells(piece)]
    f = piece.get("facing", "south")
    fx, fz = DIRS[f]
    rx, rz = DIRS[RIGHT[f]]
    out = []
    for fwd, right, up, block in PIECES[piece["type"]][1]:
        b = (block.replace("{f}", f).replace("{b}", OPPOSITE[f]).replace("{wood}", wood)
             .replace("{light}", light))
        out.append((x + fwd * fx + right * rx, up, z + fwd * fz + right * rz, b))
    return out
