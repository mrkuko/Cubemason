"""Staged design, milestone 3: the entrance, doors and the access check from the street; windows by rule and
by bay, and daylight (docs/design-staged-building.md, stages 6 and 7)."""
import json

from cubemason.design.build import build
from cubemason.design.model import derive
from cubemason.design.rules import Ruleset, Walker
from cubemason.design.session import Session


def at_stage(stage: int, storeys: int = 2, rooms=(("living", "kitchen"), ("bedroom", "bedroom", "storage")),
             rules: str = "generic") -> Session:
    s = Session("t", rules)
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"width": 11, "depth": 9, "storeys": storeys})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    for i, r in enumerate(rooms[:storeys]):
        assert "error" not in s.call("set_rooms", {"storey": i, "rooms": list(r)})
    s.call("accept_suggestion")                                         # the stairs
    s.call("next_stage")
    s.call("approve", {"approval": "B"}, by="person")
    assert s.stage == 6
    if stage == 7:
        for _ in range(4):
            s.call("accept_suggestion")
        s.call("next_stage")
        assert s.stage == 7
    return s


def bid(s, x, y, z):
    b = s.get(x, y, z)
    return None if b is None else b.split("[")[0].removeprefix("minecraft:")


# ------------------------------------------------------------------ doors
def test_stage_6_needs_an_entrance():
    s = at_stage(6)
    out = s.call("next_stage")
    assert "issues to fix" in out["error"] and "set_entrance" in " ".join(out["options"])
    assert any(i["what"] == "no entrance yet" for i in out["issues"])


def test_the_entrance_goes_on_the_ground_storey_and_lets_people_in():
    s = at_stage(6)
    out = s.call("set_entrance", {"segment": "S.1@1"})
    assert "ground storey" in out["error"] and "S.1@0" in out["options"]
    out = s.call("set_entrance", {"segment": "S.1@0"})
    assert "entrance in S.1@0 (front)" in out["changed"][0]
    d = s.derived
    ent = next(x for x in d.doors if x.kind == "entrance")
    struct = build(s.design, d)
    x, z = ent.cells[0]
    assert bid(struct, x, 1, z).endswith("_door")
    assert bid(struct, x, 0, z + 2) not in (None, "air")                   # the path out to the street
    # the rooms behind partitions cannot be reached yet: the issues name the doors that would help
    issues = out["issues"]
    assert issues and all("cannot get into" in i["what"] for i in issues)
    assert any(f.startswith("add_door(") for i in issues for f in i["fix"])


def test_doors_until_every_room_is_reached():
    s = at_stage(6)
    for _ in range(4):
        s.call("accept_suggestion")
    assert not s.open_issues(), s.open_issues()
    d = s.derived
    assert {x.kind for x in d.doors} == {"entrance", "door"}
    assert all(not x.error for x in d.doors)
    assert s.call("next_stage")["stage"] == "7 windows"


def test_a_door_between_rooms_that_do_not_meet_is_refused_with_neighbours():
    s = at_stage(6, rooms=(("living", "kitchen", "storage"), ("bedroom",)))
    s.call("set_entrance", {"segment": "S.1@0"})
    rooms = sorted(s.derived.rooms[0])
    far = [(a, b) for a in rooms for b in rooms if a < b and b not in s.neighbours(a)]
    if far:
        a, b = far[0]
        out = s.call("add_door", {"room": a, "to": b})
        assert "do not share" in out["error"] and all(o.startswith("add_door(") for o in out["options"])
    out = s.call("add_door", {"room": rooms[0], "to": "outside"})
    assert "error" not in out, out


def test_tall_walkers_get_open_doorways():
    from cubemason.design.rules import register_ruleset
    register_ruleset(Ruleset("tall_t", "test", walkers=(Walker("tall", 2.6, 1),), storey_height=5))
    s = Session("t", "tall_t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"width": 11, "depth": 9, "storeys": 1, "storey_height": 5})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_rooms", {"storey": 0, "rooms": ["living", "kitchen"]})
    s.call("next_stage")
    s.call("approve", {"approval": "B"}, by="person")
    for _ in range(3):
        s.call("accept_suggestion")
    d = s.derived
    assert d.doors and all(not x.leaf and x.height >= 3 for x in d.doors)
    assert not s.open_issues(), s.open_issues()                         # and the tall one gets everywhere


