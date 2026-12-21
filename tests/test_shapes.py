"""Shaped buildings in blueprints: hexagons, octagons, round; storey height, setbacks and terraces; open
entrances, windows on slanted faces, balconies, voids, roof gardens, spires, fins; plugin furniture. And the
editor's copy of the footprint rules agrees with Python's."""
import json
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from cubemason import furniture
from cubemason.construct import construct
from cubemason.footprint import SHAPES, Walls, clip_polygon, edge, shape_cells, shape_polygon
from cubemason.styles import STYLES


@pytest.fixture(scope="module", autouse=True)
def modern_style():
    STYLES["t_modern"] = replace(
        STYLES["spruce"], name="t_modern", description="test", foundation="polished_deepslate", stone="calcite",
        infill="calcite", floor="polished_diorite", corner="smooth_quartz", beam="waxed_cut_copper", gable="calcite",
        window="light_blue_stained_glass", shutter="", railing="waxed_copper_bars", accent="waxed_cut_copper",
        glow="sea_lantern", finial="end_rod[facing=up]", light="lantern", roof_shape="flat")
    yield
    STYLES.pop("t_modern", None)


def bid(s, x, y, z):
    b = s.get(x, y, z)
    return None if b is None else b.split("[")[0].removeprefix("minecraft:")


def hex_bp(**extra):
    b = {"id": "h", "box": [0, 0, 14, 12], "shape": "hex", "storeys": 2, "storey_height": 6,
         "walls": ["panel", "panel"], "roof": {"shape": "flat"}} | extra.pop("building", {})
    return {"style": "t_modern", "buildings": [b], "floors": extra.pop("floors", []), **extra}


# ------------------------------------------------------------------ footprints
@pytest.mark.parametrize("shape", SHAPES)
def test_every_shape_fits_its_box_and_touches_all_four_sides(shape):
    box = (2, 3, 16, 15)
    cells = shape_cells(box, shape)
    xs, zs = [x for x, _ in cells], [z for _, z in cells]
    assert (min(xs), min(zs), max(xs), max(zs)) == box


def test_a_hexagon_is_symmetric_with_flat_walls_along_its_long_side():
    cells = shape_cells((0, 0, 14, 12), "hex")
    assert all((14 - x, z) in cells and (x, 12 - z) in cells for x, z in cells)
    assert sorted(x for x, z in cells if z == 0) == list(range(4, 11))      # the flat north wall
    assert sorted(x for x, z in cells if z == 6) == list(range(15))        # corner to corner through the middle


def test_walls_of_a_box_are_the_old_rules():
    box = (0, 0, 8, 6)
    w = Walls.of(shape_cells(box), box)
    assert w.corners == {(0, 0), (8, 0), (0, 6), (8, 6)}
    assert w.side(4, 6) == "south" and w.side(0, 3) == "west" and w.side(0, 0) is None
    assert w.run(1, 6, 3) == [(1, 6), (2, 6), (3, 6)]                       # left to right from outside
    assert w.run(6, 6, 3) is None                                           # runs into the corner


def test_a_hexagon_has_six_faces_and_its_slanted_walls_take_windows():
    box = (0, 0, 14, 12)
    w = Walls.of(shape_cells(box, "hex"), box, "hex")
    assert len(w.faces) == 6 and len(w.corners) == 6
    assert sum(f.straight for f in w.faces) == 2
    slanted = next(f for f in w.faces if not f.straight)
    sides = [w.side(*c) for c in slanted.cells if c not in w.corners]
    assert sides and all(sides)                                             # staircase cells face out too
    assert len(w.posts(3) & set(slanted.cells)) >= 3                        # pilasters along it, not every step


def test_a_setback_clips_the_outline():
    poly = clip_polygon(shape_polygon((0, 0, 16, 12), "hex"), (3, 0, 13, 12))
    assert min(p[0] for p in poly) == 3 and max(p[0] for p in poly) == 13


