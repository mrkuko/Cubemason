"""Things round a building: fields, animal pens, a well, haystacks, woodpiles, gardens. Each fills a box
x1..x2 / z1..z2 on the ground (y = 0 is the ground layer, things stand at y = 1).

FEATURES lists them with their default size and options; a plan places them next to a mass.
"""
from __future__ import annotations

from .core import DIRS, Canvas
from .styles import Style

SIDES = ("north", "east", "south", "west")
CROPS = {
    "wheat": "wheat[age=7]*4,wheat[age=6]*2,wheat[age=5]*1",
    "carrots": "carrots[age=7]*4,carrots[age=6]*1",
    "potatoes": "potatoes[age=7]*4,potatoes[age=6]*1",
    "beetroots": "beetroots[age=3]*4,beetroots[age=2]*1",
}
FLOWERS = "poppy*2,dandelion*2,oxeye_daisy*2,cornflower*2,azure_bluet*1,allium*1,short_grass*6"
BUSH = "oak_leaves[distance=1,persistent=true,waterlogged=false]"

#: type -> (default width, default depth, description of it and its options)
FEATURES = {
    "field": (9, 9, "a crop field: farmland in rows with a water channel, a log border, a scarecrow. "
                    "crop: wheat, carrots, potatoes or beetroots"),
    "pen": (7, 7, "an animal pen: a fence with a gate, grass and dirt inside, hay and a water tub. "
                  "gate: the side the gate is on (default: towards the building)"),
    "well": (3, 3, "a stone well with water, four posts and a little roof (always 3 x 3)"),
    "haystack": (3, 3, "hay bales piled up"),
    "woodpile": (4, 2, "firewood: logs stacked two high under a slab roof"),
    "garden": (5, 5, "flowers and bushes on grass inside a low hedge, open on one side (gate side)"),
}


def _wood(style: Style) -> str:
    return style.door.removesuffix("_door")


