"""Cubemason as an MCP server: all of minecraft-structure-mcp's tools (new_structure, fill, render,
save_structure...) plus Cubemason's building parts (house, storey, roof, window, door, chimney, furnish).

    claude mcp add cubemason -- /path/to/cubemason/.venv/bin/cubemason
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcstructure_mcp import server as base
from mcstructure_mcp.studio.tools import TOOL_NAMES

from . import tools
from .plugins import load_plugins, plugin_instructions, plugin_tools

INSTRUCTIONS = """Cubemason builds Minecraft structures from finished building parts. For a house, call `house`
first: one call builds a complete, good-looking house (foundation, storeys, roof, windows, door, chimney,
furniture) and returns where everything is. For anything else (farms, bakeries, smithies, taverns, town
houses, villas, desert houses, wings and sheds, rooms, fields and pens), design a plan and call `building`:
list_styles shows the styles, wall kinds, roofs, room types and yard features; list_presets gives ready
plans to start from and change. Render it, read its notes and revise the plan. Then adjust with the parts
(window, door, chimney, storey, roof, furnish) or the base tools (fill, set_blocks, undo), look with render, and save with save_structure /
export_schem. Prefer parts over placing blocks by hand: the parts carry the design."""


def base_tool_names() -> list[str]:
    """The base server's tools: read from its registry, or from Studio's list if that ever moves."""
    manager = getattr(base.mcp, "_tool_manager", None)
    names = list(getattr(manager, "_tools", {}) or [])
    return names or [n for n in TOOL_NAMES if n != "build_script"] + ["list_structures"]


def make_server() -> MCPServer:
    load_plugins()
    extra = plugin_instructions()
    mcp = MCPServer("cubemason", instructions=INSTRUCTIONS + ("\n\n" + extra if extra else ""))
    for fn in [*tools.TOOLS, *plugin_tools()]:
        mcp.add_tool(fn)
    for name in base_tool_names():
        mcp.add_tool(getattr(base, name))
    return mcp


def main() -> None:
    make_server().run()


if __name__ == "__main__":
    main()