# ------------------------------------------------------------------ building them
def test_a_hexagonal_building_from_a_blueprint():
    s, info = construct(hex_bp(), "hex")
    m = info["masses"][0]
    assert m["shape"] == "hex" and m["storey_height"] == 6 and m["floors_y"] == [0, 6]
    w = m["walls"]
    # walls only where the hexagon is: the box's corners stay empty, its east and west points are walls
    for y in (2, 8):
        assert bid(s, w["x1"], y, w["z1"]) is None and bid(s, w["x2"], y, w["z2"]) is None
        assert bid(s, w["x1"], y, w["z1"] + 6) == "smooth_quartz"           # a pilaster on the corner
        assert bid(s, w["x1"] + 7, y, w["z1"]) in ("calcite", "smooth_quartz")   # the flat north wall
    assert bid(s, w["x1"] + 7, 3, w["z1"] + 6) == "air"                     # the room inside
    assert not info["notes"]


def test_a_hexagon_with_a_gable_roof_gets_a_flat_one_with_a_note():
    _, info = construct(hex_bp(building={"roof": {"shape": "gable", "ridge": "x"}}), "x")
    assert info["masses"][0]["roof"] == "flat"
    assert any("flat roof" in n for n in info["notes"])


def test_storey_height_sets_the_floors_and_the_ceiling_lamp_follows():
    bp = hex_bp(floors=[{"index": 0, "furniture": [{"building": "h", "type": "lamp", "x": 7, "z": 6}]}])
    s, info = construct(bp, "lamp")
    found = [(x, y, z) for (x, y, z), b in s.blocks.items() if "lantern" in b and "hanging=true" in b]
    assert found and all(y == 5 for _, y, _ in found)                        # under the ceiling at 6


def test_open_entrance_and_windows_on_slanted_faces():
    bp = hex_bp(floors=[{"index": 0, "openings": [
        {"kind": "door", "leaf": False, "building": "h", "x": 5, "z": 12, "width": 5, "height": 5},
        {"kind": "window", "building": "h", "x": 2, "z": 9, "width": 2, "height": 3},
        {"kind": "door", "building": "h", "x": 2, "z": 3}]}])
    s, info = construct(bp, "open")
    entrance = info["doors"][0]
    assert entrance["open"] and entrance["width"] == 5 and entrance["height"] == 5
    x0, z0 = entrance["x"], entrance["z"]
    assert all(bid(s, x0 + k, y, z0) == "air" for k in range(5) for y in range(1, 6))
    assert info["windows"] == 1
    assert any("straight wall" in n for n in info["notes"])                 # no door on a slanted face


def test_setback_terraces_balcony_void_spire_fins_garden():
    bp = hex_bp(building={"box": [0, 0, 16, 12], "setback": {"east": 3, "west": 3}, "terraces": "garden",
                          "fins": True, "plinth": 1, "roof": {"shape": "flat", "spire": 2}},
                floors=[{"index": 0}, {"index": 1,
                         "balconies": [{"building": "h", "x": 8, "z": 12, "width": 7, "depth": 4, "open": True}],
                         "voids": [{"building": "h", "x": 8, "z": 6, "r": 2}]}])
    s, info = construct(bp, "all")
    assert info["balconies"][0]["width"] == 7 and info["voids"][0]["r"] == 2
    assert not [n for n in info["notes"] if "left out" in n], info["notes"]
    bars = [b for b in s.blocks.values() if "waxed_copper_bars" in b]
    assert bars and all("north=" in b for b in bars)                        # railings are joined
    assert any("north=true" in b or "east=true" in b for b in bars)
    m = info["masses"][0]
    assert m["top_y"] >= 12 + 7                                             # the spire rises above the roof
    assert any(b.startswith("minecraft:end_rod") or b.startswith("end_rod") for b in s.blocks.values())   # finials


def test_box_buildings_take_the_new_parts_too():
    bp = {"style": "t_modern", "buildings": [{"id": "b", "box": [0, 0, 10, 8], "storeys": 2, "walls": ["panel", "panel"],
                                               "roof": {"shape": "flat", "garden": True}}],
          "floors": [{"index": 1, "balconies": [{"building": "b", "x": 5, "z": 8, "width": 5, "depth": 3}]}]}
    _, info = construct(bp, "boxy")
    assert info["balconies"] and not [n for n in info["notes"] if "left out" in n]


def test_balcony_and_void_need_an_upper_floor():
    bp = hex_bp(floors=[{"index": 0, "balconies": [{"building": "h", "x": 7, "z": 12}],
                         "voids": [{"building": "h", "x": 7, "z": 6}]}])
    _, info = construct(bp, "low")
    assert sum("left out" in n for n in info["notes"]) == 2


