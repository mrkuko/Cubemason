"""Building parts. Each one draws a finished piece of a building (a storey with its timber frame, a roof with
its trim, a window with shutters and sill...) so whoever calls it only decides where, not how.

Conventions used by every part:
- a box is x1..x2 / z1..z2 (inclusive), the outside of the walls;
- a storey stands on its floor layer at floor_y; its walls are floor_y+1 .. floor_y+height-1 and its top ring
  (beams round the edge, planks inside: the ceiling and the floor of what comes next) is at floor_y+height;
- outward = the compass direction a wall's outside faces (north, south, east, west).
"""
from __future__ import annotations

from .core import ALONG_RIGHT, DIRS, OPPOSITE, Canvas, axis_of, bay_posts, wall_cells
from .styles import WALL_KINDS, Style

SIDES = ("north", "east", "south", "west")


def _log(style: Style, axis: str) -> str:
    return f"{style.log}[axis={axis}]"


def _stairs(material: str, facing: str, half: str = "bottom") -> str:
    """A straight stair. facing = the side of the full-height back; half "top" = upside down. The shape is
    always given: without it, the game (on neighbour updates) and renderers can turn the stair into a corner."""
    return f"{material}_stairs[facing={facing},half={half},shape=straight]"


def _wall_axis(side: str) -> str:
    """The axis a wall runs along: the south and north walls run along x."""
    return "x" if side in ("north", "south") else "z"


# ------------------------------------------------------------------ foundation and floors
def foundation(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, style: Style) -> None:
    """The stone plinth under the walls (flush with them, not sticking out) and the ground floor inside."""
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            edge = x in (x1, x2) or z in (z1, z2)
            c.put(x, y, z, style.foundation if edge else style.floor)


def floor_ring(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, style: Style) -> None:
    """A floor: beams round the edge (lying along each wall; or the style's `beam` band), planks inside."""
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            edge = x in (x1, x2) or z in (z1, z2)
            if edge and style.beam:                     # a band; the corners carry on the wall's corners
                corner = x in (x1, x2) and z in (z1, z2)
                c.put(x, y, z, style.corner if corner and style.corner else style.beam)
            elif z in (z1, z2) and x not in (x1, x2):
                c.put(x, y, z, _log(style, "x"))
            elif x in (x1, x2) and z not in (z1, z2):
                c.put(x, y, z, _log(style, "z"))
            elif x in (x1, x2):
                c.put(x, y, z, _log(style, "y"))       # corner: the post's end grain
            else:
                c.put(x, y, z, style.floor)


# ------------------------------------------------------------------ storeys
def _wall_block(kind: str, style: Style, side: str, i: int, n: int, posts: list[int], row: int) -> str:
    """The block at position i (of n, left to right) in row `row` (1 = lowest) of a wall of this kind."""
    corner = i in (0, n - 1)
    if kind == "timber":
        return _log(style, "y") if i in posts else style.infill
    if kind == "panel":
        return (style.corner or style.stone) if i in posts else style.infill
    if kind == "log":                    # logs along the wall; at the corners they cross, a course at a time
        if corner:
            return _log(style, "x" if row % 2 else "z")
        return _log(style, _wall_axis(side))
    body = style.stone if kind in ("stone", "brick") else style.infill
    if kind == "brick":                  # quoins: long and short courses at the corners
        if corner or (i in (1, n - 2) and row % 2):
            return style.corner or "stone_bricks"
        return body
    if corner:
        return style.corner or _log(style, "y")
    return body


