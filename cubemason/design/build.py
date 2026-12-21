"""A derived design in blocks. Decides nothing: draws the structure the derivation worked out.

build() draws the finished structure so far (walls segment by segment, supports, slabs, beams, roof);
massing() draws plain volumes for approval A, fast enough to show after every change.
"""
from __future__ import annotations

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from .. import parts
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
    _front_path(c, d, st.path)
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
    if shape == "flat" or d.shape != "box":
        parts.cell_flat(c, top.cells, plate, st, garden=bool(d.roof.get("garden")),
                        spire=int(d.roof.get("spire") or 0))
    elif shape == "gable":
        parts.roof(c, tx1, tz1, tx2, tz2, plate, d.roof.get("ridge", "x"), st)
    elif shape == "hipped":
        parts.hipped(c, tx1, tz1, tx2, tz2, plate, st)
    else:
        parts.lean_to(c, tx1, tz1, tx2, tz2, plate, SIDE_WORD.get(d.roof.get("slope", "S"), "south"), st)
    # stairs, ladders, atria and chimneys: their holes first, then their blocks (through the roof too)
    for v in d.verticals:
        if v.error:
            continue
        for x, y, z in v.holes:
            c.put(x, y, z, "air")
        for x, y, z, b in v.blocks:
            c.put(x, y, z, b)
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
