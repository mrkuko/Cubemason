"""Depth and ornament: what makes a wall more than a flat plane, and roofs of any profile.

dress() runs after a building is built (walls, openings, roof, balconies) and adds what stands out of the
walls, in the style's trim, only into empty space outside every building:

    plain    nothing
    simple   a plinth (a sloped course at the foot of the walls), a ledge at every floor line, a sill and a drip
             hood on every window, a cornice under the roof's edge
    rich     the above, and windows framed past their sides, a corbel table under the cornice, pilasters
             standing out of stone and plaster walls, and piers round the corners

It reads the built walls (where the glass, the doors and the open cells are), so it fits whatever made them.

profile_roof() draws a roof from a height map over the footprint (any shape): mansard, gambrel, dome, tent.
Steep steps become stairs, gentle ones slabs; the gable ends of a gambrel are closed in the gable material.
"""
from __future__ import annotations

import math
from collections import deque

from .core import DIRS, OPPOSITE, Canvas
from .footprint import edge, outside_sides
from .styles import Style

DETAILS = ("plain", "simple", "rich")
PROFILE_ROOFS = ("mansard", "gambrel", "dome", "tent")
ANY_SHAPE_ROOFS = ("flat", "mansard", "dome", "tent")        # the roofs a shaped (not box) footprint takes
PARAPETS = ("solid", "balustrade", "crenellated", "none")
_RIGHT = {"north": "east", "east": "south", "south": "west", "west": "north"}
WOODS = ("oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "bamboo", "crimson",
         "warped", "pale_oak")
#: stair families without a wall block
_NO_WALL = ("smooth_sandstone", "smooth_red_sandstone", "smooth_quartz", "quartz", "polished_andesite",
            "polished_diorite", "polished_granite", "cut_copper", "exposed_cut_copper", "weathered_cut_copper",
            "oxidized_cut_copper", "purpur", "prismarine_brick", "dark_prismarine", "stone", "smooth_stone")
#: a stair family's full block when it is not the family name itself
_FULL = {"quartz": "quartz_block", "purpur": "purpur_block", "stone_brick": "stone_bricks",
         "mossy_stone_brick": "mossy_stone_bricks", "nether_brick": "nether_bricks",
         "red_nether_brick": "red_nether_bricks", "end_stone_brick": "end_stone_bricks", "brick": "bricks",
         "mud_brick": "mud_bricks", "deepslate_brick": "deepslate_bricks", "deepslate_tile": "deepslate_tiles",
         "polished_blackstone_brick": "polished_blackstone_bricks", "prismarine_brick": "prismarine_bricks",
         "tuff_brick": "tuff_bricks", "resin_brick": "resin_bricks", "bamboo_mosaic": "bamboo_mosaic",
         "smooth_stone": "smooth_stone"}


def family(name: str) -> str:
    """A stair family from a block or family name: "stone_bricks" -> "stone_brick", "spruce_planks" -> "spruce"."""
    n = name.split("[")[0].split("*")[0].split(",")[0].removeprefix("minecraft:")
    for suffix in ("_stairs", "_slab", "_wall", "_planks"):
        n = n.removesuffix(suffix)
    for fam, full in _FULL.items():
        if n == full:
            return fam
    return n


def full_block(fam: str) -> str:
    if fam in WOODS:
        return f"{fam}_planks"
    return _FULL.get(fam, fam)


def stairs(fam: str, facing: str, half: str = "bottom", shape: str = "straight") -> str:
    return f"{fam}_stairs[facing={facing},half={half},shape={shape}]"


def slab(fam: str, kind: str = "bottom") -> str:
    return f"{fam}_slab[type={kind}]"


def post(fam: str) -> str:
    """A slim post of the family: a wall block, or a fence for wood (a slab-free stone family: its stairs)."""
    if fam in WOODS:
        return f"{fam}_fence"
    if fam in _NO_WALL:
        return full_block(fam)
    return f"{fam}_wall[up=true,north=none,east=none,south=none,west=none]"


def trim_of(style: Style) -> str:
    return family(style.trim or style.roof_trim)


def pier_of(style: Style) -> str:
    return style.pier or style.corner or full_block(trim_of(style))