def storey(c: Canvas, x1: int, z1: int, x2: int, z2: int, floor_y: int, height: int, style: Style,
           kind: str = "timber", spacing: int = 4, own_floor: bool = True) -> dict:
    """One storey: walls and the top ring. kind (see styles.WALL_KINDS): "timber" a frame with posts every
    `spacing` blocks and the style's infill; "stone" stone walls; "log" a log cabin; "plaster" the infill as a
    smooth wall; "brick" stone with quoins. own_floor: also lay this storey's floor layer (beams round the
    edge, planks inside) at floor_y; off for the ground floor, which stands on the foundation. Returns the
    post positions per side (the corners, for all kinds but timber)."""
    if x2 - x1 < 2 or z2 - z1 < 2:
        raise ValueError("A storey needs at least 3 x 3 blocks.")
    if kind not in WALL_KINDS:
        raise ValueError(f"Unknown wall kind {kind!r}: {', '.join(WALL_KINDS)}")
    if kind == "panel":
        spacing = 3
    if own_floor:
        floor_ring(c, x1, z1, x2, z2, floor_y, style)
    top = floor_y + height
    posts: dict[str, list[tuple[int, int]]] = {}
    for side in SIDES:
        cells = wall_cells(x1, z1, x2, z2, side)
        idx = bay_posts(len(cells), spacing) if kind in ("timber", "panel") else [0, len(cells) - 1]
        posts[side] = [cells[i] for i in idx]
        for i, (x, z) in enumerate(cells):
            for y in range(floor_y + 1, top):
                c.put(x, y, z, _wall_block(kind, style, side, i, len(cells), idx, y - floor_y))
    if kind == "log":                    # the crossed log ends stick out at the corners
        for x, z, dx, dz in ((x1, z1, -1, -1), (x2, z1, 1, -1), (x1, z2, -1, 1), (x2, z2, 1, 1)):
            for y in range(floor_y + 1, top):
                if (y - floor_y) % 2:
                    c.put(x + dx, y, z, _log(style, "x"), keep=True)
                else:
                    c.put(x, y, z + dz, _log(style, "z"), keep=True)
    # the top ring: beams lying along each wall, planks inside
    floor_ring(c, x1, z1, x2, z2, top, style)
    # clear the room
    c.fill(x1 + 1, floor_y + 1, z1 + 1, x2 - 1, top - 1, z2 - 1, "air")
    return {"posts": posts, "walls": (floor_y + 1, top - 1), "top": top}


def corbels(c: Canvas, cells: list[tuple[int, int]], outward: str, y: int, style: Style) -> None:
    """Brackets under an overhanging upper floor: upside-down stairs on the outside of the wall below,
    their tall side against the wall."""
    dx, dz = DIRS[outward]
    for x, z in cells:
        c.put(x + dx, y, z + dz, _stairs(style.roof_trim, OPPOSITE[outward], "top"))


