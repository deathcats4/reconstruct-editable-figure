import argparse, copy, io, json
from pathlib import Path

import cairosvg
import cv2
import numpy as np
from PIL import Image, ImageDraw
from lxml import etree

from _geom import (
    parse_box,
    parse_point,
    load_rgb,
    rgb_to_lab,
    median_lab_at,
    mask_iou,
    binary_error,
    edge_metrics,
)
from _representation import assert_safe_svg

SVGNS = "http://www.w3.org/2000/svg"


def min_palette_distance(roi_lab: np.ndarray, palette: list[np.ndarray]) -> np.ndarray:
    stack = np.stack([np.linalg.norm(roi_lab - c[None, None, :], axis=2) for c in palette], axis=0)
    return np.min(stack, axis=0)



def components_for_seeds(mask: np.ndarray, seeds_local: list[tuple[int, int]]) -> np.ndarray:
    m = mask.astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 1:
        return m.astype(bool)
    chosen = set()
    H, W = m.shape
    for sx, sy in seeds_local:
        lab = 0
        if 0 <= sx < W and 0 <= sy < H:
            lab = int(labels[sy, sx])
        if lab == 0:
            # Seeds are sometimes on antialiased pixels. Search a tiny neighborhood.
            for r in (1, 2, 3, 4):
                x0, x1 = max(0, sx-r), min(W, sx+r+1)
                y0, y1 = max(0, sy-r), min(H, sy+r+1)
                vals = labels[y0:y1, x0:x1]
                vals = vals[vals > 0]
                if vals.size:
                    ids, counts = np.unique(vals, return_counts=True)
                    lab = int(ids[np.argmax(counts)])
                    break
        if lab > 0:
            chosen.add(lab)
    if not chosen:
        return m.astype(bool)
    return np.isin(labels, list(chosen))


def bbox(mask: np.ndarray):
    ys, xs = np.where(mask.astype(bool))
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)]


def mask_rgb(mask: np.ndarray) -> np.ndarray:
    # White background, black object gives stable Canny edges.
    arr = np.full((*mask.shape, 3), 255, dtype=np.uint8)
    arr[mask.astype(bool)] = 0
    return arr


def mask_centroid(mask: np.ndarray):
    ys, xs = np.where(mask.astype(bool))
    if len(xs) == 0:
        return None
    return [float(xs.mean()), float(ys.mean())]


def component_count(mask: np.ndarray) -> int:
    count, _ = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    return max(0, int(count) - 1)


def bbox_measurements(box):
    if box is None:
        return None
    x0, y0, x1, y1 = box
    width = x1 - x0
    height = y1 - y0
    return {
        "left": x0,
        "top": y0,
        "right": x1,
        "bottom": y1,
        "width": width,
        "height": height,
        "center": [(x0 + x1) / 2.0, (y0 + y1) / 2.0],
        "aspect_ratio": None if height == 0 else width / height,
    }


def bbox_delta(reference_box, candidate_box):
    ref = bbox_measurements(reference_box)
    cand = bbox_measurements(candidate_box)
    if ref is None or cand is None:
        return None
    return {
        "left": cand["left"] - ref["left"],
        "top": cand["top"] - ref["top"],
        "right": cand["right"] - ref["right"],
        "bottom": cand["bottom"] - ref["bottom"],
        "width": cand["width"] - ref["width"],
        "height": cand["height"] - ref["height"],
        "center_x": cand["center"][0] - ref["center"][0],
        "center_y": cand["center"][1] - ref["center"][1],
        "aspect_ratio": None
        if ref["aspect_ratio"] is None or cand["aspect_ratio"] is None
        else cand["aspect_ratio"] - ref["aspect_ratio"],
    }


def bbox_area(box) -> int:
    if box is None:
        return 0
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def bbox_touches_crop(box, width: int, height: int) -> bool:
    if box is None:
        return False
    return box[0] <= 0 or box[1] <= 0 or box[2] >= width or box[3] >= height


def symmetric_ratio(a: float, b: float):
    if a <= 0 or b <= 0:
        return None
    return min(a, b) / max(a, b)