# ------------------------------------------------------------------ reading the built walls
def _name(b: str | None) -> str:
    return "air" if b is None else b.split("[")[0].removeprefix("minecraft:")


def _free(c: Canvas, x: int, y: int, z: int) -> bool:
    return _name(c.get(x, y, z)) in ("air", "cave_air")


_THIN = ("glass", "pane", "door", "bars", "trapdoor", "ladder", "lantern", "torch", "fence", "air")


def _solid(b: str | None) -> bool:
    n = _name(b)
    return not any(k in n for k in _THIN)


def _glass(b: str | None) -> bool:
    n = _name(b)
    return "glass" in n or n.endswith("_pane") or n == "iron_bars"


def _outer_corner(s1: str, s2: str) -> tuple[str, str]:
    """The facing and shape of an outer corner stair outside a corner whose outsides are s1 and s2, its back
    towards the building."""
    a, b = sorted((s1, s2), key=lambda s: s not in ("north", "south"))
    facing, other = OPPOSITE[a], OPPOSITE[b]
    return facing, "outer_right" if _RIGHT[facing] == other else "outer_left"


def _ring(cells: set) -> tuple[dict, dict]:
    """The cells just outside a footprint: those beside a wall (-> the side it faces) and those diagonally off
    a corner (-> the two sides)."""
    straight: dict = {}
    corners: dict = {}
    for x, z in sorted(edge(cells)):
        sides = outside_sides(cells, x, z)
        for s in sides:
            o = (x + DIRS[s][0], z + DIRS[s][1])
            straight.setdefault(o, (s, (x, z)))
        for s1 in sides:
            for s2 in sides:
                if s1 < s2 and DIRS[s1][0] * DIRS[s2][0] + DIRS[s1][1] * DIRS[s2][1] == 0:
                    o = (x + DIRS[s1][0] + DIRS[s2][0], z + DIRS[s1][1] + DIRS[s2][1])
                    if o not in cells:
                        corners.setdefault(o, ((s1, s2), (x, z)))
    for o in straight:
        corners.pop(o, None)
    return straight, corners


def moulding(c: Canvas, cells: set, y: int, fam: str, half: str, forbidden: set, wall_y: int | None = None,
             every: int = 1) -> None:
    """A ring of stairs round the outside of a footprint at y, their backs against the wall: half "top" a ledge
    (upside down), "bottom" a slope. Only beside solid wall (at wall_y, default y) and into empty space;
    every 2: every other one (a corbel table), corners left out."""
    wall_y = y if wall_y is None else wall_y
    straight, corners = _ring(cells)
    for (x, z), (s, (wx, wz)) in straight.items():
        if every > 1 and (x + z) % every:
            continue
        if (x, z) in forbidden or not _free(c, x, y, z) or not _solid(c.get(wx, wall_y, wz)):
            continue
        c.put(x, y, z, stairs(fam, OPPOSITE[s], half))
    if every > 1:
        return
    for (x, z), ((s1, s2), (wx, wz)) in corners.items():
        if (x, z) in forbidden or not _free(c, x, y, z) or not _solid(c.get(wx, wall_y, wz)):
            continue
        facing, shape = _outer_corner(s1, s2)
        c.put(x, y, z, stairs(fam, facing, half, shape))


# ------------------------------------------------------------------ the pass
def dress(c: Canvas, storeys: list[tuple[int, int, set, object, str]], style: Style, detail: str = "simple",
          forbidden: set = frozenset()) -> int:
    """Add depth to one building. storeys, bottom up: (floor_y, height, cells, walls, wall kind) with cells and
    walls (footprint.Walls) in the canvas' coordinates. forbidden: (x, z) cells nothing may stand on (every
    building's footprint). Returns how many blocks it added."""
    if detail not in DETAILS or detail == "plain" or not storeys:
        return 0
    before = c.placed
    fam = trim_of(style)
    rich = detail == "rich"
    forbidden = set(forbidden)
    # what stands out of the walls first: pilasters and corner piers (rich)
    if rich:
        _piers(c, storeys, style, forbidden)
    # windows: a sill under, a drip hood over (rich: past the sides)
    for floor_y, h, cells, walls, _ in storeys:
        _windows(c, cells, floor_y, h, fam, forbidden, rich)
    # a ledge at every floor line, a cornice under the roof's edge, the plinth
    for i in range(1, len(storeys)):
        moulding(c, storeys[i - 1][2], storeys[i][0], fam, "top", forbidden)
    floor_y, h, cells, _, _ = storeys[-1]
    top = floor_y + h
    if rich:
        moulding(c, cells, top - 1, fam, "top", forbidden, every=2)
    moulding(c, cells, top, fam, "top", forbidden)
    moulding(c, storeys[0][2], storeys[0][0] + 1, family(style.foundation) if _has_stairs(style.foundation) else fam,
             "bottom", forbidden)
    return c.placed - before


