"""Streets and street furniture: straight streets, plazas where streets meet, dead ends, lamps and planters.

Each piece is first laid out as a blueprint (the *_blueprint functions): its ground as cells with a role (border,
channel, channel_light, paving, inlay, ring, centre, centre_light, lamp_foot: the street style's blocks for
them) and its objects (lamps, planters); construct.construct() builds it. The build_* functions do both and
return where the piece's openings are. Styles: styles.STREET_STYLES, or your own (see styles.load_styles). The pieces are made to be joined end to end,
e.g. as the street pieces of a jigsaw village: the ground is one layer at y=0 (walked on at y=1), streets are
`width` wide and enter and leave in the middle of a piece's edges, with no kerb across an opening.
"""
from __future__ import annotations

import math

from mcstructure_mcp.structure import Structure

from .core import Canvas
from .geometry import circle_cells, depth, hex_cells, rect_cells
from .styles import StreetStyle, get_street_style

DIRS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
SIDE = {"n": "north", "e": "east", "s": "south", "w": "west"}
SHAPES = ("hex", "circle", "square")


def _opening(side: str, x: int, z: int, width: int) -> dict:
    return {"side": side, "x": x, "y": 1, "z": z, "width": width}


def _width(width: int) -> int:
    width = max(3, min(15, width))
    return width if width % 2 else width + 1           # odd, so a street has a middle


def _shape_cells(shape: str, cx: float, cz: float, r: float) -> set[tuple[int, int]]:
    if shape == "hex":
        return hex_cells(cx, cz, r, "ew")
    if shape == "circle":
        return circle_cells(cx, cz, r)
    if shape == "square":
        return rect_cells(round(cx - r), round(cz - r), round(cx + r), round(cz + r))
    raise ValueError(f"shape must be one of {', '.join(SHAPES)}")


# ------------------------------------------------------------------ ground
def pave(g: dict, cells: set, st: StreetStyle, open_cells: set = frozenset(), light_phase: int = 0) -> dict:
    """Lay out paving for an area into g (cell -> role): a kerb round its edge (none across open_cells, where
    the street carries on beyond the piece), the channel just inside it with a light every few blocks, paving
    in the rest. Returns each cell's depth from the edge (0 = kerb)."""
    d = depth(cells, open_cells)
    for (x, z), k in d.items():
        if k == 0:
            g[(x, z)] = "border"
        elif k == 1:
            lit = st.channel_light and (x + z + light_phase) % st.light_every == 0
            g[(x, z)] = "channel_light" if lit else "channel"
        else:
            g[(x, z)] = "paving"
    return d


def _dashes(g: dict, cells: list[tuple[int, int]], d: dict, st: StreetStyle, phase: int = 0) -> None:
    """Inlay dashes along a street's middle line, every `light_every` blocks."""
    if not st.inlay:
        return
    for i, (x, z) in enumerate(cells):
        if d.get((x, z), 0) >= 2 and (i + phase) % st.light_every == 0:
            g[(x, z)] = "inlay"


def _blueprint(kind: str, st: StreetStyle, seed: int, size: tuple[int, int, int], ground: dict, objects: list,
               piece: dict) -> dict:
    sx, sy, sz = size
    return {"version": 1, "kind": kind, "street_style": st.name, "seed": seed, "notes": [],
            "site": {"box": [0, 0, sx - 1, sz - 1], "height": sy},
            "ground": [[x, z, role] for (x, z), role in ground.items()], "objects": objects,
            "buildings": [], "floors": [], "yard": [], "piece": dict(piece, kind=kind, style=st.name)}


def _build(bp: dict, name: str, version: str):
    from .construct import construct
    s, info = construct(bp, name, version)
    return s, dict(bp["piece"], name=name, size=list(s.size), notes=info["notes"], blueprint=bp)


