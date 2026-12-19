"""Shapes on the block grid: hexagons, circles, lines, and how far each cell of an area is from its edge.

Cells are (x, z) pairs. Everything works on sets of cells, so shapes combine with | (union), - and &.
"""
from __future__ import annotations

import math

S3 = math.sqrt(3)
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def hex_cells(cx: float, cz: float, r: float, points: str = "ew") -> set[tuple[int, int]]:
    """A regular hexagon of circumradius r around (cx, cz). points "ew": corners point east and west, flat
    edges face north and south; "ns": corners point north and south."""
    out = set()
    span = int(math.ceil(r)) + 1
    for x in range(int(cx) - span, int(cx) + span + 2):
        for z in range(int(cz) - span, int(cz) + span + 2):
            dx, dz = abs(x - cx), abs(z - cz)
            if points == "ns":
                dx, dz = dz, dx
            if max(dz * 2 / S3, dx + dz / S3) <= r + 1e-6:
                out.add((x, z))
    return out


def hex_corners(cx: float, cz: float, r: float, points: str = "ew") -> list[tuple[float, float]]:
    """The six corners, starting east (points "ew") or south (points "ns"), going round."""
    start = 0 if points == "ew" else 90
    return [(cx + r * math.cos(math.radians(start + 60 * i)), cz + r * math.sin(math.radians(start + 60 * i)))
            for i in range(6)]


def circle_cells(cx: float, cz: float, r: float) -> set[tuple[int, int]]:
    span = int(math.ceil(r)) + 1
    return {(x, z) for x in range(int(cx) - span, int(cx) + span + 2)
            for z in range(int(cz) - span, int(cz) + span + 2) if (x - cx) ** 2 + (z - cz) ** 2 <= r * r + 1e-6}


def rect_cells(x1: int, z1: int, x2: int, z2: int) -> set[tuple[int, int]]:
    return {(x, z) for x in range(min(x1, x2), max(x1, x2) + 1) for z in range(min(z1, z2), max(z1, z2) + 1)}


def line_cells(x1: float, z1: float, x2: float, z2: float) -> list[tuple[int, int]]:
    """Cells on a straight line, one per step along the longer axis."""
    n = max(1, int(round(max(abs(x2 - x1), abs(z2 - z1)))))
    out = []
    for i in range(n + 1):
        t = i / n
        p = (round(x1 + (x2 - x1) * t), round(z1 + (z2 - z1) * t))
        if not out or out[-1] != p:
            out.append(p)
    return out


def depth(cells: set[tuple[int, int]], open_cells: set[tuple[int, int]] = frozenset()) -> dict[tuple[int, int], int]:
    """How many steps each cell is from the area's edge: 0 = on the edge, 1 = the ring inside it, ...
    Cells outside the area count as edge, except open_cells (where the area carries on beyond the piece, e.g.
    where a street leaves it): those count as more area, so no edge is drawn across an opening."""
    inside = set(cells) | set(open_cells)
    d: dict[tuple[int, int], int] = {}
    frontier = [c for c in cells if any((c[0] + a, c[1] + b) not in inside for a, b in N4)]
    for c in frontier:
        d[c] = 0
    k = 0
    while frontier:
        k += 1
        nxt = []
        for x, z in frontier:
            for a, b in N4:
                n = (x + a, z + b)
                if n in cells and n not in d:
                    d[n] = k
                    nxt.append(n)
        frontier = nxt
    for c in cells:                       # cells cut off from any edge (only possible with openings)
        d.setdefault(c, k)
    return d
