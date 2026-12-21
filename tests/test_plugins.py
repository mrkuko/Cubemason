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


# ------------------------------------------------------------------ where plugins are named
@pytest.fixture
def studio_config(tmp_path, monkeypatch):
    from cubemason.studio import app
    monkeypatch.setattr(app, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(app, "CONFIG", tmp_path / "cfg" / "studio.json")
    monkeypatch.setattr(app, "OLD_CONFIG", tmp_path / "none.json")
    monkeypatch.delenv(plugins.ENV, raising=False)
    monkeypatch.setattr(app, "STARTED_WITH", {"args": [], "settings": []})
    return app


def test_check_spec_names_what_is_wrong(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "bare").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("", encoding="utf-8")
    assert plugins.check_spec(str(tmp_path / "pkg")) is None
    assert "__init__.py" in plugins.check_spec(str(tmp_path / "bare"))
    assert ".py" in plugins.check_spec(str(tmp_path / "notes.txt"))
    assert "does not exist" in plugins.check_spec(str(tmp_path / "gone"))
    assert plugins.check_spec("json") is None                       # an importable module
    assert "no file" in plugins.check_spec("surely_no_such_module_here")


def test_settings_save_plugins_and_say_a_restart_is_needed(kit, studio_config):
    app = studio_config
    with pytest.raises(ValueError, match="Not a plugin"):
        app.change_plugins({"add": str(kit / "missing")})
    st = app.change_plugins({"add": f'"{kit}"'})                    # quotes from a copied path are dropped
    assert st["saved"] == [str(kit)] and st["restart"]
    assert app.load_config()["plugins"] == [str(kit)]
    app.start_plugins()                                             # the next start loads it from the settings
    st = app.plugin_state()
    assert not st["restart"] and [(p["name"], p["via"]) for p in st["plugins"]] == [("Test kit", "settings")]
    st = app.change_plugins({"remove": str(kit)})
    assert st["saved"] == [] and st["restart"]


def test_a_broken_saved_plugin_does_not_stop_studio(kit, tmp_path, studio_config):
    app = studio_config
    bad = tmp_path / "bad.py"
    bad.write_text("def register(cm):\n    raise RuntimeError('boom')\n", encoding="utf-8")
    app.save_config({"plugins": [str(bad), str(kit)]})
    app.start_plugins()
    st = app.plugin_state()
    assert [p["name"] for p in st["plugins"]] == ["Test kit"]
    assert "boom" in st["errors"][str(bad)]


def test_the_plugin_argument(kit, studio_config):
    app = studio_config
    app.start_plugins([str(kit)])
    assert [p["via"] for p in app.plugin_state()["plugins"]] == ["--plugin"]
    from cubemason.server import make_server
    plugins._reset_for_tests()
    import asyncio
    names = [t.name for t in asyncio.run(make_server([str(kit)]).list_tools())]
    assert "obelisk" in names


def test_the_mcp_server_takes_the_plugin_argument(kit):
    out = subprocess.run([sys.executable, "-m", "cubemason.server", "--help"], capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and "--plugin" in out.stdout


def test_blueprint_mode_says_a_plugin_kind_has_no_blueprint(kit):
    from cubemason.studio import app
    plugins.load_plugins([str(kit)])
    with pytest.raises(ValueError, match="no blueprint"):
        app.layout({"kind": "obelisk", "name": "ob"})


BLUEPRINT_PLUGIN = '''
from cubemason.plugins import build_blueprint


def ring_bp(size: int = 9, seed: int = 0) -> dict:
    return {"style": "spruce", "seed": seed,
            "buildings": [{"id": "r", "box": [0, 0, size - 1, size - 1], "shape": "octagon", "storeys": 1,
                           "walls": ["stone"], "roof": {"shape": "flat"}}],
            "floors": [{"index": 0, "furniture": [{"building": "r", "type": "t_stool", "x": size // 2, "z": size // 2}]}]}


def ring_house(name: str = "ring", size: int = 9, seed: int = 0) -> str:
    """An octagonal house, built from its blueprint."""
    return build_blueprint(name, ring_bp(size, seed))


def register(cm):
    cm.furniture("t_stool", "a stool", [(0, 0, 0, "oak_slab[type=bottom,waterlogged=false]")])
    cm.tool(ring_house)
    cm.kind("ring_house", ring_house, {"size": (int, 9, None, ""), "seed": int}, blueprint=ring_bp)
'''


def test_a_plugin_kind_with_a_blueprint_goes_through_blueprint_mode(tmp_path):
    from cubemason import furniture
    from cubemason.studio import app
    f = tmp_path / "ringkit.py"
    f.write_text(BLUEPRINT_PLUGIN, encoding="utf-8")
    plugins._reset_for_tests()
    try:
        plugins.load_plugins([str(f)])
        kind = plugins.plugin_kinds()["ring_house"].describe()
        assert kind["blueprint"] is True
        bp = app.layout({"kind": "ring_house", "size": "11"})["blueprint"]
        assert bp["buildings"][0]["shape"] == "octagon" and bp["buildings"][0]["box"] == [0, 0, 10, 10]
        bp["buildings"][0]["storeys"] = 2                                   # edited in the editor
        r = app.construct_blueprint({"blueprint": bp, "name": "ring_edited"})
        assert r["info"]["masses"][0]["storeys"] == 2
        info = json.loads(plugins.plugin_tools()[0]("ring_direct"))
        assert info["masses"][0]["shape"] == "octagon"
        from cubemason import tools
        assert tools.BLUEPRINTS["ring_direct"]["buildings"][0]["shape"] == "octagon"
        cat = app.catalog()
        assert "t_stool" in cat["furniture"] and "hex" in cat["shapes"]
        assert plugins.summary()[0]["furniture"] == ["t_stool"]
    finally:
        furniture.PIECES.pop("t_stool", None)
        plugins._reset_for_tests()
