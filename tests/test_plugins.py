"""Plugins: a project's own generators, styles and instructions, loaded from outside Cubemason."""
import json
import os
import subprocess
import sys
import textwrap
import typing

import pytest

from cubemason import plugins, tools

PLUGIN = '''
from mcstructure_mcp.structure import DATA_VERSIONS, Structure
from cubemason.core import Canvas
from cubemason.plugins import piece

PLUGIN_NAME = "Test kit"


def obelisk(name: str = "obelisk", height: int = 6, seed: int = 0) -> str:
    """A stone obelisk as a new structure: a 3x3 base and a shaft `height` tall."""
    s = Structure((3, height + 1, 3), DATA_VERSIONS["26.3"])
    c = Canvas(s, seed)
    c.fill(0, 0, 0, 2, 0, 2, "stone_bricks")
    c.fill(1, 1, 1, 1, height, 1, "polished_andesite")
    return piece(name, s, {"height": height})


def register(cm):
    cm.styles("kit_styles.json")
    cm.tool(obelisk)
    cm.kind("obelisk", obelisk, {"height": (int, 6, None, "shaft height"), "seed": int}, group="Kit")
    cm.instructions("For an obelisk use `obelisk`.")
'''
STYLES = {"house_styles": {"kit_birch": {"base": "spruce", "description": "kit test style", "log": "birch_log"}}}


@pytest.fixture
def kit(tmp_path):
    folder = tmp_path / "kit"
    folder.mkdir()
    (folder / "__init__.py").write_text(PLUGIN, encoding="utf-8")
    (folder / "kit_styles.json").write_text(json.dumps(STYLES), encoding="utf-8")
    plugins._reset_for_tests()
    yield folder
    plugins._reset_for_tests()
    from cubemason.styles import STYLES as registry
    registry.pop("kit_birch", None)
    tools.refresh_types()


def test_a_plugin_adds_a_tool_a_kind_styles_and_instructions(kit):
    assert plugins.load_plugins([str(kit)]) == ["Test kit"]
    assert [f.__name__ for f in plugins.plugin_tools()] == ["obelisk"]
    assert "obelisk" in plugins.plugin_mutating()
    assert "For an obelisk" in plugins.plugin_instructions()
    (p,) = plugins.summary()
    assert p["styles"] == ["kit_birch"] and p["kinds"] == ["obelisk"]
    # its style is offered by Cubemason's own tools from now on
    assert "kit_birch" in typing.get_args(typing.get_type_hints(tools.house)["style"])
    info = json.loads(tools.house("kit_house", 7, 7, 1, style="kit_birch"))
    assert info["style"] == "kit_birch"


def test_a_plugin_tool_builds_an_open_structure(kit):
    from mcstructure_mcp import server as base
    plugins.load_plugins([str(kit)])
    info = json.loads(plugins.plugin_tools()[0]("tall", height=9))
    assert info["name"] == "tall" and info["size"] == [3, 10, 3] and info["blocks"] == 9 + 9
    assert base.STRUCTURES["tall"].get(1, 9, 1).endswith("polished_andesite")
    again = json.loads(plugins.plugin_tools()[0]("tall", height=4))
    assert any("replaced" in n for n in again["notes"])


def test_a_kind_describes_its_form(kit):
    plugins.load_plugins([str(kit)])
    d = plugins.plugin_kinds()["obelisk"].describe()
    assert d["group"] == "Kit" and d["plugin"] == "Test kit"
    assert d["fields"][0] == {"name": "height", "type": "int", "default": 6, "choices": None, "help": "shaft height"}
    assert plugins.plugin_kinds()["obelisk"].casts() == {"height": int, "seed": int}


def test_loading_twice_registers_once(kit):
    plugins.load_plugins([str(kit)])
    plugins.load_plugins([str(kit)])
    assert len(plugins.plugin_tools()) == 1


def test_a_single_file_plugin(tmp_path):
    f = tmp_path / "solo.py"
    f.write_text("def register(cm):\n    cm.instructions('solo here')\n", encoding="utf-8")
    plugins._reset_for_tests()
    try:
        assert plugins.load_plugins([str(f)]) == ["solo"]
        assert "solo here" in plugins.plugin_instructions()
    finally:
        plugins._reset_for_tests()


@pytest.mark.parametrize("body,match", [
    ("x = 1\n", "no register"),
    ("def register(cm):\n    raise RuntimeError('boom')\n", "boom"),
    ("def register(cm):\n    cm.tool(lambda name: '')\n", "docstring"),
])
def test_a_broken_plugin_says_which_and_why(tmp_path, body, match):
    f = tmp_path / "broken.py"
    f.write_text(body, encoding="utf-8")
    plugins._reset_for_tests()
    try:
        with pytest.raises(RuntimeError, match=match) as e:
            plugins.load_plugins([str(f)])
        assert "broken.py" in str(e.value)
    finally:
        plugins._reset_for_tests()


def test_studio_builds_a_plugin_kind_and_lists_it(kit):
    from cubemason.studio import app
    plugins.load_plugins([str(kit)])
    r = app.build({"kind": "obelisk", "name": "ob", "height": "5", "seed": 2})
    assert r["ok"] and r["info"]["size"] == [3, 6, 3]
    with pytest.raises(ValueError, match="obelisk"):
        app.build({"kind": "nope"})


def test_the_environment_variable_loads_plugins_into_the_mcp_server(kit):
    code = textwrap.dedent("""
        import asyncio
        from cubemason.server import make_server
        mcp = make_server()
        names = [t.name for t in asyncio.run(mcp.list_tools())]
        print("obelisk" in names, "For an obelisk" in (mcp.instructions or ""))
    """)
    env = dict(os.environ, CUBEMASON_PLUGINS=str(kit))
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["True", "True"]
