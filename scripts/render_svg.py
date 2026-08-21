import argparse
from pathlib import Path

from PIL import Image
import cairosvg

from _representation import assert_safe_svg

p = argparse.ArgumentParser(description="Render SVG to PNG, optionally at reference-image dimensions.")
p.add_argument("svg")
p.add_argument("--reference")
p.add_argument("--width", type=int)
p.add_argument("--height", type=int)
p.add_argument("--output", required=True)
args = p.parse_args()

w, h = args.width, args.height
if args.reference:
    with Image.open(args.reference) as im:
        w, h = im.size
if w is not None and w <= 0:
    raise SystemExit("--width must be positive")
if h is not None and h <= 0:
    raise SystemExit("--height must be positive")
try:
    assert_safe_svg(args.svg)
except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
    raise SystemExit(f"SVG rejected: {exc}") from exc
kwargs = {}
if w: kwargs["output_width"] = w
if h: kwargs["output_height"] = h
cairosvg.svg2png(url=args.svg, write_to=args.output, **kwargs)
print(str(Path(args.output)))
