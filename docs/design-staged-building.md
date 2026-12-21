# Staged building design: a structural model and a steering program for the AI

Status: milestones 1-4 are built (`cubemason/design/`): the model with stable names; stages 0, 1, 3, 4, 6,
7 and 8 (massing; structure with arcades, beams and the load-path checks; rooms, partitions, stairs of every
kind, ladders, atria, chimneys, each keeping its room walkable and its landings and headroom clear; the
entrance, doors and windows; furniture by room and wall, with walkways, windows and light kept); reachability
per walker checked on the built blocks, up the storeys and in from the street; the session with approvals
A-D, saving and replay; the AI tools and Studio's staged design mode. Still to come: live tool schemas
(milestone 6), stages 2 and 5.

## Why

Today a blueprint is a flat list of things pinned to cells: a box, a window at (x, z), a chair at (x, z).
`construct()` draws what the list says, and the editor snaps things to cells when the box changes. Nothing in
the model knows that a wall carries the floor above it, that an arch needs a support at each end, that a
balcony needs a door, or that the upper floor needs a stair. So:

- a change to the shape scatters what stood on it, and the editor can only guess where it goes back;
- extra storeys come out empty, because nothing says what a storey needs;
- a model asked to design something has to place cells, which a small model does badly.

The aim is a building that is **designed in stages, the way an architect works**, on a model that knows
structure. The AI does not write a program that places blocks. A **steering program** leads it from stage to
stage ("now the footprint", "now the wings", "now the walls", "now the floors and stairs"…). At each stage
the AI makes a few design decisions in words the model understands (a face, a bay, a room, a side). The
program works out the geometry, checks it, explains what is wrong, and says what comes next. The same
program sits behind the Studio editor, so a person can steer it the same way, and it also runs with no AI at
all.

## Principles

1. **The AI decides intent; the program decides geometry.** The AI never gives block coordinates. It names
   things by stable ids (the south face `S`, its second segment `S.2`, that segment's third bay `S.2.b3`,
   room `R4`) and by relations (the north side of `core`, against the east wall of `R4`).
2. **Stages in a fixed order.** Each stage reads what the earlier ones decided and adds one layer. A stage
   has decisions, derived geometry and checks.
3. **Change flows down.** A change at a stage derives every later stage again. What the AI or a person
   **pinned** is kept, adjusted to the new geometry, or reported as an issue if it no longer fits. It is
   never silently moved somewhere arbitrary.
4. **Everything is anchored to structure.** A window belongs to a bay, a balcony to a wall at a level, a
   bed to a room and the wall it stands against. Positions are derived from those anchors, so a building can
   change size and its parts stay where they mean to be.
5. **Decisions are stored, geometry is derived.** A saved design is its decisions and pins; everything else
   is computed from them, the same way every time for the same seed.
6. **Rules are data, supplied by a ruleset.** Cubemason provides the stages and generic rulesets (timber
   frame, stone, simple modern). A plugin supplies its own: other shapes, arches, room programmes, stairs,
   furniture, the size of the people who live there.
7. **Suggestions first.** At every stage the ruleset proposes a complete answer. A weak model can accept it
   and change one thing; a stronger one can do more; with no model at all the suggestions alone make a
   building. Nobody starts from an empty page.
8. **`construct()` stays the last step**: it turns the finished model into blocks and decides nothing.

## The model (blueprint v2)

A tree, saved as JSON with `"version": 2`. Every element has a stable `id` and may be `pinned`.

```
project
├─ site            the plot, its size limits, the street side and where the street connection is
├─ brief           kind, programme (rooms wanted), size or level, ruleset, style, seed
├─ plot            the building's own surroundings on its plot: yard, paths, garden, woodpile…
└─ buildings[]     the core and its nested parts
   ├─ massing      footprint (shape in a box, or a polygon), storeys with heights, setbacks, the front
   ├─ parent       for a nested part: the host, which face it docks to, and where along it
   ├─ structure
   │  ├─ supports    corners, piers, columns, buttresses: a position and a kind
   │  ├─ walls       one per pair of neighbouring supports per storey: solid | arcade | open | glazed
   │  │              arcade = arches between piers (round | pointed | segmental | flat lintel)
   │  ├─ slabs       one per floor level; holes for stairs, chimneys and atria; edges become bands
   │  ├─ beams       under walls that do not stand on a wall below (setbacks, walls over an arcade)
   │  └─ roof        shape and which storey's outline it covers
   ├─ façade       per wall: bays between its supports (and pilasters, if the ruleset adds them)
   ├─ rooms        per storey: regions between partitions, each with a type
   ├─ vertical     stairs, ladders, atria, chimneys and fireplaces
   ├─ circulation  doors (in a bay), doorways (in a partition)
   ├─ outside      balconies and terraces (on a wall at a level), outside stairs, arcades, bridges
   ├─ windows      in a bay: width, height, sill, glass
   └─ furniture    in a room: a piece, the wall it stands against (or the middle) and its order along it
```

