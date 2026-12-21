"""A derived design in blocks. Decides nothing: draws the structure the derivation worked out.

build() draws the finished structure so far (walls segment by segment, supports, slabs, beams, roof);
massing() draws plain volumes for approval A, fast enough to show after every change.
"""
from __future__ import annotations

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from .. import ornament, parts
from ..core import DIRS, Canvas
from ..styles import Style, get_style
from . import arches
from .model import Derived

SIDE_WORD = {"N": "north", "E": "east", "S": "south", "W": "west"}
AXIS = {"N": "x", "S": "x", "E": "z", "W": "z"}


def _material(style: Style, kind: str, side: str) -> str:
    """The wall block of a storey's material kind (the style's ground_walls / upper_walls)."""
    if kind in ("stone", "brick"):
        return style.stone
    if kind == "log":
        return f"{style.log}[axis={AXIS[side]}]"
    return style.infill


def _support(style: Style, kind: str) -> str:
    return f"{style.log}[axis=y]" if kind in ("timber", "log") else (style.corner or style.stone)


def _front_path(c: Canvas, d: Derived, block: str) -> None:
    """A path from the middle of the front to the plot's edge (the entrance comes at stage 6)."""
    x1, z1, x2, z2 = d.box
    mx, mz = (x1 + x2) // 2, (z1 + z2) // 2
    px, pz = d.plot
    if d.front == "S":
        cells = [(mx + k, z) for z in range(z2 + 1, pz) for k in (-1, 0, 1)]
    elif d.front == "N":
        cells = [(mx + k, z) for z in range(0, z1) for k in (-1, 0, 1)]
    elif d.front == "E":
        cells = [(x, mz + k) for x in range(x2 + 1, px) for k in (-1, 0, 1)]
    else:
        cells = [(x, mz + k) for x in range(0, x1) for k in (-1, 0, 1)]
    for x, z in cells:
        c.put(x, 0, z, block)


