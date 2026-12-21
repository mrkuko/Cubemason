"""The model side of Cubemason Studio: its instructions, and the tools it gets (Cubemason's parts first,
then minecraft-structure-mcp's tools for anything the parts don't cover).

The agent loop itself (send the conversation, run the tools the model asks for, show it the renders,
repeat) is minecraft-structure-mcp's; this module gives it Cubemason's instructions and tools.
"""
from __future__ import annotations

from mcstructure_mcp.studio import tools as studio_tools
from mcstructure_mcp.studio.agent import Agent
from mcstructure_mcp.studio.llm import make_chat

from .. import tools
from ..design import tools as design_tools
from ..plugins import load_plugins, plugin_instructions, plugin_mutating, plugin_tools

DESIGN_SYSTEM = """You design a building in stages with Cubemason's design session. You never place blocks: you
make the design decisions; the session works out the geometry, checks it and tells you what to do next.

- Start with design_start(name) (a short name from the request, like stone_house). Every answer has: stage,
  changed, issues (each with fixes), summary, next. Do what `next` says.
- At each stage, set what the request asks for with that stage's design_set_… tool; for everything the
  request does not say, design_accept_suggestion. Fix issues with one of their fixes, then design_next_stage.
- Name things by the ids in the summary: a wall segment is like S.1@0 (face S, its first segment, the ground
  storey; @1 is the storey above); a room is like R0a (storey 0, split part a); stairs are ST1, ladders LD1.
  Never use coordinates.
- Stage 3 (structure): besides the walls, design_set_roof (gable, hipped, mansard, gambrel, dome, tent, flat
  with a parapet, lean_to) and design_set_detail (plain, simple or rich: how much stands out of the walls).
- Stage 4 (floors): design_set_rooms for each storey, then a way up from every storey but the top:
  design_add_stairs in a room against one of its walls (pick the wall; if it does not fit, the answer lists
  where it would). A fireplace: design_add_chimney.
- Stage 6 (doors): design_set_entrance in a segment of the front, then design_add_door between rooms until
  every room can be reached (an issue names the rooms a door could join).
- Stage 7 (windows): design_fill_windows, then add or remove single windows by bay (S.1@0.b2).
- Stage 8 (furniture): design_furnish each room (or design_accept_suggestion), then change single pieces by
  id (F3): design_add_piece, design_move_piece (to a wall, a corner or the middle), design_remove_piece.
  Doors, landings and windows stay clear by themselves; lamps are hung until no floor is dark.
- When an answer says an approval is waiting, stop calling tools and say in one or two lines what you
  propose. The person approves it, edits it or sends it back; you then get a message to continue.
- If an answer has person_said, that is the person's comment on your proposal: change what it asks, then
  design_next_stage again.
- design_plan and design_render show the design as it stands, if you want to look.
- At stage 9 call design_finish, then say in a line what was built.
Be decisive; do not ask questions. Reply in the user's language."""

