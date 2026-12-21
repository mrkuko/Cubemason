"""A design drawn as an SVG plan for the person approving it: the plot, the storeys' outlines, supports and
wall segments by kind (with their ids), beams, the front and the path to the street."""
from __future__ import annotations

from html import escape

from .model import Derived

INK, PAPER, DIM, HOT = "#e8f0ff", "#16407a", "#8fb3e6", "#ffc94d"
KIND_COLOUR = {"solid": INK, "arcade": HOT, "open": "#7fe0a0", "glazed": "#8fd8ff"}


def _cells_path(cells) -> str:
    return "".join(f"M{x},{z}h1v1h-1z" for x, z in cells)


def _outline(cells, attrs: str) -> str:
    d = ""
    for x, z in cells:
        if (x, z - 1) not in cells:
            d += f"M{x},{z}h1"
        if (x, z + 1) not in cells:
            d += f"M{x},{z + 1}h1"
        if (x - 1, z) not in cells:
            d += f"M{x},{z}v1"
        if (x + 1, z) not in cells:
            d += f"M{x + 1},{z}v1"
    return f'<path d="{d}" fill="none" {attrs}/>'


def _text(x: float, y: float, s: str, size: float, fill: str = INK, anchor: str = "middle") -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" dominant-baseline="central" '
            f'font-family="Consolas, monospace" stroke="{PAPER}" stroke-width="{size / 4}" paint-order="stroke">'
            f'{escape(s)}</text>')


def _short(piece: str) -> str:
    """Two letters for a piece on the plan (bed: Bd, table_set: Ts)."""
    words = piece.split("_")
    return (words[0][0].upper() + (words[1][0] if len(words) > 1 else words[0][1:2])) if piece else "?"


