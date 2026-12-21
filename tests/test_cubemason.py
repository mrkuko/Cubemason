"""Run with:  python -m pytest -q"""
import asyncio
import json

import pytest
from mcstructure_mcp import server as base

from cubemason import studio, tools
from cubemason.house import build_house
from cubemason.server import make_server
from cubemason.styles import STYLES


@pytest.mark.parametrize("style", list(STYLES))
@pytest.mark.parametrize("w,d,n", [(7, 7, 1), (9, 7, 2), (7, 11, 2), (11, 9, 3)])
def test_house_builds(style, w, d, n):
    s, info = build_house("t", w, d, n, style, seed=1)
    blocks = set(s.blocks.values())
    assert info["storeys"] == n
    door = info["door"]
    assert "door" in s.get(door["x"], 1, door["z"])
    assert any(b.startswith("minecraft:campfire") for b in blocks)
    assert info["windows"], "a house without windows"
    assert all(s.inside(*p) for p in s.blocks)


@pytest.mark.parametrize("style", list(STYLES))
def test_stairs_have_their_shape(style):
    # A stair without a shape can be resolved to a corner by the game or a renderer: every one says which it is
    # (straight, or an outer corner where a moulding turns round the corner of a building).
    s, _ = build_house("t", 9, 7, 2, style)
    stairs = [b for b in s.blocks.values() if "_stairs[" in b]
    assert stairs
    assert all("shape=straight" in b or "shape=outer_" in b for b in stairs)


@pytest.mark.parametrize("w,d,n", [(9, 7, 2), (7, 7, 1), (7, 11, 2)])
def test_door_is_usable(w, d, n):
    # check_walkable also reports decorative stairs (chairs, chimney shoulders, the door hood) as steps
    # nobody can climb; those are fine. The door must work.
    tools.house("walk", w, d, n)
    report = base.check_walkable("walk")
    assert "1 doors" in report
    assert not [line for line in report.splitlines() if line.strip().startswith("[door]")], report


def test_tools_return_text_and_undo():
    info = json.loads(tools.house("h", 9, 7, 2, "oak"))
    w = info["walls"]
    before = len(base.get("h").blocks)
    tools.window("h", w["x1"] + 2, 2, w["z2"], "south", "oak", width=1, height=1)
    assert base.undo("h")
    assert len(base.get("h").blocks) == before
    assert "spruce" in tools.list_styles()


def test_studio_sees_the_parts():
    studio.install()
    from mcstructure_mcp.studio import tools as st
    names = [t["name"] for t in st.tool_specs()]
    assert names[0] == "house" and "render" in names and "roof" in names
    text, png = st.call("house", {"name": "studio_test", "width": 7, "depth": 7, "storeys": 1})
    assert "walls" in text and png is None


def test_mcp_server_lists_everything():
    mcp = make_server()
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"house", "roof", "window", "render", "save_structure", "fill"} <= names


def test_tool_schemas_follow_the_registries():
    from mcstructure_mcp.structure import DATA_VERSIONS
    tool = {t.name: t for t in asyncio.run(make_server().list_tools())}["house"]
    props = tool.input_schema["properties"]
    assert props["style"]["enum"] == list(STYLES)
    assert props["minecraft_version"]["enum"] == list(DATA_VERSIONS)


def test_unknown_minecraft_version_is_refused():
    with pytest.raises(ValueError, match="Unknown Minecraft version"):
        build_house("t", minecraft_version="1.2.5")


def test_house_reports_replacing_a_structure():
    tools.house("again", 7, 7, 1)
    info = json.loads(tools.house("again", 7, 7, 1))
    assert any("replaced" in n for n in info["notes"])