def audit_validity_report(
    confident: np.ndarray,
    reference_object: np.ndarray,
    candidate: np.ndarray,
    reference_box,
    candidate_box,
):
    """Judge whether the masks compare the same sufficiently observed object scope."""
    height, width = candidate.shape
    crop_pixels = int(candidate.size)
    reference_pixels = int(reference_object.sum())
    candidate_pixels = int(candidate.sum())
    reference_components = component_count(reference_object)
    candidate_components = component_count(candidate)
    minimum_reference_pixels = max(16, int(round(crop_pixels * 0.0005)))

    ref_measure = bbox_measurements(reference_box)
    cand_measure = bbox_measurements(candidate_box)
    width_span_ratio = None
    height_span_ratio = None
    bbox_area_ratio = symmetric_ratio(bbox_area(reference_box), bbox_area(candidate_box))
    if ref_measure and cand_measure:
        width_span_ratio = symmetric_ratio(ref_measure["width"], cand_measure["width"])
        height_span_ratio = symmetric_ratio(ref_measure["height"], cand_measure["height"])

    coverage = {
        "confident_pixel_fraction": float(confident.mean()),
        "reference_object_pixels": reference_pixels,
        "candidate_pixels": candidate_pixels,
        "minimum_reference_pixels": minimum_reference_pixels,
        "reference_to_candidate_pixel_ratio": None
        if candidate_pixels == 0 else reference_pixels / candidate_pixels,
        "bbox_area_span_ratio": bbox_area_ratio,
        "bbox_width_span_ratio": width_span_ratio,
        "bbox_height_span_ratio": height_span_ratio,
        "reference_component_count": reference_components,
        "candidate_component_count": candidate_components,
        "reference_touches_crop": bbox_touches_crop(reference_box, width, height),
        "candidate_touches_crop": bbox_touches_crop(candidate_box, width, height),
    }

    invalid_reasons = []
    review_reasons = []
    if candidate_pixels < 8:
        invalid_reasons.append("candidate silhouette is empty or nearly empty")
    if reference_pixels < minimum_reference_pixels:
        invalid_reasons.append(
            f"reference classifier found only {reference_pixels} object pixels; minimum is {minimum_reference_pixels}"
        )
    if reference_box is None:
        invalid_reasons.append("reference object bbox is unavailable")
    if candidate_box is None:
        invalid_reasons.append("candidate bbox is unavailable")
    if bbox_touches_crop(reference_box, width, height):
        invalid_reasons.append("reference object reaches the crop boundary; use a crop with margin")
    if bbox_touches_crop(candidate_box, width, height):
        invalid_reasons.append("candidate reaches the crop boundary; use a crop with margin")

    if float(confident.mean()) < 0.20:
        review_reasons.append("less than 20% of the crop is confidently classified")
    pixel_ratio = coverage["reference_to_candidate_pixel_ratio"]
    if pixel_ratio is not None and (pixel_ratio < 0.25 or pixel_ratio > 4.0):
        review_reasons.append("reference and candidate mask areas differ by more than 4x")
    if width_span_ratio is not None and width_span_ratio < 0.65:
        review_reasons.append("reference and candidate bbox widths cover different scopes")
    if height_span_ratio is not None and height_span_ratio < 0.65:
        review_reasons.append("reference and candidate bbox heights cover different scopes")
    if reference_components != candidate_components:
        review_reasons.append(
            f"component-count mismatch ({reference_components} reference vs {candidate_components} candidate)"
        )

    if invalid_reasons:
        status = "invalid"
    elif review_reasons:
        status = "review_required"
    else:
        status = "valid"
    return {
        "status": status,
        "invalid_reasons": invalid_reasons,
        "review_reasons": review_reasons,
        "coverage": coverage,
        "meaning": {
            "valid": "numeric diagnostics may inform review but cannot pass the object automatically",
            "review_required": "scope or coverage must be visually resolved before metrics can support acceptance",
            "invalid": "numeric diagnostics must not be used for acceptance; rerun or use another audit method",
        }[status],
    }