# ------------------------------------------------------------------ openings
def window(c: Canvas, x: int, y: int, z: int, outward: str, style: Style, width: int = 1, height: int = 2,
           shutters: bool = True, sill: bool = True, glass: str | None = None) -> None:
    """A window in the wall at (x, y, z) = its lower-left glass block as seen from outside, `width` to the
    right and `height` up. Glass panes joined to the wall, open shutters lying flat against the wall on both
    sides, a sill (a trapdoor ledge) under it. glass: other glass than the style's (a block or a mix, e.g.
    stained glass for a feature window). A style without a shutter has neither shutters nor sill."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    a, b = ("west", "east") if _wall_axis(outward) == "x" else ("north", "south")
    cells = [(x + ax * i, z + az * i) for i in range(width)]
    pane = glass or style.window
    joined = pane if "[" in pane or not pane.split(",")[0].split("*")[0].endswith(("_pane", "_bars")) \
        else f"{pane}[{a}=true,{b}=true]"
    for yy in range(y, y + height):
        for wx, wz in cells:
            c.put(wx, yy, wz, joined)
    if not style.shutter:
        shutters = sill = False
    if shutters:
        for sx, sz in ((x - ax, z - az), (x + ax * width, z + az * width)):
            for yy in range(y, y + height):
                c.put(sx + ox, yy, sz + oz, f"{style.shutter}[facing={outward},half=bottom,open=true]")
    if sill:
        for wx, wz in cells:
            c.put(wx + ox, y - 1, wz + oz, f"{style.shutter}[facing={OPPOSITE[outward]},half=top,open=false]")


def door(c: Canvas, x: int, y: int, z: int, outward: str, style: Style, frame: bool = True, hood: bool = True,
         lantern: bool = True, path: int = 3, width: int = 1) -> None:
    """A door in the wall at (x, y, z) (y = its lower half; with width 2, the left leaf as seen from
    outside), opening inwards. frame: log posts beside it and a beam over it; hood: a little stair roof over
    it outside; lantern: hanging under the hood; path: blocks of path from the door outwards at y-1."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    inward = OPPOSITE[outward]
    span = range(-1, width + 1)
    if frame:
        for s in (-1, width):
            for yy in (y, y + 1):
                c.put(x + ax * s, yy, z + az * s, _log(style, "y"))
        for s in span:
            c.put(x + ax * s, y + 2, z + az * s, _log(style, _wall_axis(outward)))
    for k in range(width):
        # hinge sides are as seen looking along `facing` (inwards); a pair hinges on its outer edges
        hinge = "left" if k == 0 else "right"
        px, pz = x + ax * k, z + az * k
        c.put(px, y, pz, f"{style.door}[facing={inward},half=lower,hinge={hinge},open=false]")
        c.put(px, y + 1, pz, f"{style.door}[facing={inward},half=upper,hinge={hinge},open=false]")
        c.put(px - ox, y, pz - oz, "air")                # keep the way in clear
        c.put(px - ox, y + 1, pz - oz, "air")
        for d in range(1, path + 1):
            c.put(px + ox * d, y - 1, pz + oz * d, style.path)
    if hood:
        for s in span:
            c.put(x + ax * s + ox, y + 2, z + az * s + oz, _stairs(style.roof_trim, inward))
    if lantern:
        c.put(x + ax * width + ox, y + 1, z + az * width + oz, f"{style.light}[hanging=true]")


# ------------------------------------------------------------------ roof
def roof(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, ridge_axis: str, style: Style,
         overhang: int = 1, gable_overhang: int = 1, gable_windows: bool = True) -> dict:
    """A gable roof over the box x1..x2 / z1..z2 (the outside of the top walls), starting at y = the height
    of the walls' top ring. Eaves stick out `overhang` blocks with a bracket trim under them; the ends stick
    out `gable_overhang` with a darker verge doubled underneath; a ridge beam with a cap on top; the gable
    triangles filled, framed by a centre post, with a small window. Returns the ridge height."""
    along_x = ridge_axis == "x"
    # u = across the slope, v = along the ridge
    w_lo, w_hi = (z1, z2) if along_x else (x1, x2)
    v_lo, v_hi = (x1, x2) if along_x else (z1, z2)
    lo, hi = w_lo - overhang, w_hi + overhang
    ends = (v_lo - gable_overhang, v_hi + gable_overhang)
    lo_face, hi_face = ("south", "north") if along_x else ("east", "west")   # stair facing = up the slope

    def at(u: int, v: int) -> tuple[int, int]:
        return (v, u) if along_x else (u, v)

    def put(u: int, yy: int, v: int, st: str) -> None:
        x, z = at(u, v)
        c.put(x, yy, z, st)

    width = hi - lo + 1
    rise = (width - 1) // 2
    ridge_y = y + rise
    for i in range(rise + 1):
        yy = y + i
        rows = [(lo + i, lo_face), (hi - i, hi_face)] if lo + i != hi - i else [(lo + i, None)]
        for u, face in rows:
            for v in range(ends[0], ends[1] + 1):
                verge = v in ends
                if face is None:                                  # the ridge: a beam with a cap
                    put(u, yy, v, _log(style, ridge_axis))
                    put(u, yy + 1, v, f"{style.ridge}[type=bottom]")
                    continue
                wood = style.roof_trim if verge else style.roof
                put(u, yy, v, _stairs(wood, face))
                if verge and i > 0:                               # the verge doubled underneath
                    put(u, yy - 1, v, _stairs(style.roof_trim, OPPOSITE[face], "top"))
        if lo + i == hi - i - 1:                                  # even width: close the gap at the top
            for v in range(ends[0], ends[1] + 1):
                put(lo + i, yy + 1, v, f"{style.ridge}[type=bottom]")
                put(hi - i, yy + 1, v, f"{style.ridge}[type=bottom]")
    # gable triangles in the end walls, from above the top ring up to under the roof
    centre = (w_lo + w_hi) / 2
    for v in (v_lo, v_hi):
        for u in range(w_lo, w_hi + 1):
            roof_y = y + min(u - lo, hi - u)
            for yy in range(y + 1, roof_y):
                is_post = abs(u - centre) < 0.6
                put(u, yy, v, _log(style, "y") if is_post else style.gable)
        if gable_windows and rise >= 4:                            # a small attic window either side of the post
            a, b = ("north", "south") if along_x else ("west", "east")
            for u in (round(centre) - 1, round(centre) + 1):
                if w_lo < u < w_hi and y + 2 < y + min(u - lo, hi - u):
                    put(u, y + 2, v, f"{style.window}[{a}=true,{b}=true]")
    return {"ridge_y": ridge_y, "eaves": (lo, hi), "ends": ends}


