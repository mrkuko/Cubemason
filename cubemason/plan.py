"""A building from a plan: a few masses (blocks of building), each with its size, storeys, walls, roof and
rooms, the first standing on its own and the others attached to a side of an earlier one; and features round
it (fields, pens, a well...). The plan is the design; this module does the craft: lays everything out, builds
the masses lowest first so taller ones close the joins, cuts doorways between them, divides floors into rooms
and adds windows, doors, chimneys, ladders and furniture where nothing is in the way.

A mass and a feature (dicts, as an AI assistant would write them):

    {"id": "main", "width": 11, "depth": 7, "storeys": 2, "rooms": [["shop", "bakery"], "bedroom"]}
    {"id": "shed", "attach_to": "main", "side": "east", "width": 5, "depth": 5, "roof": "lean_to"}
    {"type": "field", "attach_to": "main", "side": "west", "width": 11, "depth": 9, "crop": "carrots"}

See MASS_FIELDS and FEATURE_FIELDS for every field and its default.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from mcstructure_mcp.structure import DATA_VERSIONS, Structure

from . import parts, yard
from .core import DIRS, OPPOSITE, Canvas, axis_of, wall_cells
from .house import STOREY_HEIGHT, _windows_on
from .rooms import ROOM_NAMES
from .styles import ROOF_SHAPES, WALL_KINDS, Style, get_style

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
    "x": (0, "for a mass that is not attached: x of its north-west corner (the first mass is at 0, 0)"),
    "z": (0, "for a mass that is not attached: z of its north-west corner"),
    "roof": (None, "gable, hipped, flat (with a parapet) or lean_to (default: the style's)"),
    "ridge": ("auto", "gable: x or z, the direction the ridge runs (auto: away from the host, else along the "
                      "longer side)"),
    "slope": (None, "lean_to: the side it slopes down to (default: away from the host, else south)"),
    "walls": ("style", "the wall kind of every storey (" + ", ".join(WALL_KINDS) + "), or ground_then_upper "
                       "like stone_then_timber (default: the style's)"),
    "jetty": (None, "upper storeys overhang by one on the free long sides (default: on for 2+ storeys of "
                    "timber)"),
    "door": (None, "side for a front door with hood, lantern and path, or none (default: south for a mass "
                   "that stands on its own, none for an attached one)"),
    "door_width": (1, "1, or 2 for a double door (a barn, a shop)"),
    "chimney": (None, "side for an outside chimney (default: a free end of the first mass, unless its roof "
                      "is flat)"),
    "rooms": (None, "per storey, bottom up: a room type, or a list of room types to divide that floor into "
                    "(along its length, with partition walls and doorways); room types: " + ", ".join(ROOM_NAMES)
                    + " (default: living below, bedrooms above)"),
    "style": (None, "this mass's style, if not the building's"),
}
FEATURE_FIELDS = {
    "type": (None, "required: " + ", ".join(yard.FEATURES)),
    "id": (None, "a name, to put other features next to it"),
    "width": (None, "x size (default per type)"),
    "depth": (None, "z size (default per type)"),
    "attach_to": (None, "id of a mass or an earlier feature to stand next to (default: the first mass)"),
    "side": ("east", "which side of it: north, east, south, west"),
    "gap": (2, "free blocks between it and what it stands next to"),
    "align": ("center", "where along that side: start, center, end"),
    "offset": (0, "blocks to shift along that side"),
    "x": (None, "instead of attach_to: x of the north-west corner"),
    "z": (None, "instead of attach_to: z of the north-west corner"),
    "crop": ("wheat", "field: " + ", ".join(yard.CROPS)),
    "gate": (None, "pen, garden: the side the gate is on (default: towards what it stands next to)"),
}


@dataclass
class Mass:
    id: str
    index: int
    width: int
    depth: int
    storeys: int
    roof: str
    walls: list[str]                         # the wall kind of each storey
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
    door_width: int = 1
    chimney: str | None = None
    rooms: list[list[str]] = field(default_factory=list)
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


@dataclass
class Feature:
    id: str
    kind: str
    width: int
    depth: int
    opts: dict
    x1: int = 0
    z1: int = 0

    @property
    def box(self) -> tuple[int, int, int, int]:
        return self.x1, self.z1, self.x1 + self.width - 1, self.z1 + self.depth - 1


def _check_side(value, what: str) -> str:
    if value not in SIDES:
        raise ValueError(f"{what} must be one of {', '.join(SIDES)}, not {value!r}")
    return value


def _wall_kinds(walls: str, style: Style, storeys: int, mid: str) -> list[str]:
    if walls == "style":
        ground, upper = style.ground_walls, style.upper_walls
    elif "_then_" in walls:
        ground, upper = walls.split("_then_", 1)
    else:
        ground = upper = walls
    for k in (ground, upper):
        if k not in WALL_KINDS:
            raise ValueError(f"mass {mid!r}: wall kind {k!r} is not one of {', '.join(WALL_KINDS)}")
    return [ground] + [upper] * (storeys - 1)


def _place_next_to(box: tuple, side: str, size: tuple[int, int], align: str, offset: int, gap: int,
                   what: str) -> tuple[int, int]:
    """The north-west corner for something of `size` (x, z) beside `box` on `side`. gap -1 = sharing the
    wall (attached masses), 0+ = that many free blocks between."""
    x1, z1, x2, z2 = box
    w, d = size
    if align not in ("start", "center", "end"):
        raise ValueError(f"{what}: align must be start, center or end, not {align!r}")
    if side in ("east", "west"):
        nx = x2 + 1 + gap if side == "east" else x1 - gap - w
        lo, span, n = z1, z2 - z1 + 1, d
    else:
        nz = z2 + 1 + gap if side == "south" else z1 - gap - d
        lo, span, n = x1, x2 - x1 + 1, w
    start = {"start": lo, "center": lo + (span - n) // 2, "end": lo + span - n}[align] + offset
    return (nx, start) if side in ("east", "west") else (start, nz)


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
        st = get_style(get("style") or default_style)
        roof = get("roof") or st.roof_shape
        if roof not in ROOF_SHAPES:
            raise ValueError(f"mass {mid!r}: roof must be one of {', '.join(ROOF_SHAPES)}, not {roof!r}")
        m = Mass(mid, i, w, d, n, roof, _wall_kinds(get("walls"), st, n, mid), st)

        host_id = get("attach_to")
        if host_id is not None:
            if host_id not in by_id:
                raise ValueError(f"mass {mid!r}: attach_to {host_id!r} is not an earlier mass "
                                 f"(earlier: {', '.join(by_id) or 'none'})")
            m.host, m.side = by_id[host_id], _check_side(get("side"), f"mass {mid!r}: side")
            m.x1, m.z1 = _place_next_to(m.host.box, m.side, (w, d), get("align"), int(get("offset")), -1,
                                        f"mass {mid!r}")          # gap -1: sharing the host's wall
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
        door = get("door") or (None if m.host else "south")
        m.door = None if door in (None, "none") else _check_side(door, f"mass {mid!r}: door")
        m.door_width = 2 if int(get("door_width")) >= 2 else 1
        m.chimney = _check_side(get("chimney"), f"mass {mid!r}: chimney") if get("chimney") else None
        rooms = get("rooms")
        if rooms is None:
            rooms = (["living"] if i == 0 else ["bedroom"]) + ["bedroom"] * (n - 1)
        if isinstance(rooms, str):
            rooms = [rooms]
        rooms = [[r] if isinstance(r, str) else list(r) for r in list(rooms)[:n]]
        rooms += [["none"]] * (n - len(rooms))
        bad = [r for floor in rooms for r in floor if r not in ROOM_NAMES]
        if bad:
            raise ValueError(f"mass {mid!r}: unknown room types {bad}; room types: {', '.join(ROOM_NAMES)}")
        m.rooms = rooms
        jetty = get("jetty")
        m.jetty = n > 1 and (m.walls[1] == "timber" if jetty is None else bool(jetty))
        masses.append(m)
        by_id[mid] = m
    return masses


def _parse_features(specs: list[dict], masses: list[Mass]) -> list[Feature]:
    feats: list[Feature] = []
    boxes: dict[str, tuple] = {m.id: m.box for m in masses}
    for i, spec in enumerate(specs or []):
        unknown = set(spec) - set(FEATURE_FIELDS)
        if unknown:
            raise ValueError(f"feature {i}: unknown fields {sorted(unknown)}. Fields: {', '.join(FEATURE_FIELDS)}")
        get = lambda k: spec.get(k, FEATURE_FIELDS[k][0])
        kind = get("type")
        if kind not in yard.FEATURES:
            raise ValueError(f"feature {i}: type must be one of {', '.join(yard.FEATURES)}, not {kind!r}")
        fid = str(get("id") or f"{kind}{i}")
        if fid in boxes:
            raise ValueError(f"feature {i}: id {fid!r} is already used")
        dw, dd, _ = yard.FEATURES[kind]
        w, d = (3, 3) if kind == "well" else (int(get("width") or dw), int(get("depth") or dd))
        if not (2 <= w <= 48 and 1 <= d <= 48):
            raise ValueError(f"feature {fid!r}: width 2-48 and depth 1-48, not {w} x {d}")
        opts = {}
        if kind == "field":
            opts["crop"] = get("crop")
        f = Feature(fid, kind, w, d, opts)
        if get("x") is not None or get("z") is not None:
            f.x1, f.z1 = int(get("x") or 0), int(get("z") or 0)
            towards = None
        else:
            host = get("attach_to") or masses[0].id
            if host not in boxes:
                raise ValueError(f"feature {fid!r}: attach_to {host!r} is not a mass or an earlier feature "
                                 f"({', '.join(boxes)})")
            side = _check_side(get("side"), f"feature {fid!r}: side")
            f.x1, f.z1 = _place_next_to(boxes[host], side, (w, d), get("align"), int(get("offset")),
                                        int(get("gap")), f"feature {fid!r}")
            towards = OPPOSITE[side]
        if kind in ("pen", "garden"):
            f.opts["gate"] = _check_side(get("gate") or towards or "south", f"feature {fid!r}: gate")
        boxes[fid] = f.box
        feats.append(f)
    return feats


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


def _roof_top(m: Mass, notes: list[str]) -> int:
    """How high m's roof will reach, from its top storey's box."""
    tx1, tz1, tx2, tz2 = m.boxes[-1]
    w, d = tx2 - tx1 + 1, tz2 - tz1 + 1
    if m.roof == "gable":
        across = (d if m.ridge == "x" else w) + 2
        if across % 2 == 0:
            notes.append(f"{m.id}: {across - 2} blocks across the roof slope is even, so the ridge is flattened; "
                         "an odd number gives a sharp ridge")
        return m.plate + (across - 1) // 2 + 1
    if m.roof == "hipped":
        if min(w, d) % 2 == 0:
            notes.append(f"{m.id}: an even {min(w, d)} across a hipped roof flattens its top; odd is sharper")
        return m.plate + (min(w, d) + 1) // 2 + 1
    if m.roof == "flat":
        return m.plate + 2
    run = (w if axis_of(m.slope) == "x" else d) + 1
    return m.plate + run // 2


def _layout(masses: list[Mass], feats: list[Feature], notes: list[str]) -> None:
    """Check nothing overlaps, then decide jetties and roof heights."""
    for i, a in enumerate(masses):
        for b in masses[i + 1:]:
            ox, oz = _overlap(a.box, b.box)
            if ox > 1 and oz > 1:
                raise ValueError(f"masses {a.id!r} and {b.id!r} overlap by {ox} x {oz} blocks; masses may only "
                                 "share a wall. Attach one to the other, or move it.")
    for i, f in enumerate(feats):
        for m in masses:
            x1, z1, x2, z2 = m.box
            ox, oz = _overlap(f.box, (x1 - 1, z1 - 1, x2 + 1, z2 + 1))
            if ox > 0 and oz > 0:
                raise ValueError(f"feature {f.id!r} runs into mass {m.id!r}; give it a bigger gap or another side")
        for g in feats[i + 1:]:
            ox, oz = _overlap(f.box, g.box)
            if ox > 0 and oz > 0:
                raise ValueError(f"features {f.id!r} and {g.id!r} overlap; move one (side, gap, offset)")
    for m in masses:
        if not m.jetty:
            continue
        # m's own walls that something stands against: its host's, and those its attached masses stand on
        taken = {OPPOSITE[m.side]} if m.host else set()
        taken |= {o.side for o in masses if o.host is m}
        if m.roof == "lean_to":
            long_sides = (m.slope,)
        elif m.roof == "gable":
            long_sides = ("north", "south") if m.ridge == "x" else ("west", "east")
        else:
            long_sides = ("north", "south") if m.width >= m.depth else ("west", "east")
        if taken & set(long_sides):
            # an overhang on one side only would put the ridge off centre
            notes.append(f"{m.id}: no jetty, something stands against its "
                         f"{'/'.join(sorted(taken & set(long_sides)))} side")
            continue
        m.jetty_sides = list(long_sides)
    for m in masses:
        x1, z1, x2, z2 = m.box
        m.boxes = [m.box]
        for _ in range(1, m.storeys):
            m.boxes.append((x1 - ("west" in m.jetty_sides), z1 - ("north" in m.jetty_sides),
                            x2 + ("east" in m.jetty_sides), z2 + ("south" in m.jetty_sides)))
        m.top_y = _roof_top(m, notes)
    for m in masses:
        if m.host and m.top_y >= m.host.plate:
            other = " or ".join(r for r in ("lean_to", "flat") if r != m.roof)
            notes.append(f"{m.id}: its roof (top y {m.top_y}) reaches {m.host.id}'s eaves (y {m.host.plate}), "
                         f"so the join will be rough; make {m.id} lower or narrower, give {m.host.id} more "
                         f"storeys, or use a {other} roof")


def _blocked(masses: list[Mass], m: Mass, x: int, y: int, z: int) -> bool:
    """Whether (x, y, z), just outside one of m's walls, is taken by another mass (its walls or roof)."""
    for o in masses:
        if o is m:
            continue
        x1, z1, x2, z2 = o.box
        if x1 - 1 <= x <= x2 + 1 and z1 - 1 <= z <= z2 + 1 and y <= o.top_y + 1:
            return True
    return False


