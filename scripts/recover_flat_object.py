import argparse, json
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
from PIL import Image

from _geom import parse_box, parse_point, load_rgb, rgb_to_lab, median_lab_at, select_component, clean_mask, contour_to_path

p = argparse.ArgumentParser(description="Recover one connected flat-color filled object from reference pixels as a compact SVG path.")
p.add_argument("reference")
p.add_argument("--crop", required=True, help="absolute x,y,w,h")
p.add_argument("--seed", action="append", required=True, help="absolute x,y inside object; repeat for multiple tones of the same connected object")
p.add_argument("--tolerance", type=float, default=28.0, help="Lab color-distance threshold")
p.add_argument("--epsilon", type=float, default=0.006, help="contour simplification fraction")
p.add_argument("--curve", choices=["catmull", "line"], default="catmull")
p.add_argument("--tension", type=float, default=0.16)
p.add_argument("--close", type=int, default=2)
p.add_argument("--open", dest="open_px", type=int, default=1)
p.add_argument("--fill", help="SVG fill; default sampled first-seed RGB")
p.add_argument("--stroke", default="none")
p.add_argument("--stroke-width", type=float, default=0.0)
p.add_argument("--output", required=True)
p.add_argument("--preview")
args = p.parse_args()

rgb = load_rgb(args.reference)
H, W = rgb.shape[:2]
x, y, w, h = parse_box(args.crop)
if x < 0 or y < 0 or x + w > W or y + h > H:
    raise SystemExit("Crop must lie fully inside the reference canvas")
if args.tolerance < 0:
    raise SystemExit("--tolerance must be non-negative")
if args.epsilon < 0:
    raise SystemExit("--epsilon must be non-negative")
if args.close < 0 or args.open_px < 0:
    raise SystemExit("--close and --open must be non-negative")
if args.stroke_width < 0:
    raise SystemExit("--stroke-width must be non-negative")
seeds = [parse_point(s) for s in args.seed]
for sx, sy in seeds:
    if not (x <= sx < x + w and y <= sy < y + h):
        raise SystemExit("All seeds must lie inside crop")
lab = rgb_to_lab(rgb)
roi_lab = lab[y:y+h, x:x+w]
dists = []
for sx, sy in seeds:
    seed_lab = median_lab_at(lab, sx, sy, 2)
    dists.append(np.linalg.norm(roi_lab - seed_lab[None, None, :], axis=2))
d = np.min(np.stack(dists, axis=0), axis=0)
raw = (d <= args.tolerance).astype(np.uint8) * 255
local_seed = (seeds[0][0] - x, seeds[0][1] - y)
mask = select_component(raw, local_seed)
mask = clean_mask(mask, args.close, args.open_px)
mask = select_component(mask, local_seed)
path_d, contour, simp = contour_to_path(mask, (x, y), args.epsilon, args.curve, args.tension)
sx, sy = seeds[0]
seed_rgb = np.median(rgb[max(0, sy-2):sy+3, max(0, sx-2):sx+3].reshape(-1, 3), axis=0).astype(int)
fill = args.fill or ("#%02x%02x%02x" % tuple(seed_rgb))
svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n  <path id="recovered-object" d={quoteattr(path_d)} fill={quoteattr(fill)} stroke={quoteattr(args.stroke)} stroke-width="{args.stroke_width}"/>\n</svg>\n'''
Path(args.output).write_text(svg, encoding="utf-8")

if args.preview:
    vis = Image.fromarray(rgb.copy())
    mfull = Image.new("L", (W, H), 0)
    mfull.paste(Image.fromarray(mask), (x, y))
    red = Image.new("RGBA", (W, H), (255, 0, 0, 0))
    red.putalpha(mfull.point(lambda v: 100 if v else 0))
    vis = Image.alpha_composite(vis.convert("RGBA"), red)
    vis.save(args.preview)
print(json.dumps({
    "output": str(Path(args.output)),
    "seed_count": len(seeds),
    "contour_points": int(len(contour)),
    "simplified_points": int(len(simp)),
    "sampled_fill": fill,
}, indent=2))
