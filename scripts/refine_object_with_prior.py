import argparse, copy, io, json
from pathlib import Path

import cairosvg
import cv2
import numpy as np
from PIL import Image
from lxml import etree

from _geom import parse_box, parse_point, load_rgb, rgb_to_lab, median_lab_at, clean_mask, select_component, contour_to_path, binary_error
from _representation import assert_safe_svg

SVGNS = "http://www.w3.org/2000/svg"


def min_palette_distance(roi_lab: np.ndarray, palette: list[np.ndarray]) -> np.ndarray:
    stack = np.stack([np.linalg.norm(roi_lab - c[None, None, :], axis=2) for c in palette], axis=0)
    return np.min(stack, axis=0)


p = argparse.ArgumentParser(description="Refine one SVG path using confident reference pixels and preserve the SVG prior in ambiguous/occluded areas.")
p.add_argument("reference")
p.add_argument("svg")
p.add_argument("--element-id", required=True)
p.add_argument("--crop", required=True, help="absolute x,y,w,h")
p.add_argument("--object-seed", action="append", required=True, help="absolute x,y; repeat for multiple object tones")
p.add_argument("--background-seed", action="append", required=True, help="absolute x,y; repeat for multiple background tones")
p.add_argument("--object-threshold", type=float, default=42.0)
p.add_argument("--background-threshold", type=float, default=42.0)
p.add_argument("--margin", type=float, default=7.0, help="minimum Lab distance advantage to call a pixel confident")
p.add_argument("--epsilon", type=float, default=0.0045)
p.add_argument("--curve", choices=["catmull", "line"], default="catmull")
p.add_argument("--tension", type=float, default=0.15)
p.add_argument("--close", type=int, default=2)
p.add_argument("--open", dest="open_px", type=int, default=0)
p.add_argument("--min-relative-improvement", type=float, default=0.03)
p.add_argument("--max-uncertain-change", type=float, default=0.12, help="fraction of uncertain crop pixels allowed to change")
p.add_argument("--force", action="store_true", help="write candidate even if gate fails")
p.add_argument("--output", required=True)
p.add_argument("--qa-dir")
args = p.parse_args()

source_svg_path = Path(args.svg).resolve()
output_svg_path = Path(args.output).resolve()
if source_svg_path == output_svg_path:
    raise SystemExit("--output must differ from the source SVG; keep the only source file unchanged")
try:
    assert_safe_svg(source_svg_path)
except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
    raise SystemExit(f"SVG rejected: {exc}") from exc

rgb = load_rgb(args.reference)
H, W = rgb.shape[:2]
x, y, w, h = parse_box(args.crop)
if x < 0 or y < 0 or x + w > W or y + h > H:
    raise SystemExit("Crop must lie fully inside the reference canvas")
obj_pts = [parse_point(s) for s in args.object_seed]
bg_pts = [parse_point(s) for s in args.background_seed]
for px, py, name in [(px, py, "object") for px, py in obj_pts] + [(px, py, "background") for px, py in bg_pts]:
    if not (x <= px < x + w and y <= py < y + h):
        raise SystemExit(f"{name} seed must lie inside crop")

parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, no_network=True)
tree = etree.parse(str(source_svg_path), parser)
root = tree.getroot()
targets = root.xpath('//*[@id=$element_id]', element_id=args.element_id)
if len(targets) != 1:
    raise SystemExit(f"Expected exactly one element with id={args.element_id!r}, found {len(targets)}")
target = targets[0]
if etree.QName(target).localname != "path":
    raise SystemExit("Prior-assisted refinement currently requires the target element to be a <path>")
# Candidate is written in absolute reference coordinates. Refuse transformed target/ancestors.
cur = target
while cur is not None and cur is not root:
    if cur.get("transform"):
        raise SystemExit("Target path or an ancestor has a transform. Flatten transforms / use canvas-coordinate geometry before prior-assisted refinement.")
    cur = cur.getparent()

# Render only target for prior mask.
iso = etree.Element(f'{{{SVGNS}}}svg', nsmap={None: SVGNS})
for attr in ["width", "height", "viewBox", "preserveAspectRatio"]:
    if root.get(attr):
        iso.set(attr, root.get(attr))
for defs in root.xpath('./*[local-name()="defs"]'):
    iso.append(copy.deepcopy(defs))
chain = []
cur = target.getparent()
while cur is not None and cur is not root:
    chain.append(cur)
    cur = cur.getparent()