# ------------------------------------------------------------------ pieces
def street_blueprint(length: int = 15, width: int = 7, style: str | StreetStyle = "quartz_copper", seed: int = 0):
    """A straight street running north-south, open at both ends: kerbs, channels with lights in pairs every
    few blocks (one pair in the middle when the length is odd), paving, inlay dashes between the lights."""
    st = get_street_style(style)
    w, length = _width(width), max(3, min(32, length))
    g: dict = {}
    mid, every = (length - 1) // 2, st.light_every
    ends = {(x, -1) for x in range(w)} | {(x, length) for x in range(w)}
    d = pave(g, rect_cells(0, 0, w - 1, length - 1), st, ends, light_phase=-(1 + mid) % every)
    _dashes(g, [(w // 2, z) for z in range(length)], d, st, phase=-(mid + every // 2) % every)
    return _blueprint("street", st, seed, (w, 1, length), g, [],
                      {"openings": [_opening("north", w // 2, 0, w), _opening("south", w // 2, length - 1, w)]})


def junction_blueprint(exits: str = "nesw", radius: int = 9, shape: str = "hex", width: int = 7,
                       style: str | StreetStyle = "quartz_copper", seed: int = 0):
    """A plaza where streets meet: exits = the sides streets leave by (2-4 of n, e, s, w). shape "hex",
    "circle" or "square", radius 5-13 (the piece is 2*radius+3 square). Kerbed and lit like the streets,
    an inlaid outline of the same shape inside, and a ring with a light at the centre."""
    st = get_street_style(style)
    exits = "".join(ch for ch in "nesw" if ch in exits.lower())
    if len(exits) < 2:
        raise ValueError("A junction needs at least 2 exits (n, e, s, w).")
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {', '.join(SHAPES)}")
    w, radius = _width(width), max(5, min(13, radius))
    size = 2 * radius + 3
    cx = cz = size // 2
    g: dict = {}
    half = w // 2
    cells = _shape_cells(shape, cx, cz, radius)
    opens, openings, axes = set(), [], []
    for ch in exits:
        side = SIDE[ch]
        dx, dz = DIRS[side]
        if dz:
            zz = 0 if dz < 0 else size - 1
            cells |= rect_cells(cx - half, min(cz, zz), cx + half, max(cz, zz))
            opens |= {(x, zz + dz) for x in range(cx - half, cx + half + 1)}
            openings.append(_opening(side, cx, zz, w))
            axes.append([(cx, z) for z in (range(zz, cz) if dz < 0 else range(zz, cz, -1))])
        else:
            xx = 0 if dx < 0 else size - 1
            cells |= rect_cells(min(cx, xx), cz - half, max(cx, xx), cz + half)
            opens |= {(xx + dx, z) for z in range(cz - half, cz + half + 1)}
            openings.append(_opening(side, xx, cz, w))
            axes.append([(x, cz) for x in (range(xx, cx) if dx < 0 else range(xx, cx, -1))])
    cells = {(x, z) for x, z in cells if 0 <= x < size and 0 <= z < size}
    d = pave(g, cells, st, opens)
    plaza = _shape_cells(shape, cx, cz, radius - 1)
    for axis in axes:                                        # dashes on the streets coming in
        _dashes(g, [p for p in axis if p not in plaza], d, st, phase=1)
    if st.inlay:                                             # the inner outline, one block thick
        for (x, z), k in depth(_shape_cells(shape, cx, cz, radius * 0.55)).items():
            if k == 0 and d.get((x, z), 0) >= 2:
                g[(x, z)] = "inlay"
    for x, z in circle_cells(cx, cz, 2.5):                   # the ring and the centre
        ring = math.hypot(x - cx, z - cz) > 1.5
        g[(x, z)] = "ring" if ring and st.ring else "centre"
    if st.centre_light:
        g[(cx, cz)] = "centre_light"
    return _blueprint("junction", st, seed, (size, 1, size), g, [],
                      {"exits": exits, "shape": shape, "centre": {"x": cx, "z": cz}, "openings": openings})


def street_end_blueprint(feature: str = "planter", width: int = 7, style: str | StreetStyle = "quartz_copper",
                         seed: int = 0):
    """A dead end: the street comes in from the north and ends in a hexagonal turning place with a raised
    planter, a lamp, or nothing ("none") in the middle."""
    if feature not in ("planter", "lamp", "none"):
        raise ValueError("feature must be 'planter', 'lamp' or 'none'")
    st = get_street_style(style)
    w = _width(width)
    r = max(6, w // 2 + 3)
    size_x, length = 2 * r + 1, 2 * r + 5
    cx, cz = size_x // 2, length - 1 - r
    g: dict = {}
    half = w // 2
    cells = rect_cells(cx - half, 0, cx + half, cz) | hex_cells(cx, cz, r, "ns")
    cells = {(x, z) for x, z in cells if 0 <= x < size_x and 0 <= z < length}
    d = pave(g, cells, st, {(x, -1) for x in range(cx - half, cx + half + 1)})
    _dashes(g, [(cx, z) for z in range(0, cz - 3)], d, st, phase=1)
    objects = []
    if feature == "planter":
        objects.append({"type": "planter", "x": cx, "z": cz, "r": 2.6})
    elif feature == "lamp":
        if st.ring:
            for x, z in circle_cells(cx, cz, 1.5):
                g[(x, z)] = "ring"
        objects.append({"type": "lamp", "x": cx, "z": cz})
    # tall enough for the lamp: ground, foot, shaft, head, cap, top
    return _blueprint("street_end", st, seed, (size_x, len(st.lamp_shaft) + 5, length), g, objects,
                      {"feature": feature, "openings": [_opening("north", cx, 0, w)]})


def lamp_blueprint(style: str | StreetStyle = "quartz_copper", seed: int = 0):
    """A lamp on its own, as a small piece to set beside a street."""
    st = get_street_style(style)
    h = len(st.lamp_shaft) + 5
    # foot at y 1, the shaft, the head, then the cap and top if the style has them
    top = 2 + len(st.lamp_shaft) + bool(st.lamp_cap) + bool(st.lamp_top)
    return _blueprint("lamp", st, seed, (3, h, 3), {(1, 1): "lamp_foot"}, [{"type": "lamp", "x": 1, "z": 1}],
                      {"height": top + 1, "openings": []})


def planter_blueprint(radius: float = 2.6, style: str | StreetStyle = "quartz_copper", seed: int = 0):
    """A raised hexagonal planter on its own. radius 2-5."""
    st = get_street_style(style)
    radius = max(2.0, min(5.0, radius))
    n = 2 * int(math.ceil(radius)) + 1
    return _blueprint("planter", st, seed, (n, 4, n), {}, [{"type": "planter", "x": n // 2, "z": n // 2, "r": radius}],
                      {"openings": []})


def build_street(name: str = "street", length: int = 15, width: int = 7, style: str | StreetStyle = "quartz_copper",
                 version: str = "26.3", seed: int = 0):
    return _build(street_blueprint(length, width, style, seed), name, version)


def build_junction(name: str = "junction", exits: str = "nesw", radius: int = 9, shape: str = "hex",
                   width: int = 7, style: str | StreetStyle = "quartz_copper", version: str = "26.3", seed: int = 0):
    return _build(junction_blueprint(exits, radius, shape, width, style, seed), name, version)


def build_street_end(name: str = "street_end", feature: str = "planter", width: int = 7,
                     style: str | StreetStyle = "quartz_copper", version: str = "26.3", seed: int = 0):
    return _build(street_end_blueprint(feature, width, style, seed), name, version)


def build_lamp(name: str = "lamp", style: str | StreetStyle = "quartz_copper", version: str = "26.3", seed: int = 0):
    return _build(lamp_blueprint(style, seed), name, version)


def build_planter(name: str = "planter", radius: float = 2.6, style: str | StreetStyle = "quartz_copper",
                  version: str = "26.3", seed: int = 0):
    return _build(planter_blueprint(radius, style, seed), name, version)


build_street.__doc__, build_junction.__doc__ = street_blueprint.__doc__, junction_blueprint.__doc__
build_street_end.__doc__, build_lamp.__doc__ = street_end_blueprint.__doc__, lamp_blueprint.__doc__
build_planter.__doc__ = planter_blueprint.__doc__


# ------------------------------------------------------------------ street furniture
def lamp(c: Canvas, x: int, z: int, st: StreetStyle, y: int = 1) -> int:
    """A lamp standing at (x, z) on the ground at y: foot, shaft, head with arms either side and lanterns
    hanging under them, cap, top. Returns the height of its top block."""
    c.put(x, y, z, st.lamp_foot)
    yy = y + 1
    for block in st.lamp_shaft:
        c.put(x, yy, z, block)
        yy += 1
    c.put(x, yy, z, st.lamp_head)
    for dx, near in ((1, "west"), (-1, "east")):
        if st.lamp_arm:
            c.put(x + dx, yy, z, f"{st.lamp_arm}[{near}=true]")
            if st.lamp_hanging:
                c.put(x + dx, yy - 1, z, f"{st.lamp_hanging}[hanging=true]")
    for block in (st.lamp_cap, st.lamp_top):
        if block:
            yy += 1
            c.put(x, yy, z, block)
    return yy


def planter(c: Canvas, cx: float, cz: float, r: float, st: StreetStyle, y: int = 1) -> None:
    """A raised hexagonal planter round (cx, cz): its base at y-1, a two-course rim, soil, flowers, and a
    plant in the middle."""
    cells = hex_cells(cx, cz, r, "ew")
    for (x, z), k in depth(cells).items():
        c.put(x, y - 1, z, st.planter_base)
        if k == 0:
            c.put(x, y, z, st.planter_band)
            c.put(x, y + 1, z, st.planter_rim)
        else:
            c.put(x, y, z, st.soil)
            c.put(x, y + 1, z, st.soil)
            c.put(x, y + 2, z, st.flowers)
    c.put(round(cx), y + 2, round(cz), st.centre_plant)


#: kind -> builder, and kind -> its blueprint
PIECES = {
    "street": build_street,
    "junction": build_junction,
    "street_end": build_street_end,
    "lamp": build_lamp,
    "planter": build_planter,
}
BLUEPRINTS = {
    "street": street_blueprint,
    "junction": junction_blueprint,
    "street_end": street_end_blueprint,
    "lamp": lamp_blueprint,
    "planter": planter_blueprint,
}