### Stable names

Ids come from the shape, not from a counter, so they survive changes:

- faces of the outline by compass direction: `N`, `NE`, `E`… (a hexagon with corners east and west has
  `N`, `NE`, `SE`, `S`, `SW`, `NW`); a nested part's faces are prefixed with its id (`tower.E`);
- a face's segments between supports, left to right as seen from outside: `S.1`, `S.2`…; per storey
  `S.2@1`;
- bays in a segment: `S.2.b3`; rooms, stairs and pieces get ids when they are made (`R4`, `ST1`, `F12`).

If a face gets a support more, the segments after it are renumbered, and every element anchored to them is
re-anchored by its position along the face (a window a third of the way along stays a third of the way
along) and reported in `changed`.

### How things are anchored

| Element | Anchored to | Its position comes from |
|---|---|---|
| support | the outline (a corner, or a fraction along a face) | the footprint |
| wall segment | two supports and a storey | the supports |
| bay | a segment, between two supports or pilasters | the segment's length and the ruleset's spacing |
| door, window | a bay (plus left / centre / right) | the bay |
| balcony | a segment and a level, centred on a bay | the segment and the slab |
| stair, ladder, chimney | a room, against one of its walls, from storey i to i+1 (or to the roof) | the room, the storey height and the kind |
| nested part | a host face and a fraction along it | the host |
| furniture | a room and a wall of it (or `centre`), with an order | the room |
| plot feature | a side of the building or the plot's edge | the plot and the building's outline |

If a building gets longer, its walls get longer, the ruleset gives them more bays, and every window keeps
its bay or reports that its bay is gone. Nothing needs to be snapped by guessing.

## The stages

| # | Stage | The AI decides | The program derives | It checks |
|---|---|---|---|---|
| 0 | **Brief** | what it is, for whom, the room programme (e.g. 2 bedrooms, a workshop), size or level, ruleset, style | the plot to work in | the programme fits the plot and the site's size limits |
| 1 | **Massing** | the core: footprint shape, size, storeys, storey heights, setbacks, **the front** (the face toward the street), a raised ground floor or a cellar | the outline per storey | it fits the site; setbacks leave rooms wide enough for the ruleset's room types |
| 2 | **Nested parts and the plot** | wings, towers, annexes, porches, bridges (a kind, a host face, a size, storeys); the plot's features (yard, path to the street, garden…) | each part's outline and how it docks; the plot layout | no overlap; parts stand on the plot; the street can reach the front |
| 3 | **Structure** | for the core and every part: the support system (wall-bearing, piers and arches, columns), the kind of each wall, where arcades go, the roofs | supports, wall segments, slabs, beams, bays, roofs, the joins between parts (the shared wall becomes a passage; roofs meet) | the load path: every wall and slab stands on something down to the ground; no span longer than the ruleset allows without an arch or a pier; every arch has a support at each end |
| 4 | **Floors and vertical elements** | per storey: rooms and the partitions between them; how storeys connect (stairs, ladder, atrium); chimneys and fireplaces | room regions, stair geometry, slab holes, landings, chimney flues up through the roof | every storey can be reached by each **walker** that must reach it (see below); headroom over every stair for the tallest walker; landings clear; rooms big enough for their type |
| 5 | **Outside** | balconies and terraces, outside stairs, arcades in front of walls | decks, railings, brackets | a balcony stands on a slab edge or brackets within the cantilever limit; terraces are reachable |
| 6 | **Doors** | the entrance (a bay on the front), doors between rooms, doors to balconies and terraces | door openings, the path from the entrance to the street | the access graph: street → entrance → every room, balcony and terrace; no door opens onto a stair or into a chimney |
| 7 | **Windows** | which rule fills the empty bays, or single windows, feature windows | windows in bays | every room has light from outside; no window behind a stair, against a neighbour's wall or where a bed's head goes |
| 8 | **Furniture and life** | per room: keep the ruleset's suggestion or change pieces | furniture positions along walls and in the middle | walkways from every door stay clear; nothing blocks a window, a door or a stair; every room is lit enough that no monsters spawn inside |
| 9 | **Finish** | approve | `construct()`, the export | the summary of every stage's issues; the export fits the site's limits |