def _has_stairs(block: str) -> bool:
    f = family(block)
    return f in WOODS or f in _FULL or f in ("cobblestone", "mossy_cobblestone", "sandstone", "red_sandstone",
                                              "andesite", "diorite", "granite", "blackstone", "polished_blackstone",
                                              "cobbled_deepslate", "polished_deepslate", "tuff", "polished_tuff",
                                              "smooth_sandstone", "smooth_quartz", "prismarine", "stone")


def _windows(c: Canvas, cells: set, floor_y: int, h: int, fam: str, forbidden: set, rich: bool) -> None:
    rows = range(floor_y + 1, floor_y + h)
    for x, z in sorted(edge(cells)):
        for s in outside_sides(cells, x, z):
            dx, dz = DIRS[s]
            ox, oz = x + dx, z + dz
            if (ox, oz) in forbidden:
                continue
            ys = [y for y in rows if _glass(c.get(x, y, z))]
            if not ys:
                continue
            runs, start = [], ys[0]
            for a, b in zip(ys, ys[1:] + [None]):
                if b != a + 1:
                    runs.append((start, a))
                    start = b
            ax, az = DIRS[_RIGHT[s]]
            for lo, hi in runs:
                band = floor_y + h                       # a window up to the band: the ledge is its hood
                for y, half in ((lo - 1, "top"), (hi + 1, "bottom")):
                    if y >= band:
                        continue
                    spots = [(0, 0)] + ([(ax, az), (-ax, -az)] if rich else [])
                    for sx, sz in spots:
                        wx, wz = x + sx, z + sz
                        if (sx or sz) and (_glass(c.get(wx, lo, wz)) or (wx, wz) not in cells):
                            continue                        # beside it is another window, or no wall
                        px, pz = ox + sx, oz + sz
                        if (px, pz) in forbidden or not _free(c, px, y, pz) or not _solid(c.get(wx, y, wz)):
                            continue
                        c.put(px, y, pz, stairs(fam, OPPOSITE[s], half))


def _piers(c: Canvas, storeys: list, style: Style, forbidden: set) -> None:
    """Pilasters at the posts of stone, plaster, brick and panel walls, and piers round the corners, storey by
    storey where the wall behind is solid all the way up."""
    block = pier_of(style)
    for floor_y, h, cells, walls, kind in storeys:
        if kind in ("timber", "log") or walls is None:
            continue
        rows = list(range(floor_y + 1, floor_y + h))
        spacing = 3 if kind == "panel" else 4
        for x, z in sorted(walls.posts(spacing)):
            sides = outside_sides(cells, x, z)
            if not all(_solid(c.get(x, y, z)) for y in rows):
                continue
            outs = []
            if (x, z) in walls.corners:
                perp = [(a, b) for a in sides for b in sides if a < b and
                        DIRS[a][0] * DIRS[b][0] + DIRS[a][1] * DIRS[b][1] == 0]
                if perp:
                    a, b = perp[0]
                    outs = [(x + DIRS[a][0], z + DIRS[a][1]), (x + DIRS[b][0], z + DIRS[b][1]),
                            (x + DIRS[a][0] + DIRS[b][0], z + DIRS[a][1] + DIRS[b][1])]
            elif len(sides) == 1:
                outs = [(x + DIRS[sides[0]][0], z + DIRS[sides[0]][1])]
            for ox, oz in outs:
                if (ox, oz) in forbidden:
                    continue
                for y in range(floor_y + (0 if floor_y else 1), floor_y + h):      # an upper one through its band
                    if _free(c, ox, y, oz):
                        c.put(ox, y, oz, block)


