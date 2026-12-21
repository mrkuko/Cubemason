"""Staged design, milestone 4: furniture anchored to rooms and walls; walkways, blocking and light
(docs/design-staged-building.md, stage 8)."""
import json

import pytest

from cubemason import furniture
from cubemason.design import plan
from cubemason.design.build import build
from cubemason.design.floors import VEC
from cubemason.design.interior import emission, opaque
from cubemason.design.rules import Ruleset, Walker, register_ruleset
from cubemason.design.session import Session


def to_stage_8(width=11, depth=9, storeys=2, shape="box", rooms=None, rules="generic", storey_height=0) -> Session:
    s = Session("t", rules)
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"shape": shape, "width": width, "depth": depth, "storeys": storeys,
                           "storey_height": storey_height})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    s.call("next_stage")
    for i, r in enumerate(rooms or []):
        s.call("set_rooms", {"storey": i, "rooms": list(r)})
    for _ in range(3):
        s.call("accept_suggestion")
    s.call("next_stage")
    s.call("approve", {"approval": "B"}, by="person")
    for _ in range(6):
        s.call("accept_suggestion")
    s.call("next_stage")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("approve", {"approval": "C"}, by="person")
    return s


def _bid(b):
    return "air" if b is None else b.removeprefix("minecraft:")


def dark_on_the_blocks(struct, d) -> dict:
    """Block light worked out again on the built blocks, room by room: the floor cells a monster could
    spawn on with block light 0."""
    out = {}
    for st in d.storeys:
        y1, y2 = st.y + 1, st.y + st.height - 1
        for r in d.rooms.get(st.index, {}).values():
            vol = {(x, y, z): _bid(struct.get(x, y, z)) for x, z in r.cells for y in range(y1, y2 + 1)}
            best = {p: emission(b) for p, b in vol.items() if emission(b)}
            todo = list(best)
            while todo:
                nxt = []
                for p in todo:
                    lvl = best[p] - 1
                    x, y, z = p
                    for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
                        if q in vol and not (vol[q] != "air" and opaque(vol[q])) and best.get(q, 0) < lvl:
                            best[q] = lvl
                            nxt.append(q)
                todo = nxt
            dark = set()
            for x, z in r.cells:
                feet, head, below = vol[(x, y1, z)], vol.get((x, y1 + 1, z), "air"), _bid(struct.get(x, st.y, z))
                if feet == "air" and not (head != "air" and opaque(head)) and below != "air" and opaque(below) \
                        and best.get((x, y1, z), 0) < 1:
                    dark.add((x, z))
            if dark:
                out[r.id] = dark
    return out


def check_rooms(s: Session) -> None:
    """What stage 8 promises, room by room."""
    d = s.derived
    for st in d.storeys:
        for r in d.rooms.get(st.index, {}).values():
            pieces = [p for p in d.furniture if p.room == r.id and not p.error]
            used = set().union(*(p.cells for p in pieces)) if pieces else set()
            # nothing on a stair, a landing or the cells inside a door
            inside_doors = {(x - VEC[dr.side][0] * k, z - VEC[dr.side][1] * k) for dr in d.doors
                            if dr.storey == st.index for x, z in dr.cells for k in (1, -1)}
            stairs = set()
            for v in d.verticals:
                if not v.error and v.storey == st.index:
                    stairs |= v.keep | ({tuple(v.lo)} if v.lo else set())
                if not v.error and v.storey + 1 == st.index:
                    stairs |= v.keep_above | {tuple(c) for c in v.arrive}
            assert not used & inside_doors, (r.id, used & inside_doors)
            assert not used & stairs, (r.id, used & stairs)
            # tall pieces keep off the windows
            behind = {(x - VEC[w.side][0], z - VEC[w.side][1]) for w in d.windows if w.storey == st.index
                      for x, z in w.cells}
            for p in pieces:
                for pc in p.pieces:
                    if pc["type"] in furniture.CEILING or pc["type"] == "rug":
                        continue
                    for x, up, z, b in furniture.blocks(pc, "oak", "lantern"):
                        assert not (up >= 1 and opaque(b) and (x, z) in behind), (r.id, p.id)


# ------------------------------------------------------------------ light and blocks
def test_what_glows_and_what_light_passes():
    assert emission("lantern[hanging=true]") == 15 and emission("soul_lantern[hanging=true]") == 10
    assert emission("smoker[facing=north,lit=true]") == 13 and emission("smoker[facing=north,lit=false]") == 0
    assert emission("oak_planks") == 0
    assert opaque("bookshelf") and opaque("barrel[facing=up,open=false]") and opaque("spruce_planks")
    assert not opaque("chest[facing=north]") and not opaque("oak_fence") and not opaque("glass_pane")


