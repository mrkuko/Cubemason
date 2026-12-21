"""Cubemason Studio over HTTP: the page, the Build panel, save / open, and that it owns its port."""
import json
import socket
import threading
import urllib.request

import pytest
from mcstructure_mcp import server as base
from mcstructure_mcp.assets import find_client_jar

from cubemason.studio import app


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "WORKSPACE", tmp_path)
    monkeypatch.setattr(app, "CONFIG", tmp_path / "studio.json")
    monkeypatch.setattr(app, "OLD_CONFIG", tmp_path / "old.json")
    httpd = app.StudioServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", httpd
    httpd.shutdown()
    httpd.server_close()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.read()


def post(url, body, token=app.TOKEN):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Studio-Token": token})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def test_page_is_cubemason_studio(studio):
    url, _ = studio
    status, html = get(url + "/")
    page = html.decode()
    assert status == 200
    assert "<title>Cubemason Studio</title>" in page
    assert app.TOKEN in page and "__STUDIO_TOKEN__" not in page and "__VERSION__" not in page


def test_build_panel_builds_a_house_without_ai(studio):
    url, _ = studio
    r = post(url + "/api/build", {"name": "Panel House!", "width": 9, "depth": 7, "storeys": 2,
                                  "style": "oak", "ridge": "auto", "jetty": True, "chimney": "auto", "seed": 4})
    assert r["ok"] and r["info"]["style"] == "oak"
    state = json.loads(get(url + "/api/state?since=0")[1])
    assert state["structure"] == "panel_house_" and state["blocks"] > 500
    assert any(e["kind"] == "build" for e in state["events"])
    assert app.AGENT.context and "panel_house_" in app.AGENT.context


@pytest.mark.skipif(find_client_jar() is None, reason="rendering needs a Minecraft client jar (set MC_CLIENT_JAR)")
def test_preview_renders(studio):
    url, _ = studio
    post(url + "/api/build", {"name": "seen", "storeys": 1})
    status, png = get(url + "/api/preview?view=nw&cut_y=3")
    assert status == 200 and png[:4] == b"\x89PNG"


def test_preview_is_empty_before_anything_is_open(studio, monkeypatch):
    url, _ = studio
    monkeypatch.setattr(app.AGENT, "current", None)
    status, body = get(url + "/api/preview?view=se")
    assert status == 204 and body == b""


class FakeChat:
    """Stands in for the model: records what it was told and answers without calling any tool."""

    def __init__(self, system):
        self.system, self.user, self.effort = system, [], None

    def add_user(self, text):
        self.user.append(text)

    def turn(self, specs):
        from mcstructure_mcp.studio.llm import Reply
        self.specs = specs
        return Reply(text="ok", calls=[], stop="end", input_tokens=1, output_tokens=1)

    def add_results(self, results):
        pass


def test_ai_gets_cubemason_instructions_tools_and_the_build_context(monkeypatch):
    from cubemason.studio import agent as cm_agent
    chats = []
    monkeypatch.setattr(cm_agent, "make_chat", lambda cfg, system: chats.append(FakeChat(system)) or chats[-1])
    a = cm_agent.CubemasonAgent()
    a.context = "the open structure 'x' was built with house({})"
    a.start("Move the chimney to the west side.", {"provider": "openai", "model": "local", "base_url": "u"})
    a.thread.join(5)
    chat = chats[0]
    assert chat.system == cm_agent.SYSTEM and "call house AGAIN" in chat.system
    assert chat.user[0].startswith("(Context: the open structure 'x'") and chat.user[0].endswith("west side.")
    assert a.context is None                                    # told once, not on every message
    names = [s["name"] for s in chat.specs]
    assert names[0] == "house" and {"roof", "window", "render", "save_structure"} <= set(names)
    a.start("Thanks.", {"provider": "openai", "model": "local", "base_url": "u"})
    a.thread.join(5)
    assert len(chats) == 1 and chat.user[1] == "Thanks."     # same conversation, no context again


@pytest.mark.parametrize("body", [
    {"kind": "street", "length": 9, "width": 5, "style": "cobble"},
    {"kind": "junction", "exits": "esw", "radius": 7, "shape": "circle", "style": "quartz_copper"},
    {"kind": "street_end", "feature": "lamp", "style": "cobble"},
    {"kind": "lamp", "style": "quartz_copper"},
    {"kind": "planter", "radius": 3, "style": "cobble"},
])
def test_build_panel_builds_street_pieces(studio, body):
    url, _ = studio
    r = post(url + "/api/build", dict(body, name="piece"))
    assert r["ok"] and r["kind"] == body["kind"] and r["info"]["blocks"] > 0
    assert "built with " + body["kind"] in app.AGENT.context


def test_build_panel_refuses_an_unknown_kind(studio):
    url, _ = studio
    with pytest.raises(urllib.error.HTTPError) as e:
        post(url + "/api/build", {"kind": "castle", "name": "x"})
    assert e.value.code == 400


def test_save_then_open(studio, tmp_path):
    url, _ = studio
    post(url + "/api/build", {"name": "saved_house", "storeys": 1})
    r = post(url + "/api/save", {})
    assert r["ok"]
    assert (tmp_path / "saved_house.nbt").is_file() and (tmp_path / "saved_house.schem").is_file()
    listed = json.loads(get(url + "/api/files")[1])["files"]
    assert [f["name"] for f in listed] == ["saved_house"]
    assert post(url + "/api/open", {"name": "saved_house"})["ok"]


