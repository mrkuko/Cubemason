"""Cubemason's tools: the building parts as functions an AI assistant can call by name. They work on the same
open structures as minecraft-structure-mcp's tools (new_structure, render, save_structure...), so both sets
can be mixed in one build. Each part call can be undone with the base `undo`; `house` starts a new structure
and cannot be undone."""
from __future__ import annotations

import json
from typing import Literal

from mcstructure_mcp import server as base
from mcstructure_mcp.structure import DATA_VERSIONS

from . import parts, streets
from .core import Canvas
from .house import build_house
from .plan import FEATURE_FIELDS, MASS_FIELDS, build_plan, plan_to_blueprint
from .presets import PRESETS
from .rooms import ROOMS
from . import yard
from .styles import ROOF_SHAPES, STREET_STYLES, STYLES, WALL_KINDS, get_style

Side = Literal["north", "east", "south", "west"]
# Built from the registries so a style or version added there (or loaded from CUBEMASON_STYLES) shows up in
# the tool schemas.
StyleName = Literal[tuple(STYLES)]  # type: ignore[valid-type]
StreetStyleName = Literal[tuple(STREET_STYLES)]  # type: ignore[valid-type]
McVersion = Literal[tuple(DATA_VERSIONS)]  # type: ignore[valid-type]
WallKind = Literal[tuple(WALL_KINDS)]  # type: ignore[valid-type]
RoomName = Literal[tuple(ROOMS)]  # type: ignore[valid-type]
PresetName = Literal[tuple(PRESETS)]  # type: ignore[valid-type]


def refresh_types() -> None:
    """Rebuild the style choices from the registries, after a plugin added styles. Annotations here are
    strings, resolved when a schema is made, so the tools offer the new names from then on."""
    global StyleName, StreetStyleName
    StyleName = Literal[tuple(STYLES)]  # type: ignore[valid-type]
    StreetStyleName = Literal[tuple(STREET_STYLES)]  # type: ignore[valid-type]


def _canvas(name: str, seed: int) -> Canvas:
    s = base.get(name)
    s.snapshot()
    return Canvas(s, seed)


def list_styles() -> str:
    """Everything a design can be made of: house styles (with their walls and roof), wall kinds, roof shapes,
    room types, yard features, and street styles (for street, junction, street_end, lamp, planter)."""
    return "\n".join(
        ["House styles:"] + [f"  {n}: {s.description} (walls {s.ground_walls}/{s.upper_walls}, roof "
                             f"{s.roof_shape})" for n, s in STYLES.items()] +
        ["Wall kinds (a mass's walls):"] + [f"  {n}: {d}" for n, d in WALL_KINDS.items()] +
        ["Roofs: " + ", ".join(ROOF_SHAPES)] +
        ["Room types (a mass's rooms):"] + [f"  {n}: {r['description']}" for n, r in ROOMS.items()] +
        ["Yard features (building's features):"] + [f"  {n}: {f[2]} (default {f[0]} x {f[1]})"
                                                    for n, f in yard.FEATURES.items()] +
        ["Street styles:"] + [f"  {n}: {s.description}" for n, s in STREET_STYLES.items()])


def house(name: str, width: int = 9, depth: int = 7, storeys: int = 2, style: StyleName = "spruce",
          ridge: Literal["auto", "x", "z"] = "auto", jetty: bool = True,
          chimney: Literal["auto", "north", "east", "south", "west", "none"] = "auto", seed: int = 0,
          minecraft_version: McVersion = "26.3", plot_width: int = 0, plot_depth: int = 0,
          anchor: Literal["front", "centre", "back"] = "front") -> str:
    """Build a complete medieval house in one call, as a new structure `name` (an open structure of that
    name is replaced and cannot be brought back with undo: use a new name to keep it): stone foundation and ground floor, timber-framed upper floors, gable roof with trim and ridge, windows with
    shutters and sills, a framed front door with a hood, lantern and path, an outside chimney, furniture and
    ladders. width = x size of the ground floor walls (the front, with the door, faces south), depth = z,
    each 5-15. storeys 1-3. ridge: the direction the roof ridge runs ("auto" = along the longer side; "z" with
    a narrow house turns the gable to the street). jetty: upper floors overhang by one block on the long
    sides. chimney: which wall it stands against ("auto" = a gable end). seed: varies the block mixes.
    plot_width x plot_depth: the size of the whole structure, the house's plot (0 = just big enough); anchor:
    where the house stands on it, "front" (by the south edge, so the door stays in the same place for any
    house size), "centre" or "back"; the path runs from the door to the plot's south edge. A plot too small
    is refused with the smallest size that fits.
    Returns where everything went (walls, floor heights, door, windows, ridge), for changes afterwards."""
    width, depth = max(5, min(15, width)), max(5, min(15, depth))
    plot = (plot_width, plot_depth) if plot_width or plot_depth else None
    if plot and not (plot_width and plot_depth):
        raise ValueError("Give both plot_width and plot_depth, or neither.")
    s, info = build_house(name, width, depth, storeys, style, ridge, jetty, chimney, seed, minecraft_version,
                          plot, anchor)
    BLUEPRINTS[name] = info.pop("blueprint")
    if name in base.STRUCTURES:
        info["notes"].append(f"replaced the previous structure '{name}' (not undoable)")
    base.STRUCTURES[name] = s
    return json.dumps(info)


