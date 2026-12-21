"""The Blueprint editor's helpers: a room laid out again when its type changes, and buildings that stand wall
to wall sharing one wall."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from cubemason import furniture
from cubemason.construct import construct, furnish_room


def two_room_blueprint():
    return {"style": "spruce", "seed": 3,
            "buildings": [{"id": "main", "box": [0, 0, 12, 8], "storeys": 1, "roof": {"shape": "gable", "ridge": "x"}}],
            "floors": [{"index": 0,
                        "openings": [{"kind": "door", "building": "main", "x": 3, "z": 8, "width": 1},
                                     {"kind": "doorway", "building": "main", "x": 6, "z": 4}],
                        "partitions": [{"building": "main", "x1": 6, "z1": 1, "x2": 6, "z2": 7}],
                        "rooms": [{"building": "main", "type": "living", "x": 3, "z": 4},
                                  {"building": "main", "type": "storage", "x": 9, "z": 4}],
                        "furniture": [{"building": "main", "type": "chest", "x": 9, "z": 2, "facing": "south"}]}]}


def test_a_room_is_laid_out_again_for_its_type():
    bp = two_room_blueprint()
    bp["floors"][0]["rooms"][0]["type"] = "kitchen"
    out = furnish_room(bp, 0, "main", 3, 4)
    assert out["type"] == "kitchen"
    cells = {tuple(c) for c in out["cells"]}
    assert (3, 4) in cells and (9, 4) not in cells and all(c[0] < 6 for c in cells)
    types = {p["type"] for p in out["furniture"]}
    assert {"smoker", "tub"} <= types and all(p["building"] == "main" for p in out["furniture"])
    used = [c for p in out["furniture"] if p["type"] not in furniture.CEILING for c in furniture.cells(p)]
    assert len(used) == len(set(used)) and set(used) <= cells
    # the cells inside the door and either side of the doorway stay clear
    assert (3, 7) not in used and (5, 4) not in used
    # the same again: the same layout
    assert furnish_room(bp, 0, "main", 3, 4) == out
    # and it builds
    bp["floors"][0]["furniture"] = [p for p in bp["floors"][0]["furniture"] if (p["x"], p["z"]) not in cells] + out["furniture"]
    s, info = construct(bp, "t")
    assert "kitchen" in info["furniture"]["main"][0] and not [n for n in info["notes"] if "furniture" in n]


def test_a_room_of_no_type_is_emptied_and_a_wrong_cell_is_refused():
    bp = two_room_blueprint()
    bp["floors"][0]["rooms"][1]["type"] = "none"
    assert furnish_room(bp, 0, "main", 9, 4)["furniture"] == []
    with pytest.raises(ValueError):
        furnish_room(bp, 0, "main", 6, 4)                # on the partition
    with pytest.raises(ValueError):
        furnish_room(bp, 0, "nobody", 3, 4)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the editor's script")
def test_the_editor_makes_buildings_wall_to_wall_share_one_wall(tmp_path):
    page = (Path(__file__).parents[1] / "cubemason" / "studio" / "static" / "index.html").read_text(encoding="utf-8")
    js = "\n".join(re.findall(r"<script>(.*?)</script>", page, re.S))
    parts = [re.search(r"const DIR = .*?;\n", js).group(0), re.search(r"const R9 = .*?;\n", js).group(0),
             re.search(r"const cmpCell = .*?;\n", js).group(0), "const _cellCache = new Map(), _wallsCache = new Map();\nlet BP = null;\n"]
    for name in ("shapeCells", "shapePolygon", "clipPolygon", "segDist", "makeWalls", "outSides", "edgeOf", "pyRound",
                 "bayPosts", "cellsOf", "innerOf", "boxOf", "inBox", "wallsOf", "wallSide", "openingCells", "openingWidth",
                 "bld", "moveBuilding", "resizeBuilding", "touching", "shareWalls", "joinOpenings", "resnap", "nearest"):
        m = re.search(r"function " + name + r"\(.*?\n}\n", js, re.S)
        assert m, name
        parts.append(m.group(0))
    (tmp_path / "check.js").write_text("\n".join(parts) + r"""
const out = {};
// b2 drawn north of main, wall to wall, with a door in its south wall and a window beside it
BP = { buildings: [
  { id: "main", box: [0, 8, 8, 20], storeys: 1 },
  { id: "b2", box: [0, 0, 17, 7], storeys: 1 } ],
  floors: [{ index: 0, openings: [
    { kind: "door", building: "b2", x: 4, z: 7, side: "south", width: 1 },
    { kind: "window", building: "b2", x: 2, z: 7, side: "south", width: 1 },
    { kind: "window", building: "b2", x: 12, z: 7, side: "south", width: 1 } ], partitions: [], rooms: [], furniture: [] }] };
out.touching = touching(BP.buildings[1], BP.buildings[0]);
out.note = shareWalls(BP.buildings[1], null);
out.box = BP.buildings[1].box;
out.openings = BP.floors[0].openings;
out.again = shareWalls(BP.buildings[1], null);
// a dragged edge stretches onto the neighbour's wall instead
BP = { buildings: [ { id: "a", box: [0, 0, 6, 6], storeys: 1 }, { id: "c", box: [7, 0, 12, 6], storeys: 1 } ],
       floors: [{ index: 0, openings: [], partitions: [], rooms: [], furniture: [] }] };
shareWalls(BP.buildings[1], "west");
out.stretched = BP.buildings[1].box;
out.doorway = BP.floors[0].openings;
console.log(JSON.stringify(out));
""", encoding="utf-8")
    run = subprocess.run(["node", str(tmp_path / "check.js")], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    assert out["touching"] == "south"
    assert out["box"] == [0, 1, 17, 8]                                   # its south wall is main's north wall
    assert "shares its south wall with main" in out["note"]
    kinds = {(o["kind"], o["x"], o["z"]) for o in out["openings"]}
    assert ("doorway", 4, 8) in kinds                                    # the door became the way through
    assert ("window", 2, 8) not in kinds and ("window", 12, 8) in kinds  # beyond main the wall is outside again
    assert out["again"] == ""
    assert out["stretched"] == [6, 0, 12, 6] and [o["kind"] for o in out["doorway"]] == ["doorway"]


def test_a_shared_wall_is_built_once_with_the_doorway_through_it():
    bp = {"style": "spruce", "buildings": [
        {"id": "main", "box": [0, 8, 8, 20], "storeys": 1, "roof": {"shape": "gable", "ridge": "z"}},
        {"id": "b2", "box": [0, 1, 17, 8], "storeys": 1, "roof": {"shape": "gable", "ridge": "x"}}],
          "floors": [{"index": 0, "openings": [{"kind": "doorway", "building": "b2", "x": 4, "z": 8}],
                      "partitions": [], "rooms": [], "furniture": []}]}
    s, info = construct(bp, "t")
    x0, z0 = info["masses"][0]["walls"]["x1"], info["masses"][0]["walls"]["z1"] - 8    # where (0, 0) went

    def at(x, y, z):
        b = s.get(x + x0, y, z + z0)
        return "air" if b is None else b.removeprefix("minecraft:")
    assert at(4, 1, 8) == "air" and at(4, 2, 8) == "air"                # the way through
    assert at(4, 1, 7) == "air" and at(4, 1, 9) == "air"                # one room either side: no second wall
    assert at(2, 1, 8) != "air" and at(6, 1, 8) != "air"                # the shared wall either side of it
