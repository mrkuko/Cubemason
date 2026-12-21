"""Footprints: the floor cells a building stands on, for buildings that aren't plain boxes.

A blueprint building keeps its `box` [x1, z1, x2, z2] (what is moved and resized) and may give a `shape` that
is fitted into it:

    box       every cell of the box (the default)
    hex       a hexagon: corners at the ends of the longer side, flat walls along it ("points" can force
              "ew" = corners east and west, or "ns")
    octagon   the box with its corners cut off diagonally (`cut` blocks, default a quarter of the shorter side)
    round     an ellipse

Walls are the edge cells (a cell with a neighbour outside). A wall cell faces the one side its outside
neighbour is on; a cell with two outside neighbours is a corner. The same rules are in the Studio editor.
"""
from __future__ import annotations

import math

from .core import DIRS

SHAPES = ("box", "hex", "octagon", "round")
EPS = 1e-6

Cell = tuple[int, int]


def shape_cells(box: tuple[int, int, int, int], shape: str = "box", points: str | None = None,
                cut: int | None = None) -> set[Cell]:
    """The cells of `shape` fitted into `box`."""
    x1, z1, x2, z2 = box
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {', '.join(SHAPES)}, not {shape!r}")
    w, d = x2 - x1 + 1, z2 - z1 + 1
    cx, cz = (x1 + x2) / 2, (z1 + z2) / 2
    a, b = (w - 1) / 2, (d - 1) / 2
    out = set()
    for x in range(x1, x2 + 1):
        for z in range(z1, z2 + 1):
            dx, dz = abs(x - cx), abs(z - cz)
            if shape == "box":
                ok = True
            elif shape == "hex":
                # the long axis runs between two corners; the walls across it are half as long
                along, across, half, depth = (dx, dz, a, b) if (points or ("ew" if w >= d else "ns")) == "ew" \
                    else (dz, dx, b, a)
                ok = depth <= 0 or along <= half - (half / 2) * (across / depth) + EPS
            elif shape == "octagon":
                k = cut if cut is not None else max(1, min(w, d) // 4)
                ok = dx + dz <= a + b - k + EPS
            else:
                ok = (dx / (a + .5)) ** 2 + (dz / (b + .5)) ** 2 <= 1 + EPS
            if ok:
                out.add((x, z))
    return out


def outside_sides(cells: set[Cell], x: int, z: int) -> list[str]:
    """The sides of (x, z) whose neighbour is not in `cells`."""
    return [s for s, (dx, dz) in DIRS.items() if (x + dx, z + dz) not in cells]


def edge(cells: set[Cell]) -> set[Cell]:
    """The wall cells: those with a neighbour outside."""
    return {(x, z) for x, z in cells if outside_sides(cells, x, z)}


# ------------------------------------------------------------------ the shape's outline as a polygon
Point = tuple[float, float]


def shape_polygon(box: tuple[int, int, int, int], shape: str = "box", points: str | None = None,
                  cut: int | None = None) -> list[Point]:
    """The corners of the shape, through the centres of its outermost cells, going round."""
    x1, z1, x2, z2 = box
    w, d = x2 - x1 + 1, z2 - z1 + 1
    cx, cz = (x1 + x2) / 2, (z1 + z2) / 2
    a, b = (w - 1) / 2, (d - 1) / 2
    if shape == "hex":
        if (points or ("ew" if w >= d else "ns")) == "ew":
            return [(x1, cz), (cx - a / 2, z1), (cx + a / 2, z1), (x2, cz), (cx + a / 2, z2), (cx - a / 2, z2)]
        return [(cx, z1), (x2, cz - b / 2), (x2, cz + b / 2), (cx, z2), (x1, cz + b / 2), (x1, cz - b / 2)]
    if shape == "octagon":
        k = cut if cut is not None else max(1, min(w, d) // 4)
        return [(x1 + k, z1), (x2 - k, z1), (x2, z1 + k), (x2, z2 - k), (x2 - k, z2), (x1 + k, z2), (x1, z2 - k),
                (x1, z1 + k)]
    if shape == "round":
        return [(cx + a * math.cos(math.radians(15 + 30 * i)), cz + b * math.sin(math.radians(15 + 30 * i)))
                for i in range(12)]
    return [(x1, z1), (x2, z1), (x2, z2), (x1, z2)]


def clip_polygon(poly: list[Point], box: tuple[int, int, int, int]) -> list[Point]:
    """The part of a (convex) polygon inside box (Sutherland-Hodgman): the outline of a set-back storey."""
    x1, z1, x2, z2 = box
    for inside, cross in ((lambda p: p[0] >= x1 - EPS, lambda p, q: _at_x(p, q, x1)),
                          (lambda p: p[0] <= x2 + EPS, lambda p, q: _at_x(p, q, x2)),
                          (lambda p: p[1] >= z1 - EPS, lambda p, q: _at_z(p, q, z1)),
                          (lambda p: p[1] <= z2 + EPS, lambda p, q: _at_z(p, q, z2))):
        out = []
        for i, cur in enumerate(poly):
            prev = poly[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        poly = out
        if not poly:
            break
    return poly


def _at_x(p: Point, q: Point, x: float) -> Point:
    t = (x - p[0]) / (q[0] - p[0])
    return x, p[1] + t * (q[1] - p[1])


def _at_z(p: Point, q: Point, z: float) -> Point:
    t = (z - p[1]) / (q[1] - p[1])
    return p[0] + t * (q[0] - p[0]), z


def _seg_dist(p: Point, a: Point, b: Point) -> float:
    ax, az = b[0] - a[0], b[1] - a[1]
    n = ax * ax + az * az
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * az) / n))
    return math.hypot(p[0] - a[0] - t * ax, p[1] - a[1] - t * az)