def mismatch_review_report(iou, edge_values, ref_measure, delta, audit_validity, args):
    """Create mandatory review triggers; passing them is never automatic acceptance."""
    reasons = []
    relative_geometry = None
    if audit_validity["status"] != "valid":
        reasons.append(f"audit validity is {audit_validity['status']}")
    else:
        if not np.isfinite(iou) or iou < args.review_iou:
            reasons.append(f"confident IoU {iou:.3f} is below review trigger {args.review_iou:.3f}")
        edge_fscore = edge_values.get("edge_fscore")
        if edge_fscore is None:
            reasons.append("edge F-score is unavailable")
        elif edge_fscore < args.review_edge_fscore:
            reasons.append(
                f"edge F-score {edge_fscore:.3f} is below review trigger {args.review_edge_fscore:.3f}"
            )
        if ref_measure and delta and ref_measure["width"] > 0 and ref_measure["height"] > 0:
            relative_geometry = {
                "width_error": abs(delta["width"]) / ref_measure["width"],
                "height_error": abs(delta["height"]) / ref_measure["height"],
                "center_x_error": abs(delta["center_x"]) / ref_measure["width"],
                "center_y_error": abs(delta["center_y"]) / ref_measure["height"],
            }
            if max(relative_geometry["width_error"], relative_geometry["height_error"]) > args.review_bbox_relative:
                reasons.append(
                    "bbox size error exceeds the relative review trigger "
                    f"{args.review_bbox_relative:.3f}"
                )
            if max(relative_geometry["center_x_error"], relative_geometry["center_y_error"]) > args.review_center_relative:
                reasons.append(
                    "bbox center error exceeds the relative review trigger "
                    f"{args.review_center_relative:.3f}"
                )
        else:
            reasons.append("relative bbox diagnostics are unavailable")
    return {
        "required": bool(reasons),
        "reasons": reasons,
        "relative_geometry": relative_geometry,
        "thresholds": {
            "iou": args.review_iou,
            "edge_fscore": args.review_edge_fscore,
            "bbox_relative": args.review_bbox_relative,
            "center_relative": args.review_center_relative,
        },
        "meaning": "a trigger requires explicit visual resolution; absence of triggers is not an automatic pass",
    }


def isolated_svg(root, target, silhouette: bool):
    """Return an SVG containing only target, its ancestor transforms/styles, and defs."""
    nsmap = {None: SVGNS}
    for prefix, uri in (root.nsmap or {}).items():
        if prefix is not None:
            nsmap[prefix] = uri
    iso = etree.Element(f'{{{SVGNS}}}svg', nsmap=nsmap)
    for attr in [
        "width", "height", "viewBox", "preserveAspectRatio", "fill", "stroke",
        "stroke-width", "color", "opacity", "font-family", "font-size",
    ]:
        if root.get(attr):
            iso.set(attr, root.get(attr))
    for reusable in root.xpath('./*[local-name()="defs" or local-name()="style"]'):
        iso.append(copy.deepcopy(reusable))

    chain = []
    cur = target.getparent()
    while cur is not None and cur is not root:
        chain.append(cur)
        cur = cur.getparent()
    parent = iso
    for anc in reversed(chain):
        wrapper_tag = anc.tag if etree.QName(anc).localname == "svg" else f'{{{SVGNS}}}g'
        wrapper = etree.SubElement(parent, wrapper_tag)
        for attr, value in anc.attrib.items():
            wrapper.set(attr, value)
        parent = wrapper

    cloned = copy.deepcopy(target)
    if silhouette:
        # Preserve geometry while making all visible vector marks fully opaque.
        for element in [cloned] + list(cloned.iterdescendants()):
            tag = etree.QName(element).localname
            if tag in {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "text"}:
                if element.get("fill") != "none" or tag == "text":
                    element.set("fill", "#ffffff")
                    element.set("fill-opacity", "1")
                if element.get("stroke") not in (None, "none") or tag in {"line", "polyline"}:
                    element.set("stroke", "#ffffff")
                    element.set("stroke-opacity", "1")
                element.set("opacity", "1")
    parent.append(cloned)
    return iso