def _divide(c: Canvas, m: Mass, i: int, keep: set, notes: list[str]) -> list[tuple[str, tuple]]:
    """Split storey i of m into its rooms along its length with partition walls and doorways. Returns
    [(room type, inside box)]."""
    bx1, bz1, bx2, bz2 = m.boxes[i]
    inside = (bx1 + 1, bz1 + 1, bx2 - 1, bz2 - 1)
    rooms = m.rooms[i]
    along_x = inside[2] - inside[0] >= inside[3] - inside[1]
    lo, hi = (inside[0], inside[2]) if along_x else (inside[1], inside[3])
    length = hi - lo + 1
    k = len(rooms)
    while k > 1 and (length - (k - 1)) // k < 2:
        k -= 1
    if k < len(rooms):
        notes.append(f"{m.id} storey {i}: room for only {k} of {len(rooms)} rooms ({', '.join(rooms[k:])} left out)")
    rooms = rooms[:k]
    size = (length - (k - 1)) // k
    out, start = [], lo
    y = i * STOREY_HEIGHT + 1
    for j, room in enumerate(rooms):
        end = hi if j == k - 1 else start + size - 1
        box = (start, inside[1], end, inside[3]) if along_x else (inside[0], start, inside[2], end)
        out.append((room, box))
        if j < k - 1:                            # a partition after this room, with a doorway in it
            wall = end + 1
            cells = [(wall, z) for z in range(inside[1], inside[3] + 1)] if along_x else \
                    [(x, wall) for x in range(inside[0], inside[2] + 1)]
            free = [p for p in cells if p not in keep]
            gap = min(free, key=lambda p: abs(cells.index(p) - len(cells) // 2)) if free else None
            for p in cells:
                for yy in range(y, y + 3):
                    c.put(p[0], yy, p[1], "air" if p == gap or p in keep else m.style.gable)
            if gap:
                ax, az = (1, 0) if along_x else (0, 1)
                keep |= {gap, (gap[0] - ax, gap[1] - az), (gap[0] + ax, gap[1] + az)}
            start = wall + 1
    return out


def build_plan(name: str, masses: list[dict], style: str | Style = "spruce", chimney: bool = True,
               seed: int = 0, minecraft_version: str = "26.3",
               features: list[dict] | None = None) -> tuple[Structure, dict]:
    """Build a plan (mass dicts, see MASS_FIELDS; feature dicts, see FEATURE_FIELDS) as a new structure.
    Returns the structure and where everything went, with notes on anything that will look rough."""
    if minecraft_version not in DATA_VERSIONS:
        raise ValueError(f"Unknown Minecraft version {minecraft_version!r}. Known: {', '.join(DATA_VERSIONS)}")
    notes: list[str] = []
    ms = _parse(masses, style)
    feats = _parse_features(features or [], ms)
    _layout(ms, feats, notes)

    # move everything so the whole site, with room round it, starts at 0
    door_room = {s: PATH + 1 if any(m.door == s for m in ms) else 0 for s in SIDES}
    min_x = min([m.x1 - MARGIN - door_room["west"] for m in ms] + [f.x1 - 1 for f in feats])
    min_z = min([m.z1 - MARGIN - door_room["north"] for m in ms] + [f.z1 - 1 for f in feats])
    for m in ms:
        m.x1, m.z1 = m.x1 - min_x, m.z1 - min_z
        m.boxes = [(a - min_x, b - min_z, c_ - min_x, d - min_z) for a, b, c_, d in m.boxes]
    for f in feats:
        f.x1, f.z1 = f.x1 - min_x, f.z1 - min_z
    size = (max([m.x2 + MARGIN + door_room["east"] + 1 for m in ms] + [f.box[2] + 2 for f in feats]),
            max(m.top_y for m in ms) + 5,
            max([m.z2 + MARGIN + door_room["south"] + 1 for m in ms] + [f.box[3] + 2 for f in feats]))
    s = Structure(size, DATA_VERSIONS[minecraft_version])
    c = Canvas(s, seed)

    # the yard first, so the paths to the doors are laid over it
    feature_info = []
    for f in feats:
        info = yard.build(c, f.kind, *f.box, ms[0].style, **f.opts)
        x1, z1, x2, z2 = f.box
        feature_info.append({"id": f.id, "type": f.kind, "x1": x1, "z1": z1, "x2": x2, "z2": z2, **info})

    # the masses, lowest first: a taller one built later closes the join over a lower one's roof
    for m in sorted(ms, key=lambda m: (m.top_y, -m.index)):
        st = m.style
        parts.foundation(c, *m.box, 0, st)
        m.posts = []
        for i, (bx1, bz1, bx2, bz2) in enumerate(m.boxes):
            info = parts.storey(c, bx1, bz1, bx2, bz2, i * STOREY_HEIGHT, STOREY_HEIGHT, st, kind=m.walls[i],
                                own_floor=i > 0)
            m.posts.append(info["posts"])
        for side in m.jetty_sides:
            cells = wall_cells(*m.box, side)
            parts.corbels(c, cells[::2] if len(cells) % 2 else cells[::3], side, STOREY_HEIGHT - 1, st)
        tx1, tz1, tx2, tz2 = m.boxes[-1]
        if m.roof == "gable":
            m.top_y = parts.roof(c, tx1, tz1, tx2, tz2, m.plate, m.ridge, st)["ridge_y"] + 1
        elif m.roof == "hipped":
            m.top_y = parts.hipped(c, tx1, tz1, tx2, tz2, m.plate, st)["top_y"]
        elif m.roof == "flat":
            m.top_y = parts.flat(c, tx1, tz1, tx2, tz2, m.plate, st)["top_y"]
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
        n = m.door_width
        ok = [j for j in range(1, len(cells) - n)
              if not any(_blocked(ms, m, x + ox, 1, z + oz) for x, z in cells[j:j + n])]
        if not ok:
            notes.append(f"{m.id}: no free wall on the {m.door} side for a door")
            continue
        j = min(ok, key=lambda j: abs(j + (n - 1) / 2 - (len(cells) - 1) / 2))
        dx, dz = cells[j]
        parts.door(c, dx, 1, dz, m.door, m.style, path=PATH, width=n)
        doors.append({"mass": m.id, "side": m.door, "x": dx, "y": 1, "z": dz, "width": n})
        door_avoid[(m.id, m.door)] = set(cells[max(0, j - 2):j + n + 2])
        for x, z in cells[j:j + n]:
            keep_clear[m.id] |= {(x - ox, z - oz), (x - 2 * ox, z - 2 * oz)}
            for f in feats:
                fx1, fz1, fx2, fz2 = f.box
                if any(fx1 <= x + ox * k <= fx2 and fz1 <= z + oz * k <= fz2 for k in range(1, PATH + 1)):
                    notes.append(f"{m.id}: the path from its {m.door} door runs into {f.id}; move one of them")
                    break

    # chimneys: the ones asked for, else one on a free end of the first mass
    m0 = ms[0]
    if chimney and not any(m.chimney for m in ms) and m0.roof != "flat":
        if m0.roof == "gable":
            ends = ("east", "west") if m0.ridge == "x" else ("north", "south")
        elif m0.roof == "hipped":
            ends = ("east", "west") if m0.width >= m0.depth else ("north", "south")
        else:
            ends = ()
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
            kind = m.walls[i]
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
                for (wx, wz), w in _windows_on(cells, m.posts[i][side], avoid, kind == "timber"):
                    parts.window(c, wx, y, wz, side, m.style, width=w, height=1 if kind == "stone" else 2)
                    windows.append({"mass": m.id, "storey": i, "side": side, "x": wx, "y": y, "z": wz,
                                    "width": w})

    # ladders up through the upper floors in a free inside corner; then rooms and their furniture
    furniture = {}
    for m in ms:
        keep = keep_clear[m.id]
        if m.storeys > 1:
            corners = [(m.x1 + 1, m.z1 + 1, "south"), (m.x2 - 1, m.z1 + 1, "south"),
                       (m.x1 + 1, m.z2 - 1, "north"), (m.x2 - 1, m.z2 - 1, "north")]
            lx, lz, face = next((p for p in corners if p[:2] not in keep), corners[0])
            for i in range(1, m.storeys):
                parts.ladder(c, lx, lz, face, i * STOREY_HEIGHT - 3, i * STOREY_HEIGHT)
            keep |= {(lx, lz), (lx + 1, lz), (lx - 1, lz), (lx, lz + 1), (lx, lz - 1)}
        furniture[m.id] = {}
        for i in range(m.storeys):
            floor_keep = set(keep)
            placed = {}
            for room, box in _divide(c, m, i, floor_keep, notes):
                placed[room] = parts.furnish(c, *box, i * STOREY_HEIGHT, m.style, room, keep_clear=floor_keep)
            furniture[m.id][i] = placed

    summary = {
        "name": name, "size": size, "style": ms[0].style.name,
        "masses": [{
            "id": m.id, "attached_to": m.host.id if m.host else None, "side": m.side, "style": m.style.name,
            "walls": {"x1": m.x1, "z1": m.z1, "x2": m.x2, "z2": m.z2}, "storeys": m.storeys,
            "wall_kinds": m.walls, "floors_y": [i * STOREY_HEIGHT for i in range(m.storeys)], "roof": m.roof,
            **({"ridge": m.ridge} if m.roof == "gable" else {"slope": m.slope} if m.roof == "lean_to" else {}),
            "roof_plate_y": m.plate, "top_y": m.top_y, "jetty": m.jetty_sides, "rooms": m.rooms,
        } for m in ms],
        "features": feature_info, "doors": doors, "doorways": doorways, "chimneys": chimneys,
        "windows": len(windows), "furniture": furniture, "notes": notes, "blocks": len(s.blocks),
    }
    return s, summary
