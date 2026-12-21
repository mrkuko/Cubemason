"""A whole house from a few choices: size, storeys, style. Lays it out from the parts in parts.py and returns
where everything went, so more can be added by hand afterwards."""
from __future__ import annotations

import random

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from .core import DIRS, bay_posts, place_on_plot, wall_cells
from .furniture import cells as piece_cells
from .rooms import arrange
from .styles import Style, get_style

STOREY_HEIGHT = 4          # 3 blocks of room + the beam/floor layer


def _windows_on(cells: list[tuple[int, int]], posts: list[tuple[int, int]], avoid: set[tuple[int, int]],
                timber: bool) -> list[tuple[tuple[int, int], int]]:
    """Window positions along one wall: [(left cell, width)]. Timber walls: one window in the middle of each
    bay between posts. Stone walls: every 4th block, kept off the corners and away from `avoid`."""
    out = []
    if timber:
        idx = [cells.index(p) for p in posts]
        for a, b in zip(idx, idx[1:]):
            bay = b - a - 1                      # free blocks between two posts
            if bay < 1:
                continue
            width = 1 if bay % 2 else min(2, bay)
            start = a + 1 + (bay - width) // 2
            span = cells[start:start + width]
            if not any(cell in avoid for cell in span):
                out.append((span[0], width))
        return out
    n = len(cells)
    count = max(1, (n - 2) // 4)
    for k in range(count):
        i = round((k + 1) * (n - 1) / (count + 1))
        near = {cells[j] for j in range(max(0, i - 1), min(n, i + 2))}
        if 1 < i < n - 2 and not (near & avoid):
            out.append((cells[i], 1))
    return out


def build_house(name: str, width: int = 9, depth: int = 7, storeys: int = 2, style: str | Style = "spruce",
                ridge: str = "auto", jetty: bool = True, chimney: str = "auto", seed: int = 0,
                minecraft_version: str = "26.3", plot: tuple[int, int] | None = None,
                anchor: str = "front") -> tuple[Structure, dict]:
    """Build a house as a new structure. width = x (the front faces south), depth = z, both of the ground
    floor walls. storeys 1-3. ridge "auto" runs the roof ridge along the longer side. jetty: upper storeys
    overhang the ground floor by one block on the long sides. chimney "auto" (an outside chimney on one
    gable end), "east"/"west"/"north"/"south", or "none".
    plot: (x, z) size of the whole structure, the house's plot; None = just big enough. anchor: where the
    house stands on it, "front" (by the south edge; the door then stays put when the house size changes),
    "centre" or "back"; always centred east-west. The path runs from the door to the plot's south edge."""
    st = get_style(style)
    if minecraft_version not in DATA_VERSIONS:
        raise ValueError(f"Unknown Minecraft version {minecraft_version!r}. Known: {', '.join(DATA_VERSIONS)}")
    storeys = max(1, min(3, storeys))
    width, depth = max(5, width), max(5, depth)
    axis = ("x" if width >= depth else "z") if ridge == "auto" else ridge
    # the roof is cleanest over an odd number of blocks: make the side across the slope odd
    notes = []
    if axis == "x" and depth % 2 == 0:
        depth += 1
        notes.append(f"depth made odd ({depth}) for a clean ridge")
    if axis == "z" and width % 2 == 0:
        width += 1
        notes.append(f"width made odd ({width}) for a clean ridge")
    jet = 1 if jetty and storeys > 1 else 0
    over = 1
    m = over + jet + 2                                   # room round the walls: eaves, shutters, chimney
    # In front: the largest margin any house needs (with an overhang) plus 3 for the path, the same for every
    # house, so on a plot anchored at the front the door stays in one place whatever the size or storeys.
    front = over + 1 + 2 + 3
    x1, z1, (px, pz) = place_on_plot(width, depth, m, front, plot, anchor)
    x2, z2 = x1 + width - 1, z1 + depth - 1
    across = (depth if axis == "x" else width) + 2 * jet + 2 * over
    plate = storeys * STOREY_HEIGHT
    ridge_y = plate + (across - 1) // 2
    bp, summary = _house_blueprint(name, st, storeys, axis, jet, chimney, seed, (x1, z1, x2, z2), (px, pz),
                                   ridge_y, notes)
    summary.update(plot=[px, pz], anchor=anchor)
    from .construct import construct
    s, info = construct(bp, name, minecraft_version)
    summary["notes"] = info["notes"]
    summary["furniture"] = {i: [t for names in rooms.values() for t in names]
                            for i, rooms in info["furniture"].get("house", {}).items()}
    summary["blocks"] = len(s.blocks)
    summary["blueprint"] = bp
    return s, summary


def house_blueprint(width: int = 9, depth: int = 7, storeys: int = 2, style: str | Style = "spruce",
                    ridge: str = "auto", jetty: bool = True, chimney: str = "auto", seed: int = 0,
                    plot: tuple[int, int] | None = None, anchor: str = "front") -> dict:
    """The blueprint of the house build_house would build with these options (nothing is built)."""
    return build_house("house", width, depth, storeys, style, ridge, jetty, chimney, seed, "26.3", plot,
                       anchor)[1]["blueprint"]


def _house_blueprint(name, st, storeys, axis, jet, chimney, seed, walls, plot, ridge_y, notes):
    """A house's decisions as a blueprint: walls box, jetty, roof, chimney, door, windows, ladder, rooms
    and furniture. Coordinates are the structure's; the site is the whole plot."""
    x1, z1, x2, z2 = walls
    px, pz = plot
    boxes = []
    for i in range(storeys):
        bx1, bz1, bx2, bz2 = x1, z1, x2, z2
        if i > 0 and jet:
            if axis == "x":
                bz1, bz2 = z1 - jet, z2 + jet
            else:
                bx1, bx2 = x1 - jet, x2 + jet
        boxes.append((bx1, bz1, bx2, bz2))
    kinds = [st.ground_walls if i == 0 else st.upper_walls for i in range(storeys)]
    floors = [{"index": i, "openings": [], "partitions": [], "rooms": [], "furniture": []} for i in range(storeys)]

    # chimney on a gable end, outside
    chim_side, chim = None, None
    if chimney != "none":
        side = chimney if chimney != "auto" else ("east" if axis == "x" else "north")
        if side in ("east", "west") and axis == "z" or side in ("north", "south") and axis == "x":
            notes.append(f"chimney on the {side} side crosses the eaves, not a gable")
        cells = wall_cells(x1, z1, x2, z2, side)
        mid = cells[len(cells) // 2]
        dx, dz = DIRS[side]
        chim, chim_side = {"side": side, "x": mid[0] + dx, "z": mid[1] + dz}, side

    # door in the middle of the south side (+z), its path to the plot's edge
    door_cells = wall_cells(x1, z1, x2, z2, "south")
    door_x, door_z = door_cells[len(door_cells) // 2]
    floors[0]["openings"].append({"kind": "door", "building": "house", "x": door_x, "z": door_z, "side": "south",
                                  "width": 1, "path": pz - 1 - door_z})
    door_avoid = {(door_x + k, door_z) for k in range(-2, 3)}

    # windows: every wall of every storey, between the posts of a timber frame
    windows = []
    for i, box in enumerate(boxes):
        kind = kinds[i]
        y = i * STOREY_HEIGHT + 2
        for side in ("north", "east", "south", "west"):
            cells = wall_cells(*box, side)
            posts = [cells[k] for k in (bay_posts(len(cells), 4) if kind == "timber" else [0, len(cells) - 1])]
            avoid = set()
            if i == 0 and side == "south":
                avoid |= door_avoid
            if side == chim_side:
                # keep windows (and their shutters) off the chimney: its base is 3 wide, the stack above 1
                mid = len(cells) // 2
                reach = 2 if i == 0 else 1
                avoid |= {cells[j] for j in range(max(0, mid - reach), min(len(cells), mid + reach + 1))}
            for (wx, wz), w in _windows_on(cells, posts, avoid, kind == "timber"):
                floors[i]["openings"].append({"kind": "window", "building": "house", "x": wx, "z": wz,
                                              "side": side, "width": w, "height": 1 if kind == "stone" else 2})
                windows.append({"storey": i, "side": side, "x": wx, "y": y, "z": wz, "width": w})

    # a ladder up through each upper floor in the north-west corner; living room below, bedrooms above
    # (a cottage gets both in one room)
    lx, lz = x1 + 1, z1 + 1
    clear = {(lx, lz), (lx, lz + 1), (lx + 1, lz)} if storeys > 1 else set()
    clear |= {(door_x, door_z - 1), (door_x, door_z - 2)}
    rng = random.Random(seed)
    for i, (bx1, bz1, bx2, bz2) in enumerate(boxes):
        inside = (bx1 + 1, bz1 + 1, bx2 - 1, bz2 - 1)
        kinds_here = ["bedroom", "living"] if storeys == 1 else ["living"] if i == 0 else ["bedroom"]
        taken: set = {(lx, lz)} if storeys > 1 else set()
        floors[i]["rooms"].append({"building": "house", "type": kinds_here[-1], "x": (inside[0] + inside[2]) // 2,
                                   "z": (inside[1] + inside[3]) // 2})
        for k, room in enumerate(kinds_here):
            pieces = arrange(inside, room, rng, taken, clear)
            if k < len(kinds_here) - 1:
                pieces = [p for p in pieces if p["type"] != "lamp"]     # one lamp per room
            for p in pieces:
                taken |= set(piece_cells(p))
                floors[i]["furniture"].append({"building": "house", **p})

    plate = storeys * STOREY_HEIGHT
    bp = {
        "version": 1, "kind": "house", "style": st.name, "seed": seed, "notes": notes,
        "site": {"box": [0, 0, px - 1, pz - 1], "height": ridge_y + 5},
        "buildings": [{"id": "house", "style": st.name, "box": [x1, z1, x2, z2], "storeys": storeys,
                       "walls": kinds, "jetty": (["north", "south"] if axis == "x" else ["west", "east"]) if jet else [],
                       "roof": {"shape": "gable", "ridge": axis}, "chimney": chim,
                       "ladder": {"x": lx, "z": lz, "facing": "south"} if storeys > 1 else None}],
        "floors": floors, "yard": [],
    }
    summary = {
        "name": name, "size": (px, ridge_y + 5, pz), "style": st.name, "storeys": storeys,
        "walls": {"x1": x1, "z1": z1, "x2": x2, "z2": z2},
        "floors_y": [i * STOREY_HEIGHT for i in range(storeys)], "roof_plate_y": plate,
        "ridge_axis": axis, "ridge_y": ridge_y, "door": {"x": door_x, "y": 1, "z": door_z},
        "windows": windows, "chimney": chim_side,
    }
    return bp, summary