# ------------------------------------------------------------------ flat roofs: parapets
def parapet(c: Canvas, cells: set, y: int, style: Style, kind: str = "solid", rich: bool = False) -> int:
    """The parapet round a flat roof whose deck is at y: solid (the gable material, the corners a block
    higher), balustrade (posts and a rail with a slab coping), crenellated (merlons on every other block) or
    none. rich: a slab coping on a solid one. Returns the top height."""
    if kind == "none" or kind is False:
        return y
    rim = edge(cells)
    corners = {p for p in rim if len([s for s in outside_sides(cells, *p)]) > 1}
    fam = trim_of(style)
    accent = style.corner or style.accent or style.gable
    if kind == "balustrade":                     # pillars with a slab cap, the style's railing between
        from .parts import railing_block
        rail = railing_block(style)
        for x, z in rim:
            c.put(x, y + 1, z, accent if (x, z) in corners or (x + z) % 4 == 0 else rail)
            c.put(x, y + 2, z, slab(fam))                # a continuous rail on top
        return y + 2
    for x, z in rim:
        c.put(x, y + 1, z, style.gable)
    if kind == "crenellated":
        for x, z in rim:
            if (x, z) in corners or (x + z) % 2 == 0:
                c.put(x, y + 2, z, accent if (x, z) in corners else style.gable)
        return y + 2
    for x, z in corners:
        c.put(x, y + 2, z, accent)
    if rich:
        for x, z in rim - corners:
            c.put(x, y + 2, z, slab(fam))
    return y + 2


# ------------------------------------------------------------------ profile roofs
def _grow(cells: set, by: int) -> set:
    out = set(cells)
    for _ in range(by):
        out |= {(x + dx, z + dz) for x, z in out for dx in (-1, 0, 1) for dz in (-1, 0, 1)}
    return out


def roof_heights(cells: set, kind: str, axis: str = "x", overhang: int = 1) -> dict:
    """The roof's height over each cell of the footprint grown by the overhang, in half blocks above the top
    ring (at least 1)."""
    if kind not in PROFILE_ROOFS:
        raise ValueError(f"profile roofs: {', '.join(PROFILE_ROOFS)}")
    area = _grow(cells, overhang)
    # d: how far in from the eaves (0 at the overhang)
    if kind == "gambrel":
        zs = [z for _, z in area] if axis == "x" else [x for x, _ in area]
        lo, hi = min(zs), max(zs)
        d = {p: min((p[1] if axis == "x" else p[0]) - lo, hi - (p[1] if axis == "x" else p[0])) for p in area}
    elif kind == "dome":                             # rho: 0 at the centre, 1 at the eaves, along each ray
        out_edge = {(x + dx, z + dz) for x, z in area for dx, dz in DIRS.values()} - area
        cx = sum(x for x, _ in area) / len(area)
        cz = sum(z for _, z in area) / len(area)
        e = {p: max(0.0, min(math.dist(p, q) for q in out_edge) - 1) for p in area}
        rise = max(e.values()) or 1
        raw = {}
        for p, ep in e.items():
            r = math.dist(p, (cx, cz))
            rho = r / (r + ep) if r + ep else 0.0
            raw[p] = rise * (1 - rho ** 2.5)          # steep at the eaves but not a wall, round on top
        out = {}
        for (x, z), v in raw.items():                # smoothed once: no zigzag along stepped sides
            near = [raw[q] for q in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)) if q in raw]
            f = (2 * v + sum(near)) / (2 + len(near))
            out[(x, z)] = 2 * round(f) + 2 if v > 0 else 1     # whole-block rings, a stair on each ring's edge
        return out
    else:                                            # mansard, tent: in from the nearest eave
        d = {}
        todo = deque()
        for p in area:
            if any((p[0] + dx, p[1] + dz) not in area for dx, dz in DIRS.values()):
                d[p] = 0
                todo.append(p)
        while todo:
            p = todo.popleft()
            for dx, dz in DIRS.values():
                q = (p[0] + dx, p[1] + dz)
                if q in area and q not in d:
                    d[q] = d[p] + 1
                    todo.append(q)
    top = max(d.values()) or 1
    out = {}
    for p, v in d.items():
        if kind == "mansard":                        # steep sides, then a low hipped cap
            k = max(1, min(3, round(top / 3)))
            f = 3 * v if v <= k else 3 * k + 0.5 * (v - k)
        elif kind == "gambrel":
            k = max(1, round(top / 2))
            f = 1.5 * v if v <= k else 1.5 * k + 0.5 * (v - k)
        elif kind == "dome":
            f = top * math.sqrt(max(0.0, 1 - (1 - v / top) ** 2))
        else:                                        # tent: a steep pyramid
            f = 2 * v
        out[p] = max(1, round(2 * f) + 1)
    return out