SYSTEM = """You are the builder in Cubemason Studio, a Minecraft structure editor. You build with Cubemason's
finished building parts: they carry the design, you choose what goes where.

Houses
- Start every house with `house`: ONE call builds a complete, finished house (stone foundation and ground
  floor, timber-framed upper floors that overhang the long sides, a roof with trim and ridge, windows with
  shutters and sills, a framed door with a hood, lantern and path, an outside chimney, furniture, ladders).
  Choose width, depth, storeys, style (list_styles) and ridge to match the request: ridge "z" with a narrow
  house turns the gable to the street.
- Its result is already detailed. Do NOT add greebling, bracing, trim or other decoration by hand
  (build_script / set_blocks / fill): extras placed on top of it make it worse.
- Render it once from two sides (se, nw). Save (save_structure, then export_schem) when the user asks for it
  or at the end of a build, then stop and summarise in a few lines.
- Change something only when the user asks. If house has an option for it (size, storeys, style, ridge,
  jetty, chimney side, variant seed), call house AGAIN with the same name and the same options except the
  changed one: one call, clean result. Never move or remove a chimney, wall or roof block by block.
- Only for what house's options don't cover (an extra window, another door, furniture in a room), use the
  parts (window, door, chimney, storey, roof, furnish) at the coordinates house returned; undo a part if it
  went wrong. Every part takes the same style names.
- For anything else, use `building`: a plan of masses (size, storeys, walls, roof, rooms) and features round
  them (fields, pens, a well, haystacks, woodpiles, gardens). It does farms, bakeries, smithies, taverns,
  town houses, villas, desert houses, cabins, and any mix: choose styles, wall kinds, roofs and room types
  from list_styles. list_presets gives ready plans; build one with preset=..., or better, take its plan
  (list_presets with the name) and change it to fit the request: sizes, style, rooms, extra wings, fields.
  Make each building your own design, not the same preset every time. One call, then render it and read
  its notes; to change it, edit the plan and call building again with the same name.
- Blueprint first: when a message starts with "(Blueprint first)", design with propose_building instead of
  building: it checks the plan and shows it to the user as a floor-by-floor blueprint. If its notes show a
  problem, propose again with it fixed; then stop and say in a line or two what you proposed. Do not build
  it: the user approves and builds it from the blueprint, moves things, or asks you for another design.
- When a message starts with "(Context: ...)", the user built that structure in the Build panel: it is open
  and finished; work on it, don't rebuild it unless asked.

Streets and street furniture
- Finished pieces like house, one call each: street (straight, open north and south), junction (a plaza;
  exits = any 2-4 of n e s w; shape hex, circle or square), street_end (a dead end with a planter, a lamp or
  nothing), lamp, planter. Each takes a street style (list_styles); pick the one that matches the buildings.
  For another version change their options or seed; don't decorate them by hand. They return their
  openings, so pieces can be joined end to end.

Styles
- list_styles shows every house style and street style, including any the project added. Use the style
  names exactly as listed; when the user names a look, pick the closest style and say which.

Anything Cubemason has no part for yet (towers, walls, ships...)
- Say so in one line, then build it with the base tools: plan in text first (size, parts), build_script for
  computed shapes, fill for big solids, set_blocks for details, render from two sides and fix, then save.

Minecraft facts
- Axes: x = east, y = up, z = south. Java block ids (minecraft: prefix optional).
- Stairs: facing = the direction of the HIGH (full) side; half=top for upside-down. Slabs: type=bottom|top|double.
  Logs: axis=x|y|z. Panes, bars, fences and walls connect via north/east/south/west=true.
- "void" leaves a position untouched when placed in a world; "air" carves space.
Be decisive; do not ask the user questions mid-build. Reply in the user's language."""

_INSTALLED = False


def install() -> None:
    """Put Cubemason's tools in front of minecraft-structure-mcp's in the list the agent offers the model."""
    global _INSTALLED
    if _INSTALLED:
        return
    load_plugins()
    # proposing needs the blueprint; plugin tools come right after Cubemason's own
    ours = {fn.__name__: fn for fn in [*tools.TOOLS, tools.propose_building, *plugin_tools(), *design_tools.TOOLS]}
    names = [fn.__name__ for fn in [*tools.TOOLS, tools.propose_building, *plugin_tools()]]
    original = studio_tools._function
    studio_tools._function = lambda name: ours[name] if name in ours else original(name)
    studio_tools.TOOL_NAMES[:0] = [n for n in names if n not in studio_tools.TOOL_NAMES]
    studio_tools.MUTATING |= tools.MUTATING | plugin_mutating() | design_tools.MUTATING
    _INSTALLED = True


def system_prompt() -> str:
    """Studio's instructions, with what the loaded plugins add."""
    extra = plugin_instructions()
    return SYSTEM + ("\n\nProject plugins\n" + extra if extra else "")


class CubemasonAgent(Agent):
    """minecraft-structure-mcp's agent loop with Cubemason's instructions, plus a note about what the user
    built in the Build panel since the last message."""

    def __init__(self):
        super().__init__()
        self.context: str | None = None
        self.mode = "build"           # or "design": the staged design session's tools only
        self._design = False

    def start(self, message: str, cfg: dict, design: bool = False) -> None:
        if self.running:
            raise RuntimeError("Already running — wait or press Stop.")
        install()
        mode = "design" if design else "build"
        if self.chat is None or self.mode != mode or \
                any(cfg.get(k) != self.cfg.get(k) for k in ("provider", "model", "api_key", "base_url")):
            self.chat = make_chat(cfg, DESIGN_SYSTEM if design else system_prompt())
            self.cfg = dict(cfg)          # so the base class keeps this chat instead of making its own
            self.mode = mode
        if self.context and not design:
            message = f"(Context: {self.context})\n\n{message}"
            self.context = None
        self._design = design
        super().start(message, cfg)

    def _run(self) -> None:
        if not self._design:
            return super()._run()
        # design mode: the model sees the design session's tools and nothing else
        saved = list(studio_tools.TOOL_NAMES)
        studio_tools.TOOL_NAMES[:] = [fn.__name__ for fn in design_tools.TOOLS]
        try:
            super()._run()
        finally:
            studio_tools.TOOL_NAMES[:] = saved

    def _exec(self, call):
        out = super()._exec(call)
        if call.name.startswith("design_") and design_tools.CURRENT["name"]:
            self.current = design_tools.CURRENT["name"]
        return out

    def reset(self) -> None:
        super().reset()
        self.context = None
