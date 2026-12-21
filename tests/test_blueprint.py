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


# ------------------------------------------------------------------ houses and street pieces
from cubemason import streets                                     # noqa: E402
from cubemason.house import build_house, house_blueprint         # noqa: E402


@pytest.mark.parametrize("plot", [None, (29, 31)])
def test_a_house_is_built_from_its_blueprint(plot):
    s1, info = build_house("h", 9, 7, 2, "dark_oak", seed=3, plot=plot)
    s2, _ = construct(info["blueprint"], "h")
    assert s1.blocks == s2.blocks and s1.size == s2.size
    assert house_blueprint(9, 7, 2, "dark_oak", seed=3, plot=plot) == info["blueprint"]


def test_a_house_moved_off_its_plot_is_cut_off_with_a_note():
    bp = house_blueprint(9, 7, 1, plot=(25, 25))
    b = bp["buildings"][0]
    b["box"] = [b["box"][0] + 12, b["box"][1], b["box"][2] + 12, b["box"][3]]
    _, info = construct(bp, "h")
    assert any("past the site's edges" in n for n in info["notes"])


@pytest.mark.parametrize("kind", list(streets.PIECES))
def test_street_pieces_are_built_from_their_blueprints(kind):
    s1, info = streets.PIECES[kind](seed=4)
    s2, _ = construct(info["blueprint"], kind)
    assert s1.blocks == s2.blocks and s1.size == s2.size and info["notes"] == []


def test_street_ground_and_lamps_can_be_changed():
    bp = streets.junction_blueprint("ns", style="cobble")
    bp["ground"].append([0, 0, "border"])
    bp["objects"].append({"type": "lamp", "x": 3, "z": 3})
    s, info = construct(bp, "j")
    lanterns = [p for p, b in s.blocks.items() if "lantern" in b]
    assert len(lanterns) == 2 and all(p[2] == 3 for p in lanterns)          # under the lamp's two arms
    assert s.get(0, 0, 0) is not None and info["notes"] == []
    bp["ground"].append([1, 1, "marble"])
    assert any("unknown role" in n for n in construct(bp, "j")[1]["notes"])
