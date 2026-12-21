"""Stage 8: furniture and life (docs/design-staged-building.md).

A room's furniture is a list of items, each anchored to the room and not to cells: a piece (furniture.PIECES,
or a set: a table with chairs, a long table, a row of counters), where it goes (`wall`, `corner` or `middle`)
and, for a wall piece, optionally which wall (N/E/S/W). The order of the list is the order they are placed in,
so pieces on one wall line up. The ruleset's pieces for a room type are the suggestion; the designer keeps,
moves, adds or removes pieces by id (F3).

The program places them and keeps the room usable:
- nothing stands on a stair, a landing, the cells inside a door or where the floor is cut;
- tall pieces keep off the cells behind windows;
- the free floor stays one walkable piece joining every door and landing (as wide as the widest walker),
  and every piece can be reached from it;
- lamps are added (if the room's lamps are `auto`) until no floor cell is dark enough for monsters to spawn:
  block light 0, worked out from every light in the room (lanterns, lit furnaces, a plugin's glowing blocks).

A piece that has no place left is reported: an issue for the designer's own pieces, a note for the ones the
suggestion brought ("left out").
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import furniture
from ..rooms import ROOMS
from .floors import OPP, SIDE, VEC

SIDES = ("N", "E", "S", "W")
AT = ("wall", "corner", "middle")
#: sets of pieces placed together, besides furniture.PIECES
SETS = {"table_set": "a table with a chair either side", "long_table": "tables down the middle, chairs along both sides",
        "counter_row": "a row of counters across the room with an aisle behind (of: the counter piece)"}
#: pieces whose head goes against the wall (the others face into the room)
HEAD_TO_WALL = {"bed"}
LAMP_LIMIT = 12
RUG_MAX = 6
#: room types without pieces of their own furnished like another
LIKE = {"hall": "dining"}

# light: what glows and how much; what light passes through
_GLOW = (("soul_lantern", 10), ("soul_torch", 10), ("soul_campfire", 10), ("sea_lantern", 15), ("lantern", 15),
         ("torch", 14), ("glowstone", 15), ("shroomlight", 15), ("froglight", 15), ("jack_o_lantern", 15),
         ("campfire", 15), ("end_rod", 14), ("beacon", 15), ("crying_obsidian", 10), ("glow_lichen", 7),
         ("amethyst_cluster", 5), ("magma_block", 3))
_CLEAR = ("air", "glass", "pane", "fence", "stairs", "slab", "door", "carpet", "lantern", "torch", "chest", "bed",
          "potted", "pressure_plate", "cake", "ladder", "cauldron", "composter", "lectern", "anvil", "grindstone",
          "leaves", "bars", "chain", "sign", "banner", "candle", "flower", "sapling", "campfire", "rod", "button",
          "trapdoor", "_wall", "scaffolding", "rail", "lichen", "cluster", "pot")


def _name(block: str) -> str:
    return block.split("[")[0].removeprefix("minecraft:")


def emission(block: str) -> int:
    """The block light a block gives (0: none)."""
    n = _name(block)
    if n in ("furnace", "smoker", "blast_furnace") or n == "redstone_lamp":
        return (15 if n == "redstone_lamp" else 13) if "lit=true" in block else 0
    if n.startswith("candle") or n.endswith("_candle"):
        return 3 if "lit=true" in block else 0
    return next((lvl for key, lvl in _GLOW if key in n), 0)


def opaque(block: str) -> bool:
    """Whether a block stops light (and is in the way at head height)."""
    n = _name(block)
    return not any(k in n for k in _CLEAR)


# ------------------------------------------------------------------ decisions
def template_items(room_type: str, rules) -> list[dict]:
    """The ruleset's pieces for a room type, as items (the suggestion for stage 8)."""
    tpl = (getattr(rules, "furnishings", None) or {}).get(room_type)
    if tpl is None:
        tpl = (ROOMS.get(room_type) or ROOMS.get(LIKE.get(room_type, ""), {})).get("items", [])
    out: list[dict] = []
    for item in tpl:
        where, kind = item[0], item[1]
        n = item[2].get("count", 1) if len(item) > 2 else 1
        for _ in range(n):
            if where in ("wall", "bed"):
                out.append({"piece": kind, "at": "wall"})
            elif where == "corner":
                out.append({"piece": kind, "at": "corner"})
            elif where == "table":
                out.append({"piece": "table_set", "at": "middle"})
            elif where == "long_table":
                out.append({"piece": "long_table", "at": "middle"})
            elif where == "counter":
                out.append({"piece": "counter_row", "of": kind, "at": "middle"})
            elif where == "rug":
                out.append({"piece": "rug", "colour": kind, "at": "middle"})
    return out


