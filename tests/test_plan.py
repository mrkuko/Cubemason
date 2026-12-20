"""Plans: masses, wall kinds, roofs, rooms, yard features, presets, and the building tool."""
import asyncio
import json
from collections import Counter

import pytest
from mcstructure_mcp import server as base

from cubemason import tools
from cubemason.core import Canvas
from cubemason.plan import build_plan
from cubemason.presets import PRESETS
from cubemason.rooms import ROOMS
from cubemason.server import make_server
from cubemason.styles import STYLES, get_style
from mcstructure_mcp.structure import Structure
from test_streets import GAME_BLOCKS, _unknown

L_HOUSE = [
    {"id": "main", "width": 11, "depth": 7, "storeys": 2},
    {"id": "wing", "attach_to": "main", "side": "south", "align": "end", "width": 5, "depth": 6},
    {"id": "shed", "attach_to": "main", "side": "west", "width": 4, "depth": 5, "roof": "lean_to", "walls": "timber"},
]
FARM = [
    {"id": "hall", "width": 9, "depth": 13, "storeys": 2, "ridge": "z"},
    {"id": "kitchen", "attach_to": "hall", "side": "east", "align": "start", "offset": 1, "width": 6, "depth": 7,
     "roof": "lean_to"},
]
SINGLE = [{"width": 9, "depth": 7, "storeys": 2}]


def _check(s, info):
    """What every build must get right."""
    assert all(s.inside(*p) for p in s.blocks)
    assert all("shape=" in b for b in s.blocks.values() if "_stairs[" in b)     # never left to the game
    for d in info["doors"]:
        assert "door" in s.get(d["x"], 1, d["z"])
    for w in info["doorways"]:                                                   # open between masses
        assert s.get(w["x"], w["y"], w["z"]) in (None, "minecraft:air")
        assert s.get(w["x"], w["y"] + 1, w["z"]) in (None, "minecraft:air")


@pytest.mark.parametrize("style", list(STYLES))
@pytest.mark.parametrize("plan", [L_HOUSE, FARM, SINGLE], ids=["l_house", "farm", "single"])
def test_plans_build_in_every_style(style, plan):
    s, info = build_plan("t", plan, style)
    _check(s, info)
    assert len(info["masses"]) == len(plan)
    assert info["doors"]
    assert bool(info["chimneys"]) == (STYLES[style].roof_shape != "flat")    # no chimney on a flat roof


@pytest.mark.parametrize("name", list(PRESETS))
def test_presets_build(name):
    p = PRESETS[name]
    s, info = build_plan(name, p["masses"], p["style"], features=p["features"])
    _check(s, info)
    assert len(info["features"]) == len(p["features"])
    free = [m for m in p["masses"] if "attach_to" not in m and m.get("door") != "none"]
    assert len(info["doors"]) == len(free), info["notes"]


@pytest.mark.skipif(GAME_BLOCKS is None, reason="needs a Minecraft client jar (set MC_CLIENT_JAR)")
@pytest.mark.parametrize("name", list(PRESETS))
def test_every_preset_block_exists(name):
    p = PRESETS[name]
    for seed in range(3):
        s, _ = build_plan(name, p["masses"], p["style"], seed=seed, features=p["features"])
        assert not _unknown(s), _unknown(s)


@pytest.mark.skipif(GAME_BLOCKS is None, reason="needs a Minecraft client jar (set MC_CLIENT_JAR)")
@pytest.mark.parametrize("style", list(STYLES))
def test_every_plan_block_exists(style):
    masses = [{"id": "a", "width": 9, "depth": 9, "storeys": 2, "rooms": [list(ROOMS)[:3], list(ROOMS)[3:6]]},
              {"attach_to": "a", "side": "east", "width": 9, "depth": 9, "rooms": [list(ROOMS)[6:9]]},
              {"attach_to": "a", "side": "west", "width": 9, "depth": 9, "rooms": [list(ROOMS)[9:]],
               "roof": "lean_to"}]
    features = [{"type": t, "attach_to": "a", "side": side, "gap": 3}
                for t, side in (("field", "north"), ("pen", "south"))]
    s, _ = build_plan("t", masses, style, features=features)
    assert not _unknown(s), _unknown(s)


def test_attached_masses_share_a_wall_and_get_a_doorway():
    _, info = build_plan("t", L_HOUSE)
    walls = {m["id"]: m["walls"] for m in info["masses"]}
    assert walls["wing"]["z1"] == walls["main"]["z2"]
    assert walls["shed"]["x2"] == walls["main"]["x1"]
    assert {tuple(w["between"]) for w in info["doorways"]} == {("main", "wing"), ("main", "shed")}


def test_no_jetty_against_an_attached_mass():
    _, info = build_plan("t", FARM)
    assert info["masses"][0]["jetty"] == []
    assert any("no jetty" in n for n in info["notes"])
    _, info = build_plan("t", SINGLE)
    assert info["masses"][0]["jetty"] == ["north", "south"]
    _, info = build_plan("t", SINGLE, "brick")                  # brick upper floors don't overhang
    assert info["masses"][0]["jetty"] == []


def test_rough_join_is_reported():
    _, info = build_plan("t", L_HOUSE)
    assert any(n.startswith("wing: its roof") for n in info["notes"])


@pytest.mark.parametrize("walls,expect", [
    ("log", "spruce_log[axis=x]"), ("brick", "minecraft:stone_bricks"), ("plaster", "calcite"),
    ("stone_then_timber", "spruce_log[axis=y]")])
def test_wall_kinds(walls, expect):
    s, info = build_plan("t", [{"width": 9, "depth": 7, "storeys": 2, "walls": walls}])
    w = info["masses"][0]["walls"]
    wall = [b for (x, y, z), b in s.blocks.items() if z == w["z1"] and 1 <= y <= 7]
    assert any(expect in b for b in wall), Counter(wall).most_common(5)


