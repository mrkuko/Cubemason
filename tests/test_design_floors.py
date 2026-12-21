"""Staged design, milestone 2: rooms and partitions, stairs of every kind, ladders, atria, chimneys, slab holes,
and reachability per walker (docs/design-staged-building.md, stage 4)."""
import json

import pytest

from cubemason.design.build import build
from cubemason.design.floors import auto_splits, split_rooms
from cubemason.design.model import derive, new_design
from cubemason.design.reach import reachable
from cubemason.design.rules import GENERIC, PLAYER, Ruleset, Walker
from cubemason.design.session import Session


def house(storeys=3, width=11, depth=9, h=4, style="spruce"):
    d = new_design()
    d["brief"] = {"kind": "house", "style": style}
    d["core"] = {"shape": "box", "width": width, "depth": depth, "storeys": storeys, "storey_height": h,
                 "front": "S", "setback": {}}
    d["structure"] = {"system": "frame", "walls": [], "piers": [], "roof": {"shape": "gable", "ridge": "x"}}
    return d


def with_rooms(d, rules=GENERIC):
    r = derive(d, rules)
    for st in r.storeys:
        types = ["living", "kitchen"] if st.index == 0 else ["bedroom", "bedroom"]
        d["floors"][str(st.index)] = {"splits": auto_splits(st.index, st.inner, types), "types": {}}
    return d


def reach(d, r, walker):
    s = build(d, r, partitions=False)
    seen = reachable(s, walker, [(x, 1, z) for x, z in r.storeys[0].inner])
    return [any((x, st.y + 1, z) in seen for x, z in st.inner) for st in r.storeys]


# ------------------------------------------------------------------ rooms
def test_rooms_split_by_programme_and_keep_their_ids():
    d = with_rooms(house())
    r = derive(d, GENERIC)
    assert sorted(r.rooms[0]) == ["R0a", "R0b"] and r.rooms[0]["R0a"].area > r.rooms[0]["R0b"].area
    assert r.partitions[0] and not set(r.partitions[0]) & r.rooms[0]["R0a"].cells
    d["core"]["width"] = 15                                             # wider: the same rooms, bigger
    r2 = derive(d, GENERIC)
    assert sorted(r2.rooms[0]) == ["R0a", "R0b"] and r2.rooms[0]["R0a"].area > r.rooms[0]["R0a"].area


def test_a_split_that_leaves_nothing_is_ignored():
    rooms, walls = split_rooms(0, {(0, 0), (1, 0)}, [{"room": "R0", "axis": "z", "at": .5}], {})
    assert list(rooms) == ["R0"] and not walls


def test_a_room_too_small_for_its_type_is_an_issue():
    d = house(storeys=1, width=7, depth=5)
    d["floors"]["0"] = {"splits": [], "types": {"R0": "tavern"}}
    r = derive(d, GENERIC)
    assert any("too small for a tavern" in i["what"] and i["stage"] == 4 for i in r.issues)


# ------------------------------------------------------------------ vertical elements
@pytest.mark.parametrize("kind", ["straight", "L", "U", "spiral", "ladder"])
def test_every_kind_that_is_accepted_gets_a_player_up_three_storeys(kind):
    """Whatever placement the program accepts must really be climbable."""
    d = with_rooms(house(width=13, depth=11))
    accepted = None
    for r0 in ("R0a", "R0b"):
        for w0 in "NESW":
            for r1 in ("R1a", "R1b"):
                for w1 in "NESW":
                    d["vertical"] = [{"id": "V1", "kind": kind, "room": r0, "wall": w0},
                                     {"id": "V2", "kind": kind, "room": r1, "wall": w1}]
                    r = derive(d, GENERIC)
                    if not any(v.error for v in r.verticals):
                        accepted = (r0, w0, r1, w1)
                        assert reach(d, r, PLAYER) == [True, True, True], accepted
                        if kind != "ladder":                            # real steps: no jumping needed
                            assert reach(d, r, Walker("no_jump", 1.8, .6, step=.5, jump=.5)) == [True, True, True]
                        assert not [i for i in r.issues if i["stage"] == 4], accepted
    assert accepted, f"no place for a {kind} stair at all"


def test_without_a_way_up_nobody_gets_there():
    d = with_rooms(house())
    r = derive(d, GENERIC)
    assert sum("has no way up" in i["what"] for i in r.issues) == 2
    assert reach(d, r, PLAYER) == [True, False, False]


def test_a_stair_that_does_not_fit_says_so():
    d = with_rooms(house())
    d["vertical"] = [{"id": "V1", "kind": "straight", "room": "R0a", "wall": "E"}]   # it would land in a wall upstairs
    r = derive(d, GENERIC)
    assert r.verticals[0].error and "does not fit" in r.verticals[0].error


def test_an_atrium_is_a_way_up_only_for_flyers():
    d = with_rooms(house(storeys=2))
    d["vertical"] = [{"id": "A1", "kind": "atrium", "room": "R0a", "wall": "N", "r": 1.5}]
    r = derive(d, GENERIC)
    assert any("no way up from storey 1 for the player" in i["what"] for i in r.issues)
    flyer = Walker("flyer", 1.8, .6, flies=True)
    rules = Ruleset("fly", "test", walkers=(flyer,))
    r2 = derive(d, rules)
    assert not [i for i in r2.issues if "no way up" in i["what"]]
    assert reach(d, r2, flyer)[1]