def svg(d: Derived, storey: int | None = None, title: str = "") -> str:
    """The site plan (storey None: every storey's outline, the ground storey's walls) or one storey's plan."""
    px, pz = d.plot
    pad = 3
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {-pad} {px + 2 * pad} {pz + 2 * pad + 2}" '
           f'style="background:{PAPER}">',
           f'<rect x="0" y="0" width="{px}" height="{pz}" fill="none" stroke="{DIM}" stroke-width=".08" stroke-dasharray=".5 .3"/>']
    show = d.storeys if storey is None else [d.storeys[storey]]
    ground = show[0]
    out.append(f'<path d="{_cells_path(ground.cells)}" fill="#24589f" fill-opacity=".6"/>')
    # the front: path to the street and an arrow
    x1, z1, x2, z2 = d.box
    mx, mz = (x1 + x2 + 1) / 2, (z1 + z2 + 1) / 2
    tip = {"S": (mx, pz + 1.2), "N": (mx, -1.2), "E": (px + 1.2, mz), "W": (-1.2, mz)}[d.front]
    base = {"S": (mx, z2 + 1), "N": (mx, z1), "E": (x2 + 1, mz), "W": (x1, mz)}[d.front]
    out.append(f'<line x1="{base[0]}" y1="{base[1]}" x2="{tip[0]}" y2="{tip[1]}" stroke="{DIM}" stroke-width=".9" '
               f'stroke-opacity=".5"/>')
    out.append(_text(tip[0], tip[1] + (0.9 if d.front == "S" else -0.9 if d.front == "N" else 0), "street", .7, DIM))
    for st in show:
        cells = st.cells
        if storey is None and st.index:
            out.append(_outline(cells, f'stroke="{INK}" stroke-width=".1" stroke-dasharray=".4 .25"'))
            continue
        for seg in st.segments:
            col = KIND_COLOUR.get(seg.kind, INK)
            out.append(f'<path d="{_cells_path(seg.cells)}" fill="{col}" fill-opacity="{1 if seg.kind == "solid" else .55}"/>')
            if storey is not None or len(st.segments) <= 40:
                mxs = sum(x for x, _ in seg.cells) / len(seg.cells) + .5
                mzs = sum(z for _, z in seg.cells) / len(seg.cells) + .5
                out.append(_text(mxs, mzs, seg.id.split("@")[0], .45, PAPER if seg.kind == "solid" else INK))
        for (x, z), kind in st.supports.items():
            r = .45 if kind == "corner" else .35
            out.append(f'<rect x="{x + .5 - r}" y="{z + .5 - r}" width="{2 * r}" height="{2 * r}" fill="#0b2a55" '
                       f'stroke="{INK}" stroke-width=".06"/>')
        if storey is not None:                    # a storey's plan: its rooms, partitions and vertical elements
            for x, z in d.partitions.get(st.index, ()):
                out.append(f'<rect x="{x + .15}" y="{z + .15}" width=".7" height=".7" fill="{INK}" fill-opacity=".8"/>')
            for r in d.rooms.get(st.index, {}).values():
                mx_ = sum(x for x, _ in r.cells) / len(r.cells) + .5
                mz_ = sum(z for _, z in r.cells) / len(r.cells) + .5
                out.append(_text(mx_, mz_ - .4, r.id, .6))
                out.append(_text(mx_, mz_ + .4, r.type if r.type != "none" else "(no type)", .45, DIM))
            for v in d.verticals:
                if v.error:
                    continue
                if v.storey == st.index or (v.kind != "chimney" and v.storey + 1 == st.index):
                    cells = {(x, z) for x, _, z, _ in v.blocks} | {(x, z) for x, _, z in v.holes if v.kind == "atrium"}
                    arriving = v.storey != st.index
                    col = "#ffb4a8" if v.kind == "chimney" else HOT
                    out.append(f'<path d="{_cells_path(cells)}" fill="{col}" fill-opacity="{.25 if arriving else .55}" '
                               f'stroke="{col}" stroke-width=".05"/>')
                    xs, zs = [x for x, _ in cells], [z for _, z in cells]
                    label = v.id + ("" if v.kind == "chimney" else (" ↓" if arriving else " ↑"))
                    out.append(_text((min(xs) + max(xs) + 1) / 2, (min(zs) + max(zs) + 1) / 2, label, .5, col))
        if storey is not None:                    # doors and windows on a storey's plan
            for w in d.windows:
                if w.storey == st.index:
                    for x, z in w.cells:
                        out.append(f'<rect x="{x + .1}" y="{z + .1}" width=".8" height=".8" fill="#8fd8ff"/>')
            for dr in d.doors:
                if dr.storey == st.index and dr.cells and not dr.error:
                    for x, z in dr.cells:
                        out.append(f'<rect x="{x}" y="{z}" width="1" height="1" fill="{PAPER}" stroke="{HOT}" '
                                   f'stroke-width=".08"/>')
                    xs = [x for x, _ in dr.cells]
                    zs = [z for _, z in dr.cells]
                    out.append(_text((min(xs) + max(xs) + 1) / 2, (min(zs) + max(zs) + 1) / 2,
                                     "IN" if dr.kind == "entrance" else dr.id, .4, HOT))
        if storey is not None:                    # furniture, lamps and dark floor on a storey's plan
            for p in getattr(d, "furniture", ()):
                if p.storey != st.index or p.error:
                    continue
                for pc in p.pieces:
                    if pc["type"] == "rug":
                        out.append(f'<rect x="{pc["x"]}" y="{pc["z"]}" width="{pc["w"]}" height="{pc["d"]}" '
                                   f'fill="#c0705a" fill-opacity=".35"/>')
                    elif pc["type"] == "lamp":
                        out.append(f'<circle cx="{pc["x"] + .5}" cy="{pc["z"] + .5}" r=".22" fill="{HOT}"/>')
                if p.cells:
                    out.append(f'<path d="{_cells_path(p.cells)}" fill="#c8a46e" fill-opacity=".85" '
                               f'stroke="{PAPER}" stroke-width=".06"/>')
                    xs = [x for x, _ in p.cells]
                    zs = [z for _, z in p.cells]
                    out.append(_text((min(xs) + max(xs) + 1) / 2, (min(zs) + max(zs) + 1) / 2,
                                     _short(p.piece), .38, PAPER))
            for rid, cells in getattr(d, "dark", {}).items():
                if d.room(rid) and d.room(rid).storey == st.index:
                    for x, z in cells:
                        out.append(f'<path d="M{x + .3},{z + .3}l.4,.4M{x + .7},{z + .3}l-.4,.4" stroke="#ff6b6b" '
                                   f'stroke-width=".08"/>')
        for x, z in d.beams.get(st.index, []):
            out.append(f'<rect x="{x + .3}" y="{z + .3}" width=".4" height=".4" fill="none" stroke="{HOT}" '
                       f'stroke-width=".06" stroke-dasharray=".1 .08"/>')
    # dimensions and the legend
    out.append(_text(px / 2, -1.6, f"plot {px} × {pz}", .6, DIM))
    out.append(_text((x1 + x2 + 1) / 2, z1 - .7, f"{x2 - x1 + 1}", .5, DIM))
    out.append(_text(x1 - .8, (z1 + z2 + 1) / 2, f"{z2 - z1 + 1}", .5, DIM))
    legend = [("solid", INK), ("arcade", HOT), ("open", "#7fe0a0"), ("glazed", "#8fd8ff")]
    for k, (name, col) in enumerate(legend):
        out.append(f'<rect x="{k * 4.2}" y="{pz + 1.6}" width=".8" height=".8" fill="{col}"/>'
                   + _text(k * 4.2 + 1.1, pz + 2, name, .55, DIM, "start"))
    if title:
        out.append(_text(px / 2, pz + 3.3, title, .55, DIM))
    out.append("</svg>")
    return "".join(out)