The AI can go **back** to any stage. Stages after it are derived again, keeping what was pinned.

### Furniture and life (stage 8), as built

- A room's furniture is a list of items: a piece (or a set: `table_set`, `long_table`, `counter_row`), where it
  goes (`wall`, optionally which wall; `corner`; `middle`) and its id (`F3`). The list's order is the order
  along the walls, starting at the wall farthest from the way in. `furnish(room)` takes the ruleset's pieces
  for the room's type (`Ruleset.furnishings`, else Cubemason's room types); `add_piece`, `move_piece`,
  `remove_piece` change single pieces; a refused piece comes back with the places it would fit.
- The program refuses a place that would put a piece on a stair, a landing or the cell inside a door, a tall
  piece in front of a window, cut a door or landing off from the rest of the room (for a walker as wide as
  the widest), leave a piece nobody can reach, or wall off a corner of the floor. The suggestion's pieces
  that find no place are left out with a note; the designer's own become issues.
- Light: block light is worked out through the room (lanterns, lit ovens, a plugin's glowing blocks; full
  blocks stop it). With lamps on `auto` the program hangs lamps where they light the most dark floor until no
  cell a monster could spawn on has block light 0; `set_lamps(room, none)` leaves it to the designer, and
  dark floor is an issue (and drawn on the plan).
- Every room must be furnished or cleared before approval D.

### Stairs, ladders and chimneys (stage 4)

A storey is connected to the one above by one of these, chosen by the AI from what the ruleset allows:

| Kind | Footprint | Notes |
|---|---|---|
| ladder | 1 × 1 against a wall | the cheapest; a ruleset may forbid it as the main way up |
| straight stair | width × (storey height + 1) along a wall | the run equals the rise; a hole in the slab above the whole run |
| L stair | two flights and a landing in a corner | for rooms too short for a straight run |
| U / switchback | two flights side by side and a landing | compact; a hole half the length |
| spiral | 3 × 3 or 5 × 5 round a column | for towers |
| atrium | a hole in the slab, no stair | for people who fly or climb; a ruleset can make it the main way up, but a player still needs another way |
| outside stair | along an outside wall to a balcony or a door above | stage 5 |

The program places the stair against the wall the AI names, reserves the room for its landings and
headroom, cuts the slab, and adds its walkway to the access graph. A **chimney** is the same kind of
vertical element: a fireplace in a room, a flue through every slab above it and out through the roof; it is
placed against a wall, inside or outside.

### Walkers: who has to get where

Reachability is checked for **walkers**: profiles of whoever moves through the building. A walker has

| Field | Meaning |
|---|---|
| `height`, `width` | its size in blocks (decimals allowed): what fits through a door, under a slab, up a stair |
| `step` | the highest step it walks up without jumping (a player: 0.6, so slabs and stairs) |
| `jump` | how high it can jump (a player: 1.25) |
| `climbs` | whether it uses ladders, vines, scaffolding |
| `flies` | whether it can use an atrium or a balcony as a way in |

Cubemason has a built-in `player` walker. A ruleset adds its own (the people it builds for, with their real
size and abilities), and the brief says which walkers must reach what: e.g. the inhabitants every room and
balcony, a player at least the entrance and the main rooms. The checks in stages 4, 6 and 8 run once per
walker and name the walker in each issue ("player cannot reach storey 1: the only way up is the atrium").
Door sizes, headroom and stair widths in a ruleset follow from its walkers.

### Arches and supports (stage 3)

- A wall segment between two supports is **solid**, an **arcade** (an arch in every bay), **open** (posts
  only), or **glazed** (a glass wall between slim supports).