#: The plan each structure was last built from with `building`, so it can be shown and changed (Studio's
#: plan editor loads it, also for buildings the AI made).
PLANS: dict[str, dict] = {}
#: The blueprint each structure was built from (with `building`, or approved in Studio's blueprint mode).
BLUEPRINTS: dict[str, dict] = {}


def building(name: str, masses: list[dict] | None = None, features: list[dict] | None = None,
             preset: PresetName | None = None, style: StyleName | None = None, chimney: bool = True,
             seed: int = 0, minecraft_version: McVersion = "26.3") -> str:
    # The docstring is set below from plan.MASS_FIELDS / FEATURE_FIELDS, so what it lists is what is accepted.
    if preset:
        p = PRESETS[preset]
        masses = masses or p["masses"]
        features = p["features"] if features is None else features
        style = style or p["style"]
    if not masses:
        raise ValueError("Give masses (a plan), or a preset (list_presets).")
    s, info = build_plan(name, masses, style or "spruce", chimney, seed, minecraft_version, features)
    if name in base.STRUCTURES:
        info["notes"].append(f"replaced the previous structure '{name}' (not undoable)")
    base.STRUCTURES[name] = s
    PLANS[name] = {"style": style or "spruce", "masses": masses, "features": features or [], "seed": seed,
                   "chimney": chimney}
    BLUEPRINTS[name] = info.pop("blueprint")
    return json.dumps(info)


def _fields(fields: dict) -> str:
    return "\n".join(f"  {k} (default {v[0]}): {v[1]}" for k, v in fields.items())


building.__doc__ = """Build any building, or a whole farm or yard, from a plan, as a new structure `name` (an open
structure of that name is replaced, not undoable). You design: the masses (blocks of building: size, storeys,
walls, roof, rooms), how they attach, and the features round them (fields, pens, a well...). It builds
everything properly: masses lowest first so taller ones close the joins, doorways between masses, floors
divided into rooms with partition walls, furniture per room type, windows, doors, chimneys and ladders where
nothing is in the way. preset: start from a ready plan (list_presets shows them with their full plan to copy
and change); masses / features given with a preset replace the preset's. style: the building's style
(list_styles; it also decides walls and roof unless a mass says otherwise), each mass can have its own.
masses: a list of objects, the first standing on its own, each later one attached to an earlier one, sharing
that wall (its size counts the shared wall), or standing apart at x, z. Mass fields, all optional:
""" + _fields(MASS_FIELDS) + """
features: a list of objects next to a mass or an earlier feature. Feature fields:
""" + _fields(FEATURE_FIELDS) + """
Example: masses [{"id": "main", "width": 11, "depth": 7, "storeys": 2, "rooms": [["shop", "bakery"], "bedroom"]},
                 {"id": "shed", "attach_to": "main", "side": "west", "width": 5, "depth": 5, "roof": "lean_to"}],
         features [{"type": "field", "attach_to": "main", "side": "east", "width": 9, "depth": 9, "crop": "wheat"}]
Mix styles, wall kinds and roofs freely: a stone ground floor with a timber top, a brick house with a timber
barn, a flat-roofed wing on a hipped house. Attached masses look best lower than their host. Returns every
mass's walls, floors and roof height, the rooms, doors, doorways, chimneys and features, and notes on anything
that will look rough: read the notes, change the plan and call building again with the same name."""


#: The latest design the AI proposed with propose_building, for Studio to show as a blueprint.
PROPOSAL: dict = {"id": 0}


def propose_building(name: str, masses: list[dict], features: list[dict] | None = None,
                     style: StyleName | None = None, seed: int = 0, note: str = "") -> str:
    """Propose a design instead of building it: the same plan as `building` takes (masses, features, style),
    checked and laid out, and shown to the user as a floor-by-floor blueprint they approve, change or send
    back for another design. Nothing is built. note: one or two lines on the idea, shown with it. Returns the
    layout's notes (fix what they point out with another proposal), then stop and let the user decide."""
    bp = plan_to_blueprint(masses, style or "spruce", True, seed, features)
    PROPOSAL.update(id=PROPOSAL["id"] + 1, name=name, note=note, blueprint=bp,
                    plan={"style": style or "spruce", "masses": masses, "features": features or [], "seed": seed})
    return json.dumps({"proposed": name, "buildings": len(bp["buildings"]), "floors": len(bp["floors"]),
                       "yard": len(bp["yard"]), "notes": bp["notes"],
                       "next": "Shown to the user as a blueprint. Stop here: they approve and build it, change it, "
                               "or ask you for another design."})