# ------------------------------------------------------------------ the stage
def test_stage_8_comes_after_approval_c_and_every_room_must_be_decided():
    s = to_stage_8()
    assert s.stage == 8
    issues = s.open_issues()
    assert issues and all("no furniture decided" in i["what"] for i in issues)
    assert all(i["fix"][0].startswith("furnish(") for i in issues)
    out = s.call("next_stage")
    assert "issues to fix" in out["error"]


def test_the_suggestion_furnishes_every_room_and_approval_d_follows():
    s = to_stage_8()
    out = s.call("accept_suggestion")
    assert not out["issues"], out["issues"]
    assert any("furnished as living" in c for c in out["changed"])
    assert "F1" in out["summary"] and "lamp" in out["summary"]
    check_rooms(s)
    d = s.derived
    struct = build(s.design, d)
    assert not dark_on_the_blocks(struct, d)
    blocks = {b.split("[")[0].removeprefix("minecraft:") for b in struct.blocks.values()}
    assert {"red_bed", "furnace", "lantern"} <= blocks
    out = s.call("next_stage")
    assert s.waiting == "D", out
    s.call("approve", {"approval": "D"}, by="person")
    assert s.stage == 9


def test_every_room_of_many_houses_keeps_its_ways_clear_and_lit():
    """Furnish houses of many sizes, shapes and programmes: every promise holds on every room, the light on the
    built blocks too, and the street still reaches every room through the furniture."""
    cases = [(7, 6, 1, "box", [["living"]]), (9, 7, 2, "box", None), (11, 9, 2, "box", None),
             (13, 9, 1, "box", [["dining", "kitchen", "storage"]]), (9, 9, 2, "box", [["shop"], ["library"]]),
             (15, 11, 1, "box", [["tavern"]]), (11, 11, 2, "hex", None), (13, 13, 1, "octagon", [["workshop"]]),
             (9, 7, 1, "box", [["bakery"]]), (17, 13, 1, "box", [["barn"]]), (25, 21, 1, "box", [["hall"]]),
             (11, 9, 3, "box", [["living", "kitchen"], ["bedroom", "bedroom"], ["storage", "library"]])]
    reached = 0
    for w, dp, n, shape, rooms in cases:
        s = to_stage_8(w, dp, n, shape, rooms)
        if s.stage != 8:
            continue
        reached += 1
        out = s.call("accept_suggestion")
        assert not out["issues"], (w, dp, n, shape, rooms, out["issues"])
        check_rooms(s)
        d = s.derived
        assert not dark_on_the_blocks(build(s.design, d), d), (w, dp, n, shape)
        assert sum(1 for p in d.furniture if not p.error and p.piece != "lamp") >= len(
            [r for rs in d.rooms.values() for r in rs.values() if r.type not in ("none", "hall")])
    assert reached >= 9


def test_a_tall_wide_walker_gets_wide_walkways():
    register_ruleset(Ruleset("wide_t", "test", walkers=(Walker("wide", 2.6, 1.6),), storey_height=5))
    s = to_stage_8(13, 11, 1, rooms=[["living"]], rules="wide_t", storey_height=5)
    assert s.stage == 8, s.open_issues()
    out = s.call("accept_suggestion")
    assert not out["issues"], out["issues"]
    check_rooms(s)


# ------------------------------------------------------------------ the designer's own pieces
def test_pieces_by_id_add_move_remove():
    s = to_stage_8()
    s.call("accept_suggestion")
    for room in sorted(r for rs in s.derived.rooms.values() for r in rs):
        out = s.call("add_piece", {"room": room, "piece": "lectern", "at": "wall"})
        if "error" not in out:
            break
    assert "error" not in out, out
    pid = out["changed"][0].split(":")[0]
    p = next(x for x in s.derived.furniture if x.id == pid)
    assert p.cells and p.room == room
    out = s.call("move_piece", {"id": pid, "at": "corner"})
    assert "error" not in out or out["options"], out
    out = s.call("remove_piece", {"id": pid})
    assert "removed" in out["changed"][0] and all(x.id != pid for x in s.derived.furniture)
    out = s.call("remove_piece", {"id": "F999"})
    assert "no piece" in out["error"]
    out = s.call("remove_piece", {"id": f"{room}.L1"})
    assert "set_lamps" in out["error"]


def test_a_piece_that_cannot_go_where_asked_is_refused_with_places_it_would_go():
    s = to_stage_8()
    s.call("accept_suggestion")
    out = s.call("add_piece", {"room": "R0b", "piece": "nonsense"})
    assert "unknown piece" in out["error"] and "bed" in out["options"]
    # fill the walls of a room until a piece is refused: the options say where it would still fit
    refused = None
    for _ in range(30):
        out = s.call("add_piece", {"room": "R0b", "piece": "chest", "at": "wall", "wall": "N"}, by="person")
        if "error" in out:
            refused = out
            break
    assert refused is not None
    assert all(o.startswith("move_piece(") or o.startswith("remove_piece") for o in refused["options"])
    assert not s.open_issues()                                           # a refused piece leaves nothing behind


