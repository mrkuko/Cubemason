"""A whole house from a few choices: size, storeys, style. Lays it out from the parts in parts.py and returns
where everything went, so more can be added by hand afterwards."""
from __future__ import annotations

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from . import parts
from .core import DIRS, Canvas, place_on_plot, wall_cells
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
    size = (px, ridge_y + 5, pz)
    s = Structure(size, DATA_VERSIONS[minecraft_version])
    c = Canvas(s, seed)

    # foundation and storeys
    parts.foundation(c, x1, z1, x2, z2, 0, st)
    boxes, infos = [], []
    for i in range(storeys):
        bx1, bz1, bx2, bz2 = x1, z1, x2, z2
        if i > 0 and jet:
            if axis == "x":
                bz1, bz2 = z1 - jet, z2 + jet
            else:
                bx1, bx2 = x1 - jet, x2 + jet
        kind = st.ground_walls if i == 0 else st.upper_walls
        info = parts.storey(c, bx1, bz1, bx2, bz2, i * STOREY_HEIGHT, STOREY_HEIGHT, st, kind=kind,
                            own_floor=i > 0)
        boxes.append((bx1, bz1, bx2, bz2))
        infos.append(dict(info, kind=kind))
    # brackets under the overhang
    if jet:
        long_sides = ("north", "south") if axis == "x" else ("west", "east")
        for side in long_sides:
            cells = wall_cells(x1, z1, x2, z2, side)
            parts.corbels(c, cells[::2] if len(cells) % 2 else cells[::3], side, STOREY_HEIGHT - 1, st)

    # roof over the top storey
    tx1, tz1, tx2, tz2 = boxes[-1]
    r = parts.roof(c, tx1, tz1, tx2, tz2, plate, axis, st)

    # chimney on a gable end, outside
    chim_side = None
    if chimney != "none":
        side = chimney if chimney != "auto" else ("east" if axis == "x" else "north")
        if side in ("east", "west") and axis == "z" or side in ("north", "south") and axis == "x":
            notes.append(f"chimney on the {side} side crosses the eaves, not a gable")
        cells = wall_cells(x1, z1, x2, z2, side)
        mid = cells[len(cells) // 2]
        dx, dz = DIRS[side]
        top = r["ridge_y"] + 2
        parts.chimney(c, mid[0] + dx, mid[1] + dz, side, 0, STOREY_HEIGHT, top, st)
        chim_side = side

    # door in the middle of the south side (+z), path to the front edge
    door_cells = wall_cells(x1, z1, x2, z2, "south")
    door_x, door_z = door_cells[len(door_cells) // 2]
    parts.door(c, door_x, 1, door_z, "south", st, path=pz - 1 - door_z)      # path to the plot's edge
    door_avoid = {(door_x + k, door_z) for k in range(-2, 3)}

    # windows: every wall of every storey
    windows = []
    for i, (bx1, bz1, bx2, bz2) in enumerate(boxes):
        timber = infos[i]["kind"] == "timber"
        tall = infos[i]["kind"] != "stone"
        y = i * STOREY_HEIGHT + 2
        for side in ("north", "east", "south", "west"):
            cells = wall_cells(bx1, bz1, bx2, bz2, side)
            avoid = set()
            if i == 0 and side == "south":
                avoid |= door_avoid
            if side == chim_side:
                # keep windows (and their shutters) off the chimney: its base is 3 wide, the stack above 1
                mid = len(cells) // 2
                reach = 2 if i == 0 else 1
                avoid |= {cells[j] for j in range(max(0, mid - reach), min(len(cells), mid + reach + 1))}
            for (wx, wz), w in _windows_on(cells, infos[i]["posts"][side], avoid, timber):
                parts.window(c, wx, y, wz, side, st, width=w, height=2 if tall else 1)
                windows.append({"storey": i, "side": side, "x": wx, "y": y, "z": wz, "width": w})

    # a ladder up through each upper floor, in the north-west corner inside
    lx, lz = x1 + 1, z1 + 1
    for i in range(1, storeys):
        parts.ladder(c, lx, lz, "south", i * STOREY_HEIGHT - 3, i * STOREY_HEIGHT)

    # furniture: living room downstairs, bedrooms upstairs (a cottage gets both in one room)
    clear = {(lx, lz), (lx, lz + 1), (lx + 1, lz)} if storeys > 1 else set()
    clear |= {(door_x, door_z - 1), (door_x, door_z - 2)}
    furniture = {}
    for i, (bx1, bz1, bx2, bz2) in enumerate(boxes):
        inside = (bx1 + 1, bz1 + 1, bx2 - 1, bz2 - 1)
        rooms = ["bedroom", "living"] if storeys == 1 else ["living"] if i == 0 else ["bedroom"]
        furniture[i] = []
        for room in rooms:
            furniture[i] += parts.furnish(c, *inside, i * STOREY_HEIGHT, st, room, keep_clear=clear)

    summary = {
        "name": name, "size": size, "plot": [px, pz], "anchor": anchor, "style": st.name, "storeys": storeys,
        "walls": {"x1": x1, "z1": z1, "x2": x2, "z2": z2},
        "floors_y": [i * STOREY_HEIGHT for i in range(storeys)], "roof_plate_y": plate,
        "ridge_axis": axis, "ridge_y": r["ridge_y"], "door": {"x": door_x, "y": 1, "z": door_z},
        "windows": windows, "chimney": chim_side, "furniture": furniture, "notes": notes,
        "blocks": len(s.blocks),
    }
    return s, summary
