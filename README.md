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

- **Build tab, no AI:** name, size, storeys, style, roof direction, chimney, overhang, variant. *Build* makes
  the house at once (a few milliseconds); *New variant* builds it again with another seed.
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

## Tools

| Tool | Description |
|---|---|
| `house` | A complete house: foundation, stone ground floor, timber upper floors (overhanging the long sides), gable roof, windows, door, chimney, furniture and ladders. Returns the positions of every element. |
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

## Styles

| Style | Look |
|---|---|
| `spruce` | Dark spruce frame, white infill, stone ground floor, spruce roof with dark oak trim |
| `oak` | Light oak frame, white infill, oak roof with spruce trim |
| `dark_oak` | Black-and-white Tudor |
| `stone` | Stone ground floor, upper floors framed in spruce with stone infill, spruce roof |

Styles are defined in [cubemason/styles.py](cubemason/styles.py). To add one, copy an existing entry and
change its blocks.

## Project layout

| Path | Contents |
|---|---|
| `cubemason/core.py` | Block placement and weighted mixes, directions, wall cells, post spacing |
| `cubemason/styles.py` | Style definitions |
| `cubemason/parts.py` | Building parts |
| `cubemason/house.py` | `build_house`: the parts assembled into a house |
| `cubemason/tools.py` | The parts exposed as tools |
| `cubemason/server.py` | MCP server: base tools plus parts |
| `cubemason/studio/app.py` | Cubemason Studio: web server, Build panel, save / open |
| `cubemason/studio/agent.py` | The AI's instructions and tools in Studio |
| `cubemason/studio/static/index.html` | The page |
| `examples/preview.py` | Preview renders |
| `tests/` | Builds every style and size; checks the door, the MCP server, and Studio over HTTP |

### Compatibility note

`studio/agent.py` gives the AI its tools by wrapping a lookup function and extending a list in
`mcstructure_mcp.studio.tools`, and reuses its `Agent` class. If a future release of minecraft-structure-mcp
renames these, the tests fail and `studio/agent.py` needs updating.

## License notes

Parts of Cubemason Studio's page and request handling are adapted from minecraft-structure-mcp's Structure
Studio (MIT); its license text is in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Roadmap

- More roof shapes: hipped, cross-gabled, dormers
- Porches and lean-to sheds
- More room types