def _fence_ring(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, block: str, gate: str | None,
                gate_block: str | None = None) -> tuple[int, int] | None:
    """A fence (or hedge) round the box with its connections set, and a gate in the middle of one side."""
    ring = {(x, z) for x in range(x1, x2 + 1) for z in (z1, z2)} | {(x, z) for z in range(z1, z2 + 1) for x in (x1, x2)}
    gate_at = None
    if gate:
        mid = {"north": ((x1 + x2) // 2, z1), "south": ((x1 + x2) // 2, z2),
               "west": (x1, (z1 + z2) // 2), "east": (x2, (z1 + z2) // 2)}[gate]
        gate_at = mid
    for x, z in ring:
        if (x, z) == gate_at:
            if gate_block:
                c.put(x, y, z, f"{gate_block}[facing={gate},in_wall=false,open=false,powered=false]")
            else:
                c.put(x, y, z, "air")
            continue
        if "[" in block:
            c.put(x, y, z, block)
            continue
        conn = {s: "true" if (x + DIRS[s][0], z + DIRS[s][1]) in ring else "false" for s in SIDES}
        c.put(x, y, z, block + "[" + ",".join(f"{s}={v}" for s, v in conn.items()) + ",waterlogged=false]")
    return gate_at


def field(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, crop: str = "wheat",
          scarecrow: bool = True, **_) -> dict:
    if crop not in CROPS:
        raise ValueError(f"crop must be one of {', '.join(CROPS)}, not {crop!r}")
    long_x = x2 - x1 >= z2 - z1
    # water channels run along the long side, at most 4 blocks from any crop
    if long_x:
        across = list(range(z1 + 1, z2))
    else:
        across = list(range(x1 + 1, x2))
    n = len(across)
    channels = {across[i] for i in range(4, n, 9)} if n > 8 else ({across[n // 2]} if n > 4 else set())
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            edge = x in (x1, x2) or z in (z1, z2)
            if edge:
                axis = "x" if z in (z1, z2) and x not in (x1, x2) else "z" if x in (x1, x2) and z not in (z1, z2) else "y"
                c.put(x, 0, z, f"{style.log}[axis={axis}]")
            elif (z if long_x else x) in channels:
                c.put(x, 0, z, "water[level=0]")
            else:
                c.put(x, 0, z, "farmland[moisture=7]")
                c.put(x, 1, z, CROPS[crop])
    if scarecrow and x2 - x1 >= 6 and z2 - z1 >= 6:
        sx, sz = (x1 + x2) // 2, (z1 + z2) // 2
        if (sz if long_x else sx) in channels:
            sx, sz = (sx, sz + 1) if long_x else (sx + 1, sz)
        c.put(sx, 0, sz, "coarse_dirt")
        c.put(sx, 1, sz, f"{_wood(style)}_fence[east=false,north=false,south=false,west=false,waterlogged=false]")
        c.put(sx, 2, sz, "hay_block[axis=y]")
        c.put(sx, 3, sz, "carved_pumpkin[facing=south]")
    return {"crop": crop, "water_channels": len(channels)}


def pen(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, gate: str = "south", **_) -> dict:
    wood = _wood(style)
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            c.put(x, 0, z, "grass_block[snowy=false]*4,coarse_dirt*2,dirt*1")
    at = _fence_ring(c, x1, z1, x2, z2, 1, f"{wood}_fence", gate, f"{wood}_fence_gate")
    corners = [(x1 + 1, z1 + 1), (x2 - 1, z1 + 1), (x1 + 1, z2 - 1), (x2 - 1, z2 - 1)]
    far = [p for p in corners if abs(p[0] - at[0]) + abs(p[1] - at[1]) > 2]
    if far:
        hx, hz = far[0]
        c.put(hx, 1, hz, "hay_block[axis=y]")
        tx, tz = far[-1]
        c.put(tx, 1, tz, "water_cauldron[level=3]")
    return {"gate": {"side": gate, "x": at[0], "z": at[1]}}


def well(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, **_) -> dict:
    cx, cz = x1 + 1, z1 + 1
    for x in range(x1, x1 + 3):
        for z in range(z1, z1 + 3):
            centre = (x, z) == (cx, cz)
            for y in (0, 1):
                c.put(x, y, z, "water[level=0]" if centre else style.chimney)
            if not centre and x != cx and z != cz:          # the corners: posts
                for y in (2, 3):
                    c.put(x, y, z, f"{_wood(style)}_fence[east=false,north=false,south=false,west=false,waterlogged=false]")
            c.put(x, 4, z, f"{style.roof}_slab[type=bottom]")
    c.put(cx, 3, cz, "lantern[hanging=true]")          # under the roof (no chain: renamed in 1.21.9)
    return {}


def haystack(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, **_) -> dict:
    cx, cz = (x1 + x2) / 2, (z1 + z2) / 2
    r = max(x2 - x1, z2 - z1) / 2 + 0.5
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            h = max(1, round(3 - 2.2 * max(abs(x - cx), abs(z - cz)) / r))
            if c.rng.random() < 0.15:
                h -= 1
            for y in range(1, h + 1):
                c.put(x, y, z, "hay_block[axis=y]")
    return {}


def woodpile(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, **_) -> dict:
    axis = "x" if x2 - x1 >= z2 - z1 else "z"
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            for y in (1, 2):
                c.put(x, y, z, f"{style.log}[axis={axis}]")
            c.put(x, 3, z, f"{_wood(style)}_slab[type=bottom]")
    return {}


def garden(c: Canvas, x1: int, z1: int, x2: int, z2: int, style: Style, gate: str = "south", **_) -> dict:
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            c.put(x, 0, z, "grass_block[snowy=false]")
    _fence_ring(c, x1, z1, x2, z2, 1, BUSH, gate)
    for x in range(x1 + 1, x2):
        for z in range(z1 + 1, z2):
            c.put(x, 1, z, BUSH if c.rng.random() < 0.12 else FLOWERS)
    return {}


BUILDERS = {"field": field, "pen": pen, "well": well, "haystack": haystack, "woodpile": woodpile,
            "garden": garden}


def build(c: Canvas, kind: str, x1: int, z1: int, x2: int, z2: int, style: Style, **opts) -> dict:
    if kind not in BUILDERS:
        raise ValueError(f"Unknown feature {kind!r}. Features: {', '.join(FEATURES)}")
    return BUILDERS[kind](c, x1, z1, x2, z2, style, **opts)