def test_a_wide_walker_needs_a_wide_stair():
    wide = Walker("wide", 2.5, 1.7)
    rules = Ruleset("wide", "test", walkers=(wide,), storey_height=5)
    d = with_rooms(house(storeys=2, width=15, depth=11, h=5))
    d["vertical"] = [{"id": "V1", "kind": "straight", "room": "R0a", "wall": "W", "width": 1}]
    r = derive(d, rules)
    assert any("no way up" in i["what"] and "wide" in i["what"] for i in r.issues)
    d["vertical"][0]["width"] = 2
    r = derive(d, rules)
    assert not r.verticals[0].error and not [i for i in r.issues if "no way up" in i["what"]]


def test_a_chimney_goes_up_through_the_roof():
    d = with_rooms(house(storeys=2))
    d["vertical"] = [{"id": "C1", "kind": "chimney", "room": "R0a", "wall": "N"},
                     {"id": "V1", "kind": "straight", "room": "R0a", "wall": "W"}]
    r = derive(d, GENERIC)
    c = r.verticals[0]
    assert not c.error and "campfire" in c.blocks[0][3]
    s = build(d, r)
    x, z = c.blocks[0][0], c.blocks[0][2]
    assert max(y for (bx, y, bz) in s.blocks if (bx, bz) == (x, z)) >= r.top_y


# ------------------------------------------------------------------ the session at stage 4
def at_stage_4(storeys=3):
    s = Session("t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"width": 11, "depth": 9, "storeys": storeys})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    assert s.stage == 4
    return s


def test_done_when_every_storey_is_reached_by_stairs_against_walls_the_ai_chose():
    s = at_stage_4(3)
    assert "error" not in s.call("set_rooms", {"storey": 0, "rooms": ["living", "kitchen"]})
    assert "error" not in s.call("set_rooms", {"storey": 1, "rooms": ["bedroom", "bedroom"]})
    assert "error" not in s.call("set_rooms", {"storey": 2, "rooms": ["storage"]})
    out = s.call("next_stage")
    assert "issues" in out["error"]                                     # no way up yet
    out = s.call("add_stairs", {"room": "R0a", "wall": "N", "kind": "U"})
    assert "error" not in out, out
    out = s.call("add_stairs", {"room": "R1a", "wall": "N", "kind": "spiral"})
    assert "error" not in out, out
    assert not s.call("status")["issues"]
    out = s.call("next_stage")
    assert s.waiting == "B", out


def test_a_refused_stair_offers_places_that_fit():
    s = at_stage_4(2)
    s.call("set_rooms", {"storey": 0, "rooms": ["living", "kitchen"]})
    out = s.call("add_stairs", {"room": "R0a", "wall": "N"})
    assert "does not fit" in out["error"] and out["options"]
    opt = out["options"][0]
    args = dict(kv.split("=") for kv in opt[opt.index("(") + 1:-1].split(", "))
    out = s.call("add_stairs", args) if opt.startswith("add_stairs") else s.call("add_ladder", args)
    assert "error" not in out, out


def test_partitions_and_room_types():
    s = at_stage_4(1)
    out = s.call("add_partition", {"room": "R0", "axis": "z", "at": .6})
    assert "R0a" in out["changed"][0]
    assert "error" not in s.call("set_room", {"room": "R0b", "type": "kitchen"})
    out = s.call("set_room", {"room": "R0b", "type": "spaceship"})
    assert "kitchen" in out["options"]
    out = s.call("set_room", {"room": "R9", "type": "kitchen"})
    assert any(o.startswith("R0a") for o in out["options"])
    s.call("remove_partition", {"room": "R0"})
    assert sorted(s.derived.rooms[0]) == ["R0"]


def test_stage_4_suggestions_finish_the_stage():
    s = at_stage_4(3)
    for _ in range(3):
        s.call("accept_suggestion")
    assert not s.open_issues()
    assert s.call("next_stage") and s.waiting == "B"


def test_stage_4_issues_wait_for_stage_4():
    s = Session("t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"width": 11, "depth": 9, "storeys": 3})
    assert not s.open_issues()                                          # no "no way up" at massing


def test_stage_4_tools_and_the_plan(tmp_path, monkeypatch):
    from mcstructure_mcp import server as base
    from cubemason.design import plan, tools as dt
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    dt.design_start("floors_t", new=True)
    s = dt.current()
    for c in ("accept_suggestion", "next_stage"):
        s.call(c)
    s.call("set_massing", {"width": 11, "depth": 9, "storeys": 2})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    out = json.loads(dt.design_set_rooms(0, ["living", "kitchen"]))
    assert "R0a living" in out["changed"][0]
    out = json.loads(dt.design_add_stairs("R0a", "E"))
    assert "ST1" in out["changed"][0] and "ST1: straight" in out["summary"]
    svg = plan.svg(s.derived, 0)
    assert "R0a" in svg and "ST1 ↑" in svg
    assert "ST1 ↓" in plan.svg(s.derived, 1)