@pytest.mark.parametrize("roof", ["gable", "hipped", "flat", "lean_to"])
def test_roofs(roof):
    s, info = build_plan("t", [{"width": 9, "depth": 7, "roof": roof}])
    m = info["masses"][0]
    assert m["roof"] == roof
    above = [b for (x, y, z), b in s.blocks.items() if y > m["roof_plate_y"]]
    assert above
    if roof == "hipped":
        assert any("shape=outer_" in b for b in above)
    if roof == "flat":
        assert m["top_y"] == m["roof_plate_y"] + 2


def test_rooms_divide_a_floor():
    s, info = build_plan("t", [{"width": 13, "depth": 7, "rooms": [["shop", "bakery", "storage"]]}])
    placed = info["furniture"]["m0"][0]
    assert set(placed) == {"shop", "bakery", "storage"}
    assert "smoker" in placed["bakery"] and "counter" in placed["shop"]
    w = info["masses"][0]["walls"]
    # two partitions across the room, each with a doorway
    gable = get_style("spruce").gable
    walls_x = [x for x in range(w["x1"] + 2, w["x2"] - 1)
               if sum(1 for z in range(w["z1"] + 1, w["z2"]) if s.get(x, 2, z) == f"minecraft:{gable}") >= 3]
    assert len(walls_x) == 2


def test_too_many_rooms_are_reported():
    _, info = build_plan("t", [{"width": 7, "depth": 5, "rooms": [["shop", "bakery", "storage", "library"]]}])
    assert any("room for only" in n for n in info["notes"])


@pytest.mark.parametrize("room", list(ROOMS))
def test_every_room_type_furnishes(room):
    s = Structure((12, 6, 10))
    c = Canvas(s, 1)
    got = tools.parts.furnish(c, 1, 1, 8, 6, 0, get_style("oak"), room)
    assert got, room


def test_features():
    feats = [{"type": "field", "id": "f", "attach_to": "m0", "side": "east", "width": 11, "depth": 9,
              "crop": "carrots"},
             {"type": "pen", "attach_to": "f", "side": "south", "gap": 1},
             {"type": "well", "attach_to": "m0", "side": "west"}]
    s, info = build_plan("t", SINGLE, features=feats)
    blocks = Counter(b.split("[")[0] for b in s.blocks.values())
    assert blocks["minecraft:farmland"] > 40 and blocks["minecraft:carrots"] > 40
    assert blocks["minecraft:water"] > 5
    assert blocks["minecraft:spruce_fence_gate"] == 1
    pen = info["features"][1]
    assert pen["gate"]["side"] == "north"                       # towards the field it stands next to


@pytest.mark.parametrize("plan,features,message", [
    ([{"width": 9, "depth": 7}, {"x": 3, "z": 2, "width": 5, "depth": 5}], [], "overlap"),
    ([{"width": 9, "depth": 7, "colour": "red"}], [], "unknown fields"),
    ([{"width": 9, "depth": 7}, {"attach_to": "nope", "side": "east"}], [], "not an earlier mass"),
    ([{"width": 9, "depth": 7}, {"width": 5, "depth": 5}], [], "attach_to"),
    ([{"width": 9, "depth": 7, "roof": "dome"}], [], "roof must be"),
    ([{"width": 9, "depth": 7, "walls": "glass"}], [], "wall kind"),
    ([{"width": 9, "depth": 7, "rooms": ["ballroom"]}], [], "unknown room types"),
    ([{"width": 9, "depth": 7}, {"attach_to": "m0", "side": "up"}], [], "side must be"),
    ([{"width": 9, "depth": 7}], [{"type": "castle"}], "type must be"),
    ([{"width": 9, "depth": 7}], [{"type": "field", "attach_to": "m0", "side": "east", "gap": -3}], "runs into"),
    ([{"width": 9, "depth": 7}], [{"type": "field", "side": "east"}, {"type": "pen", "side": "east"}], "overlap"),
])
def test_bad_plans_are_explained(plan, features, message):
    with pytest.raises(ValueError, match=message):
        build_plan("t", plan, features=features)


def test_doors_default_and_none():
    masses = [{"id": "a", "width": 7, "depth": 7}, {"id": "b", "x": 12, "z": 0, "width": 7, "depth": 7},
              {"attach_to": "a", "side": "north", "width": 5, "depth": 4}]
    _, info = build_plan("t", masses)
    assert sorted(d["mass"] for d in info["doors"]) == ["a", "b"]
    masses[1]["door"] = "none"
    _, info = build_plan("t", masses)
    assert [d["mass"] for d in info["doors"]] == ["a"]


def test_building_tool_presets_and_doors():
    info = json.loads(tools.building("plan_walk", L_HOUSE, style="oak"))
    assert info["blocks"] > 1000
    report = base.check_walkable("plan_walk")
    assert not [line for line in report.splitlines() if line.strip().startswith("[door]")], report
    info = json.loads(tools.building("farm_test", preset="farm"))
    assert {f["type"] for f in info["features"]} >= {"field", "pen", "well"}
    assert json.loads(tools.list_presets("bakery"))["style"] == "dark_oak"
    assert "farm" in tools.list_presets()
    for word in ("Wall kinds", "Room types", "Yard features", "hipped"):
        assert word in tools.list_styles()
    with pytest.raises(ValueError, match="preset"):
        tools.building("empty")
    names = {t.name for t in asyncio.run(make_server().list_tools())}
    assert {"building", "list_presets"} <= names
    assert "attach_to" in tools.building.__doc__ and "crop" in tools.building.__doc__
