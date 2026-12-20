"""Build a plan and render it: two opposite corners plus a cut through the ground floor, in one image.

    python examples/preview_plan.py PLAN.json|PRESET OUT_DIR

PLAN.json: {"style": "spruce", "masses": [{...}, ...]}  (see cubemason/plan.py for the mass fields)
"""
import json
import sys
from pathlib import Path

from PIL import Image
from mcstructure_mcp.assets import Assets
from mcstructure_mcp.render import Renderer

from cubemason.plan import build_plan

from cubemason.presets import PRESETS

arg, out = sys.argv[1], Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
if arg in PRESETS:                                   # a preset name, or a JSON file
    plan, stem = PRESETS[arg], arg
else:
    plan, stem = json.loads(Path(arg).read_text(encoding="utf-8")), Path(arg).stem
s, info = build_plan(stem, plan["masses"], plan.get("style", "spruce"), seed=plan.get("seed", 0),
                     features=plan.get("features"))
r = Renderer(Assets())
shots = [r.iso(s, scale=18, yaw=yaw) for yaw in (0, 180)] + [r.iso(s, scale=18, yaw=0, cut_y=3)]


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
sheet.save(out / f"{stem}.png")
s.save(out / f"{stem}.nbt")
print(json.dumps({k: info[k] for k in ("size", "doors", "notes", "blocks")}))
