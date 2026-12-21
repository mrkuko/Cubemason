"""Rulesets: what a staged design may do and what it suggests at each stage (docs/design-staged-building.md).

A ruleset is data. Cubemason has a generic one; a plugin can add its own (more shapes, other arches, its own
people as walkers, other sizes) with `register_ruleset`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..footprint import SHAPES

SIDES4 = ("N", "E", "S", "W")


@dataclass(frozen=True)
class Walker:
    """Whoever moves through a building, for the reachability checks: its size in blocks and what it can do."""
    name: str
    height: float
    width: float
    step: float = 0.6          # the highest step it walks up without jumping
    jump: float = 1.25         # how high it can jump
    climbs: bool = True        # ladders, vines, scaffolding
    flies: bool = False


PLAYER = Walker("player", 1.8, 0.6)

#: Support systems: how a building carries itself.
SYSTEMS = {
    "walls": "load-bearing walls: supports at the corners only (and wherever a pier is added)",
    "frame": "a frame: posts at the corners and every few blocks along each wall, infill between",
    "piers": "piers at the corners and every few blocks, so walls between them can be arcades",
}
#: What a wall segment between two supports can be.
WALL_KINDS = {
    "solid": "a full wall in the storey's material",
    "arcade": "an arch between the two supports, open below it",
    "open": "nothing between the supports: posts only",
    "glazed": "glass from floor to ceiling between the supports",
}
ARCHES = ("round", "pointed", "segmental", "flat")


@dataclass(frozen=True)
class Ruleset:
    name: str
    description: str
    shapes: tuple[str, ...] = SHAPES
    storey_height: int = 4                       # floor to floor; 4 = 3 blocks of room
    storey_heights: tuple[int, int] = (3, 8)
    sizes: tuple[int, int] = (5, 31)             # smallest and largest width / depth of a core
    max_storeys: int = 4
    styles: tuple[str, ...] = ()                 # styles it suggests (empty: any)
    style: str = "spruce"                        # the default style
    systems: tuple[str, ...] = ("walls", "frame", "piers")
    system: str = "frame"                        # the default system
    spacing: int = 4                             # supports along a wall, for frame and piers
    arches: dict[str, int] = field(default_factory=lambda: {"round": 7, "pointed": 9, "segmental": 9, "flat": 4})
    open_span: int = 5                           # the widest gap a wall above may span with nothing below
    beam_span: int = 7                           # the longest beam under a set-back wall
    cantilever: int = 1                          # how far a wall may stand out over the one below
    front_yard: int = 4                          # room in front of the front, for the path
    margin: int = 2                              # room on the other sides
    walkers: tuple[Walker, ...] = (PLAYER,)
    verticals: tuple[str, ...] = ("straight", "L", "U", "spiral", "ladder", "atrium", "chimney")
    #: room type -> its pieces, in rooms.ROOMS' item format (a type not here takes rooms.ROOMS')
    furnishings: dict[str, list] = field(default_factory=dict)
    programmes: dict[str, list[str]] = field(default_factory=lambda: {
        "house": ["living", "kitchen", "bedroom"], "cottage": ["living", "bedroom"],
        "workshop": ["workshop", "storage"], "shop": ["shop", "storage", "bedroom"],
        "hall": ["dining", "kitchen"], "tower": ["storage", "bedroom", "library"]})
    footprints: dict[str, tuple[int, int, int]] = field(default_factory=lambda: {
        "house": (9, 7, 2), "cottage": (7, 6, 1), "workshop": (9, 7, 1), "shop": (9, 7, 2), "hall": (13, 9, 1),
        "tower": (7, 7, 4)})

    def describe(self) -> dict:
        return {"name": self.name, "description": self.description, "shapes": list(self.shapes),
                "storey_heights": list(self.storey_heights), "sizes": list(self.sizes),
                "max_storeys": self.max_storeys, "systems": {s: SYSTEMS[s] for s in self.systems},
                "arches": self.arches, "kinds": list(self.programmes), "walkers": [w.name for w in self.walkers]}


GENERIC = Ruleset("generic", "Cubemason's own: houses, cottages, workshops, halls and towers in any style.")
RULESETS: dict[str, Ruleset] = {"generic": GENERIC}


def register_ruleset(r: Ruleset) -> Ruleset:
    RULESETS[r.name] = r
    return r


def get_ruleset(name: str) -> Ruleset:
    try:
        return RULESETS[name]
    except KeyError:
        raise ValueError(f"Unknown ruleset {name!r}. Rulesets: {', '.join(RULESETS)}") from None
