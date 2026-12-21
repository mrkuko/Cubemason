"""Staged design, milestone 1 (docs/design-staged-building.md): the v2 model and its checks, the build, and the
steering session with approval A, as a program, as AI tools and in Studio."""
import json

import pytest

from cubemason.design import arches
from cubemason.design.build import build, massing
from cubemason.design.model import derive, face_names, new_design
from cubemason.design.rules import GENERIC, Ruleset, Walker
from cubemason.design.session import Session


def design(shape="box", width=11, depth=7, storeys=2, h=5, front="S", setback=None, system="piers", walls=(),
           roof=None, style="stone"):
    d = new_design()
    d["brief"] = {"kind": "house", "programme": ["living"], "style": style}
    d["core"] = {"shape": shape, "width": width, "depth": depth, "storeys": storeys, "storey_height": h,
                 "front": front, "setback": setback or {}}
    d["structure"] = {"system": system, "spacing": None, "walls": list(walls), "piers": [],
                      "roof": roof or {"shape": "flat" if shape != "box" else "gable"}}
    return d


def early(r, stage=3):
    """The issues of the stages up to `stage` (later stages' checks come later)."""
    return [i for i in r.issues if i["stage"] <= stage]


def bid(s, x, y, z):
    b = s.get(x, y, z)
    return None if b is None else b.split("[")[0].removeprefix("minecraft:")


# ------------------------------------------------------------------ the model
def test_faces_are_named_by_compass():
    r = derive(design(), GENERIC)
    assert list(r.storeys[0].faces) == ["N", "E", "S", "W"]
    h = derive(design("hex", 15, 13, h=6), GENERIC)
    assert sorted(h.storeys[0].faces) == sorted(["NW", "N", "NE", "SE", "S", "SW"])


def test_faces_that_would_share_a_name_are_numbered():
    class F:
        def __init__(self, n):
            self.normal = n
    names = face_names([F((0, -1)), F((0.1, -1)), F((1, 0))])
    assert all(n.startswith("F") for n in names) and len(set(names)) == 3


def test_segments_sit_between_supports_and_keep_their_ids():
    r = derive(design(width=13), GENERIC)
    s = [x for x in r.storeys[0].segments if x.face == "S"]
    assert [x.id for x in s] == ["S.1@0", "S.2@0", "S.3@0"]
    supports = r.storeys[0].supports
    for seg in s:
        assert not set(seg.cells) & set(supports)
    assert all(seg.side == "S" for seg in s)


def test_a_wall_decision_follows_its_place_along_the_face():
    walls = [{"storey": 0, "face": "S", "t": .5, "kind": "arcade", "arch": "round"}]
    a = derive(design(width=13, walls=walls), GENERIC)
    b = derive(design(width=17, walls=walls), GENERIC)       # longer: more segments, the decision stays central
    for r in (a, b):
        mid = [x for x in r.storeys[0].segments if x.face == "S" and x.kind == "arcade"]
        assert len(mid) == 1
        cells = r.storeys[0].faces["S"].cells
        assert abs(cells.index(mid[0].cells[0]) / len(cells) - .5) < .3


def test_a_decision_on_a_face_that_is_gone_is_dropped_and_said():
    r = derive(design(walls=[{"storey": 0, "face": "NE", "t": .5, "kind": "open"}]), GENERIC)
    assert r.dropped and "NE" in r.dropped[0]


def test_arches_fit_and_spans_are_checked():
    assert arches.rise("round", 3) == 2 and arches.rise("flat", 5) == 0
    assert arches.clear_height("round", 3, 4) >= 2
    wide = design(width=9, system="walls", walls=[{"storey": 0, "face": "S", "t": .5, "kind": "arcade", "arch": "flat"}])
    r = derive(wide, GENERIC)
    assert any("too wide for a flat arch" in i["what"] for i in r.issues)
    fix = next(i for i in r.issues if "too wide" in i["what"])["fix"]
    assert any(f.startswith("add_pier") for f in fix) and any("pointed" in f for f in fix)


def test_a_tall_walker_needs_a_taller_arch():
    tall = Ruleset("tall", "test", walkers=(Walker("giant", 3.6, 2),))
    r = derive(design(width=13, h=4, walls=[{"storey": 0, "face": "S", "t": .5, "kind": "arcade", "arch": "round"}]), tall)
    assert any("to walk under" in i["what"] for i in r.issues)


def test_load_path_catches_a_wall_on_nothing():
    r = derive(design(setback={"1": {"S": -3}}), GENERIC)
    on_nothing = [i for i in r.issues if "stands on nothing" in i["what"]]
    assert on_nothing and any("S wall" in i["what"] for i in on_nothing)
    assert "set_setback(storey=1, side=S, by=-1)" in on_nothing[0]["fix"][0] or any(
        "side=S" in f for i in on_nothing for f in i["fix"])
    assert not early(derive(design(setback={"1": {"S": -1}}), GENERIC))      # a jetty of one is fine


