"""Build every street piece in a street style and render them side by side (two corners each) in one image.

    python examples/preview_streets.py OUT_DIR [style]
"""
import sys
from pathlib import Path

from PIL import Image
from mcstructure_mcp.assets import Assets
from mcstructure_mcp.render import Renderer

from cubemason import streets

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
style = sys.argv[2] if len(sys.argv) > 2 else "quartz_copper"
r = Renderer(Assets())
pieces = [
    streets.build_street(style=style),
    streets.build_junction(exits="nesw", style=style),
    streets.build_junction(exits="esw", shape="circle", style=style),
    streets.build_street_end(feature="planter", style=style),
    streets.build_street_end(feature="lamp", style=style),
    streets.build_lamp(style=style),
    streets.build_planter(style=style),
]


def crop(img):
    bbox = Image.eval(img.convert("L"), lambda v: 255 if v > 40 else 0).getbbox()
    return img.crop(bbox) if bbox else img


shots = []
for s, info in pieces:
    scale = 28 if max(s.size) < 12 else 16
    shots += [crop(r.iso(s, scale=scale, yaw=0)), crop(r.iso(s, scale=scale, yaw=180))]

rows, row, width = [], [], 0
for img in shots:
    if width + img.width > 2400 and row:
        rows.append(row)
        row, width = [], 0
    row.append(img)
    width += img.width + 20
rows.append(row)
W = max(sum(i.width + 20 for i in rw) for rw in rows) + 20
H = sum(max(i.height for i in rw) + 20 for rw in rows) + 20
sheet = Image.new("RGB", (W, H), (27, 30, 38))
y = 20
for rw in rows:
    x = 20
    for i in rw:
        sheet.paste(i, (x, y))
        x += i.width + 20
    y += max(i.height for i in rw) + 20
sheet.save(out / f"streets_{style}.png")
print(out / f"streets_{style}.png")
