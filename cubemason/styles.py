"""Styles: which blocks a building uses. Every part takes a style, so one house can be rebuilt in another wood
or stone by changing one word. Mixes like "a*3,b" are picked block by block.

Two kinds: house styles (Style) and street styles (StreetStyle, for streets, plazas, lamps and planters).
Projects can add their own without changing Cubemason: point CUBEMASON_STYLES at one or more JSON files
(separated like PATH), or call load_styles(path). See load_styles for the format.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields, replace
from pathlib import Path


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
    # construction: how the building is put together, not only what it is made of
    ground_walls: str = "stone"     # wall kind of the ground floor (WALL_KINDS)
    upper_walls: str = "timber"     # wall kind of the floors above
    roof_shape: str = "gable"       # the default roof: gable, hipped, flat or lean_to
    corner: str | None = None       # corner blocks of stone, plaster and brick walls (None: timber posts)
    beam: str | None = None         # the band at each floor level round the outside (None: timber beams)
    # extras used by balconies, atria, terraces, open entrances, spires and fins (None: made from the above)
    railing: str | None = None      # railings: a fence, bars or pane id (None: the door's wood as a fence)
    accent: str | None = None       # crowns and spires; trim where there is no band (None: corner/stone)
    glow: str | None = None         # light set into crowns and balcony decks (None: the style's lantern)
    finial: str | None = None       # the tip of a spire or a fin (None: none)
    # depth and ornament (ornament.py)
    trim: str | None = None         # mouldings: sills, hoods, ledges, cornices (a stair family or block; None: roof_trim)
    pier: str | None = None         # pilasters and corner piers (None: corner, else the trim's full block)
    detail: str = "simple"          # how much stands out of the walls: plain, simple or rich


#: Wall kinds a style (or a plan) can use, with how they look.
WALL_KINDS = {
    "timber": "a timber frame: posts every few blocks, the style's infill between",
    "stone": "the style's stone, corners as the style has them",
    "log": "a log cabin: logs lying along the walls, crossed at the corners",
    "plaster": "the style's infill as a smooth wall, corners as the style has them",
    "brick": "the style's stone with quoins: corner blocks alternating with the wall",
    "panel": "the style's infill between slim pilasters (its corner block) every three blocks",
}
ROOF_SHAPES = ("gable", "hipped", "flat", "lean_to", "mansard", "gambrel", "dome", "tent")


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
        description="a stone cottage: stone walls on every storey with spruce corner posts, spruce roof",
        infill="cobblestone*5,stone_bricks*3,andesite*1,mossy_cobblestone*1", upper_walls="stone", trim="stone_brick"),
    "log_cabin": replace(
        _SPRUCE, name="log_cabin",
        description="a log cabin: spruce logs crossed at the corners on a cobblestone plinth, spruce roof",
        log="spruce_log", floor="spruce_planks", ground_walls="log", upper_walls="log",
        foundation="cobblestone*6,mossy_cobblestone*3,andesite*1", gable="stripped_spruce_log[axis=y]",
        roof="spruce", roof_trim="dark_oak", ridge="dark_oak_slab", path="coarse_dirt*3,dirt_path*3,gravel*2"),
    "brick": replace(
        _SPRUCE, name="brick",
        description="a brick town house: brick walls with stone quoins, dark slate hipped roof",
        stone="bricks*9,mud_bricks*1", infill="bricks", corner="stone_bricks", beam="bricks",
        foundation="stone_bricks*6,polished_andesite*3,cracked_stone_bricks*1", ground_walls="brick",
        upper_walls="brick", roof_shape="hipped", log="dark_oak_log", floor="dark_oak_planks",
        roof="deepslate_tile", roof_trim="polished_deepslate", ridge="polished_deepslate_slab",
        gable="bricks", shutter="dark_oak_trapdoor", door="dark_oak_door",
        chimney="bricks*5,stone_bricks*1", path="stone_bricks*4,cobblestone*2,andesite*2",
        trim="stone_brick", pier="stone_bricks"),
    "desert": replace(
        _SPRUCE, name="desert",
        description="a desert house: smooth sandstone walls and flat roofs with a parapet, jungle wood",
        stone="smooth_sandstone*6,sandstone*3,cut_sandstone*1", infill="smooth_sandstone*7,sandstone*3",
        corner="cut_sandstone", beam="cut_sandstone", ground_walls="plaster", upper_walls="plaster",
        roof_shape="flat", foundation="sandstone*5,smooth_sandstone*3,cut_sandstone*2",
        log="stripped_jungle_log", floor="smooth_sandstone", roof="sandstone", roof_trim="smooth_sandstone",
        ridge="smooth_sandstone_slab", gable="smooth_sandstone", shutter="jungle_trapdoor",
        door="jungle_door", chimney="sandstone*3,cut_sandstone*1", path="sand*3,sandstone*2,smooth_sandstone*1",
        trim="smooth_sandstone", pier="cut_sandstone"),
    "mediterranean": replace(
        _SPRUCE, name="mediterranean",
        description="a Mediterranean villa: white plaster walls, stripped oak beams, red tile hipped roof, "
                    "teal shutters",
        stone="calcite*6,white_concrete_powder*3,diorite*1", infill="calcite*7,white_concrete_powder*3",
        corner="calcite", ground_walls="plaster", upper_walls="plaster", roof_shape="hipped",
        foundation="stone_bricks*5,smooth_stone*3,andesite*2", log="stripped_oak_log", floor="oak_planks",
        roof="brick", roof_trim="mud_brick", ridge="mud_brick_slab", gable="calcite",
        shutter="warped_trapdoor", door="oak_door", chimney="calcite*3,bricks*1",
        path="smooth_stone*3,gravel*2,stone_bricks*1", trim="smooth_quartz"),
    "barn": replace(
        _SPRUCE, name="barn",
        description="a farm barn: plank walls between spruce posts on a stone plinth, dark oak roof",
        infill="spruce_planks*5,stripped_spruce_log[axis=y]*1", ground_walls="timber", upper_walls="timber",
        floor="spruce_planks", roof="dark_oak", roof_trim="spruce", gable="spruce_planks",
        path="coarse_dirt*3,dirt_path*3,gravel*2"),
}


def get_style(name: str | Style) -> Style:
    if isinstance(name, Style):
        return name
    if name not in STYLES:
        raise ValueError(f"Unknown style {name!r}. Styles: {', '.join(STYLES)}")
    return STYLES[name]


# ------------------------------------------------------------------ street styles
@dataclass(frozen=True)
class StreetStyle:
    """Blocks for streets, plazas, lamps and planters. A role set to None is left out (no ground lights, no
    inlay...). Full block states are allowed anywhere ("quartz_pillar[axis=y]")."""
    name: str
    description: str
    # ground
    border: str                       # the kerb round a paved area
    channel: str                      # the ring just inside the kerb...
    channel_light: str | None         # ...with this light every `light_every` blocks (None: no lights)
    paving: str                       # the rest
    inlay: str | None                 # lines in the paving: dashes down a street, a plaza's inner outline
    ring: str | None                  # the ring at a plaza's centre
    centre: str                       # inside that ring
    centre_light: str | None          # the very centre
    # lamp, bottom to top: foot, shaft (any number of blocks), head, cap, top; arms either side of the head
    # with something hanging under them
    lamp_foot: str
    lamp_shaft: tuple[str, ...]
    lamp_head: str
    lamp_cap: str | None
    lamp_top: str | None
    lamp_arm: str | None              # a block that connects sideways (bars, fence, wall); its [east/west] is set
    lamp_hanging: str | None          # a lantern id; [hanging=true] is set
    # planter
    planter_base: str
    planter_band: str                 # the rim's lower course
    planter_rim: str                  # the rim's top (a slab looks best)
    soil: str
    flowers: str
    centre_plant: str
    light_every: int = 4


_QUARTZ_COPPER = StreetStyle(
    name="quartz_copper",
    description="clean and modern: calcite kerbs, dark channels with sea lanterns set into the ground, stone "
                "paving with copper inlays, white quartz lamps with copper heads",
    border="calcite", channel="polished_deepslate", channel_light="sea_lantern",
    paving="smooth_stone*5,polished_andesite*4,light_gray_concrete*1",
    inlay="waxed_cut_copper", ring="waxed_oxidized_cut_copper", centre="smooth_quartz", centre_light="sea_lantern",
    lamp_foot="smooth_basalt",
    lamp_shaft=("quartz_pillar[axis=y]", "quartz_pillar[axis=y]", "waxed_cut_copper", "quartz_pillar[axis=y]"),
    lamp_head="waxed_copper_bulb[lit=true,powered=false]", lamp_cap="waxed_oxidized_cut_copper_slab[type=bottom]",
    lamp_top="end_rod[facing=up]", lamp_arm="waxed_copper_bars", lamp_hanging="waxed_copper_lantern",
    planter_base="smooth_basalt", planter_band="waxed_cut_copper", planter_rim="smooth_quartz_slab[type=bottom]",
    soil="moss_block", flowers="blue_orchid*3,cornflower*3,lily_of_the_valley*2,allium*2,short_grass*4",
    centre_plant="flowering_azalea",
)

STREET_STYLES: dict[str, StreetStyle] = {
    "quartz_copper": _QUARTZ_COPPER,
    "cobble": StreetStyle(
        name="cobble",
        description="old town: stone-brick kerbs, cobbled paving, wooden lamp posts with hanging lanterns, "
                    "wooden planters",
        border="stone_bricks*6,mossy_stone_bricks*1", channel="cobblestone*5,mossy_cobblestone*1",
        channel_light=None,
        paving="cobblestone*4,stone*2,andesite*2,mossy_cobblestone*1",
        inlay=None, ring="stone_bricks", centre="polished_andesite", centre_light=None,
        lamp_foot="cobblestone", lamp_shaft=("spruce_fence",) * 4, lamp_head="spruce_planks",
        lamp_cap="spruce_slab[type=bottom]", lamp_top=None, lamp_arm="spruce_fence", lamp_hanging="lantern",
        planter_base="cobblestone", planter_band="spruce_planks", planter_rim="spruce_slab[type=bottom]",
        soil="grass_block[snowy=false]", flowers="poppy*2,dandelion*2,oxeye_daisy*2,short_grass*5",
        centre_plant="flowering_azalea",
    ),
}


def get_street_style(name: str | StreetStyle) -> StreetStyle:
    if isinstance(name, StreetStyle):
        return name
    if name not in STREET_STYLES:
        raise ValueError(f"Unknown street style {name!r}. Street styles: {', '.join(STREET_STYLES)}")
    return STREET_STYLES[name]


# ------------------------------------------------------------------ project styles from JSON
def load_styles(path: str | Path) -> list[str]:
    """Add the styles in a JSON file to STYLES / STREET_STYLES and return their names. Format:

        {"house_styles":  {"my_house":  {"base": "spruce", "description": "...", "log": "birch_log"}},
         "street_styles": {"my_street": {"base": "quartz_copper", "description": "...", "inlay": null}}}

    "base" (optional) is an existing style whose blocks the new one starts from; give only what differs.
    Without a base every field of the style is needed. Lists (lamp_shaft) are written as JSON arrays."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    added = []
    for key, registry, cls in (("house_styles", STYLES, Style), ("street_styles", STREET_STYLES, StreetStyle)):
        known = {f.name for f in fields(cls)}
        for name, spec in (data.get(key) or {}).items():
            spec = dict(spec)
            base = spec.pop("base", None)
            unknown = set(spec) - known
            if unknown:
                raise ValueError(f"{path}: {key}.{name}: unknown fields {sorted(unknown)}")
            if "lamp_shaft" in spec:
                spec["lamp_shaft"] = tuple(spec["lamp_shaft"])
            spec["name"] = name
            if base is not None:
                if base not in registry:
                    raise ValueError(f"{path}: {key}.{name}: unknown base {base!r}")
                registry[name] = replace(registry[base], **spec)
            else:
                registry[name] = cls(**spec)
            added.append(name)
    return added


for _path in filter(None, os.environ.get("CUBEMASON_STYLES", "").split(os.pathsep)):
    load_styles(_path)
