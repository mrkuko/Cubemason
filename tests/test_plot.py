"""Plots: a house on a given plot size, where it stands on it, and refusing a plot that is too small."""
import json

import pytest

from cubemason import tools
from cubemason.core import place_on_plot
from cubemason.house import build_house


def door_of(info):
    return info["door"]["x"], info["door"]["z"]


def test_without_a_plot_nothing_changes():
    s, info = build_house("t", 9, 7, 2)
    assert info["plot"] == [s.size[0], s.size[2]]
    _, again = build_house("t", 9, 7, 2, plot=tuple(info["plot"]))
    assert again["walls"] == info["walls"] and again["door"] == info["door"]


@pytest.mark.parametrize("w,d,n", [(5, 5, 1), (7, 7, 1), (9, 7, 2), (11, 9, 2), (13, 11, 3)])
def test_house_fills_the_given_plot(w, d, n):
    s, info = build_house("t", w, d, n, plot=(31, 31))
    assert (s.size[0], s.size[2]) == (31, 31) and info["plot"] == [31, 31]
    assert all(s.inside(*p) for p in s.blocks)


def test_front_anchor_keeps_the_door_in_place_as_the_house_grows():
    # odd widths keep the door on the same column; the front wall always stands the same distance from the edge
    sizes = [(5, 5, 1), (7, 5, 1), (9, 7, 2), (11, 9, 2), (13, 11, 3)]
    doors = {door_of(build_house("t", w, d, n, plot=(31, 31))[1]) for w, d, n in sizes}
    assert len(doors) == 1, doors


def test_the_path_reaches_the_plot_edge():
    s, info = build_house("t", 7, 7, 1, plot=(25, 31), anchor="back")
    x, z = door_of(info)
    path = [s.get(x, 0, zz) for zz in range(z + 1, 31)]
    assert all(path), "a gap in the path between the door and the south edge"


@pytest.mark.parametrize("anchor", ["front", "centre", "back"])
def test_anchors(anchor):
    _, info = build_house("t", 9, 7, 1, plot=(29, 29), anchor=anchor)
    w = info["walls"]
    north, south = w["z1"], 28 - w["z2"]
    assert w["x1"] == 28 - w["x2"], "always centred east-west"
    if anchor == "front":
        assert north > south
    elif anchor == "back":
        assert north < south
    else:
        assert abs(north - south) <= 4        # the front keeps its extra room for the path


def test_a_plot_too_small_names_the_smallest_that_fits():
    _, tight = build_house("t", 9, 7, 2)
    need = tight["plot"]
    with pytest.raises(ValueError, match=rf"at least {need[0]} x {need[1]}"):
        build_house("t", 9, 7, 2, plot=(need[0] - 1, need[1]))
    build_house("t", 9, 7, 2, plot=tuple(need))            # exactly that is enough


def test_place_on_plot_rejects_unknown_anchor():
    with pytest.raises(ValueError, match="anchor"):
        place_on_plot(5, 5, 2, 3, (20, 20), "left")


def test_house_tool_takes_a_plot():
    info = json.loads(tools.house("plotted", 7, 7, 1, plot_width=21, plot_depth=25, anchor="centre"))
    assert info["plot"] == [21, 25] and info["size"][0] == 21 and info["size"][2] == 25
    with pytest.raises(ValueError, match="both"):
        tools.house("half", 7, 7, 1, plot_width=21)
