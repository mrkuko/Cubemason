"""Cubemason Studio over HTTP: the page, the Build panel, save / open, and that it owns its port."""
import json
import socket
import threading
import urllib.request

import pytest
from mcstructure_mcp import server as base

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
    status, png = get(url + "/api/preview?view=se")
    assert status == 200 and png[:4] == b"\x89PNG"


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
    assert {s["name"] for s in styles} >= {"spruce", "oak", "dark_oak", "stone"}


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