def list_presets(name: str = "") -> str:
    """Ready building plans (farm, bakery, smithy, town house, tavern, villa, desert house, log cabin,
    cottage). Without a name: what each is. With a name: its full plan (style, masses, features) as JSON, to
    build with building(preset=...) or to copy, change and pass to building(masses=..., features=...)."""
    if name:
        if name not in PRESETS:
            raise ValueError(f"Unknown preset {name!r}. Presets: {', '.join(PRESETS)}")
        return json.dumps(PRESETS[name])
    return "\n".join(f"{n}: {p['description']} (style {p['style']})" for n, p in PRESETS.items())


def foundation(name: str, x1: int, z1: int, x2: int, z2: int, y: int = 0, style: StyleName = "spruce",
               seed: int = 0) -> str:
    """A stone plinth under walls x1..x2 / z1..z2 at height y (flush with the walls), floor planks inside."""
    c = _canvas(name, seed)
    parts.foundation(c, x1, z1, x2, z2, y, get_style(style))
    return f"Foundation: {c.placed} blocks."


def storey(name: str, x1: int, z1: int, x2: int, z2: int, floor_y: int, height: int = 4,
           kind: WallKind = "timber", style: StyleName = "spruce", spacing: int = 4,
           own_floor: bool = True, seed: int = 0) -> str:
    """One storey with box x1..x2 / z1..z2 (the outside of its walls) standing on floor_y: walls from
    floor_y+1 to floor_y+height-1, and at floor_y+height a top ring (beams round the edge, planks inside:
    the ceiling and the next floor). kind: timber (posts every `spacing` blocks, the style's infill), stone,
    log, plaster or brick (see list_styles). own_floor: also lay its floor at floor_y (beams and planks;
    use False on a foundation). For an overhang, make an upper storey's box one bigger on that side and add
    corbels under it with set_blocks if wanted. The room inside is cleared to air."""
    c = _canvas(name, seed)
    info = parts.storey(c, x1, z1, x2, z2, floor_y, height, get_style(style), kind, spacing, own_floor)
    return f"Storey: walls y {info['walls'][0]}-{info['walls'][1]}, top ring y {info['top']}. " \
           f"Posts: " + json.dumps({k: v for k, v in info["posts"].items()})


def roof(name: str, x1: int, z1: int, x2: int, z2: int, y: int, ridge_axis: Literal["x", "z"],
         style: StyleName = "spruce", overhang: int = 1, gable_overhang: int = 1, seed: int = 0) -> str:
    """A finished gable roof over walls x1..x2 / z1..z2 (the outside of the top storey), starting at y = the
    height of those walls' top ring: 45 degree stairs, eaves `overhang` out, ends `gable_overhang` out with a
    darker doubled verge, a ridge beam with a cap, and the gable triangles filled (centre post, attic
    windows). Use an odd number of blocks across the slope for a clean ridge."""
    c = _canvas(name, seed)
    r = parts.roof(c, x1, z1, x2, z2, y, ridge_axis, get_style(style), overhang, gable_overhang)
    return f"Roof: ridge at y {r['ridge_y']}, {c.placed} blocks."


def window(name: str, x: int, y: int, z: int, outward: Side, style: StyleName = "spruce", width: int = 1,
           height: int = 2, shutters: bool = True, sill: bool = True) -> str:
    """A window in a wall: (x, y, z) = the lower-left glass block as seen from outside, in the wall itself;
    outward = the side the wall faces. Glass panes `width` wide and `height` tall, open shutters flat
    against the wall on both sides (they need the blocks just outside, left and right), a sill under it."""
    c = _canvas(name, 0)
    parts.window(c, x, y, z, outward, get_style(style), width, height, shutters, sill)
    return f"Window: {c.placed} blocks."


def door(name: str, x: int, y: int, z: int, outward: Side, style: StyleName = "spruce", frame: bool = True,
         hood: bool = True, lantern: bool = True, path: int = 3) -> str:
    """A front door in a wall at (x, y, z) (y = its lower half, the floor's walk level), opening inwards:
    log frame round it, a little stair hood over it outside with a hanging lantern, and `path` blocks of
    path leading away from it at y-1."""
    c = _canvas(name, 0)
    parts.door(c, x, y, z, outward, get_style(style), frame, hood, lantern, path)
    return f"Door: {c.placed} blocks."