def test_a_setback_wall_stands_on_a_beam_and_long_beams_are_issues():
    ok = derive(design(width=11, depth=9, setback={"1": {"E": 3}}), GENERIC)
    assert ok.beams.get(1) and not early(ok)
    long = derive(design(width=11, depth=15, setback={"1": {"E": 3}}), GENERIC)
    assert any("beam" in i["what"] for i in long.issues)


def test_an_open_wall_under_a_storey_must_be_narrow():
    walls = [{"storey": 0, "face": "S", "t": .5, "kind": "open"}]
    r = derive(design(width=17, system="walls", walls=walls), GENERIC)
    assert any("open" in i["what"] and "under the wall of storey 2" in i["what"] for i in r.issues)


# ------------------------------------------------------------------ the build
def test_an_arcade_is_built_open_under_its_arch():
    walls = [{"storey": 0, "face": "S", "t": .5, "kind": "arcade", "arch": "round"}]
    d = design(width=13, walls=walls)
    r = derive(d, GENERIC)
    s = build(d, r)
    seg = next(x for x in r.storeys[0].segments if x.kind == "arcade")
    mid = seg.cells[len(seg.cells) // 2]
    assert bid(s, mid[0], 1, mid[1]) == "air" and bid(s, mid[0], 2, mid[1]) == "air"
    assert bid(s, mid[0], 4, mid[1]) not in (None, "air")                 # wall over the crown
    solid = next(x for x in r.storeys[0].segments if x.kind == "solid")
    assert all(bid(s, x, 1, z) not in (None, "air") for x, z in solid.cells)
    for x, z in r.storeys[0].supports:
        assert bid(s, x, 2, z) not in (None, "air")


def test_beams_and_massing():
    d = design(width=11, depth=9, setback={"1": {"E": 3}})
    r = derive(d, GENERIC)
    s = build(d, r)
    x, z = r.beams[1][0]
    assert bid(s, x, r.storeys[1].y - 1, z) not in (None, "air")
    m = massing(d, r)
    assert len(m.blocks) and m.size == s.size


def test_a_hexagon_builds_with_a_flat_roof():
    d = design("hex", 15, 13, h=6, setback={"1": {"E": 3, "W": 3}}, system="frame")
    r = derive(d, GENERIC)
    assert not early(r) and r.roof["shape"] == "flat"
    assert build(d, r).blocks


# ------------------------------------------------------------------ the session
def walk_to_A(s):
    for call in ("accept_suggestion", "next_stage", "accept_suggestion", "next_stage", "next_stage"):
        out = s.call(call)
        assert "error" not in out, out
    return out


def test_a_session_stops_at_approval_A_and_locks_the_ai():
    s = Session("t")
    out = walk_to_A(s)
    assert s.waiting == "A" and "approval A is waiting" in out["changed"][0]
    assert "Stop here" in out["next"]
    assert "error" in s.call("set_supports", {"system": "piers"})
    assert "error" in s.call("approve", {"approval": "A"})                 # the AI cannot approve
    assert "error" not in s.call("status")                               # looking still works


def test_the_ai_is_told_what_is_allowed():
    s = Session("t")
    out = s.call("set_massing", {"width": 9})
    assert "stage 1" in out["error"] and out["options"] == ["next_stage"]
    s.call("accept_suggestion")
    s.call("next_stage")
    out = s.call("set_massing", {"shape": "star"})
    assert out["options"] == list(GENERIC.shapes)


def test_send_back_brings_the_comment_and_an_edit_is_pinned():
    s = Session("t")
    walk_to_A(s)
    s.call("send_back", {"approval": "A", "comment": "make it wider"}, by="person")
    out = s.call("status")
    assert s.stage == 1 and out["person_said"] == "make it wider"
    s.call("set_massing", {"width": 13, "depth": 7, "storeys": 2})
    s.call("next_stage")
    s.call("next_stage")
    s.call("edit_massing", {"storey_height": 5}, by="person")
    assert s.design["core"]["storey_height"] == 5 and s.design["core"]["width"] == 13
    assert "massing" in s.design["pins"]
    s.call("approve", {"approval": "A"}, by="person")
    assert s.stage == 3 and not s.waiting


def test_next_stage_waits_for_the_issues_to_be_fixed():
    s = Session("t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("accept_suggestion")
    s.call("set_setback", {"storey": 1, "side": "S", "by": -3})
    out = s.call("next_stage")
    assert "issues to fix" in out["error"] and s.stage == 1


def test_structure_then_approval_B_then_finish_builds_it():
    from mcstructure_mcp import server as base
    s = Session("finished_t")
    walk_to_A(s)
    s.call("approve", {"approval": "A"}, by="person")
    s.call("accept_suggestion")
    seg = s.derived.storeys[0].segments[0].id
    assert "error" not in s.call("set_wall", {"segment": seg, "kind": "arcade", "arch": "round"})
    assert "error" in s.call("set_wall", {"segment": "X.9@0", "kind": "solid"})
    out = s.call("next_stage")
    assert s.stage == 4, out
    s.call("accept_suggestion")                                          # rooms
    s.call("accept_suggestion")                                          # a stair
    out = s.call("next_stage")
    assert s.waiting == "B", out
    s.call("approve", {"approval": "B"}, by="person")
    assert s.stage == 6                                                  # doors
    for _ in range(3):
        s.call("accept_suggestion")
    s.call("next_stage")
    s.call("accept_suggestion")                                          # windows
    s.call("next_stage")
    assert s.waiting == "C"
    s.call("approve", {"approval": "C"}, by="person")
    assert s.stage == 8                                                  # furniture
    s.call("accept_suggestion")
    s.call("next_stage")
    assert s.waiting == "D"
    s.call("approve", {"approval": "D"}, by="person")
    assert s.stage == 9
    out = s.call("finish")
    assert "built 'finished_t'" in out["changed"][0] and "finished_t" in base.STRUCTURES


def test_the_budget_takes_over_when_the_ai_goes_in_circles():
    s = Session("t", budget=4)
    for _ in range(3):
        s.call("set_massing", {"width": 9})                              # wrong stage, three times
    assert s.waiting == "A"                                              # the suggestions took it to A
    assert s.design["core"]


def test_autopilot_approves_by_itself():
    s = Session("t")
    s.call("set_autopilot", {"approval": "A"}, by="person")
    walk_to_A(s)
    assert s.waiting is None and s.stage == 3 and "A" in s.approved


def test_a_session_is_saved_resumed_and_replayed(tmp_path):
    s = Session("t")
    walk_to_A(s)
    s.call("send_back", {"approval": "A", "comment": "wider"}, by="person")
    s.call("set_massing", {"width": 13, "depth": 7, "storeys": 2})
    p = s.save(tmp_path)
    back = Session.from_json(json.loads(p.read_text(encoding="utf-8")))
    assert back.design == s.design and back.stage == s.stage and back.comment == "wider"
    again = Session.replay("t", s.log)
    assert again.design == s.design and again.stage == s.stage


# ------------------------------------------------------------------ as AI tools and in Studio
def test_design_tools_answer_in_json(tmp_path, monkeypatch):
    from mcstructure_mcp import server as base
    from cubemason.design import tools as dt
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    out = json.loads(dt.design_start("tool_t", new=True))
    assert out["stage"] == "0 brief"
    out = json.loads(dt.design_accept_suggestion())
    assert out["changed"]
    json.loads(dt.design_next_stage())
    json.loads(dt.design_accept_suggestion())
    assert "tool_t" in base.STRUCTURES                                   # the massing shows as it is made
    assert (tmp_path / "designs" / "tool_t.design.json").exists()
    out = json.loads(dt.design_set_massing("star"))
    assert out["error"]


def test_studio_design_panel_and_approval(tmp_path, monkeypatch):
    from mcstructure_mcp import server as base
    from cubemason.design import tools as dt
    from cubemason.studio import app
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    started = []
    monkeypatch.setattr(app.AGENT, "start", lambda msg, cfg, design=False: started.append((msg, design)))
    dt.design_start("panel_t", new=True)
    for f in (dt.design_accept_suggestion, dt.design_next_stage, dt.design_accept_suggestion, dt.design_next_stage,
              dt.design_next_stage):
        f()
    st = app.design_state()
    assert st["waiting"] == "A" and st["svg"].startswith("<svg") and "street" in st["svg"]
    app.design_act({"act": "edit", "changes": {"width": 11}})
    assert dt.current().design["core"]["width"] == 11 and not started
    app.design_act({"act": "send_back", "comment": "the front to the east"})
    assert started[-1] == ("(The person sent it back.) the front to the east", True)
    with pytest.raises(ValueError, match="Say what"):
        dt.current().waiting = "A"
        app.design_act({"act": "send_back", "comment": " "})
    app.design_act({"act": "approve"})
    assert started[-1][1] is True and dt.current().stage == 3


def test_design_mode_offers_only_the_design_tools(monkeypatch):
    from cubemason.studio import agent as cm_agent
    from mcstructure_mcp.studio.llm import Reply

    class Fake:
        def __init__(self, system):
            self.system, self.specs = system, None

        def add_user(self, text):
            pass

        def turn(self, specs):
            self.specs = specs
            return Reply(text="ok", calls=[], stop="end", input_tokens=1, output_tokens=1)

        def add_results(self, results):
            pass
    chats = []
    monkeypatch.setattr(cm_agent, "make_chat", lambda cfg, system: chats.append(Fake(system)) or chats[-1])
    a = cm_agent.CubemasonAgent()
    a.start("Design a stone house.", {"provider": "openai", "model": "local", "base_url": "u"}, design=True)
    a.thread.join(5)
    names = {s["name"] for s in chats[0].specs}
    assert chats[0].system == cm_agent.DESIGN_SYSTEM
    assert names and all(n.startswith("design_") for n in names) and "fill" not in names
    from mcstructure_mcp.studio import tools as st
    assert "house" in st.TOOL_NAMES and "design_start" not in st.TOOL_NAMES     # restored after the run