def test_styles_listed(studio):
    url, _ = studio
    styles = json.loads(get(url + "/api/styles")[1])
    assert {s["name"] for s in styles["house"]} >= {"spruce", "oak", "dark_oak", "stone"}
    assert {s["name"] for s in styles["street"]} >= {"quartz_copper", "cobble"}


def test_post_needs_the_token(studio):
    url, _ = studio
    with pytest.raises(urllib.error.HTTPError) as e:
        post(url + "/api/build", {"name": "x"}, token="wrong")
    assert e.value.code == 403


def test_a_second_studio_cannot_take_the_port(studio):
    _, httpd = studio
    port = httpd.server_address[1]
    if not hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        pytest.skip("exclusive ports are a Windows feature; elsewhere the OS refuses a second bind anyway")
    with pytest.raises(OSError):
        app.StudioServer(("127.0.0.1", port), app.Handler)


def test_plan_editor_catalog_and_building(studio):
    url, _ = studio
    cat = json.loads(get(url + "/api/catalog")[1])
    assert {"farm", "bakery"} <= set(cat["presets"]) and "brick" in cat["wall_kinds"]
    assert "hipped" in cat["roofs"] and "bakery" in cat["rooms"] and "field" in cat["features"]
    assert "attach_to" in cat["mass_fields"] and "crop" in cat["feature_fields"]
    farm = cat["presets"]["farm"]
    r = post(url + "/api/build", {"kind": "building", "name": "My Farm", "style": farm["style"],
                                  "masses": farm["masses"], "features": farm["features"], "seed": 2})
    assert r["ok"] and len(r["info"]["masses"]) == 3 and len(r["info"]["features"]) == 5
    assert "building(" in app.AGENT.context
    # the editor can load the plan behind the open building again
    plan = json.loads(get(url + "/api/plan")[1])
    assert plan["name"] == "my_farm" and plan["plan"]["masses"] == farm["masses"] and plan["plan"]["seed"] == 2


def test_plan_editor_reports_a_bad_plan(studio):
    url, _ = studio
    with pytest.raises(urllib.error.HTTPError) as e:
        post(url + "/api/build", {"kind": "building", "name": "bad", "masses": [{"width": 9, "rooms": ["ballroom"]}]})
    assert "ballroom" in json.loads(e.value.read())["error"]


def test_plan_of_a_structure_not_built_from_a_plan(studio):
    url, _ = studio
    post(url + "/api/build", {"name": "plain_house", "width": 7, "depth": 7, "storeys": 1})
    status, body = get(url + "/api/plan")
    assert status == 204 and body == b""


def test_blueprint_mode_lay_out_change_build(studio):
    url, _ = studio
    farm = json.loads(get(url + "/api/catalog")[1])["presets"]["farm"]
    before = json.loads(get(url + "/api/state")[1])["structure"]
    bp = post(url + "/api/layout", {"style": farm["style"], "masses": farm["masses"], "features": farm["features"]})["blueprint"]
    assert json.loads(get(url + "/api/state")[1])["structure"] == before      # laying out builds nothing
    bp["buildings"][0]["roof"] = {"shape": "hipped"}                           # a change made in the blueprint
    r = post(url + "/api/construct", {"name": "bp_farm", "blueprint": bp})
    assert r["ok"] and r["info"]["masses"][0]["roof"] == "hipped"
    assert json.loads(get(url + "/api/state")[1])["structure"] == "bp_farm"
    back = json.loads(get(url + "/api/blueprint")[1])
    assert back["name"] == "bp_farm" and back["blueprint"]["buildings"][0]["roof"] == {"shape": "hipped"}


def test_a_proposal_reaches_the_page(studio):
    url, _ = studio
    from cubemason import tools
    tools.propose_building("idea", [{"width": 9, "depth": 7}], style="oak", note="small")
    state = json.loads(get(url + "/api/state")[1])
    p = json.loads(get(url + "/api/proposal")[1])
    assert state["proposal"] == p["id"] and p["name"] == "idea" and p["blueprint"]["buildings"]


@pytest.mark.parametrize("kind,form", [
    ("house", {"width": 9, "depth": 7, "storeys": 2, "style": "oak", "plot_width": 29, "plot_depth": 31}),
    ("street", {"length": 11, "width": 5, "style": "cobble"}),
    ("junction", {"exits": "esw", "radius": 7}),
    ("street_end", {"feature": "lamp"}),
    ("lamp", {}), ("planter", {"radius": 3}),
])
def test_every_kind_in_blueprint_mode(studio, kind, form):
    url, _ = studio
    bp = post(url + "/api/layout", dict(form, kind=kind))["blueprint"]
    assert bp["kind"] == kind and bp["site"]["box"]
    r = post(url + "/api/construct", {"name": "bp_" + kind, "blueprint": bp})
    assert r["ok"] and r["info"]["blocks"] > 0 and r["info"]["notes"] == []
    assert json.loads(get(url + "/api/blueprint")[1])["blueprint"]["kind"] == kind
