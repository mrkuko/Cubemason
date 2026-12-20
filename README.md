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

A building plan (see [Buildings from a plan](#buildings-from-a-plan)), from a JSON file
`{"style": "dark_oak", "masses": [...]}`:

```bash
python examples/preview_plan.py PLAN.json OUT_DIR
```

## Tools

| Tool | Description |
|---|---|
| `house` | A complete house: foundation, stone ground floor, timber upper floors (overhanging the long sides), gable roof, windows, door, chimney, furniture and ladders. Returns the positions of every element. |
| `building` | A building of several masses from a plan: an L or T shape, a house with a wing, a lean-to shed. See below. |
| `list_styles` | The available styles. |
| `foundation` | Stone plinth flush with the walls, floor inside. |
| `storey` | Walls of one storey, `timber` (posts every 4 blocks, infill) or `stone` (timber corners), with the beam ring on top. |
| `roof` | Gable roof: 45° stairs, eaves overhang, darker doubled verge at the ends, ridge beam with cap, gable triangles with a centre post and attic windows. |
| `window` | Glass panes joined to the wall, open shutters flat against the wall, a sill. |
| `door` | Door with log frame, stair hood, hanging lantern and path. |
| `chimney` | Outside chimney, 3 wide at the base, stepping in to a 1-wide stack topped with a smoking campfire. |
| `furnish` | `living` (furnace, crafting table, barrels, table and chairs) or `bedroom` (bed, chest, bookshelf), plus a lantern. |

**Coordinates:** x = east, y = up, z = south. Walls are given as a box `x1..x2 / z1..z2` (their outside
faces). A storey stands on `floor_y`; its walls occupy `floor_y+1 .. floor_y+3` and its beam ring is at
`floor_y+4`.

### Buildings from a plan

`house` always builds one rectangle. `building` takes a **plan**: a list of masses (blocks of building), the
first standing on its own and each later one attached to a side of an earlier one, sharing that wall. The AI
designs (which masses, how big, how tall, which roof); Cubemason builds every mass properly, lowest first so
taller ones close the joins, cuts doorways between masses and adds windows, doors, a chimney, ladders and
furniture only where nothing is in the way.

```json
[{"id": "main", "width": 11, "depth": 7, "storeys": 2},
 {"id": "wing", "attach_to": "main", "side": "south", "align": "end", "width": 5, "depth": 6},
 {"id": "shed", "attach_to": "main", "side": "west", "width": 4, "depth": 5, "roof": "lean_to"}]
```

Each mass takes a size, storeys, `roof` (`gable` or `lean_to`), `walls`, `jetty`, and optionally a `door`,
`chimney` and `rooms`; the full list with defaults is `MASS_FIELDS` in [cubemason/plan.py](cubemason/plan.py)
and the tool's description. The result includes **notes** on anything that will look rough (a wing whose roof
reaches its host's eaves, an even span under a gable): the AI reads them, changes the plan and calls
`building` again.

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

House styles (`house` and its parts):

| Style | Look |
|---|---|
| `spruce` | Dark spruce frame, white infill, stone ground floor, spruce roof with dark oak trim |
| `oak` | Light oak frame, white infill, oak roof with spruce trim |
| `dark_oak` | Black-and-white Tudor |
| `stone` | Stone ground floor, upper floors framed in spruce with stone infill, spruce roof |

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

## Project layout

| Path | Contents |
|---|---|
| `cubemason/core.py` | Block placement and weighted mixes, directions, wall cells, post spacing |
| `cubemason/styles.py` | House and street styles; loading project styles from JSON |
| `cubemason/parts.py` | Building parts |
| `cubemason/house.py` | `build_house`: the parts assembled into a house |
| `cubemason/plan.py` | `build_plan`: a building from a plan of masses |
| `cubemason/geometry.py` | Hexagons, circles, lines, and each cell's distance from an area's edge |
| `cubemason/streets.py` | Streets, junctions, dead ends, lamps and planters |
| `cubemason/tools.py` | The parts exposed as tools |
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

- Buildings beyond the timber house: flat-roofed and polygonal footprints, window bands, balconies
- More roof shapes: hipped, cross-gabled (wings as tall as their host), dormers
- More masses for plans: towers, porches
- `house` as a one-mass plan
- More room types