_RIGHT = {"north": "east", "east": "south", "south": "west", "west": "north"}   # of someone facing that way


def hipped(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, style: Style, overhang: int = 1) -> dict:
    """A hipped roof over the box x1..x2 / z1..z2, starting at y = the height of the walls' top ring: sloping
    up from all four sides at 45 degrees, eaves `overhang` out, the hips (where two slopes meet) in the trim
    wood, a ridge beam with a cap on top (a point over a square box). No gables. Returns the top height."""
    lx, hx, lz, hz = x1 - overhang, x2 + overhang, z1 - overhang, z2 + overhang
    peak = min(hx - lx, hz - lz) // 2
    long_axis = "x" if hx - lx >= hz - lz else "z"
    for x in range(lx, hx + 1):
        for z in range(lz, hz + 1):
            d = {"west": x - lx, "east": hx - x, "north": z - lz, "south": hz - z}
            level = min(d.values())
            nearest = [s for s in SIDES if d[s] == level]
            yy = y + level
            if level == peak and len(nearest) == 4:     # the point of a square roof: just the cap
                c.put(x, yy, z, f"{style.ridge}[type=bottom]")
                continue
            if level == peak and any(OPPOSITE[s] in nearest for s in nearest):   # on the ridge line
                c.put(x, yy, z, _log(style, long_axis))
                c.put(x, yy + 1, z, f"{style.ridge}[type=bottom]")
                continue
            if len(nearest) == 1:
                c.put(x, yy, z, _stairs(style.roof, OPPOSITE[nearest[0]]))
            else:                                       # a hip: an outer corner stair, high towards the middle
                a, b = sorted(nearest, key=lambda s: s not in ("north", "south"))
                facing, other = OPPOSITE[a], OPPOSITE[b]
                shape = "outer_right" if _RIGHT[facing] == other else "outer_left"
                c.put(x, yy, z, f"{style.roof_trim}_stairs[facing={facing},half=bottom,shape={shape}]")
            if level == peak:                           # an even span: close the top with a slab
                c.put(x, yy + 1, z, f"{style.ridge}[type=bottom]")
    return {"top_y": y + peak + 1}


def flat(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, style: Style) -> dict:
    """A flat roof: the top ring at y is the deck; a parapet one block high round the edge, in the gable
    material, with the corners a block higher. Returns the top height."""
    for side in SIDES:
        for x, z in wall_cells(x1, z1, x2, z2, side):
            c.put(x, y + 1, z, style.gable)
    for x in (x1, x2):
        for z in (z1, z2):
            c.put(x, y + 2, z, style.corner or style.gable)
    return {"top_y": y + 2}