def render_isolated(root, target, width: int, height: int, silhouette: bool) -> np.ndarray:
    iso = isolated_svg(root, target, silhouette)
    png = cairosvg.svg2png(
        bytestring=etree.tostring(iso), output_width=width, output_height=height
    )
    return np.array(Image.open(io.BytesIO(png)).convert("RGBA"))


def edge_overlay(reference_mask: np.ndarray, candidate_mask: np.ndarray) -> np.ndarray:
    ref_edge = cv2.Canny((reference_mask.astype(np.uint8) * 255), 50, 150) > 0
    cand_edge = cv2.Canny((candidate_mask.astype(np.uint8) * 255), 50, 150) > 0
    overlay = np.full((*reference_mask.shape, 3), 245, dtype=np.uint8)
    overlay[ref_edge] = [230, 80, 70]
    overlay[cand_edge] = [70, 190, 220]
    overlay[ref_edge & cand_edge] = [35, 35, 35]
    return overlay


def trim_text(draw: ImageDraw.ImageDraw, value: str, max_width: int) -> str:
    if draw.textbbox((0, 0), value)[2] <= max_width:
        return value
    suffix = "..."
    while value and draw.textbbox((0, 0), value + suffix)[2] > max_width:
        value = value[:-1]
    return value + suffix


def save_audit_board(output_path: Path, panels, scale: float, audit_validity, review_triggers):
    """Save a labeled 3x2 visual audit board with a non-optional validity banner."""
    panel_width, panel_height = panels[0][1].size
    render_width = max(1, int(round(panel_width * scale)))
    render_height = max(1, int(round(panel_height * scale)))
    margin = 14
    gap = 12
    title_height = 26
    banner_height = 50
    board_width = margin * 2 + render_width * 3 + gap * 2
    board_height = banner_height + margin * 2 + (title_height + render_height) * 2 + gap
    board = Image.new("RGB", (board_width, board_height), (232, 234, 237))
    draw = ImageDraw.Draw(board)
    status = audit_validity["status"]
    if status == "invalid":
        banner_color = (156, 37, 35)
    elif status == "review_required" or review_triggers["required"]:
        banner_color = (166, 99, 19)
    else:
        banner_color = (37, 112, 69)
    draw.rectangle((0, 0, board_width, banner_height), fill=banner_color)
    review_label = "YES" if review_triggers["required"] else "NO"
    draw.text(
        (margin, 7),
        f"AUDIT VALIDITY: {status.upper()} | MANDATORY REVIEW: {review_label}",
        fill=(255, 255, 255),
    )
    reason_parts = (
        audit_validity["invalid_reasons"]
        + audit_validity["review_reasons"]
        + review_triggers["reasons"]
    )
    reason_text = "No automatic pass; complete the visual feature audit."
    if reason_parts:
        reason_text = "; ".join(reason_parts)
    draw.text(
        (margin, 26),
        trim_text(draw, reason_text, board_width - margin * 2),
        fill=(255, 255, 255),
    )
    lanczos = getattr(Image, "Resampling", Image).LANCZOS
    nearest = getattr(Image, "Resampling", Image).NEAREST
    for index, (title, panel, is_mask) in enumerate(panels):
        row, col = divmod(index, 3)
        left = margin + col * (render_width + gap)
        top = banner_height + margin + row * (title_height + render_height + gap)
        draw.text((left, top + 4), title, fill=(25, 28, 32))
        resample = nearest if is_mask else lanczos
        resized = panel.convert("RGB").resize((render_width, render_height), resample)
        board.paste(resized, (left, top + title_height))
    board.save(output_path)


