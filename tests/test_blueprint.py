"""Blueprints: a plan is laid out as a blueprint (no blocks), the blueprint can be changed, and the 3D model is
built exactly from it."""
import copy
import json

import pytest
from mcstructure_mcp import server as base

from cubemason import furniture, tools
from cubemason.construct import Building, construct, room_regions
from cubemason.plan import build_plan, plan_to_blueprint
from cubemason.presets import PRESETS

BAKERY = PRESETS["bakery"]


def bakery():
    return plan_to_blueprint(BAKERY["masses"], BAKERY["style"], features=BAKERY["features"])


def opening(bp, kind, floor=0):
    return next(o for o in bp["floors"][floor]["openings"] if o["kind"] == kind)


def test_a_blueprint_is_data_only():
    bp = bakery()
    json.dumps(bp)                                              # plain data: it can be saved, sent and edited
    assert {b["id"] for b in bp["buildings"]} == {"bakery", "store"}
    f0 = bp["floors"][0]
    assert {r["type"] for r in f0["rooms"]} >= {"shop", "bakery", "storage"}
    assert any(o["kind"] == "door" and o["width"] == 2 for o in f0["openings"])
    assert any(p["type"] == "oven" for p in f0["furniture"])
    assert f0["partitions"] and bp["yard"]


@pytest.mark.parametrize("name", list(PRESETS))
def test_building_a_plan_goes_through_its_blueprint(name):
    p = PRESETS[name]
    s1, info = build_plan(name, p["masses"], p["style"], features=p["features"])
    s2, _ = construct(info["blueprint"], name)
    assert s1.blocks == s2.blocks                               # the same blueprint, the same blocks


def test_moving_a_window_in_the_blueprint_moves_it_in_3d():
    bp = bakery()
    w = opening(bp, "window")
    s, _ = construct(bp, "a")
    glass = {p for p, b in s.blocks.items() if "glass" in b}
    moved = copy.deepcopy(bp)
    m = opening(moved, "window")
    m["x" if m["side"] in ("north", "south") else "z"] += 1
    s2, info = construct(moved, "a")
    glass2 = {p for p, b in s2.blocks.items() if "glass" in b}
    assert glass != glass2 and not [n for n in info["notes"] if "window" in n]
    assert w != m


def test_added_furniture_is_built_and_misplaced_things_are_left_out_with_a_note():
    bp = bakery()
    b = bp["buildings"][0]
    x1, z1, x2, z2 = b["box"]
    bp["floors"][1]["furniture"] = []                         # an empty floor, then one piece put by hand
    bp["floors"][1]["furniture"].append({"building": "bakery", "type": "anvil", "x": x1 + 2, "z": z1 + 2,
                                         "facing": "east"})
    bp["floors"][0]["openings"].append({"kind": "window", "building": "bakery", "x": x1 + 3, "z": z1 + 3})
    bp["floors"][0]["furniture"].append({"building": "bakery", "type": "bed", "x": x2 + 9, "z": z2 + 9})
    s, info = construct(bp, "b")
    assert any("anvil" in v for v in s.blocks.values())
    assert any("isn't on a wall" in n for n in info["notes"])
    assert any("bed" in n and "left out" in n for n in info["notes"])


def test_rooms_follow_the_partitions():
    bp = bakery()
    b = Building(bp["buildings"][0], bp["style"])
    names = sorted(n for n, _ in room_regions(b, 0, bp["floors"][0]))
    assert names == ["bakery", "shop"]
    bp["floors"][0]["partitions"] = [p for p in bp["floors"][0]["partitions"] if p["building"] != "bakery"]
    assert len(room_regions(b, 0, bp["floors"][0])) == 1     # no partition: one room


def test_furniture_pieces_turn():
    p = {"type": "bed", "x": 5, "z": 5, "facing": "north"}
    assert furniture.cells(p) == [(5, 5), (5, 6)]
    assert furniture.cells(dict(p, facing="east")) == [(5, 5), (4, 5)]
    assert "facing=east" in furniture.blocks(dict(p, facing="east"), "oak", "lantern")[0][3]


def test_propose_building_shows_a_blueprint_and_builds_nothing():
    before = set(base.STRUCTURES)
    r = json.loads(tools.propose_building("proposed_bakery", BAKERY["masses"], BAKERY["features"], "dark_oak",
                                          note="a corner bakery"))
    assert r["proposed"] == "proposed_bakery" and "Stop here" in r["next"]
    assert tools.PROPOSAL["blueprint"]["buildings"] and tools.PROPOSAL["note"] == "a corner bakery"
    assert set(base.STRUCTURES) == before
