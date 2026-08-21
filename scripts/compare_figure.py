import argparse, io, json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageEnhance
import cairosvg

from _geom import parse_box, edge_metrics
from _representation import assert_safe_svg

p = argparse.ArgumentParser(description="Compare a reference raster to an SVG/PNG candidate and write overlay/diff QA images.")
p.add_argument("reference")
p.add_argument("candidate")
p.add_argument("--roi", help="x,y,w,h")
p.add_argument("--output-dir", default="qa")
p.add_argument("--edge-tolerance", type=float, default=2.0)
args = p.parse_args()

ref = Image.open(args.reference).convert("RGB")
w, h = ref.size
if args.candidate.lower().endswith(".svg"):
    try:
        assert_safe_svg(args.candidate)
    except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
        raise SystemExit(f"Candidate SVG rejected: {exc}") from exc
    png_bytes = cairosvg.svg2png(url=args.candidate, output_width=w, output_height=h)
    cand = Image.open(io.BytesIO(png_bytes)).convert("RGB")
else:
    cand = Image.open(args.candidate).convert("RGB").resize((w,h), Image.Resampling.LANCZOS)

if args.roi:
    x,y,rw,rh = parse_box(args.roi)
    if x < 0 or y < 0 or x + rw > w or y + rh > h:
        raise SystemExit("ROI must lie fully inside the reference canvas")
    box=(x,y,x+rw,y+rh)
    ref = ref.crop(box); cand = cand.crop(box)
if args.edge_tolerance < 0:
    raise SystemExit("--edge-tolerance must be non-negative")

ra = np.array(ref).astype(np.float32)
ca = np.array(cand).astype(np.float32)
mae = float(np.mean(np.abs(ra-ca)))
rmse = float(np.sqrt(np.mean((ra-ca)**2)))
metrics = {"mae_0_255": mae, "rmse_0_255": rmse}
metrics.update(edge_metrics(ra.astype(np.uint8), ca.astype(np.uint8), args.edge_tolerance))

out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
overlay = Image.blend(ref, cand, 0.5)
overlay.save(out/"overlay.png")
diff = ImageChops.difference(ref, cand)
diff = ImageEnhance.Contrast(diff).enhance(3.0)
diff = ImageEnhance.Brightness(diff).enhance(2.0)
diff.save(out/"diff-boost.png")
(out/"metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
print(json.dumps(metrics, indent=2))
