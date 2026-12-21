"""Depth and ornament (ornament.py): what stands out of the walls, parapets, and roofs of any profile."""
import copy

import pytest

from cubemason.construct import construct
from cubemason.footprint import shape_cells
from cubemason.ornament import DETAILS, PROFILE_ROOFS, family, full_block, roof_heights, roof_top
from cubemason.plan import plan_to_blueprint


def villa(detail: str, style: str = "mediterranean", **roof):
    bp = plan_to_blueprint([{"id": "main", "width": 11, "depth": 9, "storeys": 3, "roof": "flat"},
                            {"id": "wing", "attach_to": "main", "side": "east", "width": 7, "depth": 7, "storeys": 2,
                             "roof": "flat"}], style, seed=1)
    for b in bp["buildings"]:
        b["detail"] = detail
        b["roof"].update(roof)
    return construct(bp, "t")


def _air(b):
    return b is None or b.split("[")[0].removeprefix("minecraft:") == "air"


def test_families_and_their_blocks():
    assert family("stone_bricks") == "stone_brick" and full_block("stone_brick") == "stone_bricks"
    assert family("spruce_planks") == "spruce" and full_block("spruce") == "spruce_planks"
    assert family("smooth_quartz") == "smooth_quartz" and family("quartz_block") == "quartz"


@pytest.mark.parametrize("style", ["mediterranean", "spruce", "brick", "desert"])
def test_detail_only_fills_empty_space_and_more_detail_adds_more(style):
    plain, _ = villa("plain", style)
    counts = {}
    for detail in ("simple", "rich"):
        s, info = villa(detail, style)
        changed = [p for p, b in s.blocks.items() if plain.blocks.get(p) != b]
        assert changed, detail
        assert all(_air(plain.blocks.get(p)) for p in changed), detail          # never over what was built
        counts[detail] = len(changed)
    assert counts["rich"] > counts["simple"]


def test_the_ways_in_stay_clear():
    s, info = villa("rich")
    for d in info["doors"]:
        ox, oz = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[d["side"]]
        for y in (d["y"], d["y"] + 1):
            assert _air(s.get(d["x"] + ox, y, d["z"] + oz)), d


def test_windows_get_a_sill_or_a_hood():
    s, _ = villa("simple")
    glass = [p for p, b in s.blocks.items() if "glass" in b]
    assert glass
    stairs = {p for p, b in s.blocks.items() if "_stairs[" in b}
    near = sum(1 for x, y, z in glass if any((x + dx, y + dy, z + dz) in stairs for dx, dz in
                                             ((1, 0), (-1, 0), (0, 1), (0, -1)) for dy in (-1, 1)))
    assert near >= len(glass) // 2


def test_rich_walls_get_piers_in_the_style_s_pier_block():
    simple, _ = villa("simple", "brick")
    rich, _ = villa("rich", "brick")
    piers = [p for p, b in rich.blocks.items() if b.endswith("stone_bricks") and simple.blocks.get(p) != b]
    assert len(piers) > 20


@pytest.mark.parametrize("parapet", ["balustrade", "crenellated", False])
def test_parapets(parapet):
    s, info = villa("simple", parapet=parapet)
    top = info["masses"][0]["roof_plate_y"]
    above = [b for (x, y, z), b in s.blocks.items() if y == top + 1]
    if parapet == "balustrade":
        assert any("fence" in b or "_wall" in b or "bars" in b for b in above)
    if parapet == "crenellated":
        assert any(y == top + 2 for (x, y, z) in s.blocks)