def lean_to(c: Canvas, x1: int, z1: int, x2: int, z2: int, y: int, down: str, style: Style,
            overhang: int = 1, end_overhang: int = 1) -> dict:
    """A low lean-to (shed) roof over the box x1..x2 / z1..z2, starting at y = the height of the walls' top
    ring, sloping down towards `down`: slabs rising half a block per block from an eave `overhang` out on the
    low side to the opposite (high) wall, ends `end_overhang` out with a trim verge. The walls are filled up
    to the roof. Against a taller building, put the high side on its wall. Returns the top height."""
    along = axis_of(down)                      # the slope runs along this axis
    u_lo, u_hi = (x1, x2) if along == "x" else (z1, z2)
    v_lo, v_hi = (z1, z2) if along == "x" else (x1, x2)
    low_first = down in ("east", "south")      # the low side is the high-coordinate end
    eave = u_hi + overhang if low_first else u_lo - overhang
    high = u_lo if low_first else u_hi
    step = -1 if low_first else 1
    ends = (v_lo - end_overhang, v_hi + end_overhang)
    wood = style.roof + "_slab"
    trim = style.roof_trim + "_slab"

    def put(u: int, yy: int, v: int, st: str) -> None:
        c.put(*((u, yy, v) if along == "x" else (v, yy, u)), st)

    top = y
    for i, u in enumerate(range(eave, high + step, step)):
        h = 2 * y + 1 + i                       # in half blocks: the eave sits on the top half of y
        yy, half = h // 2, "top" if h % 2 else "bottom"
        top = max(top, yy)
        on_wall = u_lo <= u <= u_hi
        for v in range(ends[0], ends[1] + 1):
            verge = v in ends
            wall = on_wall and (v in (v_lo, v_hi) or u == high)
            if wall:                             # the walls rise to meet the roof
                for fy in range(y + 1, yy):
                    put(u, fy, v, style.gable)
                if half == "top":                # a full block under a top slab looks the same from above
                    put(u, yy, v, style.gable)
                    continue
            put(u, yy, v, f"{trim if verge else wood}[type={half}]")
    return {"top_y": top}


# ------------------------------------------------------------------ chimney
def chimney(c: Canvas, x: int, z: int, outward: str, y0: int, shoulder_y: int, top_y: int, style: Style) -> None:
    """An outside chimney against a wall: (x, z) = the cell just outside the wall where its stack rises.
    3 wide up to shoulder_y, stepping in with stairs, then a 1-wide stack up to top_y with a smoking
    campfire on top. Clears whatever roof it passes through."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    for yy in range(y0, top_y + 1):
        c.put(x, yy, z, style.chimney)
        if yy <= shoulder_y:
            for s in (-1, 1):
                c.put(x + ax * s, yy, z + az * s, style.chimney)
    for s, face in ((-1, ALONG_RIGHT[outward]), (1, OPPOSITE[ALONG_RIGHT[outward]])):
        c.put(x + ax * s, shoulder_y + 1, z + az * s, _stairs("stone_brick", face))
    c.put(x, top_y + 1, z, "campfire[lit=true,signal_fire=false,facing=north]")


# ------------------------------------------------------------------ inside
def ladder(c: Canvas, x: int, z: int, facing: str, y1: int, y2: int) -> None:
    """A ladder from y1 to y2 at (x, z), on the wall behind it (facing = away from that wall); the floor
    it passes through is opened."""
    for yy in range(y1, y2 + 1):
        c.put(x, yy, z, f"ladder[facing={facing}]")


def furnish(c: Canvas, x1: int, z1: int, x2: int, z2: int, floor_y: int, style: Style, room: str,
            keep_clear: set[tuple[int, int]] = frozenset()) -> list[str]:
    """Furniture for a room (x1..x2 / z1..z2 = the inside, floor at floor_y), never on a cell in keep_clear.
    room: any of rooms.ROOMS (living, bedroom, kitchen, bakery, shop, ...). A lantern hangs in the middle."""
    from .rooms import furnish as furnish_room
    return furnish_room(c, x1, z1, x2, z2, floor_y, style, room, keep_clear)


# ------------------------------------------------------------------ any footprint (footprint.py)
# The parts below work on a set of floor cells instead of a box, so a building can be a hexagon, an
# octagon or round, and on what such buildings often have: balconies, atria, terraces, spires.
def _wood(style: Style) -> str:
    return style.door.removesuffix("_door")


def railing_block(style: Style) -> str:
    """The style's railing (connected afterwards by connect())."""
    return style.railing or f"{_wood(style)}_fence"


