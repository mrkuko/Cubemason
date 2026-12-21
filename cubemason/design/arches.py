"""Arch openings on the block grid: which cells of a bay are open above the springing line.

A bay is `width` cells wide; u = 0..width-1 across it (cell centres at u + 0.5), k = 0, 1, … rows above the
springing line (centres at k + 0.5). Below the springing line the whole width is open.
"""
from __future__ import annotations

import math


def _open(kind: str, width: int, u: int, k: int) -> bool:
    x, y, w = u + 0.5, k + 0.5, float(width)
    if kind == "round":
        return (x - w / 2) ** 2 + y ** 2 <= (w / 2) ** 2 + 1e-9
    if kind == "pointed":                          # equilateral: two arcs of radius w from the springers
        return (x - w) ** 2 + y ** 2 <= w * w + 1e-9 and x * x + y * y <= w * w + 1e-9
    if kind == "segmental":                        # a shallow arc of radius w
        c = math.sqrt(max(0.0, w * w - (w / 2) ** 2))
        return (x - w / 2) ** 2 + (y + c) ** 2 <= w * w + 1e-9
    return False                                   # flat: a lintel straight across


def rise(kind: str, width: int) -> int:
    """How many rows the arch rises above its springing line."""
    k = 0
    while any(_open(kind, width, u, k) for u in range(width)):
        k += 1
    return k


def opening(kind: str, width: int, rows: int) -> set[tuple[int, int]]:
    """The open cells (u, row) of a bay `rows` high (row 0 at the floor), the arch as high as it fits with
    one row of wall over its crown. Returns {} if not even the arch fits."""
    r = rise(kind, width)
    spring = max(0, rows - r - 1)
    out = set()
    for row in range(rows):
        for u in range(width):
            if row < spring or (row - spring < r and _open(kind, width, u, row - spring)):
                out.add((u, row))
    return out


def clear_height(kind: str, width: int, rows: int) -> int:
    """The open height in the middle of the bay: what walks through."""
    cells = opening(kind, width, rows)
    mid = [(width - 1) // 2, width // 2]
    return min(sum(1 for row in range(rows) if (u, row) in cells) for u in mid)