class Face:
    """One side of the outline: its outward side (the compass direction it mostly faces), whether it runs
    straight along an axis, and its wall cells left to right as seen from outside."""

    def __init__(self, a: Point, b: Point, centre: Point):
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz) or 1.0
        nx, nz = dz / length, -dx / length
        mx, mz = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if nx * (mx - centre[0]) + nz * (mz - centre[1]) < 0:
            nx, nz = -nx, -nz
        self.a, self.b, self.normal = a, b, (nx, nz)
        if abs(nx) > abs(nz) + EPS:
            self.side = "east" if nx > 0 else "west"
        else:
            self.side = "south" if nz > 0 else "north"
        self.straight = abs(nx) < EPS or abs(nz) < EPS
        self.right = (nz, -nx)                      # left to right, as seen from outside
        self.cells: list[Cell] = []


class Walls:
    """The walls of one storey: every wall cell with its face, the corners, and where openings can go.

    A cell on a face's corner is a corner (no opening there). Any other wall cell faces its face's side, also
    on a slanted face, whose cells step like a staircase. An opening `width` wide runs along the face."""

    def __init__(self, cells: set[Cell], polygon: list[Point]):
        self.cells = set(cells)
        self.rim = edge(self.cells)
        pts = [p for i, p in enumerate(polygon) if math.dist(p, polygon[i - 1]) > EPS] or polygon
        self.polygon = pts
        centre = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        self.faces = [Face(pts[i], pts[(i + 1) % len(pts)], centre) for i in range(len(pts))]
        self.face_of: dict[Cell, int] = {}
        for cell in self.rim:                      # the nearest face; on a tie the first
            self.face_of[cell] = min(range(len(self.faces)),
                                     key=lambda k: (round(_seg_dist(cell, self.faces[k].a, self.faces[k].b), 9), k))
        # the corners: the wall cell nearest each corner of the outline
        self.corners: set[Cell] = set()
        for k, v in enumerate(pts):
            if self.rim:
                self.corners.add(min(self.rim, key=lambda c: (round(math.dist(c, v), 9), c)))
        for k, f in enumerate(self.faces):
            own = {c for c, j in self.face_of.items() if j == k}
            own |= {c for c in self.corners if math.dist(c, f.a) < 1.5 or math.dist(c, f.b) < 1.5}
            f.cells = sorted(own, key=lambda c: (round(c[0] * f.right[0] + c[1] * f.right[1], 9), c))

    @classmethod
    def of(cls, cells: set[Cell], box: tuple[int, int, int, int], shape: str = "box", points: str | None = None,
           cut: int | None = None, clip: tuple[int, int, int, int] | None = None) -> "Walls":
        poly = shape_polygon(box, shape, points, cut)
        if clip and tuple(clip) != tuple(box):
            poly = clip_polygon(poly, clip)
        return cls(cells, poly)

    def shifted(self, dx: int, dz: int) -> "Walls":
        return Walls({(x + dx, z + dz) for x, z in self.cells}, [(x + dx, z + dz) for x, z in self.polygon])

    def face(self, x: int, z: int) -> Face | None:
        k = self.face_of.get((x, z))
        return None if k is None else self.faces[k]

    def side(self, x: int, z: int) -> str | None:
        """The side the wall cell (x, z) faces; None for a corner or a cell not on a wall."""
        if (x, z) not in self.rim or (x, z) in self.corners:
            return None
        out = outside_sides(self.cells, x, z)
        if len(out) == 1:
            return out[0]
        f = self.face(x, z)
        return f.side if f and f.side in out else None

    def run(self, x: int, z: int, width: int) -> list[Cell] | None:
        """`width` wall cells from (x, z) to the right along its face, none a corner; None if the face ends."""
        f = self.face(x, z)
        if not f or not self.side(x, z):
            return None
        cells = [c for c in f.cells if c not in self.corners]
        if (x, z) not in cells:
            return None
        i = cells.index((x, z))
        seq = cells[i:i + width]
        return seq if len(seq) == width and all(self.side(*c) for c in seq) else None

    def posts(self, spacing: int) -> set[Cell]:
        """Where posts or pilasters go: every corner, and evenly along each face with bays of about
        `spacing` blocks."""
        from .core import bay_posts
        out = set(self.corners)
        for f in self.faces:
            out |= {f.cells[i] for i in bay_posts(len(f.cells), spacing)} if f.cells else set()
        return out


def wall_side(cells: set[Cell], x: int, z: int) -> str | None:
    """For a box (or any set of cells without a shape): the side the wall cell faces, None for a corner."""
    if (x, z) not in cells:
        return None
    sides = outside_sides(cells, x, z)
    return sides[0] if len(sides) == 1 else None