# ------------------------------------------------------------------ windows
def test_windows_fill_the_bays_and_keep_off_doors_and_stairs():
    s = at_stage(7)
    out = s.call("fill_windows", {"rule": "every_bay"})
    assert "windows: every_bay" in out["changed"][0]
    d = s.derived
    doors = {(x.storey, c) for x in d.doors for c in x.cells}
    assert d.windows and not any((w.storey, c) in doors for w in d.windows for c in w.cells)
    every = len(d.windows)
    s.call("fill_windows", {"rule": "every_other"})
    assert 0 < len(s.derived.windows) < every
    struct = build(s.design, s.derived)
    w = s.derived.windows[0]
    x, z = w.cells[0]
    assert "glass" in bid(struct, x, s.derived.storeys[w.storey].y + 2, z)


def test_single_windows_by_bay():
    s = at_stage(7)
    s.call("fill_windows", {"rule": "none"})
    seg = next(x for x in s.derived.storeys[1].segments if x.kind == "solid")
    out = s.call("add_window", {"bay": f"{seg.id}.b1", "width": 1})
    assert "added" in out["changed"][0] and [w.id for w in s.derived.windows] == [f"{seg.id}.b1"]
    out = s.call("add_window", {"bay": f"{seg.id}.b9"})
    assert f"{seg.id}.b1" in out["options"]
    s.call("fill_windows", {"rule": "every_bay"})
    s.call("remove_window", {"bay": f"{seg.id}.b1"})
    assert f"{seg.id}.b1" not in [w.id for w in s.derived.windows]


def test_every_room_needs_daylight():
    s = at_stage(7)
    s.call("fill_windows", {"rule": "none"})
    issues = [i for i in s.open_issues() if "has no window" in i["what"]]
    assert issues and not any("storage" in i["what"] for i in issues)
    s.call("accept_suggestion") if s.suggestions() else None
    s.call("fill_windows", {"rule": "every_bay"})
    assert not [i for i in s.open_issues() if "has no window" in i["what"]]


def test_the_whole_way_to_a_finished_house():
    from mcstructure_mcp import server as base
    s = at_stage(7)
    s.call("accept_suggestion")
    out = s.call("next_stage")
    assert s.waiting == "C", out
    s.call("approve", {"approval": "C"}, by="person")
    assert s.stage == 8
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("approve", {"approval": "D"}, by="person")
    out = s.call("finish")
    assert "built 't'" in out["changed"][0]
    struct = base.STRUCTURES["t"]
    assert any(b.split("[")[0].endswith("_door") for b in struct.blocks.values())
    assert any("glass" in b for b in struct.blocks.values())


def test_stage_6_and_7_tools_and_plan(tmp_path, monkeypatch):
    from mcstructure_mcp import server as base
    from cubemason.design import plan, tools as dt
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    dt.design_start("open_t", new=True)
    s = at_stage(6)
    dt.SESSIONS["open_t"] = s
    dt.CURRENT["name"] = "open_t"
    out = json.loads(dt.design_set_entrance("S.1@0"))
    assert "entrance" in out["changed"][0]
    out = json.loads(dt.design_add_door("R0a", "R0b"))
    assert "D1" in out["changed"][0] or "error" in out
    svg = plan.svg(s.derived, 0)
    assert ">IN<" in svg


def test_the_entrance_keeps_off_a_partition_that_meets_the_front():
    """A 13 x 9 ground floor split dining | kitchen / storage: the partition meets the front wall in the
    middle of its segment. The entrance moves beside it and the doors reach every room."""
    s = Session("t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"width": 13, "depth": 9, "storeys": 1})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_rooms", {"storey": 0, "rooms": ["dining", "kitchen", "storage"]})
    s.call("next_stage")
    s.call("approve", {"approval": "B"}, by="person")
    for _ in range(4):
        s.call("accept_suggestion")
    d = s.derived
    ent = next(x for x in d.doors if x.kind == "entrance")
    behind = {(x, z - 1) for x, z in ent.cells}                          # the front is S
    assert not behind & d.partitions[0] and not ent.error
    assert not s.open_issues(), s.open_issues()


def test_a_window_is_one_piece_of_neighbouring_cells():
    s = at_stage(7)
    s.call("fill_windows", {"rule": "every_bay"})
    for w in s.derived.windows:
        for (ax, az), (bx, bz) in zip(w.cells, w.cells[1:]):
            assert abs(ax - bx) + abs(az - bz) == 1, w