# ------------------------------------------------------------------ profile roofs
@pytest.mark.parametrize("kind", PROFILE_ROOFS)
@pytest.mark.parametrize("shape", ["box", "hex", "octagon", "round"])
def test_profile_roofs_cover_the_building(kind, shape):
    if kind == "gambrel" and shape != "box":
        pytest.skip("a gambrel has gable ends: boxes only")
    bp = plan_to_blueprint([{"id": "m", "width": 11, "depth": 9, "storeys": 2, "roof": "flat"}], "brick", seed=1)
    b = bp["buildings"][0]
    b["roof"] = {"shape": kind, **({"ridge": "x"} if kind == "gambrel" else {})}
    if shape != "box":
        b["shape"] = shape
    s, info = construct(bp, "t")
    m = info["masses"][0]
    assert m["roof"] == kind and not [n for n in info["notes"] if "roof" in n]
    plate, top = m["roof_plate_y"], m["top_y"]
    assert top > plate + 1 and top < s.size[1]
    x1, z1 = m["walls"]["x1"], m["walls"]["z1"]
    cells = shape_cells((0, 0, 10, 8), shape) if shape != "box" else {(x, z) for x in range(11) for z in range(9)}
    for x, z in cells:                                   # something over every cell: no holes in the roof
        assert any(not _air(s.get(x + x1, y, z + z1)) for y in range(plate + 1, top + 1)), (x, z)


def test_a_gambrel_closes_its_gable_ends():
    bp = plan_to_blueprint([{"id": "m", "width": 11, "depth": 9, "storeys": 1, "roof": "flat"}], "barn", seed=1)
    bp["buildings"][0]["roof"] = {"shape": "gambrel", "ridge": "x"}
    s, info = construct(bp, "t")
    m = info["masses"][0]
    plate, (x1, z1, x2, z2) = m["roof_plate_y"], (m["walls"][k] for k in ("x1", "z1", "x2", "z2"))
    for x in (x1, x2):
        for z in range(z1 + 1, z2):
            # from the plate up the end wall is closed to the roof, and nothing floats above it
            col = [s.get(x, y, z) for y in range(plate + 1, m["top_y"] + 1)]
            first_air = next((i for i, b in enumerate(col) if _air(b)), len(col))
            assert first_air >= 1 and all(_air(b) for b in col[first_air:]), (x, z)


def test_roof_heights_are_symmetric_and_the_top_is_right():
    cells = {(x, z) for x in range(9) for z in range(9)}
    for kind in ("mansard", "tent", "dome"):
        t = roof_heights(cells, kind)
        assert all(t[(x, z)] == t[(8 - x, z)] == t[(x, 8 - z)] == t[(z, x)] for x, z in cells)
        assert roof_top(cells, kind, 10) == 10 + (max(t.values()) - 1) // 2 + 1


def test_shaped_buildings_take_the_roofs_that_fit_them():
    bp = plan_to_blueprint([{"id": "m", "width": 11, "depth": 11, "storeys": 1, "roof": "flat"}], "brick", seed=1)
    b = bp["buildings"][0]
    b["shape"] = "hex"
    b["roof"] = {"shape": "dome"}
    _, info = construct(copy.deepcopy(bp), "t")
    assert info["masses"][0]["roof"] == "dome"
    b["roof"] = {"shape": "gable", "ridge": "x"}
    _, info = construct(bp, "t")
    assert info["masses"][0]["roof"] == "flat" and any("flat roof" in n for n in info["notes"])


def test_a_bad_detail_is_refused():
    with pytest.raises(ValueError, match="detail"):
        villa("baroque")
    assert DETAILS == ("plain", "simple", "rich")


# ------------------------------------------------------------------ the staged design
def test_the_staged_design_takes_roofs_and_detail():
    from cubemason.design.build import build
    from cubemason.design.session import Session
    s = Session("t")
    s.call("accept_suggestion")
    s.call("next_stage")
    s.call("set_massing", {"shape": "hex", "width": 13, "depth": 13, "storeys": 2})
    s.call("next_stage")
    s.call("next_stage")
    s.call("approve", {"approval": "A"}, by="person")
    out = s.call("set_roof", {"shape": "gable"})
    assert "error" in out and "dome" in out["options"]
    assert "error" not in s.call("set_roof", {"shape": "dome"})
    assert "error" in s.call("set_roof", {"shape": "dome", "parapet": "balustrade"})
    s.call("accept_suggestion")
    sizes = {}
    for level in ("plain", "rich"):
        assert "error" not in s.call("set_detail", {"level": level})
        sizes[level] = len(build(s.design, s.derived).blocks)
    assert sizes["rich"] > sizes["plain"]
    assert "error" in s.call("set_detail", {"level": "baroque"})
    assert s.derived.top_y > s.derived.storeys[-1].y + s.derived.storeys[-1].height + 2