def build(design: dict, d: Derived, minecraft_version: str = "26.3", partitions: bool = True) -> Structure:
    """partitions: draw the walls between rooms (off for checking reach before doors exist)."""
    st = get_style((design.get("brief") or {}).get("style") or "spruce")
    seed = int(design.get("seed", 0))
    s = Structure((d.plot[0], d.top_y + 4, d.plot[1]), DATA_VERSIONS[minecraft_version])
    c = Canvas(s, seed)
    kinds = [st.ground_walls] + [st.upper_walls] * (len(d.storeys) - 1)
    parts.cell_foundation(c, d.storeys[0].cells, 0, st)
    entrance = next((dr for dr in d.doors if dr.kind == "entrance" and dr.cells and not dr.error), None)
    if entrance is None:
        _front_path(c, d, st.path)
    else:
        _door_path(c, d, entrance, st.path)
    for i, sto in enumerate(d.storeys):
        y, h, kind = sto.y, sto.height, kinds[i]
        if i:
            parts.cell_ring(c, sto.cells, y, st)
        for x, z in sto.inner:
            for yy in range(y + 1, y + h):
                c.put(x, yy, z, "air")
        for (x, z) in sto.supports:
            for yy in range(y + 1, y + h):
                c.put(x, yy, z, _support(st, kind))
        for seg in sto.segments:
            wall = _material(st, kind, seg.side)
            rows = h - 1
            if seg.kind == "solid":
                for x, z in seg.cells:
                    for yy in range(y + 1, y + h):
                        c.put(x, yy, z, wall)
            elif seg.kind == "arcade":
                open_cells = arches.opening(seg.arch or "round", seg.width, rows)
                lintel = seg.arch == "flat"
                top_open = max((r for _, r in open_cells), default=-1)
                for u, (x, z) in enumerate(seg.cells):
                    for r in range(rows):
                        if (u, r) in open_cells:
                            c.put(x, y + 1 + r, z, "air")
                        elif lintel and r == top_open + 1:
                            c.put(x, y + 1 + r, z, st.beam or f"{st.log}[axis={AXIS[seg.side]}]")
                        else:
                            c.put(x, y + 1 + r, z, wall)
            elif seg.kind == "open":
                for x, z in seg.cells:
                    for yy in range(y + 1, y + h):
                        c.put(x, yy, z, "air")
            elif seg.kind == "glazed":
                for x, z in seg.cells:
                    parts.window(c, x, y + 1, z, SIDE_WORD[seg.side], st, height=rows, shutters=False, sill=False)
        parts.cell_ring(c, sto.cells, y + h, st)
        if partitions:
            for x, z in d.partitions.get(i, ()):
                for yy in range(y + 1, y + h):
                    c.put(x, yy, z, st.gable)
    # beams under set-back walls, brackets under overhangs
    for i, cells in d.beams.items():
        y = d.storeys[i].y - 1
        for x, z in cells:
            c.put(x, y, z, st.beam or f"{st.log}[axis=y]")
    for i, cells in d.overhangs.items():
        lower = d.storeys[i - 1]
        y = d.storeys[i].y - 1
        for x, z in cells:
            toward = min(DIRS, key=lambda k: min(abs(x + DIRS[k][0] - a) + abs(z + DIRS[k][1] - b) for a, b in lower.walls.rim))
            c.put(x, y, z, f"{st.roof_trim}_stairs[facing={toward},half=top,shape=straight]")
    # the roof over the top storey
    top = d.storeys[-1]
    plate = top.y + top.height
    shape = d.roof["shape"]
    tx1, tz1, tx2, tz2 = top.box
    detail = (design.get("structure") or {}).get("detail") or st.detail
    if shape in ornament.PROFILE_ROOFS:
        ornament.profile_roof(c, top.cells, plate, shape, st, d.roof.get("ridge", "x"))
    elif shape == "flat" or d.shape != "box":
        kind = d.roof.get("parapet") or "solid"
        if kind != "solid":
            ornament.parapet(c, top.cells, plate, st, kind, detail == "rich")
        parts.cell_flat(c, top.cells, plate, st, parapet=kind == "solid", garden=bool(d.roof.get("garden")),
                        spire=int(d.roof.get("spire") or 0))
    elif shape == "gable":
        parts.roof(c, tx1, tz1, tx2, tz2, plate, d.roof.get("ridge", "x"), st)
    elif shape == "hipped":
        parts.hipped(c, tx1, tz1, tx2, tz2, plate, st)
    else:
        parts.lean_to(c, tx1, tz1, tx2, tz2, plate, SIDE_WORD.get(d.roof.get("slope", "S"), "south"), st)
    # doors and windows
    for dr in d.doors:
        if dr.error or not dr.cells:
            continue
        y = d.storeys[dr.storey].y
        if dr.kind == "entrance" and d.storeys[dr.storey].segments and all(
                c in {x for s in d.storeys[dr.storey].segments if s.kind in ("arcade", "open") for x in s.cells}
                for c in dr.cells):
            continue                                    # an arcade is its own way in
        _door(c, dr, y, st, partitions)
    for w in d.windows:
        y = d.storeys[w.storey].y
        if w.straight:
            parts.window(c, w.cells[0][0], y + 2, w.cells[0][1], SIDE_WORD[w.side], st, width=len(w.cells),
                         height=w.height, glass=w.glass)
        else:
            for x, z in w.cells:
                parts.window(c, x, y + 2, z, SIDE_WORD[w.side], st, height=w.height, shutters=False, sill=False,
                             glass=w.glass)
    # stairs, ladders, atria and chimneys: their holes first, then their blocks (through the roof too)
    for v in d.verticals:
        if v.error:
            continue
        for x, y, z in v.holes:
            c.put(x, y, z, "air")
        for x, y, z, b in v.blocks:
            c.put(x, y, z, b)
    # what stands out of the walls (ornament.py)
    every = {cell for sto in d.storeys for cell in sto.cells}
    ornament.dress(c, [(sto.y, sto.height, sto.cells, sto.walls, kinds[i]) for i, sto in enumerate(d.storeys)], st,
                   detail, every)
    # furniture and lamps, into the free space of their rooms
    from ..rooms import place
    for p in getattr(d, "furniture", ()):
        if p.error or not p.pieces:
            continue
        sto = d.storeys[p.storey]
        room = d.room(p.room)
        place(c, p.pieces, sto.y, st, inside=room.cells if room else None, ceiling_y=sto.y + sto.height)
    return s


