"""Styles: which blocks a building uses. Every part takes a style, so one house can be rebuilt in another wood
or stone by changing one word. Mixes like "a*3,b" are picked block by block."""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Style:
    name: str
    description: str
    foundation: str            # the plinth at ground level
    stone: str                 # stone walls (ground floor of most houses)
    log: str                   # posts and beams (a log id; the axis is set per block)
    infill: str                # between the timbers of a framed storey
    floor: str                 # floors inside
    roof: str                  # wood or stone type of the roof: roof + "_stairs", "_slab"
    roof_trim: str             # wood of the eaves and verge trim: trim + "_stairs"
    ridge: str                 # the ridge cap (a slab)
    gable: str                 # the triangle under the roof at the ends
    window: str                # glass pane
    shutter: str               # trapdoor id
    door: str                  # door id
    chimney: str               # chimney stone
    light: str                 # lantern id
    path: str                  # the path to the door


_SPRUCE = Style(
    name="spruce",
    description="dark spruce frame, white infill, stone ground floor, spruce roof with dark oak trim",
    foundation="cobblestone*5,stone_bricks*3,mossy_cobblestone*2",
    stone="cobblestone*5,stone_bricks*3,andesite*1,mossy_cobblestone*1",
    log="spruce_log",
    infill="calcite*7,white_concrete_powder*2,diorite*1",
    floor="spruce_planks",
    roof="spruce",
    roof_trim="dark_oak",
    ridge="dark_oak_slab",
    gable="spruce_planks",
    window="glass_pane",
    shutter="spruce_trapdoor",
    door="spruce_door",
    chimney="stone_bricks*4,cobblestone*3,mossy_stone_bricks*1",
    light="lantern",
    path="dirt_path*3,gravel*2,coarse_dirt*2,cobblestone*1",
)

STYLES: dict[str, Style] = {
    "spruce": _SPRUCE,
    "oak": replace(
        _SPRUCE, name="oak",
        description="light oak frame, calcite infill, oak roof with spruce trim: a friendly village look",
        log="oak_log", infill="calcite*6,white_concrete_powder*3,diorite*1", floor="oak_planks",
        roof="oak", roof_trim="spruce", ridge="spruce_slab", gable="oak_planks",
        shutter="oak_trapdoor", door="oak_door"),
    "dark_oak": replace(
        _SPRUCE, name="dark_oak",
        description="black-and-white Tudor: dark oak frame, bright white infill, dark oak roof",
        log="dark_oak_log", infill="white_concrete_powder*5,calcite*5",
        floor="dark_oak_planks", roof="dark_oak", roof_trim="spruce", ridge="spruce_slab",
        gable="dark_oak_planks", shutter="dark_oak_trapdoor", door="dark_oak_door",
        stone="stone_bricks*5,cobblestone*3,cracked_stone_bricks*1,mossy_stone_bricks*1"),
    "stone": replace(
        _SPRUCE, name="stone",
        description="a stone cottage: stone ground floor, upper floors framed in spruce with stone infill, "
                    "spruce roof",
        infill="cobblestone*5,stone_bricks*3,andesite*1,mossy_cobblestone*1"),
}


def get_style(name: str | Style) -> Style:
    if isinstance(name, Style):
        return name
    if name not in STYLES:
        raise ValueError(f"Unknown style {name!r}. Styles: {', '.join(STYLES)}")
    return STYLES[name]