def piece_names() -> list[str]:
    return sorted(set(furniture.PIECES) | set(SETS))


# ------------------------------------------------------------------ derived
@dataclass
class Placed:
    id: str                                 # F3, or R0a.L1 for a lamp the program added
    room: str
    storey: int
    piece: str
    at: str
    wall: str | None = None
    pieces: list[dict] = field(default_factory=list)    # what it became: furniture pieces {type, x, z, facing…}
    cells: set = field(default_factory=set)              # floor cells it takes
    auto: bool = False                       # from the suggestion (left out quietly if it has no place)
    error: str | None = None


@dataclass
class _Room:
    """What the placement of one room needs to know."""
    room: object
    floor_y: int
    ceiling_y: int
    taken: set                  # stairs, landings, flues, cut floor: no piece here
    blocked: set                # something at foot or head height (not walkable)
    no_floor: set               # the floor is cut away
    keep_clear: set             # inside doors, landings
    windows: set                # cells behind windows and glazed walls: no tall piece here
    access: list                # cells that must stay joined: inside doors, landings
    no_lamp: set                # no lamp hangs over these (stairs, holes in the ceiling)
    solid3d: dict               # (x, y, z) -> block of the stairs, flues… in the room's volume
    width: int                  # the widest walker, in cells
    low_ceiling: bool           # a hanging lamp would be in the walkers' way over the walkway


def _wall_ring(cells: set, start: str) -> tuple[list[tuple[int, int, str]], list[tuple[int, int, str]]]:
    """The cells along a room's walls (each with the side its wall is on), clockwise from `start`, and the
    inside corners. A corner cell is in no wall's run."""
    out_sides = {c: [s for s in SIDES if (c[0] + VEC[s][0], c[1] + VEC[s][1]) not in cells] for c in cells}
    corners = []
    for c, ss in sorted(out_sides.items()):
        pair = [s for s in ss if s in ("N", "S")], [s for s in ss if s in ("E", "W")]
        if pair[0] and pair[1]:
            corners.append((c[0], c[1], pair[0][0] + pair[1][0]))
    corner_cells = {(x, z) for x, z, _ in corners}
    runs = {}
    for s in SIDES:
        run = [c for c, ss in out_sides.items() if s in ss and c not in corner_cells]
        key = {"N": lambda c: (c[0], c[1]), "E": lambda c: (c[1], -c[0]), "S": lambda c: (-c[0], -c[1]),
               "W": lambda c: (-c[1], c[0])}[s]
        runs[s] = [(x, z, s) for x, z in sorted(run, key=key)]
    order = SIDES[SIDES.index(start):] + SIDES[:SIDES.index(start)]
    return [c for s in order for c in runs[s]], corners


def _far_side(cells: set, access: list) -> str:
    xs, zs = [x for x, _ in cells], [z for _, z in cells]
    x1, z1, x2, z2 = min(xs), min(zs), max(xs), max(zs)
    if not access:
        return "N"
    ex = sum(a[0] for a in access) / len(access)
    ez = sum(a[1] for a in access) / len(access)
    dist = {"N": abs(ez - z1), "S": abs(ez - z2), "W": abs(ex - x1), "E": abs(ex - x2)}
    return max(SIDES, key=lambda s: (dist[s], -SIDES.index(s)))


