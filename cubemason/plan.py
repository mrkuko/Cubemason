"""A building from a plan: a few masses (blocks of building), each with its size, storeys and roof, the first
standing on its own and the others attached to a side of an earlier one. The plan is the design; this module
does the craft: lays the masses out, builds them lowest first so taller ones close the joins, cuts doorways
between them and adds windows, doors, chimneys, ladders and furniture where nothing is in the way.

A mass (a dict, as an AI assistant would write it):

    {"id": "main", "width": 11, "depth": 7, "storeys": 2, "roof": "gable"}
    {"id": "shed", "attach_to": "main", "side": "east", "width": 5, "depth": 5, "roof": "lean_to"}

See MASS_FIELDS for every field and its default.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from . import parts
from .core import DIRS, OPPOSITE, Canvas, axis_of, wall_cells
from .house import STOREY_HEIGHT, _windows_on
from .styles import Style, get_style

SIDES = ("north", "east", "south", "west")
MARGIN = 4              # room round the walls: eaves, jetty, shutters, chimney
PATH = 4                # path length in front of a door

#: field -> (default, what it is). A default of None means "decided from the rest of the plan".
MASS_FIELDS = {
    "id": (None, "a name for the mass, to attach others to it (default m0, m1, ...)"),
    "width": (9, "x size, outside of the walls, 3-31"),
    "depth": (7, "z size, outside of the walls, 3-31"),
    "storeys": (1, "1-4"),
    "attach_to": (None, "id of an earlier mass; this one then stands against its `side` and shares that wall"),
    "side": ("east", "which side of attach_to it stands on: north, east, south, west"),
    "align": ("center", "where along that wall: start (north/west end), center, end (south/east end)"),
    "offset": (0, "blocks to shift from the aligned position, along the wall"),
    "x": (0, "for a mass that is not attached: x of its north-west corner"),
    "z": (0, "for a mass that is not attached: z of its north-west corner"),
    "roof": ("gable", "gable or lean_to"),
    "ridge": ("auto", "gable: x or z, the direction the ridge runs (auto: away from the host, else along the "
                      "longer side)"),
    "slope": (None, "lean_to: the side it slopes down to (default: away from the host, else south)"),
    "walls": ("stone_then_timber", "stone_then_timber, timber or stone"),
    "jetty": (None, "upper storeys overhang by one on the free long sides (default: on, when 2+ storeys)"),
    "door": (None, "side for a front door with hood, lantern and path (default: south of the first mass)"),
    "chimney": (None, "side for an outside chimney (default: a free gable end of the first mass)"),
    "rooms": (None, "per storey, bottom up: living, bedroom or none (default: living below, bedrooms above)"),
    "style": (None, "this mass's style, if not the building's"),
}


@dataclass
class Mass:
    id: str
    index: int
    width: int
    depth: int
    storeys: int
    roof: str
    walls: str
    style: Style
    host: "Mass | None" = None
    side: str | None = None                  # the side of the host it stands on
    x1: int = 0
    z1: int = 0
    ridge: str = "x"
    slope: str = "south"
    jetty: bool = False
    jetty_sides: list[str] = field(default_factory=list)
    door: str | None = None
    chimney: str | None = None
    rooms: list[str] = field(default_factory=list)
    top_y: int = 0
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    posts: list[dict] = field(default_factory=list)

    @property
    def x2(self) -> int:
        return self.x1 + self.width - 1

    @property
    def z2(self) -> int:
        return self.z1 + self.depth - 1

    @property
    def box(self) -> tuple[int, int, int, int]:
        return self.x1, self.z1, self.x2, self.z2

    @property
    def plate(self) -> int:
        return self.storeys * STOREY_HEIGHT


def _check_side(value, what: str) -> str:
    if value not in SIDES:
        raise ValueError(f"{what} must be one of {', '.join(SIDES)}, not {value!r}")
    return value


def _parse(spec_list: list[dict], default_style: str | Style) -> list[Mass]:
    if not spec_list:
        raise ValueError("A plan needs at least one mass.")
    masses: list[Mass] = []
    by_id: dict[str, Mass] = {}
    for i, spec in enumerate(spec_list):
        unknown = set(spec) - set(MASS_FIELDS)
        if unknown:
            raise ValueError(f"mass {i}: unknown fields {sorted(unknown)}. Fields: {', '.join(MASS_FIELDS)}")
        get = lambda k: spec.get(k, MASS_FIELDS[k][0])
        mid = str(get("id") or f"m{i}")
        if mid in by_id:
            raise ValueError(f"mass {i}: id {mid!r} is used twice")
        w, d, n = int(get("width")), int(get("depth")), int(get("storeys"))
        if not (3 <= w <= 31 and 3 <= d <= 31):
            raise ValueError(f"mass {mid!r}: width and depth must be 3-31, not {w} x {d}")
        if not 1 <= n <= 4:
            raise ValueError(f"mass {mid!r}: storeys must be 1-4, not {n}")
        roof = get("roof")
        if roof not in ("gable", "lean_to"):
            raise ValueError(f"mass {mid!r}: roof must be gable or lean_to, not {roof!r}")
        walls = get("walls")
        if walls not in ("stone_then_timber", "timber", "stone"):
            raise ValueError(f"mass {mid!r}: walls must be stone_then_timber, timber or stone, not {walls!r}")
        m = Mass(mid, i, w, d, n, roof, walls, get_style(get("style") or default_style))

        host_id = get("attach_to")
        if host_id is not None:
            if host_id not in by_id:
                raise ValueError(f"mass {mid!r}: attach_to {host_id!r} is not an earlier mass "
                                 f"(earlier: {', '.join(by_id) or 'none'})")
            m.host, m.side = by_id[host_id], _check_side(get("side"), f"mass {mid!r}: side")
            _place_attached(m, get("align"), int(get("offset")))
        elif i == 0 or "x" in spec or "z" in spec:
            m.x1, m.z1 = int(get("x")), int(get("z"))
        else:
            raise ValueError(f"mass {mid!r}: give attach_to (and side), or x and z")

        ridge = get("ridge")
        if ridge == "auto":
            ridge = axis_of(m.side) if m.host else ("x" if w >= d else "z")
        if ridge not in ("x", "z"):
            raise ValueError(f"mass {mid!r}: ridge must be auto, x or z, not {ridge!r}")
        m.ridge = ridge
        m.slope = _check_side(get("slope") or (m.side if m.host else "south"), f"mass {mid!r}: slope")
        m.door = _check_side(get("door"), f"mass {mid!r}: door") if get("door") else None
        m.chimney = _check_side(get("chimney"), f"mass {mid!r}: chimney") if get("chimney") else None
        rooms = get("rooms")
        if rooms is None:
            rooms = (["living"] if i == 0 else ["bedroom"]) + ["bedroom"] * (n - 1)
        rooms = list(rooms)[:n] + ["none"] * (n - len(rooms))
        bad = [r for r in rooms if r not in ("living", "bedroom", "none")]
        if bad:
            raise ValueError(f"mass {mid!r}: rooms must be living, bedroom or none, not {bad}")
        m.rooms = rooms
        jetty = get("jetty")
        m.jetty = n > 1 and (True if jetty is None else bool(jetty))
        masses.append(m)
        by_id[mid] = m
    return masses


def _place_attached(m: Mass, align: str, offset: int) -> None:
    """Put m against its host's side, sharing the wall: its box overlaps the host's by that one line."""
    h, side = m.host, m.side
    if align not in ("start", "center", "end"):
        raise ValueError(f"mass {m.id!r}: align must be start, center or end, not {align!r}")
    if side in ("east", "west"):
        m.x1 = h.x2 if side == "east" else h.x1 - m.width + 1
        lo, span, size = h.z1, h.depth, m.depth
    else:
        m.z1 = h.z2 if side == "south" else h.z1 - m.depth + 1
        lo, span, size = h.x1, h.width, m.width
    start = {"start": lo, "center": lo + (span - size) // 2, "end": lo + span - size}[align] + offset
    if side in ("east", "west"):
        m.z1 = start
    else:
        m.x1 = start


def _overlap(a: tuple, b: tuple) -> tuple[int, int]:
    """How far two boxes overlap along x and along z (<= 0: not at all)."""
    return min(a[2], b[2]) - max(a[0], b[0]) + 1, min(a[3], b[3]) - max(a[1], b[1]) + 1


def _shared_wall(a: Mass, b: Mass) -> list[tuple[int, int]]:
    """The cells of the wall two masses share (empty if they don't touch along a wall)."""
    ox, oz = _overlap(a.box, b.box)
    if ox <= 0 or oz <= 0:
        return []
    xs = range(max(a.x1, b.x1), min(a.x2, b.x2) + 1)
    zs = range(max(a.z1, b.z1), min(a.z2, b.z2) + 1)
    return [(x, z) for x in xs for z in zs]


def _layout(masses: list[Mass], notes: list[str]) -> None:
    """Check the masses only touch along walls, then decide jetties and roof heights."""
    for i, a in enumerate(masses):
        for b in masses[i + 1:]:
            ox, oz = _overlap(a.box, b.box)
            if ox > 1 and oz > 1:
                raise ValueError(f"masses {a.id!r} and {b.id!r} overlap by {ox} x {oz} blocks; masses may only "
                                 "share a wall. Attach one to the other, or move it.")
    for m in masses:
        if not m.jetty:
            continue
        # m's own walls that something stands against: its host's, and those its attached masses stand on
        taken = {OPPOSITE[m.side]} if m.host else set()
        taken |= {o.side for o in masses if o.host is m}
        if m.roof == "gable":
            long_sides = ("north", "south") if m.ridge == "x" else ("west", "east")
        else:
            long_sides = (m.slope,)
        if taken & set(long_sides):
            # an overhang on one side only would put the ridge off centre
            notes.append(f"{m.id}: no jetty, something stands against its {'/'.join(sorted(taken & set(long_sides)))} side")
            continue
        m.jetty_sides = list(long_sides)
    for m in masses:
        x1, z1, x2, z2 = m.box
        m.boxes = [m.box]
        for _ in range(1, m.storeys):
            bx1 = x1 - ("west" in m.jetty_sides)
            bz1 = z1 - ("north" in m.jetty_sides)
            bx2 = x2 + ("east" in m.jetty_sides)
            bz2 = z2 + ("south" in m.jetty_sides)
            m.boxes.append((bx1, bz1, bx2, bz2))
        tx1, tz1, tx2, tz2 = m.boxes[-1]
        if m.roof == "gable":
            across = (tz2 - tz1 if m.ridge == "x" else tx2 - tx1) + 1 + 2
            m.top_y = m.plate + (across - 1) // 2 + 1                # + the ridge cap
            if across % 2 == 0:
                notes.append(f"{m.id}: {across - 2} blocks across the roof slope is even, so the ridge is "
                             "flattened; an odd number gives a sharp ridge")
        else:
            run = (tx2 - tx1 if axis_of(m.slope) == "x" else tz2 - tz1) + 2
            m.top_y = m.plate + run // 2
    for m in masses:
        if m.host and m.top_y >= m.host.plate:
            notes.append(f"{m.id}: its roof (top y {m.top_y}) reaches {m.host.id}'s eaves (y {m.host.plate}), "
                         f"so the join will be rough; make {m.id} lower or narrower, give {m.host.id} more "
                         "storeys, or use a lean_to roof")


def _blocked(masses: list[Mass], m: Mass, x: int, y: int, z: int) -> bool:
    """Whether (x, y, z), just outside one of m's walls, is taken by another mass (its walls or roof)."""
    for o in masses:
        if o is m:
            continue
        x1, z1, x2, z2 = o.box
        if x1 - 1 <= x <= x2 + 1 and z1 - 1 <= z <= z2 + 1 and y <= o.top_y + 1:
            return True
    return False


def build_plan(name: str, masses: list[dict], style: str | Style = "spruce", chimney: bool = True,
               seed: int = 0, minecraft_version: str = "26.3") -> tuple[Structure, dict]:
    """Build a plan (a list of mass dicts, see MASS_FIELDS) as a new structure. Returns the structure and
    where everything went, with notes on anything that will look rough."""
    if minecraft_version not in DATA_VERSIONS:
        raise ValueError(f"Unknown Minecraft version {minecraft_version!r}. Known: {', '.join(DATA_VERSIONS)}")
    notes: list[str] = []
    ms = _parse(masses, style)
    _layout(ms, notes)
    if not any(m.door for m in ms):
        ms[0].door = "south"

    # move everything so the whole building, with room round it, starts at 0
    door_room = {s: PATH + 1 if any(m.door == s for m in ms) else 0 for s in SIDES}
    min_x = min(m.x1 for m in ms) - MARGIN - door_room["west"]
    min_z = min(m.z1 for m in ms) - MARGIN - door_room["north"]
    for m in ms:
        m.x1, m.z1 = m.x1 - min_x, m.z1 - min_z
        m.boxes = [(a - min_x, b - min_z, c_ - min_x, d - min_z) for a, b, c_, d in m.boxes]
    size = (max(m.x2 for m in ms) + MARGIN + door_room["east"] + 1,
            max(m.top_y for m in ms) + 5,
            max(m.z2 for m in ms) + MARGIN + door_room["south"] + 1)
    s = Structure(size, DATA_VERSIONS[minecraft_version])
    c = Canvas(s, seed)

    # the masses, lowest first: a taller one built later closes the join over a lower one's roof
    for m in sorted(ms, key=lambda m: (m.top_y, -m.index)):
        st = m.style
        parts.foundation(c, *m.box, 0, st)
        m.posts = []
        for i, (bx1, bz1, bx2, bz2) in enumerate(m.boxes):
            kind = "stone" if m.walls == "stone" or (m.walls == "stone_then_timber" and i == 0) else "timber"
            info = parts.storey(c, bx1, bz1, bx2, bz2, i * STOREY_HEIGHT, STOREY_HEIGHT, st, kind=kind,
                                own_floor=i > 0)
            m.posts.append(info["posts"])
        for side in m.jetty_sides:
            cells = wall_cells(*m.box, side)
            parts.corbels(c, cells[::2] if len(cells) % 2 else cells[::3], side, STOREY_HEIGHT - 1, st)
        tx1, tz1, tx2, tz2 = m.boxes[-1]
        if m.roof == "gable":
            m.top_y = parts.roof(c, tx1, tz1, tx2, tz2, m.plate, m.ridge, st)["ridge_y"] + 1
        else:
            m.top_y = parts.lean_to(c, tx1, tz1, tx2, tz2, m.plate, m.slope, st)["top_y"]

    # doorways through shared walls, on every storey both masses have
    keep_clear: dict[str, set[tuple[int, int]]] = {m.id: set() for m in ms}
    doorways = []
    for i, a in enumerate(ms):
        for b in ms[i + 1:]:
            wall = _shared_wall(a, b)
            corners = {(x, z) for m in (a, b) for x in (m.x1, m.x2) for z in (m.z1, m.z2)}
            free = [p for p in wall if p not in corners]
            if not free:
                if len(wall) > 1:
                    notes.append(f"{a.id} and {b.id} share too short a wall for a doorway")
                continue
            dx, dz = free[len(free) // 2]
            for k in range(min(a.storeys, b.storeys)):
                y = k * STOREY_HEIGHT + 1
                c.put(dx, y, dz, "air")
                c.put(dx, y + 1, dz, "air")
                doorways.append({"between": [a.id, b.id], "x": dx, "y": y, "z": dz})
            for m in (a, b):
                keep_clear[m.id] |= {(dx + ex, dz + ez) for ex in (-1, 0, 1) for ez in (-1, 0, 1)}

    # front doors
    doors = []
    door_avoid: dict[tuple[str, str], set] = {}
    for m in ms:
        if not m.door:
            continue
        cells = wall_cells(*m.box, m.door)
        ox, oz = DIRS[m.door]
        ok = [p for p in cells[1:-1] if not _blocked(ms, m, p[0] + ox, 1, p[1] + oz)]
        if not ok:
            notes.append(f"{m.id}: no free wall on the {m.door} side for a door")
            continue
        mid = cells[len(cells) // 2]
        dx, dz = min(ok, key=lambda p: abs(p[0] - mid[0]) + abs(p[1] - mid[1]))
        parts.door(c, dx, 1, dz, m.door, m.style, path=PATH)
        doors.append({"mass": m.id, "side": m.door, "x": dx, "y": 1, "z": dz})
        door_avoid[(m.id, m.door)] = {(dx + k * abs(oz), dz + k * abs(ox)) for k in range(-2, 3)}
        keep_clear[m.id] |= {(dx - ox, dz - oz), (dx - 2 * ox, dz - 2 * oz)}

    # chimneys: the ones asked for, else one on a free gable end of the first mass
    if chimney and not any(m.chimney for m in ms):
        m0 = ms[0]
        ends = (("east", "west") if m0.ridge == "x" else ("north", "south")) if m0.roof == "gable" else ()
        for side in (*ends, *SIDES):
            cells = wall_cells(*m0.box, side)
            mx, mz = cells[len(cells) // 2]
            ox, oz = DIRS[side]
            if side != m0.door and not _blocked(ms, m0, mx + ox, 1, mz + oz):
                m0.chimney = side
                break
    chimneys = []
    chim_sides: set[tuple[str, str]] = set()
    for m in ms:
        if not m.chimney:
            continue
        cells = wall_cells(*m.box, m.chimney)
        mx, mz = cells[len(cells) // 2]
        ox, oz = DIRS[m.chimney]
        if any(_blocked(ms, m, x + ox, 1, z + oz) for x, z in cells[len(cells) // 2 - 1:len(cells) // 2 + 2]):
            notes.append(f"{m.id}: the {m.chimney} side is taken, no chimney there")
            continue
        top = m.top_y + 1                                         # 2 above the ridge beam
        parts.chimney(c, mx + ox, mz + oz, m.chimney, 0, STOREY_HEIGHT, top, m.style)
        chimneys.append({"mass": m.id, "side": m.chimney, "x": mx + ox, "z": mz + oz, "top_y": top})
        chim_sides.add((m.id, m.chimney))

    # windows wherever the wall is free outside
    windows = []
    for m in ms:
        for i, box in enumerate(m.boxes):
            y = i * STOREY_HEIGHT + 2
            timber = m.walls == "timber" or (m.walls == "stone_then_timber" and i > 0)
            for side in SIDES:
                cells = wall_cells(*box, side)
                ox, oz = DIRS[side]
                avoid = {p for p in cells if _blocked(ms, m, p[0] + ox, y + 1, p[1] + oz)}
                avoid |= {cells[j + k] for j, p in enumerate(cells) if p in avoid for k in (-1, 1)
                          if 0 <= j + k < len(cells)}
                if i == 0:
                    avoid |= door_avoid.get((m.id, side), set())
                if (m.id, side) in chim_sides:
                    mid, reach = len(cells) // 2, 2 if i == 0 else 1
                    avoid |= {cells[j] for j in range(max(0, mid - reach), min(len(cells), mid + reach + 1))}
                for (wx, wz), w in _windows_on(cells, m.posts[i][side], avoid, timber):
                    parts.window(c, wx, y, wz, side, m.style, width=w, height=2 if timber else 1)
                    windows.append({"mass": m.id, "storey": i, "side": side, "x": wx, "y": y, "z": wz,
                                    "width": w})

    # ladders up through the upper floors, in a free inside corner; then furniture
    furniture = {}
    for m in ms:
        if m.storeys > 1:
            corners = [(m.x1 + 1, m.z1 + 1, "south"), (m.x2 - 1, m.z1 + 1, "south"),
                       (m.x1 + 1, m.z2 - 1, "north"), (m.x2 - 1, m.z2 - 1, "north")]
            lx, lz, face = next((p for p in corners if p[:2] not in keep_clear[m.id]), corners[0])
            for i in range(1, m.storeys):
                parts.ladder(c, lx, lz, face, i * STOREY_HEIGHT - 3, i * STOREY_HEIGHT)
            keep_clear[m.id] |= {(lx, lz), (lx + 1, lz), (lx - 1, lz), (lx, lz + 1), (lx, lz - 1)}
        furniture[m.id] = {}
        for i, (bx1, bz1, bx2, bz2) in enumerate(m.boxes):
            if m.rooms[i] != "none":
                furniture[m.id][i] = parts.furnish(c, bx1 + 1, bz1 + 1, bx2 - 1, bz2 - 1, i * STOREY_HEIGHT,
                                                   m.style, m.rooms[i], keep_clear=keep_clear[m.id])

    summary = {
        "name": name, "size": size, "style": ms[0].style.name,
        "masses": [{
            "id": m.id, "attached_to": m.host.id if m.host else None, "side": m.side,
            "walls": {"x1": m.x1, "z1": m.z1, "x2": m.x2, "z2": m.z2}, "storeys": m.storeys,
            "floors_y": [i * STOREY_HEIGHT for i in range(m.storeys)], "roof": m.roof,
            **({"ridge": m.ridge} if m.roof == "gable" else {"slope": m.slope}),
            "roof_plate_y": m.plate, "top_y": m.top_y, "jetty": m.jetty_sides, "rooms": m.rooms,
        } for m in ms],
        "doors": doors, "doorways": doorways, "chimneys": chimneys, "windows": len(windows),
        "furniture": furniture, "notes": notes, "blocks": len(s.blocks),
    }
    return s, summary
