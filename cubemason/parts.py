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
from .styles import Style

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
    if kind not in ("timber", "stone", "log", "plaster", "brick"):
        raise ValueError(f"Unknown wall kind {kind!r}: timber, stone, log, plaster or brick")
    if own_floor:
        floor_ring(c, x1, z1, x2, z2, floor_y, style)
    top = floor_y + height
    posts: dict[str, list[tuple[int, int]]] = {}
    for side in SIDES:
        cells = wall_cells(x1, z1, x2, z2, side)
        idx = bay_posts(len(cells), spacing) if kind == "timber" else [0, len(cells) - 1]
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
           shutters: bool = True, sill: bool = True) -> None:
    """A window in the wall at (x, y, z) = its lower-left glass block as seen from outside, `width` to the
    right and `height` up. Glass panes joined to the wall, open shutters lying flat against the wall on both
    sides, a sill (a trapdoor ledge) under it."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    a, b = ("west", "east") if _wall_axis(outward) == "x" else ("north", "south")
    cells = [(x + ax * i, z + az * i) for i in range(width)]
    for yy in range(y, y + height):
        for wx, wz in cells:
            c.put(wx, yy, wz, f"{style.window}[{a}=true,{b}=true]")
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