def chimney(name: str, x: int, z: int, outward: Side, top_y: int, shoulder_y: int = 4, y0: int = 0,
            style: StyleName = "spruce", seed: int = 0) -> str:
    """An outside chimney against a wall: (x, z) = the cell just outside the wall where the stack rises,
    outward = the side of the house it stands on. 3 wide from y0 to shoulder_y, stepping in with stairs,
    then 1 wide up to top_y (2 above the roof ridge looks right) with a smoking campfire on top. It replaces
    any roof blocks it passes through."""
    c = _canvas(name, seed)
    parts.chimney(c, x, z, outward, y0, shoulder_y, top_y, get_style(style))
    return f"Chimney: {c.placed} blocks."


def furnish(name: str, x1: int, z1: int, x2: int, z2: int, floor_y: int,
            room: RoomName = "living", style: StyleName = "spruce", seed: int = 0) -> str:
    """Furnish a room: x1..x2 / z1..z2 = the free space inside its walls, floor at floor_y. room: a room type
    (list_styles: living, bedroom, kitchen, bakery, shop, storage, workshop, library, dining, tavern, barn,
    stable). A lantern hangs from the middle. Only empty positions are used, so walls and doors stay."""
    c = _canvas(name, seed)
    got = parts.furnish(c, x1, z1, x2, z2, floor_y, get_style(style), room)
    return "Furnished: " + (", ".join(got) or "nothing fitted")


# ------------------------------------------------------------------ streets and street furniture
def _new_piece(name: str, built) -> str:
    s, info = built
    BLUEPRINTS[name] = info.pop("blueprint")
    info["name"] = name
    info["blocks"] = len(s.blocks)
    info["notes"] = [f"replaced the previous structure '{name}' (not undoable)"] if name in base.STRUCTURES else []
    base.STRUCTURES[name] = s
    return json.dumps(info)


def street(name: str = "street", length: int = 15, width: int = 7, style: StreetStyleName = "quartz_copper",
           seed: int = 0, minecraft_version: McVersion = "26.3") -> str:
    """A finished straight street piece as a new structure, running north-south and open at both ends:
    `width` wide (odd, 3-15; x), `length` long (3-32; z). Kerbs, channels with lights in pairs every few
    blocks, paving, inlay dashes down the middle, as the street style has them (list_styles). The ground is
    one layer at y=0, walked on at y=1. Returns its openings (side, middle cell, width) for joining pieces."""
    return _new_piece(name, streets.build_street(name, length, width, style, minecraft_version, seed))


def junction(name: str = "junction", exits: str = "nesw", radius: int = 9,
             shape: Literal["hex", "circle", "square"] = "hex", width: int = 7,
             style: StreetStyleName = "quartz_copper", seed: int = 0, minecraft_version: McVersion = "26.3") -> str:
    """A finished plaza where streets meet, as a new structure: exits = the sides streets leave by, any 2-4 of
    n, e, s, w ("nesw" a crossing, "esw" a T, "ns" a widening). shape of the plaza, radius 5-13 (the piece is
    2*radius+3 square), width of the streets. Kerbed and lit like the streets, an inlaid outline inside, a
    ring with a light at the centre. Returns its openings and centre."""
    return _new_piece(name, streets.build_junction(name, exits, radius, shape, width, style, minecraft_version, seed))


def street_end(name: str = "street_end", feature: Literal["planter", "lamp", "none"] = "planter", width: int = 7,
               style: StreetStyleName = "quartz_copper", seed: int = 0, minecraft_version: McVersion = "26.3") -> str:
    """A finished dead end as a new structure: the street comes in from the north and ends in a hexagonal
    turning place with a raised planter, a lamp, or nothing in the middle. Returns its opening."""
    return _new_piece(name, streets.build_street_end(name, feature, width, style, minecraft_version, seed))


def lamp(name: str = "lamp", style: StreetStyleName = "quartz_copper", seed: int = 0,
         minecraft_version: McVersion = "26.3") -> str:
    """A street lamp as a small new structure (3 wide), to set beside a street: foot, shaft, a head with
    lanterns hanging from arms either side, cap, as the street style has them."""
    return _new_piece(name, streets.build_lamp(name, style, minecraft_version, seed))


def planter(name: str = "planter", radius: float = 2.6, style: StreetStyleName = "quartz_copper", seed: int = 0,
            minecraft_version: McVersion = "26.3") -> str:
    """A raised hexagonal planter as a new structure: base, a two-course rim, soil, flowers and a plant in the
    middle, as the street style has them. radius 2-5."""
    return _new_piece(name, streets.build_planter(name, radius, style, minecraft_version, seed))


#: Every Cubemason tool, in the order an assistant should meet them.
TOOLS = [house, building, list_presets, list_styles, foundation, storey, roof, window, door, chimney, furnish,
         street, junction, street_end, lamp, planter]
#: The ones that change blocks.
MUTATING = {"house", "building", "foundation", "storey", "roof", "window", "door", "chimney", "furnish",
            "street", "junction", "street_end", "lamp", "planter"}