parent = iso
for anc in reversed(chain):
    g = etree.SubElement(parent, f'{{{SVGNS}}}g')
    for attr in ["transform", "opacity", "style", "fill", "stroke", "stroke-width", "clip-path", "mask"]:
        if anc.get(attr):
            g.set(attr, anc.get(attr))
    parent = g
copy_target = copy.deepcopy(target)
copy_target.set("fill", "#ffffff")
copy_target.set("stroke", "#ffffff" if target.get("stroke") not in (None, "none") else "none")
copy_target.set("opacity", "1")
parent.append(copy_target)
iso_bytes = etree.tostring(iso)
png = cairosvg.svg2png(bytestring=iso_bytes, output_width=W, output_height=H)
prior_rgba = np.array(Image.open(io.BytesIO(png)).convert("RGBA"))
prior_full = prior_rgba[:, :, 3] > 16
inside_crop = np.zeros_like(prior_full, dtype=bool)
inside_crop[y:y+h, x:x+w] = True
outside_pixels = int(np.count_nonzero(prior_full & (~inside_crop)))
if outside_pixels:
    raise SystemExit(
        f"Crop does not fully contain the rendered target ({outside_pixels} target pixels lie outside it). "
        "Enlarge --crop or split the path before refinement; replacing the full path would otherwise truncate it."
    )
prior = prior_full[y:y+h, x:x+w]

lab = rgb_to_lab(rgb)
roi = lab[y:y+h, x:x+w]
obj_palette = [median_lab_at(lab, px, py, 2) for px, py in obj_pts]
bg_palette = [median_lab_at(lab, px, py, 2) for px, py in bg_pts]
do = min_palette_distance(roi, obj_palette)
db = min_palette_distance(roi, bg_palette)
conf_obj = (do <= args.object_threshold) & (do + args.margin < db)
conf_bg = (db <= args.background_threshold) & (db + args.margin < do)
conf = conf_obj | conf_bg
target_class = conf_obj
combined = prior.copy()
combined[conf_obj] = True
combined[conf_bg] = False
mask = clean_mask(combined.astype(np.uint8) * 255, args.close, args.open_px)
local_seed = (obj_pts[0][0] - x, obj_pts[0][1] - y)
mask = select_component(mask, local_seed) > 0

# Candidate path.
d, contour, simp = contour_to_path(mask.astype(np.uint8) * 255, (x, y), args.epsilon, args.curve, args.tension)
old_d = target.get("d")
target.set("d", d)
# Target-only candidate mask.
copy_target.set("d", d)
cpng = cairosvg.svg2png(bytestring=etree.tostring(iso), output_width=W, output_height=H)
cand_target = np.array(Image.open(io.BytesIO(cpng)).convert("RGBA"))[:, :, 3] > 16
cand = cand_target[y:y+h, x:x+w]

prior_error = binary_error(prior, target_class, conf)
cand_error = binary_error(cand, target_class, conf)
relative_improvement = (prior_error - cand_error) / max(prior_error, 1e-9) if prior_error > 0 else 0.0
uncertain = ~conf
uncertain_change = float(np.mean((cand != prior)[uncertain])) if uncertain.any() else 0.0
accepted = (
    cand_error < prior_error
    and relative_improvement >= args.min_relative_improvement
    and uncertain_change <= args.max_uncertain_change
)
if args.force:
    accepted = True
if not accepted:
    target.set("d", old_d)

tree.write(str(output_svg_path), encoding="utf-8", xml_declaration=True, pretty_print=False)

metrics = {
    "accepted": bool(accepted),
    "prior_confident_error": float(prior_error),
    "candidate_confident_error": float(cand_error),
    "relative_improvement": float(relative_improvement),
    "uncertain_change_fraction": float(uncertain_change),
    "confident_pixel_fraction": float(conf.mean()),
    "object_seed_count": len(obj_pts),
    "background_seed_count": len(bg_pts),
    "contour_points": int(len(contour)),
    "simplified_points": int(len(simp)),
    "output": str(Path(args.output)),
}
if args.qa_dir:
    q = Path(args.qa_dir)
    q.mkdir(parents=True, exist_ok=True)
    Image.fromarray((prior * 255).astype(np.uint8)).save(q / "prior-mask.png")
    Image.fromarray((cand * 255).astype(np.uint8)).save(q / "candidate-mask.png")
    cls = np.zeros((h, w, 3), dtype=np.uint8) + 128
    cls[conf_bg] = [30, 80, 220]
    cls[conf_obj] = [220, 50, 40]
    Image.fromarray(cls).save(q / "confident-classification.png")
    (q / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
print(json.dumps(metrics, indent=2))