p = argparse.ArgumentParser(description="Compare one SVG element/group against reference-derived confident object/background pixels in a tight ROI.")
p.add_argument("reference")
p.add_argument("svg")
p.add_argument("--element-id", required=True)
p.add_argument("--crop", required=True, help="absolute x,y,w,h")
p.add_argument("--object-seed", action="append", required=True, help="absolute x,y; repeat for multiple object tones")
p.add_argument("--background-seed", action="append", required=True, help="absolute x,y; repeat for multiple background tones")
p.add_argument("--object-threshold", type=float, default=46.0)
p.add_argument("--background-threshold", type=float, default=46.0)
p.add_argument("--margin", type=float, default=6.0, help="minimum Lab-distance advantage for confident classification")
p.add_argument("--edge-tolerance", type=float, default=2.0)
p.add_argument("--audit-scale", type=float, default=2.0, help="display scale for the 3x2 audit board")
p.add_argument("--review-iou", type=float, default=0.90, help="mandatory-review trigger; never an automatic pass threshold")
p.add_argument("--review-edge-fscore", type=float, default=0.80, help="mandatory-review trigger; never an automatic pass threshold")
p.add_argument("--review-bbox-relative", type=float, default=0.08, help="relative bbox size-error review trigger")
p.add_argument("--review-center-relative", type=float, default=0.05, help="relative bbox center-error review trigger")
p.add_argument("--output-dir", required=True)
args = p.parse_args()

rgb = load_rgb(args.reference)
H, W = rgb.shape[:2]
x, y, w, h = parse_box(args.crop)
if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > W or y + h > H:
    raise SystemExit("Crop must be a positive rectangle fully inside the reference image")
if args.audit_scale <= 0:
    raise SystemExit("--audit-scale must be positive")
for name in ["review_iou", "review_edge_fscore", "review_bbox_relative", "review_center_relative"]:
    value = getattr(args, name)
    if value < 0:
        raise SystemExit(f"--{name.replace('_', '-')} must be non-negative")
obj_pts = [parse_point(s) for s in args.object_seed]
bg_pts = [parse_point(s) for s in args.background_seed]
for px, py in obj_pts + bg_pts:
    if not (x <= px < x + w and y <= py < y + h):
        raise SystemExit("All seeds must lie inside crop")

try:
    assert_safe_svg(args.svg)
except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
    raise SystemExit(f"SVG rejected: {exc}") from exc
parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, no_network=True)
tree = etree.parse(args.svg, parser)
root = tree.getroot()
targets = root.xpath('//*[@id=$element_id]', element_id=args.element_id)
if len(targets) != 1:
    raise SystemExit(f"Expected exactly one element with id={args.element_id!r}, found {len(targets)}")
target = targets[0]

normal_rgba = render_isolated(root, target, W, H, silhouette=False)
silhouette_rgba = render_isolated(root, target, W, H, silhouette=True)
cand_full = silhouette_rgba[:, :, 3] > 16
cand = cand_full[y:y+h, x:x+w]

lab = rgb_to_lab(rgb)
roi = lab[y:y+h, x:x+w]
obj_palette = [median_lab_at(lab, px, py, 2) for px, py in obj_pts]
bg_palette = [median_lab_at(lab, px, py, 2) for px, py in bg_pts]
do = min_palette_distance(roi, obj_palette)
db = min_palette_distance(roi, bg_palette)
conf_obj_raw = (do <= args.object_threshold) & (do + args.margin < db)
conf_bg = (db <= args.background_threshold) & (db + args.margin < do)
seed_local = [(px-x, py-y) for px, py in obj_pts]
conf_obj = components_for_seeds(conf_obj_raw, seed_local)
# Do not allow a selected foreground component to also count as confident background.
conf_bg = conf_bg & (~conf_obj)
conf = conf_obj | conf_bg

err = binary_error(cand, conf_obj, conf)
iou = mask_iou(cand, conf_obj, conf)
ref_bbox = bbox(conf_obj)
cand_bbox = bbox(cand)

# Edge metrics only where classification is confident; ambiguous pixels are white/background.
ref_eval = conf_obj & conf
cand_eval = cand & conf
em = edge_metrics(mask_rgb(ref_eval), mask_rgb(cand_eval), args.edge_tolerance)
ref_measure = bbox_measurements(ref_bbox)
cand_measure = bbox_measurements(cand_bbox)
delta = bbox_delta(ref_bbox, cand_bbox)
audit_validity = audit_validity_report(conf, conf_obj, cand, ref_bbox, cand_bbox)
review_triggers = mismatch_review_report(
    iou, em, ref_measure, delta, audit_validity, args
)