def massing(design: dict, d: Derived, minecraft_version: str = "26.3") -> Structure:
    """Plain volumes for approval A: each storey's outline as a shell, its slabs, the front path."""
    s = Structure((d.plot[0], d.top_y + 4, d.plot[1]), DATA_VERSIONS[minecraft_version])
    c = Canvas(s, int(design.get("seed", 0)))
    for x in range(d.plot[0]):                     # the plot
        for z in range(d.plot[1]):
            c.put(x, 0, z, "moss_block")
    _front_path(c, d, "gravel")
    shades = ("white_concrete", "light_gray_concrete", "white_terracotta", "smooth_stone")
    for i, sto in enumerate(d.storeys):
        for x, z in sto.cells:
            c.put(x, sto.y, z, "light_gray_concrete")
        for x, z in sto.walls.rim:
            for yy in range(sto.y + 1, sto.y + sto.height):
                c.put(x, yy, z, shades[i % len(shades)])
        for x, z in sto.walls.corners:
            for yy in range(sto.y + 1, sto.y + sto.height):
                c.put(x, yy, z, "gray_concrete")
        for x, z in sto.cells:
            c.put(x, sto.y + sto.height, z, "light_gray_concrete")
    return s


def _door(c: Canvas, dr, y: int, st: Style, partitions: bool) -> None:
    """A door's blocks: leaves (with a frame; inside, without a hood or a lantern) or an open doorway."""
    from .floors import OPP
    if dr.kind == "door" and not partitions:
        return
    first = dr.cells[0]
    outward = SIDE_WORD[dr.side]
    if dr.leaf and len(dr.cells) <= 2:
        inside = dr.kind == "door"
        # parts.door wants the left cell as seen from outside: the cells run left to right on outer walls;
        # in a partition they are sorted west-east / north-south, which is left to right seen from the side
        # the door's `side` points to only for S and W; turn them for N and E
        cells = dr.cells if dr.side in ("S", "W") or dr.kind != "door" else list(reversed(dr.cells))
        parts.door(c, cells[0][0], y + 1, cells[0][1], outward, st, frame=not inside, hood=not inside,
                   lantern=not inside, path=0, width=len(cells))
    else:
        for x, z in dr.cells:
            for yy in range(y + 1, y + 1 + dr.height):
                c.put(x, yy, z, "air")
        if dr.kind != "door":
            ax = [(x, z) for x, z in dr.cells]
            lo, hi = ax[0], ax[-1]
            step = (hi[0] - lo[0], hi[1] - lo[1])
            n = max(1, len(ax) - 1)
            ux, uz = (step[0] // n, step[1] // n) if len(ax) > 1 else ((0, 1) if dr.side in "EW" else (1, 0))
            trim = st.beam or st.accent or st.corner or f"{st.log}[axis=y]"
            for x, z in ((lo[0] - ux, lo[1] - uz), (hi[0] + ux, hi[1] + uz)):
                for yy in range(y + 1, y + 2 + dr.height):
                    c.put(x, yy, z, trim)
            for x, z in ax:
                c.put(x, y + 1 + dr.height, z, trim)


def _door_path(c: Canvas, d: Derived, dr, block: str) -> None:
    """The path from the entrance straight out to the plot's edge."""
    from .floors import VEC
    dx, dz = VEC[dr.side]
    px, pz = d.plot
    for x, z in dr.cells:
        k = 1
        while 0 <= x + dx * k < px and 0 <= z + dz * k < pz:
            c.put(x + dx * k, 0, z + dz * k, block)
            k += 1