_NO_JOIN = ("lantern", "torch", "potted", "flower", "carpet", "end_rod", "lightning_rod", "chain", "azalea",
            "button", "pressure_plate", "rail", "_slab", "_bed", "banner", "sapling", "short_grass", "fern")


def connect(c: Canvas, positions) -> None:
    """Join fences, bars, panes and walls at `positions` to their neighbours: whatever solid stands next to
    them, or another of them."""
    for x, y, z in positions:
        here = c.get(x, y, z)
        if not here:
            continue
        bid = here.split("[", 1)[0].removeprefix("minecraft:")
        if not bid.endswith(("_fence", "_bars", "_pane")) and bid not in ("iron_bars", "glass_pane"):
            continue
        sides = {}
        for side, (dx, dz) in DIRS.items():
            n = c.get(x + dx, y, z + dz)
            nid = n.split("[", 1)[0].removeprefix("minecraft:") if n else ""
            sides[side] = "true" if nid and nid != "air" and not any(k in nid for k in _NO_JOIN) else "false"
        c.s.set(x, y, z, f"{bid}[east={sides['east']},north={sides['north']},south={sides['south']},"
                         f"waterlogged=false,west={sides['west']}]")


def cell_ring(c: Canvas, cells: set, y: int, style: Style) -> None:
    """A floor layer over `cells`: the style's band (or beams lying along the walls) round the edge, its floor
    inside."""
    from .footprint import outside_sides
    for x, z in cells:
        out = outside_sides(cells, x, z)
        if not out:
            c.put(x, y, z, style.floor)
        elif style.beam:
            c.put(x, y, z, style.beam)
        else:
            c.put(x, y, z, _log(style, "y" if len(out) > 1 else _wall_axis(out[0])))


def cell_foundation(c: Canvas, cells: set, y: int, style: Style, plinth: int = 0) -> None:
    """The plinth under the walls and the floor inside; plinth: that many stepped rings round the outside."""
    from .footprint import edge
    rim = edge(cells)
    for x, z in cells:
        c.put(x, y, z, style.foundation if (x, z) in rim else style.floor)
    grown = set(cells)
    for _ in range(plinth):
        ring = {(x + dx, z + dz) for x, z in grown for dx in (-1, 0, 1) for dz in (-1, 0, 1)} - grown
        for x, z in ring:
            c.put(x, y, z, style.foundation)
        grown |= ring


def cell_storey(c: Canvas, cells: set, floor_y: int, height: int, style: Style, kind: str = "timber",
                own_floor: bool = True, posts: set | None = None) -> dict:
    """One storey on any footprint: walls on the edge cells, the top ring, the room cleared. posts: where the
    posts or pilasters of timber and panel walls go, and the corners of the others (footprint.Walls.posts);
    default: the cells with two sides out. Returns the posts."""
    from .footprint import edge, outside_sides
    if kind not in WALL_KINDS:
        raise ValueError(f"Unknown wall kind {kind!r}: {', '.join(WALL_KINDS)}")
    if own_floor:
        cell_ring(c, cells, floor_y, style)
    top = floor_y + height
    rim = edge(cells)
    if posts is None:
        posts = {p for p in rim if len(outside_sides(cells, *p)) > 1}
    for x, z in rim:
        out = outside_sides(cells, x, z)
        corner = (x, z) in posts
        for y in range(floor_y + 1, top):
            row = y - floor_y
            if kind == "timber":
                b = _log(style, "y") if (x, z) in posts else style.infill
            elif kind == "panel":
                b = (style.corner or style.stone) if (x, z) in posts else style.infill
            elif kind == "log":
                b = _log(style, ("x" if row % 2 else "z") if corner else _wall_axis(out[0]))
            elif kind in ("stone", "brick"):
                b = (style.corner or "stone_bricks") if corner and (kind == "brick" or style.corner) else style.stone
            else:                                            # plaster
                b = (style.corner or _log(style, "y")) if corner else style.infill
            c.put(x, y, z, b)
    cell_ring(c, cells, top, style)
    for x, z in cells - rim:
        for y in range(floor_y + 1, top):
            c.put(x, y, z, "air")
    return {"posts": posts, "top": top}