- An arch spans a bay: its kind (round, pointed, segmental, flat lintel) and its spring height come from
  the ruleset, which also sets the widest span each kind may have.
- A wall over an arcade stands on the arches. A set-back upper wall stands on a beam across the slab. The
  load-path check follows each wall down to the ground and reports any wall standing on nothing.
- Supports show on the façade the way the ruleset wants: posts, pilasters, buttresses or quoins.
- A round building is a polygon of short faces (twelve, say), so it gets supports at its corners and bays
  and arches on its faces like any other shape. No curved walls are needed.

## The steering program (how the AI is led)

The AI works in a **design session**. The program keeps the state, and only the current stage's tools are
offered. Block tools (`fill`, `set_blocks`) are not offered in this mode at all.

### Every tool answer has the same shape

```json
{
  "stage": "4 floors and vertical elements",
  "changed": ["stair ST1: U stair in R2 against its east wall, storey 0 to 1", "hole in the storey-1 slab over ST1"],
  "issues": [
    {"id": "I7", "what": "R5 (bedroom, storey 1) can only be reached through R6 (bedroom)",
     "fix": ["add_door R5 landing", "move_partition P2 east 2"]}
  ],
  "summary": "core: hexagon 15 x 13, 2 storeys of 6, front S; storey 1: R4 bedroom, R5 bedroom, R6 study; ST1 U stair",
  "next": "Fix I7, then next_stage. Or accept_suggestion I7."
}
```

The summary uses ids and relations, not coordinates, so the model can keep track.

### Pictures

A model that sees images gets both: a **plan** of the storey it works on after each stage, and a **render**
at every approval and at the end. A model without vision gets the text summary only.

### Tools by stage

| Stage | Tools (examples) |
|---|---|
| any | `status()`, `suggest()`, `accept_suggestion(id \| "all")`, `next_stage()`, `back_to(stage)`, `pin(id)`, `unpin(id)`, `plan(storey)`, `render(view)` |
| 0 | `set_brief(kind, programme, size \| level, ruleset, style)` |
| 1 | `set_massing(shape, width, depth, storeys, storey_height, front)`, `set_setback(storey, faces, by)`, `set_ground(raised \| cellar)` |
| 2 | `add_part(kind, host_face, at, width, depth, storeys)`, `connect(a, b, kind)`, `add_plot_feature(kind, side, size)` |
| 3 | `set_supports(building, system, spacing)`, `set_wall(segment, kind, arch)`, `add_pier(segment, at)`, `set_roof(building, shape, …)` |
| 4 | `set_rooms(storey, [types])`, `add_partition(storey, from_wall, to_wall, at)`, `move_partition(id, by)`, `add_stairs(kind, room, wall, from_storey)`, `add_ladder(room, wall)`, `add_atrium(room, r)`, `add_chimney(room, wall)` |
| 5 | `add_balcony(segment, storey, bay, depth, open)`, `add_terrace(…)`, `add_outside_stair(segment, to)` |
| 6 | `set_entrance(bay, width)`, `add_door(room_a, room_b)`, `add_door(room, balcony)` |
| 7 | `fill_windows(rule)`, `add_window(bay, width, height, glass)`, `remove_window(id)` |
| 8 | `furnish(room, keep \| pieces)`, `move_piece(id, wall, order)` |

### Guard rails

- **Only valid ids can be chosen.** The tool schemas are rebuilt after every call: an argument that names a
  segment, a room or a stair kind is an enum of what exists and what the ruleset allows right now. A
  function-calling model cannot even write a wall that is not there.
