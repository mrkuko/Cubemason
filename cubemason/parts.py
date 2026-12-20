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
    """A timber floor: beams round the edge (lying along each wall), planks inside."""
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            if z in (z1, z2) and x not in (x1, x2):
                c.put(x, y, z, _log(style, "x"))
            elif x in (x1, x2) and z not in (z1, z2):
                c.put(x, y, z, _log(style, "z"))
            elif x in (x1, x2):
                c.put(x, y, z, _log(style, "y"))       # corner: the post's end grain
            else:
                c.put(x, y, z, style.floor)


# ------------------------------------------------------------------ storeys
def storey(c: Canvas, x1: int, z1: int, x2: int, z2: int, floor_y: int, height: int, style: Style,
           kind: str = "timber", spacing: int = 4, own_floor: bool = True) -> dict:
    """One storey: walls, posts and the top ring. kind "stone": stone walls with timber corner posts;
    "timber": a timber frame (posts every `spacing` blocks) filled with the style's infill.
    own_floor: also lay this storey's floor layer (beams round the edge, planks inside) at floor_y; off for
    the ground floor, which stands on the foundation. Returns the post positions per side."""
    if x2 - x1 < 2 or z2 - z1 < 2:
        raise ValueError("A storey needs at least 3 x 3 blocks.")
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
                c.put(x, y, z, _log(style, "y") if i in idx else (style.infill if kind == "timber" else style.stone))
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
         lantern: bool = True, path: int = 3) -> None:
    """A door in the wall at (x, y, z) (y = its lower half), opening inwards. frame: log posts beside it and a
    beam over it; hood: a little stair roof over it outside; lantern: hanging under the hood; path: blocks
    of path from the door outwards at y-1."""
    ax, az = DIRS[ALONG_RIGHT[outward]]
    ox, oz = DIRS[outward]
    inward = OPPOSITE[outward]
    if frame:
        for s in (-1, 1):
            for yy in (y, y + 1):
                c.put(x + ax * s, yy, z + az * s, _log(style, "y"))
        for s in (-1, 0, 1):
            c.put(x + ax * s, y + 2, z + az * s, _log(style, _wall_axis(outward)))
    c.put(x, y, z, f"{style.door}[facing={inward},half=lower,hinge=left,open=false]")
    c.put(x, y + 1, z, f"{style.door}[facing={inward},half=upper,hinge=left,open=false]")
    c.put(x - ox, y, z - oz, "air")                      # keep the way in clear
    c.put(x - ox, y + 1, z - oz, "air")
    if hood:
        for s in (-1, 0, 1):
            c.put(x + ax * s + ox, y + 2, z + az * s + oz, _stairs(style.roof_trim, inward))
    if lantern:
        c.put(x + ax + ox, y + 1, z + az + oz, f"{style.light}[hanging=true]")
    for k in range(1, path + 1):
        c.put(x + ox * k, y - 1, z + oz * k, style.path)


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
    """Furniture along the walls of a room (x1..x2 / z1..z2 = the inside, floor at floor_y), never on a
    cell in keep_clear (the way from the door, the ladder). room: "living" (table and chairs, workbench,
    furnace, barrels) or "bedroom" (bed, chest, bookshelf). A lantern hangs from the middle of the ceiling."""
    y = floor_y + 1
    wood = style.floor.removesuffix("_planks")
    free = lambda x, z: (x, z) not in keep_clear and c.get(x, y, z) in (None, "minecraft:air")
    placed = []

    def put(x, z, st, what):
        if x1 <= x <= x2 and z1 <= z <= z2 and free(x, z):
            c.put(x, y, z, st)
            placed.append(what)
            return True
        return False

    if room == "living":
        # along the back (north) wall, from the east end: furnace, workbench, barrels
        row = [("furnace[facing=south,lit=false]", "furnace"), ("crafting_table", "workbench"),
               ("barrel[facing=up,open=false]", "barrel"), ("barrel[facing=up,open=false]", "barrel")]
        x = x2
        for st, what in row:
            while x >= x1 and not free(x, z1):
                x -= 1
            if x < x1:
                break
            put(x, z1, st, what)
            x -= 1
        # a table with a chair either side, against the west wall in the middle
        zc = (z1 + z2) // 2
        if put(x1, zc, f"{wood}_fence", "table"):
            c.put(x1, y + 1, zc, f"{wood}_pressure_plate")
            put(x1, zc - 1, _stairs(wood, "north"), "chair")
            put(x1, zc + 1, _stairs(wood, "south"), "chair")
        put(x2, z2, "barrel[facing=up,open=false]", "barrel")
    elif room == "bedroom":
        # the bed against the back (north) wall at the east end, head to the wall; a chest beside it
        if free(x2, z1) and free(x2, z1 + 1):
            c.put(x2, y, z1, "red_bed[facing=north,part=head,occupied=false]")
            c.put(x2, y, z1 + 1, "red_bed[facing=north,part=foot,occupied=false]")
            placed.append("bed")
        put(x2 - 1, z1, "chest[facing=south,type=single,waterlogged=false]", "chest")
        put(x2, z2, "bookshelf", "bookshelf")
        put(x2 - 1, z2, "barrel[facing=up,open=false]", "barrel")
    c.put((x1 + x2) // 2, floor_y + 3, (z1 + z2) // 2, f"{style.light}[hanging=true]")
    return placed
