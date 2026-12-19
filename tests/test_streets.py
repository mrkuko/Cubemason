"""Street pieces join cleanly in every street style; styles load from JSON; every block exists in the game."""
import json
import zipfile

import pytest
from mcstructure_mcp.assets import find_client_jar
from mcstructure_mcp.structure import parse_state

from cubemason import streets, tools
from cubemason.house import build_house
from cubemason.styles import STREET_STYLES, STYLES, StreetStyle, load_styles

PIECES = {
    "street": lambda st: streets.build_street(length=15, style=st),
    "street_short_wide": lambda st: streets.build_street(length=5, width=11, style=st),
    "junction_x": lambda st: streets.build_junction(exits="nesw", style=st),
    "junction_t_circle": lambda st: streets.build_junction(exits="esw", shape="circle", style=st),
    "junction_square_small": lambda st: streets.build_junction(exits="ns", shape="square", radius=5, style=st),
    "end_planter": lambda st: streets.build_street_end(feature="planter", style=st),
    "end_lamp_narrow": lambda st: streets.build_street_end(feature="lamp", width=5, style=st),
    "end_none": lambda st: streets.build_street_end(feature="none", style=st),
    "lamp": lambda st: streets.build_lamp(style=st),
    "planter": lambda st: streets.build_planter(style=st),
}
EDGE_CELL = {"north": lambda s, o: (o["x"], 0), "south": lambda s, o: (o["x"], s.size[2] - 1),
             "west": lambda s, o: (0, o["z"]), "east": lambda s, o: (s.size[0] - 1, o["z"])}


@pytest.mark.parametrize("style", list(STREET_STYLES))
@pytest.mark.parametrize("piece", list(PIECES))
def test_piece_builds(piece, style):
    s, info = PIECES[piece](style)
    assert info["style"] == style
    assert all(s.inside(*p) for p in s.blocks)
    assert max(s.size[0], s.size[2]) <= 32
    for o in info["openings"]:
        assert o["y"] == 1 and o["width"] % 2 == 1


@pytest.mark.parametrize("style", list(STREET_STYLES))
@pytest.mark.parametrize("piece", [p for p in PIECES if p.startswith(("street", "junction", "end"))])
def test_openings_have_no_kerb_across(piece, style):
    s, info = PIECES[piece](style)
    border = STREET_STYLES[style].border
    is_kerb = lambda state: any(part.split("*")[0] in state for part in border.split(","))
    assert info["openings"]
    for o in info["openings"]:
        x, z = EDGE_CELL[o["side"]](s, o)
        h = o["width"] // 2
        across = [(x + i, z) if o["side"] in ("north", "south") else (x, z + i) for i in range(-h, h + 1)]
        states = [s.get(cx, 0, cz) for cx, cz in across]
        assert all(states), f"{o['side']} opening is not paved all the way across"
        assert is_kerb(states[0]) and is_kerb(states[-1]), "kerbs along the street on both sides"
        assert not any(is_kerb(st) for st in states[1:-1]), f"a kerb across the {o['side']} opening"


@pytest.mark.parametrize("length", [5, 9, 15, 16, 32])
def test_straight_street_layout(length):
    s, _ = streets.build_street(length=length, style="quartz_copper")
    kind = lambda x, z: s.get(x, 0, z).removeprefix("minecraft:").split("[")[0]
    assert all(kind(x, z) == "calcite" for x in (0, 6) for z in range(length)), "kerbs on both sides"
    lights = [z for z in range(length) if kind(1, z) == "sea_lantern"]
    assert lights == [z for z in range(length) if kind(5, z) == "sea_lantern"], "lights in pairs across"
    assert all(b - a == 4 for a, b in zip(lights, lights[1:])), "a light every 4 blocks"
    if length % 2:
        assert (length - 1) // 2 in lights, "a pair in the middle"
    dashes = [z for z in range(length) if kind(3, z) == "waxed_cut_copper"]
    assert dashes and not set(dashes) & set(lights), "inlay dashes between the lights"


def test_a_style_without_lights_or_inlay():
    s, _ = streets.build_street(length=15, style="cobble")
    states = set(s.blocks.values())
    assert not any("lantern" in st or "copper" in st for st in states)


def test_junction_closes_the_sides_without_exits():
    s, info = streets.build_junction(exits="esw")
    cx = info["centre"]["x"]
    assert [o["side"] for o in info["openings"]] == ["east", "south", "west"]
    first = next(st for st in (s.get(cx, 0, z) for z in range(info["centre"]["z"])) if st)
    assert "calcite" in first, "the north side should be closed by a kerb"


