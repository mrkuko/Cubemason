"""Structure Studio (from minecraft-structure-mcp) with Cubemason's parts added to its tools.

Nothing in minecraft-structure-mcp is changed on disk: before Studio starts, this adds Cubemason's tools to
the list Studio offers the model, and a short note to its instructions.

    cubemason-studio [--port 8790] [--no-browser]
"""
from __future__ import annotations

from mcstructure_mcp.studio import agent, app
from mcstructure_mcp.studio import tools as studio_tools

from . import tools

NOTE = """

Cubemason building parts — these OVERRIDE the method above for houses
- house: ONE call builds a complete, finished medieval house (foundation, stone ground floor, timber upper
  floors, roof with trim, windows with shutters, door with hood and path, chimney, furniture). Start every
  house with it, choosing size, storeys, style (list_styles) and roof direction to match the request.
- Its result is already detailed and finished. Do NOT add greebling, bracing, trim or other decoration with
  build_script / set_blocks / fill: hand-placed extras on top of it make it worse. Render it once from two
  sides; if it matches the request, save_structure and export_schem and stop.
- Change something only when the user asks for it, and then with the parts (window, door, chimney, storey,
  roof, furnish) or undo, not by placing blocks one by one."""

_PATCHED = False


def install() -> None:
    """Add Cubemason's tools to Studio (once)."""
    global _PATCHED
    if _PATCHED:
        return
    ours = {fn.__name__: fn for fn in tools.TOOLS}
    original = studio_tools._function
    studio_tools._function = lambda name: ours[name] if name in ours else original(name)
    studio_tools.TOOL_NAMES[:0] = [n for n in ours if n not in studio_tools.TOOL_NAMES]
    studio_tools.MUTATING |= tools.MUTATING
    agent.SYSTEM += NOTE
    _PATCHED = True


def main() -> None:
    install()
    app.main()


if __name__ == "__main__":
    main()