def roof_top(cells: set, kind: str, y: int, axis: str = "x", overhang: int = 1) -> int:
    """The highest block of a profile roof on the top ring at y."""
    t = max(roof_heights(cells, kind, axis, overhang).values())
    return y + (t - 1) // 2 + 1


def profile_roof(c: Canvas, cells: set, y: int, kind: str, style: Style, axis: str = "x", overhang: int = 1) -> dict:
    """A roof over the footprint `cells` (the outside of the top walls), on the top ring at y. Returns the top."""
    t = roof_heights(cells, kind, axis, overhang)
    fam = family(style.roof)
    full = full_block(fam)

    def top_y(p):                                    # the level of a cell's top piece
        return y + (t[p] - 1) // 2

    trim = family(style.roof_trim)
    along = {"x": ("east", "west"), "z": ("south", "north")}[axis] if kind == "gambrel" else ()
    xs = [p[0] if axis == "x" else p[1] for p in cells]
    ends = (min(xs), max(xs))

    def height(q, s, own):                           # a neighbour's height (past a gambrel's end: level with it)
        if q in t:
            return t[q]
        return own if s in along else -99

    top = y
    for p, tp in t.items():
        x, z = p
        ty = top_y(p)
        nbrs = {s: (x + DIRS[s][0], z + DIRS[s][1]) for s in DIRS}
        hs = {s: height(q, s, tp) for s, q in nbrs.items()}
        known = [top_y(q) for q in nbrs.values() if q in t]
        start = max(y, min(known) if known else ty)
        verge = kind == "gambrel" and not (ends[0] <= (x if axis == "x" else z) <= ends[1])
        f = trim if verge else fam
        for yy in range(start, ty):
            c.put(x, yy, z, full_block(f) if not verge else stairs(trim, OPPOSITE[max(hs, key=hs.get)], "top"))
        lower = [s for s in DIRS if hs[s] <= tp - 2]
        if lower:
            uphill = max(hs, key=lambda s: (hs[s], s))           # the back faces up the slope
            perp = [(a, b) for a in lower for b in lower if a < b and
                    DIRS[a][0] * DIRS[b][0] + DIRS[a][1] * DIRS[b][1] == 0]
            up = [s for s in DIRS if hs[s] > tp]
            up_perp = [(a, b) for a in up for b in up if a < b and
                       DIRS[a][0] * DIRS[b][0] + DIRS[a][1] * DIRS[b][1] == 0]
            if perp and len(lower) == 2 and hs[OPPOSITE[perp[0][0]]] > tp and hs[OPPOSITE[perp[0][1]]] > tp:
                facing, shape = _outer_corner(*perp[0])
                c.put(x, ty, z, stairs(f, facing, "bottom", shape))
            elif len(up) == 2 and up_perp:            # a slope turning on a diagonal: an inner corner
                a_, b_ = sorted(up_perp[0], key=lambda s: s not in ("north", "south"))
                c.put(x, ty, z, stairs(f, a_, "bottom", "inner_right" if _RIGHT[a_] == b_ else "inner_left"))
            elif hs[uphill] > tp - 2 and len(lower) < 4:
                c.put(x, ty, z, stairs(f, uphill))
            else:
                c.put(x, ty, z, slab(f))
        else:
            c.put(x, ty, z, slab(f) if tp % 2 else full_block(f))
        top = max(top, ty)
    # the gable ends of a gambrel: the end walls closed up to the roof
    if kind == "gambrel":
        for x, z in edge(cells):
            v = x if axis == "x" else z
            if v in ends:
                for yy in range(y + 1, top_y((x, z))):
                    if _free(c, x, yy, z):
                        c.put(x, yy, z, style.gable)
    return {"top_y": top + 1}
