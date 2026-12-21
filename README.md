# Cubemason

Building parts for Minecraft structures: a storey with its timber frame, a roof with its trim, a window with
shutters and sill, a framed door with a hood, an outside chimney, furniture, and `house`, which combines them
into a finished house in one call. The caller (an AI assistant or a script) decides **what** and **where**;
the parts handle **how** it looks.

Use it three ways: **Cubemason Studio**, its own local web app (build from a form with no AI, or ask an AI;
preview; save into your project), as an **MCP server** for Claude Code or OpenCode, or from **Python**.

Cubemason is built on [minecraft-structure-mcp](https://github.com/WebitroHQ/minecraft-structure-mcp), which
holds the structure in memory, saves `.nbt` / `.schem` files and renders with the game's own textures.
Cubemason uses it as a library and registers its parts alongside that project's tools without modifying it.

```
 Cubemason Studio (browser)      Claude Code / OpenCode (MCP)      your Python script
   Build form │  AI chat │                 │                              │
              ▼          ▼                 ▼                              ▼
 cubemason       building parts and their design: house, storey, roof, window, door, chimney, furnish
        │ places blocks through
        ▼
 minecraft-structure-mcp   structures in memory, .nbt/.schem files, renders, the AI's tool loop
```

## Motivation

A small local model placing blocks one at a time tends to build boxes: it follows instructions but has no
sense of design. Measured on the same request (a simple medieval house) with Qwen4-35B-A3B on an RTX 5070 Ti:

| | Block-by-block (Studio's built-in tools) | With Cubemason |
|---|---|---|
| Time | 6.5 min | 23 s |
| Tokens | 681k | 60k |
| Result | a box with a striped roof and a floating chimney | a finished two-storey house |

## Installation

Requires Python 3.11+. Rendering needs a Minecraft client jar, which is found automatically in
`.minecraft/versions` or the Fabric Loom cache; set `MC_CLIENT_JAR` to point to one explicitly.

```bash
git clone <this repository> cubemason
cd cubemason
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install git+https://github.com/WebitroHQ/minecraft-structure-mcp
pip install -e ".[dev]"
python -m pytest -q
```

## Usage

### Cubemason Studio

A local web app (127.0.0.1 only):

```bash
export MCSTRUCT_WORKSPACE=/path/to/structures   # where Save to project writes, and Open… lists
cubemason-studio                                # http://127.0.0.1:8790   (--port, --no-browser)
```

- **Build tab, no AI:** pick what to build (a house, or a street, junction, dead end, lamp or planter) and
  its options and style. *Build* makes it at once (a few milliseconds); *New variant* builds it again
  with another seed.
- **Building (plan) in the Build tab:** a plan editor for your own designs: a card per mass (size, storeys,
  style, walls, roof, door, chimney, rooms per storey, what it is attached to) and per yard feature (field,
  pen, well, ...). Start from a preset, or press *From open* to load the plan of the open building, also
  one the AI made, and change it by hand. *Plan as JSON* copies the plan or takes one pasted in.
- **Blueprint mode** (a switch in the header and beside the Build button, off by default): prompt or plan →
  **blueprint** → you approve → 3D, for every kind: plans, houses (with their plot) and street pieces. Street
  pieces show their ground by role (kerb, channel, lights, paving, inlay, ring, centre): paint it by clicking
  or dragging, and move, add or delete lamps and planters. A plan is laid out as a blueprint, drawn floor by floor in blue and white: the site (footprints, roofs,
  yard, paths) and every floor (walls, windows, doors with their swing, partitions, rooms with their sizes,
  furniture, ladders). Drag buildings (and their edges, to resize), yard features, windows and doors along the
  walls, partitions, room labels and furniture; add anything from *+ Add*; *R* turns a piece, *Del* removes
  it, *Ctrl+Z* undoes. *Build 3D* builds exactly the blueprint. With the mode on, the AI proposes a design
  with `propose_building` instead of building it: it opens as a blueprint to *Approve & build*, change, or
  *Regenerate* with what to change. Off, everything is built straight away, as before.
- **AI tab:** describe a building, or ask for changes to the one that is open, including one made in the
  Build tab (the AI is told how it was built). Requests can be short:
  `Build medieval_bakery: one storey, 9 x 7, oak style. Save it.` or `Move the chimney to the west side.`
  The AI changes what `house` has an option for by rebuilding with that option, and adds the rest with the
  parts. Settings: a local model through llama.cpp (default `http://127.0.0.1:8080/v1`), Ollama, LM Studio,
  Claude or any OpenAI-compatible server; stored in `~/.cubemason/studio.json`.
- **Preview:** four corners, a cut at any height. **Save to project** writes `.nbt` and `.schem` into the
  workspace; **Open…** loads a saved one.

The AI's tool loop and the model connections come from minecraft-structure-mcp; the page, the server, the
AI's instructions and the Build panel are Cubemason's.

### MCP server

For Claude Code, OpenCode or any other MCP client. Exposes all base tools plus the parts.

```bash
claude mcp add cubemason -- /path/to/cubemason/.venv/bin/cubemason
```

On Windows the executable is `.venv\Scripts\cubemason.exe`.

### Python

For generator scripts and batches of variants:

```python
from cubemason.house import build_house

s, info = build_house("medieval_house_a", width=9, depth=7, storeys=2, style="dark_oak", seed=3)
s.save("medieval_house_a.nbt")
```

### Preview

Renders a house from two sides plus a cut through each floor, in a single image:

```bash
python examples/preview.py OUT_DIR 9 7 2 dark_oak 3   # width depth storeys style seed
```

A building plan (see [Buildings from a plan](#buildings-from-a-plan)): a preset by name, or a JSON file
`{"style": "dark_oak", "masses": [...], "features": [...]}`:

```bash
python examples/preview_plan.py farm OUT_DIR
python examples/preview_plan.py PLAN.json OUT_DIR
```

## Tools

| Tool | Description |
|---|---|
| `house` | A complete house: foundation, stone ground floor, timber upper floors (overhanging the long sides), gable roof, windows, door, chimney, furniture and ladders. Optionally on a plot of a given size (see below). Returns the positions of every element. |
| `building` | Any building, farm or yard from a plan: masses with their walls, roofs and rooms, and features round them (fields, pens, a well...). See below. |
| `list_presets` | Ready plans (farm, bakery, smithy, town house, tavern, villa, desert house, log cabin, cottage), each with its full plan to copy and change. |
| `list_styles` | Everything a design can use: house styles, wall kinds, roof shapes, room types, yard features, street styles. |
| `foundation` | Stone plinth flush with the walls, floor inside. |
| `storey` | Walls of one storey of any wall kind (`timber`, `stone`, `log`, `plaster`, `brick`), with the beam ring on top. |
| `roof` | Gable roof: 45° stairs, eaves overhang, darker doubled verge at the ends, ridge beam with cap, gable triangles with a centre post and attic windows. |
| `window` | Glass panes joined to the wall, open shutters flat against the wall, a sill. |
| `door` | Door with log frame, stair hood, hanging lantern and path. |
| `chimney` | Outside chimney, 3 wide at the base, stepping in to a 1-wide stack topped with a smoking campfire. |
| `furnish` | Furniture for a room of any room type (living, bedroom, kitchen, bakery, shop, storage, workshop, library, dining, tavern, barn, stable), plus a lantern. |

**Plots:** `house` takes `plot_width` x `plot_depth`, the size of the whole structure, and `anchor`, where
the house stands on it: `front` (by the south edge), `centre` or `back`, always centred east-west. The path
runs from the door to the plot's south edge. With `front` the door stays in the same place for any house
size or number of storeys (keep the width odd), so differently sized houses on one plot size line up, e.g.
as stages of a building that grows. A plot too small is refused with the smallest size that fits.

**Coordinates:** x = east, y = up, z = south. Walls are given as a box `x1..x2 / z1..z2` (their outside
faces). A storey stands on `floor_y`; its walls occupy `floor_y+1 .. floor_y+3` and its beam ring is at
`floor_y+4`.

### Buildings from a plan

`house` always builds one rectangle. `building` takes a **plan**, and the AI designs it:

- **masses** (blocks of building): the first stands on its own, each later one is attached to a side of an
  earlier one (sharing that wall) or stands apart. Each has a size, storeys, a style, a wall kind per storey
  (`timber`, `stone`, `log`, `plaster`, `brick`, or `stone_then_timber`...), a roof (`gable`, `hipped`, `flat`
  with a parapet, `lean_to`, `mansard`, `gambrel`, `dome`, `tent`), a **detail** level, doors (1 or 2 wide), a
  chimney, and **rooms**: per storey a room type, or a list of room types to divide that floor into with
  partition walls and doorways.
- **features** round the masses: `field` (farmland, irrigation, crops, a scarecrow), `pen` (fence, gate, hay,
  water), `well`, `haystack`, `woodpile`, `garden`, placed beside a mass or another feature.

```json
{"style": "dark_oak",
 "masses": [{"id": "bakery", "width": 11, "depth": 7, "storeys": 2, "door_width": 2,
             "rooms": [["shop", "bakery"], ["bedroom", "living"]]},
            {"id": "store", "attach_to": "bakery", "side": "west", "width": 5, "depth": 5, "roof": "lean_to",
             "rooms": ["storage"]}],
 "features": [{"type": "woodpile", "attach_to": "bakery", "side": "north", "width": 5, "depth": 2}]}
```

Cubemason does the craft: masses lowest first so taller ones close the joins, doorways between masses,
windows, doors and chimneys only where nothing is in the way, ladders, and furniture laid out per room type.
Styles, wall kinds and roofs mix freely (a brick house beside a timber barn, a flat-roofed wing on a hipped
villa). The full field lists are `MASS_FIELDS` and `FEATURE_FIELDS` in [cubemason/plan.py](cubemason/plan.py)
and the tool's description.

The result includes **notes** on anything that will look rough (a wing whose roof reaches its host's eaves, an
even span under a gable, a path running into a field): the AI reads them, changes the plan and calls
`building` again.

**Presets** ([cubemason/presets.py](cubemason/presets.py)) are ready plans: `farm`, `bakery`, `smithy`,
`townhouse`, `tavern`, `villa`, `desert_house`, `log_cabin`, `cottage`. `building(preset="farm")` builds one
as it is; `list_presets("farm")` returns its plan for the AI to change (sizes, style, rooms, more fields).

**Room types** ([cubemason/rooms.py](cubemason/rooms.py)) are data: a list of items with where they go
(`wall`, `corner`, `bed`, `table`, `long_table`, `counter`, `rug`). A new room type is a few lines.

### Shaped buildings in blueprints

A plan is laid out as a **blueprint** (the format is at the top of
[cubemason/construct.py](cubemason/construct.py)), and Studio's blueprint mode edits it before it is built. A
blueprint building can be more than a box:

- **shape** `hex`, `octagon` or `round`, fitted into its box: moving and resizing the box moves and resizes
  the shape. Its walls follow the faces of the outline: a slanted face steps like a staircase and still takes
  pilasters and windows ([cubemason/footprint.py](cubemason/footprint.py));
- **storey_height** (the default 4 is three blocks of room), **setback** (upper storeys pulled in from some
  sides; the roof left open becomes a railed terrace, planted with `terraces: "garden"`), a **plinth** of
  stepped rings, **fins** at the ends;
- the `panel` wall kind (the infill between slim pilasters), open **entrances** (`"leaf": false`, up to 5 wide
  and as tall as the storey), windows up to 5 wide, taller than a storey or with their own **glass**;
- per upper floor, **balconies** (open at the front for a landing) and **voids** (an atrium through the floor,
  railed round);
- a flat roof with a **garden** or a crown with a **spire**.

Styles have optional blocks for these: `railing`, `accent`, `glow` and `finial`.

### Depth, ornament and roofs

Walls are not left flat: after a building is built, a detail pass ([cubemason/ornament.py](cubemason/ornament.py))
adds what stands out of them, in the style's `trim`, only into empty space and never in front of a door:

| `detail` | What stands out |
|---|---|
| `plain` | nothing |
| `simple` (default) | a sloped plinth at the foot of the walls, a ledge at every floor line, a sill and a drip hood on every window, a cornice under the roof's edge |
| `rich` | the above, windows framed past their sides, a corbel table under the cornice, pilasters standing out of stone, plaster, brick and panel walls, piers round the corners (in the style's `pier`) |

It is set per building in a blueprint or a plan (`"detail": "rich"`), or for a style. Roofs: besides `gable`,
`hipped`, `flat` and `lean_to`, a **mansard** (steep sides, a low hipped top), a **gambrel** (a barn roof with
closed gable ends), a **dome** and a **tent** (a steep pyramid for towers), drawn from a height map over the
footprint, so `mansard`, `dome` and `tent` also fit hex, octagon and round buildings. A flat roof's `parapet`
is `true` (solid), `"balustrade"`, `"crenellated"` or `false`.

### Staged design (in progress)

A building can also be **designed in stages** with a steering program that leads the AI (or a person, or
nobody) through brief, massing, structure and later floors, doors, windows and furniture, and stops for
the person's approval in between. The AI never places blocks: it makes decisions (a face, a segment, a
room) and the program works out the geometry, checks it (does every wall stand on something? does every
arch fit?) and says what to do next. The design is in
[docs/design-staged-building.md](docs/design-staged-building.md); the code in
[cubemason/design/](cubemason/design/). In Studio: the AI tab's **Staged design** switch. So far: the
massing (any shape, storeys, setbacks and jetties), the structure (walls, frames or piers, arcades with
round, pointed, segmental or flat arches, beams, roofs), rooms with stairs, ladders and chimneys, the
entrance, doors and windows, and furniture with lamps that leave no floor dark, with approvals A to D.
Nested parts, the plot, balconies and terraces come next.

### Streets and street furniture

Finished pieces made to be joined end to end, e.g. as the street pieces of a jigsaw village: the ground is
one layer at y=0 (walked on at y=1), streets enter and leave in the middle of a piece's edges with no kerb
across an opening, and every piece returns its openings (side, middle cell, width).

| Tool | Piece |
|---|---|
| `street` | Straight street, odd width 3-15, length 3-32, running north-south: kerbs, channels with lights in pairs every few blocks, paving, inlay dashes down the middle. |
| `junction` | Plaza where streets meet: 2-4 exits (`nesw` crossing, `esw` T, `ns` widening), shape `hex`, `circle` or `square`, radius 5-13. Kerbed and lit like the streets, an inlaid outline inside, a ring with a light at the centre. |
| `street_end` | Dead end: the street ends in a hexagonal turning place with a raised planter, a lamp or nothing. |
| `lamp` | Street lamp: foot, shaft, a head with lanterns hanging from arms either side, cap, top. |
| `planter` | Raised hexagonal planter: base, two-course rim, soil, flowers, a plant in the middle. |

`examples/preview_streets.py OUT_DIR [style]` renders all of them in one image.

## Styles

House styles (`house`, `building` and the parts). A style decides the blocks *and* the construction: the
wall kind of the ground and upper floors, the default roof, corner blocks and floor bands, and how much
ornament stands out of the walls (`trim`, `pier`, `detail`).

| Style | Look | Walls | Roof |
|---|---|---|---|
| `spruce` | Dark spruce frame, white infill, spruce roof with dark oak trim | stone / timber | gable |
| `oak` | Light oak frame, white infill, oak roof with spruce trim | stone / timber | gable |
| `dark_oak` | Black-and-white Tudor | stone / timber | gable |
| `stone` | Stone cottage with spruce corner posts | stone / stone | gable |
| `log_cabin` | Spruce logs crossed at the corners | log / log | gable |
| `brick` | Brick town house with stone quoins, dark slate roof | brick / brick | hipped |
| `desert` | Smooth sandstone, parapets, jungle wood | plaster / plaster | flat |
| `mediterranean` | White plaster, stripped oak beams, red tiles, teal shutters | plaster / plaster | hipped |
| `barn` | Plank walls between spruce posts | timber / timber | gable |

Street styles (`street`, `junction`, `street_end`, `lamp`, `planter`):

| Style | Look |
|---|---|
| `quartz_copper` | Clean and modern: calcite kerbs, dark channels with sea lanterns in the ground, stone paving with copper inlays, white quartz lamps with copper heads |
| `cobble` | Old town: stone-brick kerbs, cobbled paving, wooden lamp posts with hanging lanterns, wooden planters |

### Your own styles

A project can add styles without changing Cubemason: write them in a JSON file and point the
`CUBEMASON_STYLES` environment variable at it (several files: separated like `PATH`), or call
`cubemason.styles.load_styles(path)` from Python. They then appear everywhere: in the tools, in
`list_styles`, and in Cubemason Studio's Build tab.

```json
{
  "street_styles": {
    "harbour": {"base": "cobble", "description": "harbour quay: dark planks, no planters",
                "paving": "spruce_planks*3,dark_oak_planks*2", "channel": "stripped_spruce_log[axis=z]"}
  },
  "house_styles": {
    "birch": {"base": "oak", "description": "pale birch frame", "log": "birch_log", "roof": "birch"}
  }
}
```

`base` is an existing style to start from; give only the blocks that differ. Every field is listed in
[cubemason/styles.py](cubemason/styles.py) (`Style`, `StreetStyle`); a field set to `null` is left out
(e.g. `"channel_light": null` for no lights in the ground).

## Plugins

Styles change the blocks. When a project needs buildings of its own (a culture's houses, a faction's
towers), it adds them as a **plugin**: a Python module or package that lives in the project, not in
Cubemason. A plugin can add:

- **tools** for the AI, offered by the MCP server and in Studio next to Cubemason's own;
- **kinds** for Studio's Build panel, with a form made from the fields the plugin declares;
- **styles**, from a JSON file next to the plugin;
- **furniture** pieces that blueprints can place;
- **instructions**: what the AI is told about the project's buildings.

A plugin's buildings should be **blueprints**: the plugin decides the layout (buildings, shapes, storeys,
openings, balconies, furniture) and Cubemason's `construct()` builds it. Studio's blueprint mode then shows the
layout floor by floor, lets you move and change things, and builds the result.

```python
# my_project/cubemason_plugin/__init__.py
from cubemason.plugins import build_blueprint


def tower_blueprint(height: int = 3, seed: int = 0) -> dict:
    return {"style": "my_stone", "seed": seed,
            "buildings": [{"id": "t", "box": [0, 0, 8, 8], "shape": "octagon", "storeys": height,
                           "roof": {"shape": "flat", "spire": 1}}],
            "floors": [{"index": 0, "openings": [{"kind": "door", "building": "t", "x": 4, "z": 8}],
                        "furniture": [{"building": "t", "type": "brazier", "x": 4, "z": 4}]}]}


def watchtower(name: str = "watchtower", height: int = 3, seed: int = 0) -> str:
    """An octagonal watchtower as a new structure, `height` storeys."""   # the AI reads this
    return build_blueprint(name, tower_blueprint(height, seed))           # built by construct(), returns JSON


def register(cm):
    cm.styles("my_styles.json")                     # relative to the plugin's folder
    cm.furniture("brazier", "a lit brazier", [(0, 0, 0, "campfire[lit=true,facing=south]")])
    cm.tool(watchtower)
    cm.kind("watchtower", watchtower, {"height": (int, 3, [1, 2, 3, 4], "storeys"), "seed": int},
            group="My project", blueprint=tower_blueprint)
    cm.instructions("For a watchtower use `watchtower`.")
```

For something that is not a building (a statue, a fountain), a tool can also place blocks itself and return
`cubemason.plugins.piece(name, structure, info)`; such a kind has no blueprint.

A plugin is named by the path of its package folder or `.py` file, or by a module name. Cubemason loads it
from any of these:

| Where | How |
|---|---|
| Command line | `cubemason-studio --plugin PATH`, `cubemason --plugin PATH` (repeat for several) |
| Studio's Settings | **Plugins**: add or remove a path; saved in `~/.cubemason/studio.json`, loaded at the next start |
| Environment | `CUBEMASON_PLUGINS`, several separated like `PATH` |
| Installed packages | an entry point in the group `cubemason.plugins` |
| A script | `cubemason.plugins.load_plugins([path])` |

Studio's Settings show every loaded plugin, where it was named and what it adds. A plugin that fails to
load is listed there with its error, and Studio starts without it. The MCP server stops with an error that
names the plugin.

A kind's fields are `name: type` or `name: (type, default, choices, help)`.

## Project layout

| Path | Contents |
|---|---|
| `cubemason/core.py` | Block placement and weighted mixes, directions, wall cells, post spacing |
| `cubemason/styles.py` | House and street styles; loading project styles from JSON |
| `cubemason/parts.py` | Building parts |
| `cubemason/house.py` | `build_house`: the parts assembled into a house |
| `cubemason/plan.py` | A plan of masses and features laid out as a blueprint (`plan_to_blueprint`); `build_plan` = that, then construct |
| `cubemason/construct.py` | A blueprint built in 3D, exactly as it is (invalid parts left out with a note) |
| `cubemason/furniture.py` | Furniture pieces: their blocks from an anchor cell and a facing |
| `cubemason/rooms.py` | Room types and how a room is furnished |
| `cubemason/yard.py` | Fields, pens, wells, haystacks, woodpiles, gardens |
| `cubemason/presets.py` | Ready plans: farm, bakery, smithy, town house, ... |
| `cubemason/footprint.py` | Shaped footprints: hexagons, octagons, round; their faces, corners and where openings go |
| `cubemason/geometry.py` | Hexagons, circles, lines, and each cell's distance from an area's edge |
| `cubemason/streets.py` | Streets, junctions, dead ends, lamps and planters |
| `cubemason/tools.py` | The parts exposed as tools |
| `cubemason/plugins.py` | Loading project plugins: their tools, Build panel kinds, styles and instructions |
| `cubemason/server.py` | MCP server: base tools plus parts |
| `cubemason/studio/app.py` | Cubemason Studio: web server, Build panel, save / open |
| `cubemason/studio/agent.py` | The AI's instructions and tools in Studio |
| `cubemason/studio/static/index.html` | The page |
| `examples/preview.py`, `examples/preview_streets.py`, `examples/preview_plan.py` | Preview renders |
| `tests/` | Builds every style, size and piece; street pieces join cleanly; styles load from JSON; every block exists in the game (needs a client jar); the door; the MCP server; Studio over HTTP |

### Compatibility note

`studio/agent.py` gives the AI its tools by wrapping a lookup function and extending a list in
`mcstructure_mcp.studio.tools`, and reuses its `Agent` class. If a future release of minecraft-structure-mcp
renames these, the tests fail and `studio/agent.py` needs updating.

## License notes

Parts of Cubemason Studio's page and request handling are adapted from minecraft-structure-mcp's Structure
Studio (MIT); its license text is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Roadmap

- Cross-gabled joins (wings as tall as their host), dormers, steeper roofs
- More masses for plans: towers, porches, balconies; polygonal footprints
- Animals in pens (entities), signs over shops
- Terrain: building on a slope
- `house` as a one-mass plan; a plan editor in the Studio Build panel