def test_pieces_are_anchored_to_their_wall_and_follow_the_room_when_it_grows():
    from cubemason.design.model import clone, derive
    s = to_stage_8(rooms=[["living"], ["bedroom"]])
    s.call("accept_suggestion")
    placed = None
    for wall in ("S", "E", "N", "W"):
        out = s.call("add_piece", {"room": "R0", "piece": "bookshelf", "at": "wall", "wall": wall})
        if "error" not in out:
            placed = (out["changed"][0].split(":")[0], wall)
            break
    assert placed, out
    pid, wall = placed
    item = next(it for e in s.design["furniture"].values() for it in e["items"] if it["id"] == pid)
    assert item["wall"] == wall and "x" not in item and "z" not in item          # anchored, not cells
    bigger = clone(s.design)
    bigger["core"]["width"] += 4
    bigger["core"]["depth"] += 2
    d = derive(bigger, s.rules)
    p = next(x for x in d.furniture if x.id == pid)
    room = d.room("R0")
    dx, dz = VEC[wall]
    assert not p.error and all((x + dx, z + dz) not in room.cells for x, z in p.cells)   # still on that wall


def test_lamps_none_leaves_the_floor_dark_and_an_issue_says_so():
    s = to_stage_8(9, 7, 1, rooms=[["living"]])
    s.call("clear_room", {"room": "R0"})
    s.call("set_lamps", {"room": "R0", "lamps": "none"})
    issues = s.open_issues()
    assert any("dark" in i["what"] for i in issues)
    assert s.derived.dark.get("R0")
    s.call("add_piece", {"room": "R0", "piece": "lamp", "at": "middle"})
    assert not any("dark" in i["what"] for i in s.open_issues())
    assert not dark_on_the_blocks(build(s.design, s.derived), s.derived)


def test_a_ruleset_brings_its_own_furniture():
    register_ruleset(Ruleset("monks_t", "test", furnishings={"bedroom": [("wall", "lectern"), ("bed", "bed")]}))
    s = to_stage_8(rooms=[["living"], ["bedroom"]], rules="monks_t")
    s.call("accept_suggestion")
    pieces = {p.piece for p in s.derived.furniture if p.room == "R1" and not p.error}
    assert pieces == {"lectern", "bed", "lamp"}


def test_the_plan_shows_furniture_and_lamps_and_the_session_saves():
    s = to_stage_8()
    s.call("accept_suggestion")
    svg = plan.svg(s.derived, 1)
    assert "<circle" in svg and ">Be<" in svg
    again = Session.from_json(json.loads(json.dumps(s.to_json())))
    assert [p.pieces for p in again.derived.furniture] == [p.pieces for p in s.derived.furniture]
    replayed = Session.replay("t", s.log)
    assert [p.pieces for p in replayed.derived.furniture] == [p.pieces for p in s.derived.furniture]


def test_stage_8_tools(tmp_path, monkeypatch):
    from mcstructure_mcp import server as base
    from cubemason.design import tools as dt
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    s = to_stage_8()
    dt.SESSIONS["inner_t"] = s
    dt.CURRENT["name"] = "inner_t"
    out = json.loads(dt.design_furnish("R0a"))
    assert "furnished as living" in out["changed"][0]
    out = json.loads(dt.design_add_piece("R0a", "plant", at="corner"))
    assert "error" not in out or out["options"]
    assert {"design_furnish", "design_add_piece", "design_move_piece", "design_remove_piece"} <= dt.MUTATING


def test_a_bed_lies_along_the_wall_in_a_narrow_bedroom_and_a_missing_one_is_an_issue():
    """Found by the first run with the local model: 2-wide bedrooms got no bed, quietly."""
    s = to_stage_8(11, 8, 2, rooms=[["kitchen", "living"], ["bedroom", "bedroom", "storage"]])
    assert s.stage == 8, s.open_issues()
    s.call("accept_suggestion")
    d = s.derived
    for r in (r for rs in d.rooms.values() for r in rs.values() if r.type == "bedroom"):
        beds = [p for p in d.furniture if p.room == r.id and p.piece == "bed"]
        assert beds and (not beds[0].error or any(beds[0].id in i["what"] for i in s.open_issues())), r.id


def test_no_door_to_the_outside_above_the_ground_storey():
    s = to_stage_8()
    s.call("back_to", {"stage": 6})
    upstairs = sorted(s.derived.rooms[1])[0]
    out = s.call("add_door", {"room": upstairs, "to": "outside"})
    assert "opens onto nothing" in out["error"]