def cell_flat(c: Canvas, cells: set, y: int, style: Style, parapet: bool = True, garden: bool = False,
              spire: int = 0) -> dict:
    """A flat roof on the top ring at y: a parapet round the edge (the gable material), optionally a planted
    bed in the middle (garden) or a stepped crown with a spire (spire 1 small, 2 tall). Returns the top."""
    from .footprint import edge
    from .geometry import circle_cells
    top = y
    if parapet:
        for x, z in edge(cells):
            c.put(x, y + 1, z, style.gable)
        top = y + 1
    mx = sum(x for x, _ in cells) / len(cells)
    mz = sum(z for _, z in cells) / len(cells)
    accent = style.accent or style.corner or style.stone
    glow = style.glow or "sea_lantern"
    if garden and not spire:
        bed = circle_cells(mx, mz, 1.6) & cells
        for x, z in bed:
            c.put(x, y + 1, z, "moss_block")
            c.put(x, y + 2, z, c.pick("flowering_azalea*1,azalea*1,cornflower*2,blue_orchid*2,short_grass*3"))
        top = max(top, y + 2)
    if spire:
        tiers = [(1.6, accent), (0.6, glow)] if spire == 1 else \
            [(2.3, accent), (2.3, "RING"), (1.3, accent), (1.3, accent), (0.6, accent), (0.6, accent)]
        k = y + 1
        for r, block in tiers:
            for x, z in circle_cells(mx, mz, r):
                if block == "RING":
                    outer = (x - mx) ** 2 + (z - mz) ** 2 > (r - 1.1) ** 2
                    c.put(x, k, z, accent if outer and (x + z) % 2 else glow)
                else:
                    c.put(x, k, z, block)
            k += 1
        if style.finial:
            cx, cz = round(mx), round(mz)
            c.put(cx, k, cz, style.finial)
            k += 1
        top = max(top, k - 1)
    return {"top_y": top}


def terrace(c: Canvas, lower: set, upper: set, y: int, style: Style, garden: bool = False) -> list:
    """The part of a roof at y that a smaller storey above leaves open: a railing round its edge, planted
    beds on it with garden. Returns the railing positions (to connect())."""
    from .footprint import edge
    rim = edge(lower) - upper
    rails = []
    for x, z in rim:
        c.put(x, y + 1, z, railing_block(style))
        rails.append((x, y + 1, z))
    if garden:
        for x, z in lower - upper - rim:
            if any((x + dx, z + dz) in upper for dx in (-1, 0, 1) for dz in (-1, 0, 1)):
                continue                                     # keep a walkway along the wall
            c.put(x, y, z, "moss_block")
            c.put(x, y + 1, z, c.pick("flowering_azalea*2,azalea*2,cornflower*2,blue_orchid*2,short_grass*4,air*4"))
    return rails