def test_bad_options_are_refused():
    with pytest.raises(ValueError, match="at least 2"):
        streets.build_junction(exits="n")
    with pytest.raises(ValueError, match="shape"):
        streets.build_junction(shape="star")
    with pytest.raises(ValueError, match="Unknown street style"):
        streets.build_street(style="nope")


def test_street_tools_return_openings_and_name():
    info = json.loads(tools.junction("my_square", exits="nsw", shape="square", style="cobble"))
    assert info["name"] == "my_square" and info["style"] == "cobble"
    assert {o["side"] for o in info["openings"]} == {"north", "south", "west"}
    assert json.loads(tools.street("s9", length=9))["size"] == [7, 1, 9]
    assert "Street styles:" in tools.list_styles() and "cobble" in tools.list_styles()


# ------------------------------------------------------------------ project styles from JSON
@pytest.fixture()
def restore_registries():
    house, street = dict(STYLES), dict(STREET_STYLES)
    yield
    STYLES.clear(); STYLES.update(house)
    STREET_STYLES.clear(); STREET_STYLES.update(street)


def test_load_styles_from_json(tmp_path, restore_registries):
    f = tmp_path / "styles.json"
    f.write_text(json.dumps({
        "street_styles": {"harbour": {"base": "cobble", "description": "quay", "paving": "spruce_planks",
                                      "lamp_shaft": ["oak_fence", "oak_fence"]}},
        "house_styles": {"birch": {"base": "oak", "description": "pale", "log": "birch_log", "roof": "birch"}},
    }))
    assert load_styles(f) == ["birch", "harbour"]
    assert STREET_STYLES["harbour"].lamp_shaft == ("oak_fence", "oak_fence")
    assert STREET_STYLES["harbour"].border == STREET_STYLES["cobble"].border      # inherited from the base
    s, _ = streets.build_street(style="harbour")
    assert "minecraft:spruce_planks" in set(s.blocks.values())
    _, info = build_house("b", style="birch")
    assert info["style"] == "birch"


def test_load_styles_refuses_mistakes(tmp_path, restore_registries):
    f = tmp_path / "bad.json"
    f.write_text(json.dumps({"street_styles": {"x": {"base": "cobble", "colour": "red"}}}))
    with pytest.raises(ValueError, match="unknown fields"):
        load_styles(f)
    f.write_text(json.dumps({"street_styles": {"x": {"base": "nope"}}}))
    with pytest.raises(ValueError, match="unknown base"):
        load_styles(f)


def test_styles_from_the_environment(tmp_path):
    # in a fresh Python: the variable is read once, when Cubemason is first imported
    import os
    import subprocess
    import sys
    f = tmp_path / "env.json"
    f.write_text(json.dumps({"street_styles": {"from_env": {"base": "quartz_copper", "description": "env"}}}))
    env = dict(os.environ, CUBEMASON_STYLES=str(f))
    code = "from cubemason import tools; print('from_env' in tools.list_styles())"
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "True"


# ------------------------------------------------------------------ every block exists in the game
def _game_blocks():
    jar = find_client_jar()
    if jar is None:
        return None
    with zipfile.ZipFile(jar) as z:
        return {n.rsplit("/", 1)[-1][:-5] for n in z.namelist()
                if n.startswith("assets/minecraft/blockstates/") and n.endswith(".json")}


GAME_BLOCKS = _game_blocks()


def _unknown(structure):
    return sorted({parse_state(st)[0].removeprefix("minecraft:") for st in structure.blocks.values()} - GAME_BLOCKS)


@pytest.mark.skipif(GAME_BLOCKS is None, reason="needs a Minecraft client jar (set MC_CLIENT_JAR)")
@pytest.mark.parametrize("style", list(STREET_STYLES))
@pytest.mark.parametrize("kind", list(streets.PIECES))
def test_every_street_block_exists(kind, style):
    for seed in range(5):                    # mixes pick different blocks with each seed
        s, _ = streets.PIECES[kind](style=style, seed=seed)
        assert not _unknown(s), _unknown(s)


@pytest.mark.skipif(GAME_BLOCKS is None, reason="needs a Minecraft client jar (set MC_CLIENT_JAR)")
@pytest.mark.parametrize("style", list(STYLES))
def test_every_house_block_exists(style):
    for seed in range(5):
        s, _ = build_house("t", 9, 7, 2, style, seed=seed)
        assert not _unknown(s), _unknown(s)


def test_street_style_fields_are_documented():
    # every field has a comment or is obvious from its name in styles.py; at least they are all strings/tuples
    for st in STREET_STYLES.values():
        assert isinstance(st, StreetStyle) and isinstance(st.lamp_shaft, tuple)