- **Wrong calls explain themselves**: why, and the valid options ("S.2 has 2 bays; a balcony 7 wide needs
  3: SE.1 or SW.1 have 3").
- **A budget per approval**, counted in calls (25 by default, adjustable; a time limit would depend on the
  computer). When it runs out, or after a few failed calls in a row, the session takes the ruleset's
  suggestion for what is still open, says so, and moves to the approval. A model cannot loop.

### Approvals: the person decides between groups of stages

In Studio's blueprint mode the session stops at four **approvals**. Each covers what can be judged on one
drawing; ten stops per building would be tiring, and the early stages alone mean little to look at.

| Approval | The AI proposes | Stages | Shown as |
|---|---|---|---|
| **A. Site** | the core's footprint, storeys and front; wings, towers and annexes; the plot (yard, paths, garden) | 0–2 | the site plan and a rough 3D massing (plain volumes) |
| **B. Structure and floors** | walls and arches, rooms per storey, stairs and ladders, atria, chimneys, roofs | 3–4 | a plan per storey, a section through each stair |
| **C. Openings and outside** | the entrance and doors, balconies, terraces, windows | 5–7 | elevations and floor plans |
| **D. Interior** | furniture and life per room | 8 | floor plans with furniture |

- While an approval waits, the AI's tools for later stages are off: it cannot run ahead.
- The person can **approve**, **edit** in the editor first (what they change is pinned), or **send it back**
  with a comment ("the west wing shorter", "the stairs by the entrance"). Sending back gives the AI the
  comment and re-opens only that approval's stages.
- Going back to an earlier approval derives the later ones again around what was pinned; what no longer
  fits comes back as issues.
- Each approval can be set to **autopilot** (accept what the AI proposes): a village house can go from A
  straight to a build; a landmark gets all four.
- Each approval is a short task with its own context, which keeps a small model on track.

### Sessions are saved

A session is saved as the design (decisions and pins) plus a log of the calls that made it, so it can be
closed and resumed, undone call by call within a stage, and replayed. The same design and seed always
derive the same building.

### Why this suits a small local model

- It makes one kind of decision at a time, with the state summarised in a few lines.
- Its choices come from short lists (faces, bays, rooms, stair kinds), not free coordinates, and the tool
  schemas only offer what exists.
- The ruleset's suggestion is always one call away, and the budget stops loops.
- Mistakes cost one call and come back with the fix.
- The stage order keeps it from decorating before the structure exists.

## Without the AI

Every stage has a suggestion, so a design can be run from the brief to the build with no model: the
ruleset's answers, varied by the seed. Uses:

- the Build panel's one-click buildings;
- **batches**: many variants of a building kind for a settlement's piece pools, each from a seed;
- tests: a scripted session (a list of calls) is a test case.

## Series and levels

A design can be the first of a **series**: the same building at levels 1, 2, 3… (a settlement that grows,
a house its owners upgrade). The series fixes what must not move between levels: the plot, the front and
the entrance, the anchors of what stays. Each level is a design derived from the one before, and the
ruleset says how a level grows:

- the footprint only grows (or stays), so the next level can be built over the last;
- storeys, parts, balconies and details are added in the ruleset's order;
- materials move up a chain of styles;
- functional pieces (beds, workstations) keep their rooms where they can.

The approvals work per level, and a level can start from the suggestion "the last level, grown".

## Settlements: one session per building

A session designs **one building on its plot**, including its own yard. A settlement (a farmstead, a street,
a village) is a level above: a **site session** that lays out plots, streets, fields and pens, with its own
ruleset, and starts a building session for each plot (or reuses a design). Separate sessions keep a model's
context to one thing at a time, so it does not mix up a farm field's style with a house's.

## Rulesets (what a plugin provides)

A ruleset answers the stages' questions. Cubemason defines the interface and generic rulesets; a plugin adds
its own with `cm.ruleset(...)`.

| Stage | The ruleset gives |
|---|---|
| 0 | building kinds and their programmes; its **walkers** (the people it builds for: size, step, jump, climbing, flying) and which must reach what |
| 1 | allowed shapes, sizes per level, storey heights, setback habits, raised floors and cellars |
| 2 | part templates (wing, tower, porch…) and where they may dock; plot features |
| 3 | support systems, support spacing, arch kinds and their widest spans, how supports show on the façade, roofs |
| 4 | room types with minimum sizes, how a floor is split into rooms, allowed stair kinds, chimneys and fireplaces |
| 5 | balconies (which storeys, depth, cantilever limit, brackets), terraces |
| 6 | door sizes, entrance rules |
| 7 | window rules: bays to fill, sizes, feature windows |
| 8 | furniture per room type, life details, light |
| series | how a level grows, the style chain |
| all | materials: which block each structural element is drawn in (a support, a slab edge, an arch voussoir…), mostly from the style |

## The editor

- The blueprint view shows the stages as layers: massing and plot, parts, structure (supports, walls,
  arches, beams), rooms and vertical elements, outside, doors, windows, furniture.
- Selecting an element shows what it is anchored to, its issues and its pin.
- Dragging an element changes its anchor (a window to another bay, a stair to another wall), never its
  cells.
- The same steering engine and tools sit behind the buttons, so whatever a person can do, the AI can do,
  and the reverse.

## Export

`construct()` builds the structure; the finish stage also records what a game needs to place it: the size
(checked against the site's limits, e.g. a piece no larger than the settlement generator allows), the
street connection (where the entrance path meets the plot's edge, for a jigsaw connector), and for a series
the level and what it replaces.

## What stays, what changes

- `construct()` stays the drawing step. It gets new parts: arches, beams, stairs of every kind, piers,
  arcades, chimneys and fireplaces.
- The current blueprint format (v1) keeps working. v2 is new; a v1 → v2 converter covers simple box
  buildings. `house` and `building` move onto v2 once v2 does everything they do.
- `footprint.py` (shapes, faces, corners) becomes part of the geometry of stages 1–3.
- The current plugin API (`cm.kind`, `cm.tool`, `cm.furniture`, `cm.styles`) stays; `cm.ruleset` is added.

## Testing

- **Derivation**: for each stage, designs in and checks out (a wall over nothing is caught; a resized
  building keeps its windows in their bays).
- **Scripted sessions**: lists of tool calls replayed to a known result, including going back and pins.
- **The model**: a set of briefs run through the local model; count how many reach the finish, the calls
  per approval, and how often the budget had to step in. This is how a change to the prompts, the summaries
  or a ruleset is judged.
- **Editor parity**: the editor's copy of the geometry agrees with Python's (as the footprint test does now).
- **Speed**: deriving and building a house takes under a second, so every call can show its result.

## Milestones

Each one builds, is tested, and can be tried in Studio on its own.

1. **The model, stages 0, 1 and 3 for a core, approval A.** The v2 model with stable names; brief and
   massing (front, setbacks); supports, walls, arcades and arches, slabs, beams, roofs; the load-path and
   span checks; `construct()` draws them. Session tools for these stages, saving and replay, and approval A
   in Studio (the site plan and a rough massing; approve / edit / send back).
   *Done when:* the AI can lay out a core with an arcaded ground floor and a solid upper storey by stage
   tools alone, stops for approval A, takes a comment back, and the checks catch a wall standing on nothing.
2. **Stage 4.** Rooms and partitions, stairs of every kind, ladders, atria, chimneys, slab holes, headroom,
   walkers (the built-in player and a ruleset's own) and reachability per walker.
   *Done when:* every storey of a three-storey building is reachable by a stair the program placed against a
   wall the AI chose.
3. **Stages 6–7.** Entrance, doors, the access graph; windows by rule and by hand.
4. **Stage 8.** Furniture anchored to rooms and walls; walkway, blocking and light checks.
5. **Stages 2 and 5.** Nested parts docked to host faces, the plot; balconies, terraces, outside stairs,
   bridges.
6. **The steering session in Studio's AI tab**: the stage tools only, live tool schemas, the budget, the
   status after every call, plans and renders, approvals B–D and autopilot per approval.
7. **Rulesets**: the generic ones and the plugin interface, then a plugin's own ruleset as its first user;
   runs without AI and batches.
8. **Series and levels.**
9. **The editor's layers and anchored dragging.**
10. **Site sessions** for settlements.

## Decisions taken

- **Rooms (stage 4)**: the AI names the rooms *and* can draw the partitions; the ruleset's split is the
  suggestion it starts from.
- **Pictures**: both, a plan after each stage and a render at each approval and at the end.
- **Round buildings**: a polygon of short faces, not curved walls.
- **Several buildings**: one session per building; a site session above them for a settlement.
- **Who must get where**: configurable walkers (size, step, jump, climbing, flying), a built-in player and a
  ruleset's own people; the brief says which walker must reach what.
- **Budget**: a number of calls per approval (25 by default), not a time limit.
- **Terrain**: flat plots first. Slopes (a stepped plinth, a cellar on the low side) come later, at stage 1.

## Open questions

- None at the moment. New ones go here as the milestones raise them.
