import asyncio
import json

import pytest
from mcstructure_mcp import server as base

from cubemason import tools
from cubemason.plan import build_plan
from cubemason.server import make_server
from cubemason.styles import STYLES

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


@pytest.mark.parametrize("style", list(STYLES))
@pytest.mark.parametrize("plan", [L_HOUSE, FARM, SINGLE], ids=["l_house", "farm", "single"])
def test_plans_build(style, plan):
    s, info = build_plan("t", plan, style)
    assert all(s.inside(*p) for p in s.blocks)
    assert len(info["masses"]) == len(plan)
    d = info["doors"][0]
    assert "door" in s.get(d["x"], 1, d["z"])
    assert info["chimneys"]
    assert all("shape=straight" in b for b in s.blocks.values() if "_stairs[" in b)
    for w in info["doorways"]:                          # doorways between masses are open
        assert s.get(w["x"], w["y"], w["z"]) in (None, "minecraft:air")
        assert s.get(w["x"], w["y"] + 1, w["z"]) in (None, "minecraft:air")


def test_attached_masses_share_a_wall_and_get_a_doorway():
    _, info = build_plan("t", L_HOUSE)
    walls = {m["id"]: m["walls"] for m in info["masses"]}
    assert walls["wing"]["z1"] == walls["main"]["z2"]
    assert walls["shed"]["x2"] == walls["main"]["x1"]
    assert {tuple(w["between"]) for w in info["doorways"]} == {("main", "wing"), ("main", "shed")}


def test_no_jetty_against_an_attached_mass():
    _, info = build_plan("t", FARM)
    hall = info["masses"][0]
    assert hall["jetty"] == []
    assert any("no jetty" in n for n in info["notes"])
    _, info = build_plan("t", SINGLE)
    assert info["masses"][0]["jetty"] == ["north", "south"]


def test_rough_join_is_reported():
    _, info = build_plan("t", L_HOUSE)
    assert any(n.startswith("wing: its roof") for n in info["notes"])


@pytest.mark.parametrize("plan,message", [
    ([{"width": 9, "depth": 7}, {"x": 3, "z": 2, "width": 5, "depth": 5}], "overlap"),
    ([{"width": 9, "depth": 7, "colour": "red"}], "unknown fields"),
    ([{"width": 9, "depth": 7}, {"attach_to": "nope", "side": "east"}], "not an earlier mass"),
    ([{"width": 9, "depth": 7}, {"width": 5, "depth": 5}], "attach_to"),
    ([{"width": 9, "depth": 7, "roof": "dome"}], "roof must be"),
    ([{"width": 9, "depth": 7}, {"attach_to": "m0", "side": "up"}], "side must be"),
])
def test_bad_plans_are_explained(plan, message):
    with pytest.raises(ValueError, match=message):
        build_plan("t", plan)


def test_building_tool_and_its_doors():
    info = json.loads(tools.building("plan_walk", L_HOUSE, "oak"))
    assert info["blocks"] > 1000
    report = base.check_walkable("plan_walk")
    assert not [line for line in report.splitlines() if line.strip().startswith("[door]")], report
    names = {t.name for t in asyncio.run(make_server().list_tools())}
    assert "building" in names
    assert "attach_to" in tools.building.__doc__