def _components(walk: set, k: int) -> tuple[list[set], dict]:
    """Where a walker k cells wide fits: squares of k x k free cells (by their north-west cell), grouped into
    the pieces it can move between. Returns the groups (as the cells they cover) and cell -> group index."""
    if k <= 1:
        squares = set(walk)
    else:
        squares = {(x, z) for x, z in walk if all((x + i, z + j) in walk for i in range(k) for j in range(k))}
    groups: list[set] = []
    seen: set = set()
    for sq in sorted(squares):
        if sq in seen:
            continue
        seen.add(sq)
        todo, mine = [sq], {sq}
        while todo:
            x, z = todo.pop()
            for n in ((x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
                if n in squares and n not in seen:
                    seen.add(n)
                    mine.add(n)
                    todo.append(n)
        groups.append({(x + i, z + j) for x, z in mine for i in range(max(1, k)) for j in range(max(1, k))})
    where = {}
    for gi, g in enumerate(groups):
        for c in g:
            where.setdefault(c, gi)
    return groups, where


class _Layout:
    """Places a room's items one by one, refusing a place that would spoil the room."""

    def __init__(self, ctx: _Room, wood: str, light: str):
        self.ctx = ctx
        self.cells = ctx.room.cells
        self.wood, self.light = wood, light
        self.used: set = set()                 # floor cells taken by pieces (rugs aside)
        self.rugs: set = set()
        self.groups: list[set] = []            # each placed thing's floor cells (to be reachable)
        self.base_walk = self.cells - ctx.blocked - ctx.no_floor
        self.base_pockets = self._pockets(self.base_walk)

    # ---- checks
    def _root(self, groups: list[set], where: dict) -> int | None:
        hits = [where[a] for a in self.ctx.access if a in where]
        if hits:
            return hits[0]
        return max(range(len(groups)), key=lambda i: len(groups[i])) if groups else None

    def _pockets(self, walk: set) -> int:
        groups, where = _components(walk, self.ctx.width)
        root = self._root(groups, where)
        return len(walk - groups[root]) if root is not None else len(walk)

    def _ok(self, extra: set) -> str | None:
        walk = self.base_walk - self.used - extra
        groups, where = _components(walk, self.ctx.width)
        root = self._root(groups, where)
        if root is None:
            return "it would leave no floor to walk on"
        main = groups[root]
        if any(a in self.base_walk and a not in main for a in self.ctx.access):
            return "it would cut a door or a landing off from the rest of the room"
        for g in self.groups + [extra]:
            if g and not any((x + dx, z + dz) in main for x, z in g for dx, dz in VEC.values()):
                return "a piece could not be reached"
        if self.ctx.width <= 1 and len(walk - main) > self.base_pockets:
            return "it would shut off a corner of the floor"
        return None

    def _free(self, c, rug: bool = False) -> bool:
        ctx = self.ctx
        if c not in self.cells or c in ctx.taken or c in self.used or c in self.rugs:
            return False
        return rug or c not in ctx.keep_clear

    def _tall(self, pieces: list[dict]) -> set:
        """Floor cells where a piece stands up into a window's height."""
        out = set()
        for p in pieces:
            if p["type"] in furniture.CEILING or p["type"] == "rug":
                continue
            for x, up, z, b in furniture.blocks(p, self.wood, self.light):
                if up >= 1 and opaque(b):
                    out.add((x, z))
        return out

    def try_place(self, pieces: list[dict]) -> str | None:
        """Place these pieces together if they fit; None when they did, else why not."""
        cells: set = set()
        for p in pieces:
            cells |= set(furniture.cells(p))
        if not all(self._free(c) for c in cells):
            return "no free floor there"
        if self._tall(pieces) & self.ctx.windows:
            return "it would stand in front of a window"
        why = self._ok(cells)
        if why:
            return why
        self.used |= cells
        self.groups.append(cells)
        return None

    # ---- the kinds of place
    def place(self, item: dict, ring: list, corners: list) -> tuple[list[dict], str | None]:
        piece, at, wall = item["piece"], item.get("at", "wall"), item.get("wall")
        if piece == "lamp":
            return self._lamp(item)
        if piece == "rug":
            return self._rug(item)
        if piece in SETS:
            return self._set(piece, item)
        why = "no free place left"
        if at == "corner":
            spots = [(x, z, OPP[ss[0]]) for x, z, ss in corners]
            spots += [(x, z, OPP[ss[1]]) for x, z, ss in corners]
        elif at == "middle":
            spots = [(x, z, f) for x, z in self._by_centre() for f in ("S",)]
        else:
            spots = [(x, z, s if piece in HEAD_TO_WALL else OPP[s]) for x, z, s in ring if not wall or s == wall]
            if piece in HEAD_TO_WALL:                    # or lying along the wall, its head towards a corner
                along = {"N": ("E", "W"), "S": ("E", "W"), "E": ("N", "S"), "W": ("N", "S")}
                spots += [(x, z, f) for x, z, s in ring if not wall or s == wall for f in along[s]]
            if wall and not spots:
                return [], f"the room has no {SIDE[wall]} wall free of corners"
        for x, z, f in spots:
            p = {"type": piece, "x": x, "z": z, "facing": SIDE[f]}
            res = self.try_place([p])
            if res is None:
                return [p], None
            why = res if res != "no free floor there" else why
        return [], why

    def _by_centre(self) -> list[tuple[int, int]]:
        xs, zs = [x for x, _ in self.cells], [z for _, z in self.cells]
        cx, cz = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
        return sorted(self.cells, key=lambda c: ((c[0] - cx) ** 2 + (c[1] - cz) ** 2, c))

    def _long_x(self) -> bool:
        xs, zs = [x for x, _ in self.cells], [z for _, z in self.cells]
        return max(xs) - min(xs) >= max(zs) - min(zs)

    def _set(self, kind: str, item: dict) -> tuple[list[dict], str | None]:
        long_x = self._long_x()
        ax, az = (1, 0) if long_x else (0, 1)
        if kind == "table_set":
            looks = ("east", "west") if long_x else ("south", "north")
            why = "no room for a table with chairs"
            for tx, tz in self._by_centre():
                ps = [{"type": "table", "x": tx, "z": tz, "facing": "south"},
                      {"type": "chair", "x": tx - ax, "z": tz - az, "facing": looks[0]},
                      {"type": "chair", "x": tx + ax, "z": tz + az, "facing": looks[1]}]
                res = self.try_place(ps)
                if res is None:
                    return ps, None
                why = res if res != "no free floor there" else why
            return [], why
        xs, zs = [x for x, _ in self.cells], [z for _, z in self.cells]
        x1, z1, x2, z2 = min(xs), min(zs), max(xs), max(zs)
        if kind == "long_table":
            cx, cz = (x1 + x2) // 2, (z1 + z2) // 2
            if long_x:
                line, sides = [(x, cz) for x in range(x1 + 2, x2 - 1)], ((0, -1, "south"), (0, 1, "north"))
            else:
                line, sides = [(cx, z) for z in range(z1 + 2, z2 - 1)], ((-1, 0, "east"), (1, 0, "west"))
            out = []
            for tx, tz in line:
                t = {"type": "table", "x": tx, "z": tz, "facing": "south"}
                if self.try_place([t]) is None:
                    out.append(t)
                    for dx, dz, looking in sides:
                        ch = {"type": "chair", "x": tx + dx, "z": tz + dz, "facing": looking}
                        if self.try_place([ch]) is None:
                            out.append(ch)
            return (out, None) if out else ([], "the room is too narrow for a long table")
        # counter_row: across the room, one cell in from the wall farthest from the way in
        of = item.get("of") or "counter"
        if of not in furniture.PIECES:
            return [], f"unknown counter piece {of!r}"
        far = _far_side(self.cells, self.ctx.access)
        if far in ("N", "S"):
            zz = z1 + 1 if far == "N" else z2 - 1
            line = [(x, zz) for x in range(x1, x2)]                 # the last cell is the way through
        else:
            xx = x1 + 1 if far == "W" else x2 - 1
            line = [(xx, z) for z in range(z1, z2)]
        out = []
        for x, z in line:
            p = {"type": of, "x": x, "z": z, "facing": SIDE[OPP[far]]}
            if (x, z) in self.cells and self.try_place([p]) is None:
                out.append(p)
        return (out, None) if out else ([], "no room for a row of counters")

    def _rug(self, item: dict) -> tuple[list[dict], str | None]:
        """The largest free rectangle (2 x 2 to RUG_MAX, off the walls) nearest the middle."""
        xs, zs = [x for x, _ in self.cells], [z for _, z in self.cells]
        x1, z1, x2, z2 = min(xs), min(zs), max(xs), max(zs)
        cx, cz = (x1 + x2) / 2, (z1 + z2) / 2
        ok = {c for c in self.cells if self._free(c, rug=True)}
        best = None
        for w in range(min(RUG_MAX, x2 - x1 - 1), 1, -1):
            for d in range(min(RUG_MAX, z2 - z1 - 1), 1, -1):
                if best and w * d < best[0][0]:
                    continue
                for rx in range(x1 + 1, x2 - w + 1):
                    for rz in range(z1 + 1, z2 - d + 1):
                        if all((rx + i, rz + j) in ok for i in range(w) for j in range(d)):
                            key = (w * d, -abs(rx + (w - 1) / 2 - cx) - abs(rz + (d - 1) / 2 - cz))
                            if best is None or key > best[0]:
                                best = (key, (rx, rz, w, d))
        if not best:
            return [], "no free floor 2 x 2 for a rug"
        best = best[1]
        p = {"type": "rug", "x": best[0], "z": best[1], "facing": "south", "w": best[2], "d": best[3],
             "color": item.get("colour") or "red"}
        self.rugs |= set(furniture.cells(p))
        return [p], None

    def _lamp(self, item: dict) -> tuple[list[dict], str | None]:
        for x, z in self._lamp_spots(item):
            return [{"type": "lamp", "x": x, "z": z, "facing": "south"}], None
        return [], "nowhere to hang a lamp"

    def _lamp_spots(self, item: dict | None = None) -> list[tuple[int, int]]:
        ctx = self.ctx
        ok = [c for c in self._by_centre() if c not in ctx.no_lamp and (not ctx.low_ceiling or c in self.used)]
        wall = (item or {}).get("wall")
        if wall:
            ring, _ = _wall_ring(self.cells, wall)
            near = {(x, z) for x, z, s in ring if s == wall}
            ok = [c for c in ok if c in near] or ok
        return ok


# ------------------------------------------------------------------ light
def _light(ctx: _Room, placed: list[dict], wood: str, light: str) -> tuple[dict, set, set]:
    """The room's volume: what is in it (block by cell), the cells light cannot pass and the floor cells a
    monster could spawn on."""
    y1, y2 = ctx.floor_y + 1, ctx.ceiling_y - 1
    blocks: dict = {k: v for k, v in ctx.solid3d.items()}
    for p in placed:
        hangs = p["type"] in furniture.CEILING
        for x, up, z, b in furniture.blocks(p, wood, light):
            y = ctx.ceiling_y - 1 - (2 - up) if hangs else ctx.floor_y + 1 + up
            if y1 <= y <= y2 and (x, z) in ctx.room.cells:
                blocks.setdefault((x, y, z), b)
    walls = {k for k, b in blocks.items() if opaque(b)}
    spawn = set()
    for x, z in ctx.room.cells:
        if (x, z) in ctx.no_floor or (x, z) in ctx.blocked:
            continue
        if (x, y1, z) in blocks or (x, y1 + 1, z) in walls:
            continue
        spawn.add((x, z))
    return blocks, walls, spawn


def _spread(ctx: _Room, walls: set, sources: list[tuple[tuple[int, int, int], int]]) -> set:
    """Floor cells (at foot height) with block light 1 or more from these sources."""
    y1, y2 = ctx.floor_y + 1, ctx.ceiling_y - 1
    cells = ctx.room.cells
    best: dict = {}
    todo = []
    for pos, lvl in sources:
        if lvl > best.get(pos, 0):
            best[pos] = lvl
            todo.append(pos)
    while todo:
        nxt = []
        for p in todo:
            lvl = best[p] - 1
            if lvl <= 0:
                continue
            x, y, z = p
            for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
                if (q[0], q[2]) in cells and y1 <= q[1] <= y2 and q not in walls and best.get(q, 0) < lvl:
                    best[q] = lvl
                    nxt.append(q)
        todo = nxt
    return {(x, z) for (x, y, z), lvl in best.items() if y == y1 and lvl >= 1}


def _lamp_source(ctx: _Room, x: int, z: int, light: str) -> tuple[tuple[int, int, int], int]:
    return (x, ctx.ceiling_y - 1, z), emission(light) or 15


# ------------------------------------------------------------------ the stage
def derive_furniture(design: dict, rules, d, issue, style) -> None:
    """Place every furnished room's items and lamps; issues for pieces that do not fit, rooms left
    undecided and dark floor."""
    d.furniture, d.dark = [], {}
    decided = design.get("furniture") or {}
    wood, light = style.door.removesuffix("_door"), style.light
    k = max(1, max(math.ceil(w.width - 1e-9) for w in rules.walkers))
    tallest = max(math.ceil(w.height - 1e-9) for w in rules.walkers)
    for st in d.storeys:
        ctxs = _contexts(d, st, k, tallest)
        for rid, room in sorted(d.rooms.get(st.index, {}).items()):
            entry = decided.get(rid)
            if entry is None:
                issue(f"{rid} ({room.type}) has no furniture decided", [f"furnish({rid})", f"clear_room({rid})"],
                      rid, 8)
                continue
            ctx = ctxs[rid]
            lay = _Layout(ctx, wood, light)
            ring, corners = _wall_ring(room.cells, _far_side(room.cells, ctx.access))
            items = list(entry.get("items") or [])
            items.sort(key=lambda it: it.get("piece") == "rug")          # rugs over the floor that is left
            placed_pieces: list[dict] = []
            for it in items:
                pl = Placed(it["id"], rid, st.index, it["piece"], it.get("at", "wall"), it.get("wall"),
                            auto=bool(it.get("auto")))
                if it["piece"] not in furniture.PIECES and it["piece"] not in SETS:
                    pl.error = f"unknown piece {it['piece']!r}"
                else:
                    pl.pieces, pl.error = lay.place(it, ring, corners)
                    for p in pl.pieces:
                        if p["type"] not in furniture.CEILING and p["type"] != "rug":
                            pl.cells |= set(furniture.cells(p))
                d.furniture.append(pl)
                placed_pieces += pl.pieces
                if pl.error and (not pl.auto or it.get("essential")):
                    others = [f"move_piece({pl.id}, wall={s})" for s in SIDES if s != pl.wall] if pl.at == "wall" else []
                    issue(f"{pl.id} ({pl.piece}) in {rid}: {pl.error}",
                          others[:3] + [f"move_piece({pl.id}, at=corner)" if pl.at != "corner" else
                                        f"move_piece({pl.id}, at=wall)", f"remove_piece({pl.id})"], pl.id, 8)
            # light: what the pieces give, then lamps until no floor is dark
            blocks, walls, spawn = _light(ctx, placed_pieces, wood, light)
            sources = [(pos, emission(b)) for pos, b in blocks.items() if emission(b)]
            lit = _spread(ctx, walls, sources)
            if entry.get("lamps", "auto") == "auto":
                n = 0
                spots = lay._lamp_spots()
                reach = {}
                while spawn - lit and n < LAMP_LIMIT and spots:
                    for c in spots:
                        if c not in reach:
                            reach[c] = _spread(ctx, walls, [_lamp_source(ctx, *c, light)])
                    c = max(spots, key=lambda c: (len((spawn - lit) & reach[c]), -spots.index(c)))
                    if not (spawn - lit) & reach[c]:
                        break
                    n += 1
                    lit |= reach[c]
                    spots.remove(c)
                    d.furniture.append(Placed(f"{rid}.L{n}", rid, st.index, "lamp", "middle",
                                              pieces=[{"type": "lamp", "x": c[0], "z": c[1], "facing": "south"}],
                                              auto=True))
            dark = spawn - lit
            if dark:
                d.dark[rid] = dark
                issue(f"{rid}: {len(dark)} floor cells are dark (block light 0): monsters could spawn there",
                      [f"add_piece({rid}, lamp)", f"set_lamps({rid}, auto)"], rid, 8)


def _contexts(d, st, k: int, tallest: int) -> dict:
    """For each room of a storey, what placing its furniture must respect."""
    i = st.index
    blocked, no_floor, taken, keep, no_lamp = set(), set(), set(), set(), set()
    solid3d: dict = {}
    access: list = []
    ceiling = st.y + st.height
    for v in d.verticals:
        if v.error:
            continue
        for x, y, z, b in v.blocks:
            if st.y < y < ceiling:
                solid3d[(x, y, z)] = b
                no_lamp.add((x, z))
            if y in (st.y + 1, st.y + 2):
                blocked.add((x, z))
        for x, y, z in v.holes:
            if y == st.y:
                no_floor.add((x, z))
            if y == ceiling:
                no_lamp.add((x, z))
        if v.storey == i:
            taken |= v.keep
            no_lamp |= v.keep
            if v.lo is not None:
                keep.add(tuple(v.lo))
                access.append(tuple(v.lo))
        if v.storey + 1 == i:
            taken |= v.keep_above
            no_lamp |= v.keep_above
            for c in (v.arrive or ([v.hi] if v.hi is not None else [])):
                keep.add(tuple(c))
                access.append(tuple(c))
    for dr in d.doors:
        if dr.storey != i or dr.error:
            continue
        dx, dz = VEC[dr.side]
        for x, z in dr.cells:
            for c in ((x - dx, z - dz), (x + dx, z + dz)):
                keep.add(c)
                access.append(c)
    windows = set()
    for w in d.windows:
        if w.storey == i:
            dx, dz = VEC[w.side]
            windows |= {(x - dx, z - dz) for x, z in w.cells}
    for seg in st.segments:
        if seg.kind == "glazed":
            dx, dz = VEC[seg.side]
            windows |= {(x - dx, z - dz) for x, z in seg.cells}
    low = st.height - 1 <= tallest           # a lamp hangs at the ceiling's underside, one block down
    out = {}
    for rid, room in d.rooms.get(i, {}).items():
        out[rid] = _Room(room, st.y, ceiling, (taken | blocked | no_floor) & room.cells, blocked & room.cells,
                         no_floor & room.cells, keep & room.cells, windows & room.cells,
                         [a for a in dict.fromkeys(access) if a in room.cells], no_lamp | blocked,
                         {p: b for p, b in solid3d.items() if (p[0], p[2]) in room.cells}, k, low)
    return out