metrics = {
    "element_id": args.element_id,
    "crop": [x, y, w, h],
    "reference_classification": {
        "object_seeds_absolute": [list(point) for point in obj_pts],
        "background_seeds_absolute": [list(point) for point in bg_pts],
        "object_threshold": args.object_threshold,
        "background_threshold": args.background_threshold,
        "margin": args.margin,
    },
    "interpretation": "diagnostic_only_no_automatic_pass",
    "automatic_pass": None,
    "audit_validity": audit_validity,
    "review_triggers": review_triggers,
    "confident_pixel_fraction": float(conf.mean()),
    "confident_object_fraction": float(conf_obj.mean()),
    "confident_error": float(err),
    "confident_iou": float(iou),
    "reference_confident_bbox_local": ref_bbox,
    "candidate_bbox_local": cand_bbox,
    "reference_bbox_measurements": ref_measure,
    "candidate_bbox_measurements": cand_measure,
    "candidate_minus_reference_bbox_delta": delta,
    "reference_confident_centroid_local": mask_centroid(conf_obj),
    "candidate_centroid_local": mask_centroid(cand),
    "reference_confident_component_count": component_count(conf_obj),
    "candidate_component_count": component_count(cand),
    **em,
}

out = Path(args.output_dir)
out.mkdir(parents=True, exist_ok=True)
reference_crop = Image.fromarray(rgb[y:y+h, x:x+w])
reference_crop.save(out / "reference-crop.png")
candidate_render = Image.fromarray(normal_rgba[y:y+h, x:x+w], mode="RGBA")
candidate_render.save(out / "candidate-render.png")
candidate_on_white = Image.new("RGBA", (w, h), (255, 255, 255, 255))
candidate_on_white.alpha_composite(candidate_render)
candidate_on_white = candidate_on_white.convert("RGB")
candidate_mask_image = Image.fromarray((cand * 255).astype(np.uint8))
candidate_mask_image.save(out / "candidate-mask.png")
reference_mask_image = Image.fromarray((conf_obj * 255).astype(np.uint8))
reference_mask_image.save(out / "reference-confident-object.png")
cls = np.zeros((h, w, 3), dtype=np.uint8) + 128
cls[conf_bg] = [45, 95, 220]
cls[conf_obj] = [225, 55, 45]
classification_image = Image.fromarray(cls)
classification_image.save(out / "confident-classification.png")
# Diagnostic overlay: ref object red, candidate cyan, overlap near white.
ov = np.zeros((h, w, 3), dtype=np.uint8) + 245
ov[conf_obj] = [230, 80, 70]
ov[cand] = np.minimum(ov[cand], np.array([80, 200, 220], dtype=np.uint8))
ov[conf_obj & cand] = [245, 245, 245]
silhouette_overlay_image = Image.fromarray(ov)
silhouette_overlay_image.save(out / "silhouette-overlay.png")
edge_overlay_image = Image.fromarray(edge_overlay(ref_eval, cand_eval))
edge_overlay_image.save(out / "edge-overlay.png")
save_audit_board(
    out / "audit-board.png",
    [
        ("Reference crop", reference_crop, False),
        ("Isolated candidate", candidate_on_white, False),
        ("Confident classification", classification_image, True),
        ("Candidate silhouette", Image.fromarray(mask_rgb(cand)), True),
        ("Silhouette mismatch", silhouette_overlay_image, True),
        ("Edge alignment", edge_overlay_image, True),
    ],
    args.audit_scale,
    audit_validity,
    review_triggers,
)
(out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
status_lines = [
    f"Audit validity: {audit_validity['status']}",
    f"Mandatory review: {'yes' if review_triggers['required'] else 'no'}",
]
for reason in audit_validity["invalid_reasons"]:
    status_lines.append(f"INVALID: {reason}")
for reason in audit_validity["review_reasons"]:
    status_lines.append(f"VALIDITY REVIEW: {reason}")
for reason in review_triggers["reasons"]:
    status_lines.append(f"REVIEW TRIGGER: {reason}")
status_lines.append("Absence of triggers is not automatic acceptance.")
(out / "audit-status.txt").write_text("\n".join(status_lines) + "\n", encoding="utf-8")
print(json.dumps(metrics, indent=2))
