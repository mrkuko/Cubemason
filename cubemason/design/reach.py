"""Where a walker can get to in a structure: a search over the blocks for one walker profile (rules.Walker).

A walker stands with its feet in a free cell over something to stand on; its body is ceil(width) x
ceil(width) cells wide and ceil(height) tall, all free. It walks to a neighbour on the same level, steps up
one (a stair or a bottom slab is a half step: it needs step >= 0.5; a full block needs jump >= 1), drops
down up to three, climbs ladders (climbs), or moves freely through the air (flies).
"""
from __future__ import annotations

import math
from collections import deque

from mcstructure_mcp.structure import Structure

from .rules import Walker

AIR = ("air", "cave_air", "void_air")
PASS = ("ladder", "carpet", "pressure_plate", "torch", "button", "lever", "rail", "vine", "short_grass",
        "tall_grass", "fern", "banner", "sign", "_door", "trapdoor", "flower", "tulip", "orchid", "allium",
        "daisy", "bluet", "poppy", "dandelion", "cornflower", "lily_of_the_valley", "sapling", "cobweb",
        "scaffolding", "snow[layers=1")
HALF = ("_stairs", "_slab[type=bottom")


def _id(b: str | None) -> str:
    return "air" if b is None else b.removeprefix("minecraft:")


class Space:
    def __init__(self, s: Structure, solid_off: set | None = None):
        self.s = s
        self.off = solid_off or set()            # (x, y, z) to treat as free (e.g. partitions before doors exist)

    def kind(self, x: int, y: int, z: int) -> str:
        if not self.s.inside(x, y, z) or (x, y, z) in self.off:
            return "free"
        b = _id(self.s.get(x, y, z))
        base = b.split("[", 1)[0]
        if base in AIR:
            return "free"
        if base == "ladder":
            return "ladder"
        if any(p in b for p in PASS):
            return "free"
        if any(h in b for h in HALF):
            return "half"
        return "solid"


def reachable(s: Structure, walker: Walker, starts: list[tuple[int, int, int]], solid_off: set | None = None,
              limit: int = 200000) -> set[tuple[int, int, int]]:
    """Feet positions the walker can reach from any start."""
    sp = Space(s, solid_off)
    k = max(1, math.ceil(walker.width - 1e-9))
    H = max(1, math.ceil(walker.height - 1e-9))
    sx, sy, sz = s.size

    def body_free(x, y, z):
        for a in range(k):
            for b in range(k):
                for h in range(H):
                    if sp.kind(x + a, y + h, z + b) not in ("free", "ladder"):
                        return False
        return True

    def supported(x, y, z):
        return any(sp.kind(x + a, y - 1, z + b) in ("solid", "half", "ladder") or
                   sp.kind(x + a, y, z + b) == "ladder" for a in range(k) for b in range(k))

    def stands(x, y, z):
        return 0 <= y < sy + 2 and body_free(x, y, z) and (walker.flies or supported(x, y, z))

    def ok_move(a, p):
        (x, y, z), (px, py, pz) = a, p
        if walker.flies:
            return body_free(px, py, pz)
        if (px, pz) == (x, z):                     # up or down a ladder
            return body_free(px, py, pz)
        if py < y:                                 # step out, then drop
            return all(body_free(px, yy, pz) for yy in range(py, y + 1)) and stands(px, py, pz)
        return stands(px, py, pz)

    seen: set = set()
    q = deque()
    for st in starts:
        if stands(*st):
            seen.add(st)
            q.append(st)
    while q and len(seen) < limit:
        x, y, z = q.popleft()
        nxt = []
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = x + dx, z + dz
            if not (-k <= nx <= sx and -k <= nz <= sz):
                continue
            if walker.flies:
                nxt.append((nx, y, nz))
                continue
            nxt.append((nx, y, nz))
            # up one: onto a half block (a step) or a full block (a jump)
            below = [sp.kind(nx + a, y, nz + b) for a in range(k) for b in range(k)]
            if "half" in below and walker.step >= 0.5 or "solid" in below and walker.jump >= 1:
                nxt.append((nx, y + 1, nz))
            for drop in (1, 2, 3):
                nxt.append((nx, y - drop, nz))
        if walker.flies:
            nxt += [(x, y + 1, z), (x, y - 1, z)]
        elif walker.climbs:
            if any(sp.kind(x + a, y + h, z + b) == "ladder" for a in range(k) for b in range(k) for h in (0, 1)):
                nxt += [(x, y + 1, z), (x, y - 1, z)]
        for p in nxt:
            if p in seen or not ok_move((x, y, z), p):
                continue
            seen.add(p)
            q.append(p)
    return seen