def test_plugin_furniture_can_sit_in_the_floor():
    furniture.register("t_pit", "a pit", [(f, r, -1, "white_wool") for f in (-1, 0, 1) for r in (-1, 0, 1)])
    try:
        bp = hex_bp(floors=[{"index": 0, "furniture": [{"building": "h", "type": "t_pit", "x": 7, "z": 6}]}])
        s, info = construct(bp, "pit")
        assert sum(1 for b in s.blocks.values() if "white_wool" in b) == 9
        assert furniture.floor_cells("t_pit") == sorted((f, r) for f in (-1, 0, 1) for r in (-1, 0, 1))
    finally:
        furniture.PIECES.pop("t_pit", None)


# ------------------------------------------------------------------ the editor agrees
@pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the editor's script")
def test_the_editor_draws_the_same_walls(tmp_path):
    cases = []
    for box, shape, clip in [((0, 0, 14, 12), "hex", None), ((0, 0, 18, 14), "hex", (3, 0, 15, 14)),
                             ((0, 0, 10, 10), "octagon", None), ((0, 0, 12, 8), "round", None),
                             ((0, 0, 8, 6), "box", None), ((0, 0, 9, 15), "hex", None)]:
        whole = shape_cells(box, shape)
        cells = whole if not clip else {c for c in whole if clip[0] <= c[0] <= clip[2] and clip[1] <= c[1] <= clip[3]}
        w = Walls.of(cells, box, shape, clip=clip)
        cases.append({"box": box, "shape": shape, "clip": clip, "all": sorted(f"{x},{z}" for x, z in whole),
                      "cells": sorted(f"{x},{z}" for x, z in cells),
                      "sides": {f"{x},{z}": w.side(x, z) for x, z in w.rim},
                      "runs": {f"{x},{z}": w.run(x, z, 2) for x, z in w.rim},
                      "corners": sorted(f"{x},{z}" for x, z in w.corners),
                      "posts3": sorted(f"{x},{z}" for x, z in w.posts(3)),
                      "posts4": sorted(f"{x},{z}" for x, z in w.posts(4))})
    page = (Path(__file__).parents[1] / "cubemason" / "studio" / "static" / "index.html").read_text(encoding="utf-8")
    js = "\n".join(re.findall(r"<script>(.*?)</script>", page, re.S))
    parts = [re.search(r"const DIR = .*?;\n", js).group(0), re.search(r"const R9 = .*?;\n", js).group(0),
             re.search(r"const cmpCell = .*?;\n", js).group(0)]
    for name in ("shapeCells", "shapePolygon", "clipPolygon", "segDist", "makeWalls", "outSides", "edgeOf", "pyRound",
                 "bayPosts"):
        parts.append(re.search(r"function " + name + r"\(.*?\n}\n", js, re.S).group(0))
    (tmp_path / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    (tmp_path / "check.js").write_text("\n".join(parts) + r"""
const cases = require(process.argv[2]); const bad = [];
for (const c of cases) {
  if (JSON.stringify([...shapeCells(c.box, c.shape)].sort()) !== JSON.stringify(c.all)) bad.push(["cells", c.shape]);
  let poly = shapePolygon(c.box, c.shape); if (c.clip) poly = clipPolygon(poly, c.clip);
  const W = makeWalls(new Set(c.cells), poly);
  for (const [k, s] of Object.entries(c.sides)) { const [x, z] = k.split(",").map(Number);
    if (W.side(x, z) !== s) bad.push(["side", c.shape, k]);
    if (JSON.stringify(W.run(x, z, 2)) !== JSON.stringify(c.runs[k])) bad.push(["run", c.shape, k]); }
  if (JSON.stringify([...W.corners].sort()) !== JSON.stringify(c.corners)) bad.push(["corners", c.shape]);
  for (const n of [3, 4]) if (JSON.stringify([...W.posts(n)].sort()) !== JSON.stringify(c["posts" + n])) bad.push(["posts" + n, c.shape]);
}
console.log(JSON.stringify(bad));
""", encoding="utf-8")
    out = subprocess.run(["node", str(tmp_path / "check.js"), str(tmp_path / "cases.json")], capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == []
