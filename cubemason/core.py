"""Drawing on a structure: placing blocks and weighted mixes with one shared random source, and directions.

Axes as in the game: x = east, y = up, z = south. A "side" of a box is the compass direction its outside
faces: the south wall of a house is the row z = z2, and its outside is +z.
"""
from __future__ import annotations

import random

from mcstructure_mcp.shapes import split_states
from mcstructure_mcp.structure import Structure

#: side -> (dx, dz) pointing outwards
DIRS = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}
OPPOSITE = {"north": "south", "south": "north", "west": "east", "east": "west"}
#: for a wall facing `side`, the direction along the wall that is to the right of someone looking at it
#: from outside (so "left to right" positions on a facade read the same way on every wall)
ALONG_RIGHT = {"south": "east", "north": "west", "east": "north", "west": "south"}


def axis_of(direction: str) -> str:
    """The axis a direction runs along: east/west -> x, north/south -> z."""
    return "x" if direction in ("east", "west") else "z"


class Canvas:
    """A structure plus a random source, so a whole building is repeatable from one seed."""

    def __init__(self, s: Structure, seed: int = 0):
        self.s = s
        self.rng = random.Random(seed)
        self.placed = 0
        self._mixes: dict[str, tuple[list[str], list[float]]] = {}

    def pick(self, state: str) -> str:
        """'a*3,b' -> a weighted random choice; a plain state comes back unchanged."""
        if "*" not in state and "," not in state.split("[", 1)[0]:
            return state
        if state not in self._mixes:
            states, weights = [], []
            for part in split_states(state):
                tail = part.rsplit("]", 1)[-1]
                if "*" in tail:
                    st, w = part.rsplit("*", 1)
                    states.append(st.strip())
                    weights.append(float(w))
                else:
                    states.append(part)
                    weights.append(1.0)
            self._mixes[state] = (states, weights)
        states, weights = self._mixes[state]
        return self.rng.choices(states, weights)[0]

    def put(self, x: int, y: int, z: int, state: str | None, keep: bool = False) -> bool:
        """Place a block (or a mix). Outside the structure: silently skipped. keep: only empty positions.
        state None removes the block (structure void); "air" places air."""
        if not self.s.inside(x, y, z):
            return False
        if keep and (x, y, z) in self.s.blocks:
            return False
        self.s.set(x, y, z, None if state is None else self.pick(state))
        self.placed += 1
        return True

    def get(self, x: int, y: int, z: int) -> str | None:
        return self.s.get(x, y, z)

    def fill(self, x1: int, y1: int, z1: int, x2: int, y2: int, z2: int, state: str | None, keep: bool = False) -> None:
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                for z in range(min(z1, z2), max(z1, z2) + 1):
                    self.put(x, y, z, state, keep)


def wall_cells(x1: int, z1: int, x2: int, z2: int, side: str) -> list[tuple[int, int]]:
    """The (x, z) cells of one wall of the box, ordered left to right as seen from outside."""
    if side == "south":
        return [(x, z2) for x in range(x1, x2 + 1)]
    if side == "north":
        return [(x, z1) for x in range(x2, x1 - 1, -1)]
    if side == "east":
        return [(x2, z) for z in range(z2, z1 - 1, -1)]
    if side == "west":
        return [(x1, z) for z in range(z1, z2 + 1)]
    raise ValueError(f"side must be north, south, east or west, not {side!r}")


def bay_posts(length: int, spacing: int) -> list[int]:
    """Indices 0..length-1 of the timber posts along a wall: both ends, and evenly in between with bays of
    about `spacing` blocks, symmetric about the middle."""
    if length <= 2:
        return list(range(length))
    gaps = max(1, round((length - 1) / spacing))
    return sorted({round(i * (length - 1) / gaps) for i in range(gaps + 1)})


# ------------------------------------------------------------------ plots
ANCHORS = ("front", "centre", "back")


def place_on_plot(width: int, depth: int, margin: int, front: int, plot: tuple[int, int] | None = None,
                  anchor: str = "front") -> tuple[int, int, tuple[int, int]]:
    """Where a building of width x depth (its walls) goes on its plot, the whole structure's footprint.

    margin: room it needs round its walls on every side (eaves, shutters, a chimney...); front: room it needs
    in front, on the south side where the entrance is (at least margin). Without a plot the plot is made just
    big enough. anchor: "front" stands it as far south as it can go (its entrance then stays in the same
    place when the building changes size: what a series of upgrades needs), "centre" in the middle, "back"
    as far north as it can go; it is always centred east-west.

    Returns (x1, z1, (plot_width, plot_depth)), x1 / z1 being the walls' north-west corner. Raises ValueError,
    naming the smallest plot that would do, if it doesn't fit."""
    if anchor not in ANCHORS:
        raise ValueError(f"anchor must be one of {', '.join(ANCHORS)}")
    front = max(front, margin)
    need = (width + 2 * margin, depth + margin + front)
    if plot is None:
        return margin, margin, need
    px, pz = plot
    if px < need[0] or pz < need[1]:
        raise ValueError(f"A {width} x {depth} building needs a plot of at least {need[0]} x {need[1]} "
                         f"(it was given {px} x {pz}).")
    x1 = (px - width) // 2
    z1 = {"front": pz - front - depth, "back": margin, "centre": margin + (pz - need[1]) // 2}[anchor]
    return x1, z1, (px, pz)
