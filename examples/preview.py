"""Build a house and render it: four corners plus a cut through each floor, side by side in one image.

    python examples/preview.py OUT_DIR [width depth storeys style seed]
"""
import json
import sys
from pathlib import Path

from PIL import Image
from mcstructure_mcp.assets import Assets
from mcstructure_mcp.render import Renderer

from cubemason.house import build_house

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
w, d, n = (int(v) for v in sys.argv[2:5]) if len(sys.argv) > 4 else (9, 7, 2)
style = sys.argv[5] if len(sys.argv) > 5 else "spruce"
seed = int(sys.argv[6]) if len(sys.argv) > 6 else 0
s, info = build_house("preview", w, d, n, style, seed=seed)
r = Renderer(Assets())
tag = f"{style}_{w}x{d}x{n}_s{seed}"
shots = [r.iso(s, scale=22, yaw=yaw) for yaw in (0, 180)]
shots += [r.iso(s, scale=22, yaw=0, cut_y=y + 3) for y in info["floors_y"]]


def crop(img):
    bbox = Image.eval(img.convert("L"), lambda v: 255 if v > 40 else 0).getbbox()
    return img.crop(bbox) if bbox else img


shots = [crop(i) for i in shots]
W = sum(i.width for i in shots) + 20 * (len(shots) + 1)
H = max(i.height for i in shots) + 40
sheet = Image.new("RGB", (W, H), (27, 30, 38))
x = 20
for i in shots:
    sheet.paste(i, (x, 20))
    x += i.width + 20
sheet.save(out / f"{tag}.png")
s.save(out / f"{tag}.nbt")
print(json.dumps({k: v for k, v in info.items() if k not in ("windows",)}))