def entrance(c: Canvas, x: int, y: int, z: int, outward: str, style: Style, width: int = 3, height: int = 4,
             path: int = 3) -> None:
    """An open entrance (no door leaves) in the wall at (x, y, z), its left cell as seen from outside,
    `width` to the right and `height` up: a frame (the band, else the accent) round it and a path outwards
    at y-1."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    trim = style.beam or style.accent or style.corner or _log(style, "y")
    for k in range(-1, width + 1):
        px, pz = x + ax * k, z + az * k
        if k in (-1, width):
            for yy in range(y, y + height + 1):
                c.put(px, yy, pz, trim)
        else:
            for yy in range(y, y + height):
                c.put(px, yy, pz, "air")
            c.put(px, y + height, pz, trim)
            for d in range(1, path + 1):
                c.put(px + ox * d, y - 1, pz + oz * d, style.path)


def balcony(c: Canvas, x: int, z: int, outward: str, floor_y: int, style: Style, width: int = 5, depth: int = 3,
            open_front: bool = False) -> list:
    """A balcony on the outside of the wall at (x, z), its deck level with the floor at floor_y: `width`
    along the wall (centred on x, z), `depth` out; a railing round it (not across the front if open_front:
    a landing), brackets under it. Returns the railing positions (to connect())."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    lo = -(width // 2)
    span = range(lo, lo + width)
    rail = railing_block(style)
    edge_block = style.beam or style.accent or style.floor
    rails = []
    for k in span:
        for d in range(1, depth + 1):
            px, pz = x + ax * k + ox * d, z + az * k + oz * d
            rim = k in (span[0], span[-1]) or d == depth
            c.put(px, floor_y, pz, edge_block if rim else style.floor)
            if k in (span[0], span[-1]) or (d == depth and not open_front):
                c.put(px, floor_y + 1, pz, rail)
                rails.append((px, floor_y + 1, pz))
    if style.glow and depth >= 3 and width >= 5:
        for k in (span[1], span[-2]):
            c.put(x + ax * k + ox * (depth // 2 + 1), floor_y, z + az * k + oz * (depth // 2 + 1), style.glow)
    for k in (span[0], span[-1]):                            # brackets: upside-down stairs against the wall
        c.put(x + ax * k + ox, floor_y - 1, z + az * k + oz, _stairs(style.roof_trim, OPPOSITE[outward], "top"))
    return rails


def void(c: Canvas, inner: set, x: int, z: int, r: float, floor_y: int, style: Style) -> list:
    """A round opening of radius r in the floor at floor_y round (x, z) (an atrium, a light well), only within
    `inner` (the room's free floor), with a railing round it. Returns the railing positions."""
    from .geometry import circle_cells
    hole = circle_cells(x, z, r) & inner
    for hx, hz in hole:
        c.put(hx, floor_y, hz, "air")
    rails = []
    rail = railing_block(style)
    for px, pz in inner - hole:
        if any((px + dx, pz + dz) in hole for dx in (-1, 0, 1) for dz in (-1, 0, 1)):
            c.put(px, floor_y + 1, pz, rail)
            rails.append((px, floor_y + 1, pz))
    return rails


def fins(c: Canvas, cells: set, top: int, bands: list[int], style: Style) -> None:
    """Fins: a slim column one block outside each end of the footprint's long axis, from the ground to above
    the roof, banded at each floor (bands), with the style's finial on top."""
    xs = [x for x, _ in cells]
    zs = [z for _, z in cells]
    if max(xs) - min(xs) >= max(zs) - min(zs):
        mid = round((min(zs) + max(zs)) / 2)
        ends = [(min(x for x, z in cells if z == mid) - 1, mid), (max(x for x, z in cells if z == mid) + 1, mid)]
    else:
        mid = round((min(xs) + max(xs)) / 2)
        ends = [(mid, min(z for x, z in cells if x == mid) - 1), (mid, max(z for x, z in cells if x == mid) + 1)]
    post = style.corner or style.stone
    for fx, fz in ends:
        for y in range(1, top + 2):
            c.put(fx, y, fz, (style.beam or post) if y in bands else post)
        c.put(fx, 0, fz, style.foundation)
        if style.finial:
            c.put(fx, top + 2, fz, style.finial)
