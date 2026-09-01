#!/usr/bin/env python3
"""Recover one inventoried object with an evidence-gated deterministic backend."""

from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import math
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

from _geom import clean_mask, contour_to_path, load_rgb, rgb_to_lab, select_component
from _representation import assert_safe_svg, local_name
from figure_pipeline import (
    PipelineError,
    SVG_NS,
    atomic_write_json,
    atomic_write_xml,
    set_object_status,
    find_object,
    job_path,
    load_job,
    load_json,
    resolve_job_member,
    utc_now,
)


def parse_point(value: str) -> tuple[int, int]:
    try:
        x, y = (int(round(float(part.strip()))) for part in value.split(","))
    except (ValueError, TypeError) as exc:
        raise PipelineError("points must be x,y") from exc
    return x, y


def ensure_tier_a_gate(root: Path, state: dict[str, Any], item: dict[str, Any]) -> None:
    if state.get("mode") != "audit" or item["tier"] != "A":
        return
    evidence = root / "qa" / "geometry-evidence.json"
    if not evidence.is_file():
        raise PipelineError(
            "audit-mode Tier A recovery is blocked until qa/geometry-evidence.json exists"
        )
    checker = Path(__file__).resolve().parent / "check_geometry_evidence.py"
    completed = subprocess.run(
        [sys.executable, str(checker), str(evidence)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stdout.strip() or completed.stderr.strip()
        raise PipelineError("Tier A geometry evidence gate failed:\n" + detail)


def svg_document(width: float, height: float, object_id: str) -> tuple[ET.Element, ET.Element]:
    root = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "width": str(width),
            "height": str(height),
            "viewBox": f"0 0 {width} {height}",
        },
    )
    group = ET.SubElement(root, f"{{{SVG_NS}}}g", {"id": object_id})
    return root, group


def bbox_values(item: dict[str, Any], canvas: dict[str, Any]) -> tuple[int, int, int, int]:
    if not item.get("bbox"):
        raise PipelineError(f"object {item['id']!r} needs a bbox before pixel recovery")
    x, y, width, height = (int(round(float(value))) for value in item["bbox"])
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise PipelineError("object bbox is invalid")
    if x + width > int(canvas["width"]) or y + height > int(canvas["height"]):
        raise PipelineError("object bbox extends outside the canvas")
    return x, y, width, height


def active_reference(root: Path, state: dict[str, Any]) -> Path:
    reference = resolve_job_member(root, state["source"]["reference"], "working reference")
    if reference.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}:
        raise PipelineError("run prepare_source before pixel recovery")
    return reference


def seed_mask(
    rgb: np.ndarray,
    bbox: tuple[int, int, int, int],
    seed: tuple[int, int] | None,
    tolerance: float,
) -> tuple[np.ndarray, str]:
    x, y, width, height = bbox
    roi = rgb[y : y + height, x : x + width]
    lab = rgb_to_lab(rgb)
    roi_lab = lab[y : y + height, x : x + width]
    if seed:
        sx, sy = seed
        if not (x <= sx < x + width and y <= sy < y + height):
            raise PipelineError("--seed must lie inside the object bbox")
        patch = rgb[max(0, sy - 2) : sy + 3, max(0, sx - 2) : sx + 3]
        color = np.median(patch.reshape(-1, 3), axis=0).astype(np.uint8)
        target_lab = rgb_to_lab(color.reshape(1, 1, 3))[0, 0]
        distance = np.linalg.norm(roi_lab - target_lab[None, None, :], axis=2)
        raw = (distance <= tolerance).astype(np.uint8) * 255
        local_seed = (sx - x, sy - y)
        mask = select_component(raw, local_seed)
    else:
        border = np.concatenate([roi[0], roi[-1], roi[:, 0], roi[:, -1]], axis=0)
        color = np.median(roi.reshape(-1, 3), axis=0).astype(np.uint8)
        background = np.median(border, axis=0).astype(np.uint8)
        background_lab = rgb_to_lab(background.reshape(1, 1, 3))[0, 0]
        distance = np.linalg.norm(roi_lab - background_lab[None, None, :], axis=2)
        raw = (distance >= tolerance).astype(np.uint8) * 255
        mask = select_component(raw)
        selected = roi[mask > 0]
        if len(selected):
            color = np.median(selected, axis=0).astype(np.uint8)
    mask = clean_mask(mask, close_px=2, open_px=1)
    if cv2.countNonZero(mask) < 4:
        raise PipelineError("segmentation produced no usable foreground")
    return mask, f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def recover_contour(
    root: ET.Element,
    group: ET.Element,
    rgb: np.ndarray,
    bbox: tuple[int, int, int, int],
    seed: tuple[int, int] | None,
    tolerance: float,
    carrier: str,
    object_id: str,
) -> dict[str, Any]:
    mask, color = seed_mask(rgb, bbox, seed, tolerance)
    x, y, _, _ = bbox
    path_d, contour, simplified = contour_to_path(mask, (x, y), 0.006, "catmull", 0.16)
    attributes = {"id": f"{object_id}-shape", "d": path_d}
    if carrier == "outlined-silhouette":
        attributes.update({"fill": "none", "stroke": color, "stroke-width": "1.5"})
    else:
        attributes.update({"fill": color, "stroke": "none"})
    ET.SubElement(group, f"{{{SVG_NS}}}path", attributes)
    return {
        "method": "opencv-contour",
        "sampled_color": color,
        "contour_points": len(contour),
        "simplified_points": len(simplified),
    }


def recover_primitive(
    group: ET.Element,
    rgb: np.ndarray,
    bbox: tuple[int, int, int, int],
    seed: tuple[int, int] | None,
    tolerance: float,
    object_id: str,
) -> dict[str, Any]:
    mask, color = seed_mask(rgb, bbox, seed, tolerance)
    x, y, _, _ = bbox
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contour = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(contour))
    perimeter = float(cv2.arcLength(contour, True))
    circularity = 4 * math.pi * area / max(1.0, perimeter * perimeter)
    bx, by, bw, bh = cv2.boundingRect(contour)
    aspect = bw / max(1.0, bh)
    approximated = cv2.approxPolyDP(contour, max(1.0, perimeter * 0.025), True)
    element_id = f"{object_id}-primitive"
    if 3 <= len(approximated) <= 6 and circularity < 0.84:
        points = approximated.reshape(-1, 2).astype(float)
        points[:, 0] += x
        points[:, 1] += y
        ET.SubElement(
            group,
            f"{{{SVG_NS}}}polygon",
            {"id": element_id, "points": " ".join(f"{px:.3f},{py:.3f}" for px, py in points), "fill": color},
        )
        primitive = "polygon"
    elif circularity >= 0.84 and 0.85 <= aspect <= 1.18:
        (cx, cy), radius = cv2.minEnclosingCircle(contour)
        ET.SubElement(
            group,
            f"{{{SVG_NS}}}circle",
            {"id": element_id, "cx": f"{cx + x:.3f}", "cy": f"{cy + y:.3f}", "r": f"{radius:.3f}", "fill": color},
        )
        primitive = "circle"
    elif len(contour) >= 5 and circularity >= 0.55:
        (cx, cy), (major, minor), angle = cv2.fitEllipse(contour)
        ET.SubElement(
            group,
            f"{{{SVG_NS}}}ellipse",
            {
                "id": element_id,
                "cx": f"{cx + x:.3f}",
                "cy": f"{cy + y:.3f}",
                "rx": f"{major / 2:.3f}",
                "ry": f"{minor / 2:.3f}",
                "transform": f"rotate({angle:.3f} {cx + x:.3f} {cy + y:.3f})",
                "fill": color,
            },
        )
        primitive = "ellipse"
    else:
        rectangle = cv2.minAreaRect(contour)
        points = cv2.boxPoints(rectangle)
        points[:, 0] += x
        points[:, 1] += y
        ET.SubElement(
            group,
            f"{{{SVG_NS}}}polygon",
            {"id": element_id, "points": " ".join(f"{px:.3f},{py:.3f}" for px, py in points), "fill": color},
        )
        primitive = "polygon"
    return {"method": "opencv-primitive-fit", "primitive": primitive, "sampled_color": color, "circularity": circularity}


def recover_centerline(
    svg_root: ET.Element,
    group: ET.Element,
    rgb: np.ndarray,
    bbox: tuple[int, int, int, int],
    points: list[tuple[int, int]],
    object_id: str,
    marker: str,
    dashed: bool,
) -> dict[str, Any]:
    x, y, width, height = bbox
    if len(points) < 2:
        roi = rgb[y : y + height, x : x + width]
        gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray, 50, 150)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=20, minLineLength=max(8, min(width, height) // 3), maxLineGap=8)
        if lines is None:
            raise PipelineError("no reliable straight centerline found; provide --point twice or more")
        x1, y1, x2, y2 = max(lines[:, 0], key=lambda line: (line[2] - line[0]) ** 2 + (line[3] - line[1]) ** 2)
        points = [(x + int(x1), y + int(y1)), (x + int(x2), y + int(y2))]
        method = "opencv-hough-line"
    else:
        method = "evidence-points"
    attributes = {
        "id": f"{object_id}-route",
        "d": "M " + " L ".join(f"{px} {py}" for px, py in points),
        "fill": "none",
        "stroke": "#222222",
        "stroke-width": "2",
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
    }
    if dashed:
        attributes["stroke-dasharray"] = "6 4"
    if marker in {"start", "end", "both"}:
        defs = ET.Element(f"{{{SVG_NS}}}defs")
        marker_id = f"{object_id}-arrowhead"
        marker_element = ET.SubElement(
            defs,
            f"{{{SVG_NS}}}marker",
            {"id": marker_id, "viewBox": "0 0 10 10", "refX": "9", "refY": "5", "markerWidth": "6", "markerHeight": "6", "orient": "auto-start-reverse"},
        )
        ET.SubElement(marker_element, f"{{{SVG_NS}}}path", {"d": "M 0 0 L 10 5 L 0 10 Z", "fill": "#222222"})
        svg_root.insert(0, defs)
        if marker in {"start", "both"}:
            attributes["marker-start"] = f"url(#{marker_id})"
        if marker in {"end", "both"}:
            attributes["marker-end"] = f"url(#{marker_id})"
    ET.SubElement(group, f"{{{SVG_NS}}}path", attributes)
    return {"method": method, "points": points, "marker": marker, "dashed": dashed}


def recover_text(group: ET.Element, root: Path, bbox: tuple[int, int, int, int], object_id: str) -> dict[str, Any]:
    manifest = load_json(root / "text-manifest.json")
    x, y, width, height = bbox
    selected = []
    for item in manifest.get("items", []):
        item_bbox = item.get("bbox")
        if not item_bbox:
            continue
        ix, iy, iw, ih = (float(value) for value in item_bbox)
        center_x, center_y = ix + iw / 2, iy + ih / 2
        if x <= center_x <= x + width and y <= center_y <= y + height and str(item.get("text", "")).strip():
            selected.append(item)
    if not selected:
        raise PipelineError("no reliable text-manifest items fall inside the object bbox")
    for index, item in enumerate(selected, 1):
        ix, iy, iw, ih = (float(value) for value in item["bbox"])
        attributes = {
            "id": f"{object_id}-text-{index}",
            "x": f"{ix:.3f}",
            "y": f"{float(item.get('baseline') or iy + ih * 0.85):.3f}",
            "font-size": f"{float(item.get('font_size') or ih * 0.9):.3f}",
            "fill": "#111111",
        }
        if item.get("font_family"):
            attributes["font-family"] = str(item["font_family"])
        element = ET.SubElement(group, f"{{{SVG_NS}}}text", attributes)
        element.text = str(item["text"])
    return {"method": "text-manifest", "items": [item["id"] for item in selected]}


def recover_local_raster(group: ET.Element, rgb: np.ndarray, bbox: tuple[int, int, int, int], canvas: dict[str, Any], object_id: str) -> dict[str, Any]:
    x, y, width, height = bbox
    if width * height >= float(canvas["width"]) * float(canvas["height"]) * 0.9:
        raise PipelineError("local-raster bbox is too close to full canvas and would fake editability")
    crop = Image.fromarray(rgb[y : y + height, x : x + width])
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    ET.SubElement(
        group,
        f"{{{SVG_NS}}}image",
        {
            "id": f"{object_id}-raster",
            "x": str(x),
            "y": str(y),
            "width": str(width),
            "height": str(height),
            "href": f"data:image/png;base64,{encoded}",
        },
    )
    return {"method": "embedded-local-raster", "bytes": len(buffer.getvalue())}


def namespace_fragment_ids(root: ET.Element, prefix: str, protected: set[ET.Element]) -> None:
    """Make copied source IDs unique and rewrite their local references."""
    id_map: dict[str, str] = {}
    for element in root.iter():
        old_id = element.get("id")
        if old_id and element not in protected:
            new_id = f"{prefix}--{old_id}"
            id_map[old_id] = new_id
            element.set("id", new_id)
    if not id_map:
        return
    for element in root.iter():
        for name, original in list(element.attrib.items()):
            value = original
            for old_id, new_id in id_map.items():
                if value == f"#{old_id}":
                    value = f"#{new_id}"
                value = value.replace(f"url(#{old_id})", f"url(#{new_id})")
            if value != original:
                element.set(name, value)
        if local_name(element) == "style" and element.text:
            for old_id, new_id in id_map.items():
                element.text = element.text.replace(f"url(#{old_id})", f"url(#{new_id})")


def source_svg_candidate(job_root: Path, source: Path, object_id: str, width: float, height: float) -> tuple[ET.Element, dict[str, Any]]:
    _, source_root = assert_safe_svg(source)
    parents = {child: parent for parent in source_root.iter() for child in parent}
    target = next((element for element in source_root.iter() if element.get("id") == object_id), None)
    if target is None:
        raise PipelineError(f"source SVG has no element with id {object_id!r}")
    candidate, group = svg_document(width, height, object_id)
    source_defs = next((child for child in source_root if local_name(child) == "defs"), None)
    if source_defs is not None:
        candidate.insert(0, copy.deepcopy(source_defs))
    chain = []
    current = parents.get(target)
    while current is not None and current is not source_root:
        chain.append(current)
        current = parents.get(current)
    container = group
    inherited = {"transform", "style", "fill", "stroke", "opacity", "clip-path", "mask", "filter"}
    for ancestor in reversed(chain):
        attributes = {key: value for key, value in ancestor.attrib.items() if key in inherited}
        container = ET.SubElement(container, f"{{{SVG_NS}}}g", attributes)
    cloned = copy.deepcopy(target)
    cloned.set("id", f"{object_id}-source")
    container.append(cloned)
    namespace_fragment_ids(candidate, object_id, {group, cloned})
    return candidate, {"method": "source-svg", "source_id": object_id}


def source_svg_has_id(source: Path, object_id: str) -> bool:
    """Return whether a safe source SVG exposes the requested object ID."""
    _, source_root = assert_safe_svg(source)
    return any(element.get("id") == object_id for element in source_root.iter())


def vtracer_candidate(
    rgb: np.ndarray,
    bbox: tuple[int, int, int, int],
    seed: tuple[int, int] | None,
    tolerance: float,
    object_id: str,
    width: float,
    height: float,
) -> tuple[ET.Element, dict[str, Any]]:
    executable = shutil.which("vtracer")
    if not executable:
        raise PipelineError("VTracer backend requested but the vtracer executable is not installed")
    mask, _ = seed_mask(rgb, bbox, seed, tolerance)
    x, y, box_width, box_height = bbox
    rgba = np.dstack([rgb[y : y + box_height, x : x + box_width], mask])
    with tempfile.TemporaryDirectory(prefix="vtracer-object-") as temporary:
        input_path = Path(temporary) / "object.png"
        output_path = Path(temporary) / "object.svg"
        Image.fromarray(rgba, "RGBA").save(input_path)
        completed = subprocess.run(
            [executable, "--input", str(input_path), "--output", str(output_path), "--preset", "poster", "--mode", "spline"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if completed.returncode != 0 or not output_path.is_file():
            raise PipelineError("VTracer failed: " + (completed.stderr.strip() or completed.stdout.strip()))
        _, traced = assert_safe_svg(output_path)
        candidate, group = svg_document(width, height, object_id)
        traced_defs = next((child for child in traced if local_name(child) == "defs"), None)
        if traced_defs is not None:
            candidate.insert(0, copy.deepcopy(traced_defs))
        placed = ET.SubElement(group, f"{{{SVG_NS}}}g", {"id": f"{object_id}-trace", "transform": f"translate({x} {y})"})
        for child in traced:
            if local_name(child) not in {"defs", "title", "desc", "metadata"}:
                placed.append(copy.deepcopy(child))
    return candidate, {"method": "vtracer-object", "preset": "poster", "mode": "spline"}


def mark(root: Path, object_id: str, status: str, candidate: Path | None = None, message: str | None = None) -> None:
    set_object_status(root, object_id, status, candidate=candidate, message=message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recover one inventoried object with a deterministic backend")
    parser.add_argument("job_dir")
    parser.add_argument("object_id")
    parser.add_argument("--backend", choices=("auto", "opencv", "source", "vtracer"), default="auto")
    parser.add_argument("--seed", help="absolute x,y inside a flat object")
    parser.add_argument("--point", action="append", default=[], help="absolute x,y centerline point; repeat")
    parser.add_argument("--color-tolerance", type=float, default=28.0)
    parser.add_argument("--marker", choices=("none", "start", "end", "both"), default="none")
    parser.add_argument("--dashed", action="store_true")
    args = parser.parse_args()
    root: Path | None = None
    started = False
    try:
        root = job_path(args.job_dir)
        state, inventory = load_job(root)
        item = find_object(inventory, args.object_id)
        ensure_tier_a_gate(root, state, item)
        canvas = inventory.get("canvas")
        if not canvas:
            raise PipelineError("job canvas is unresolved")
        width, height = float(canvas["width"]), float(canvas["height"])
        carrier = item["carrier"]
        if carrier in {"multi-part", "repeated-master", "composite"}:
            raise PipelineError(f"{carrier} must be decomposed or assembled from approved child objects")
        source_inventory = load_json(root / "source-inventory.json")
        source_copy = resolve_job_member(
            root, source_inventory.get("source_copy") or source_inventory["reference"], "source copy"
        )
        backend = args.backend
        if backend == "auto":
            backend = (
                "source"
                if source_copy.suffix.lower() == ".svg" and source_svg_has_id(source_copy, item["id"])
                else "opencv"
            )
        mark(root, item["id"], "running")
        started = True
        candidate_path = resolve_job_member(root, item["candidate"], "candidate path")
        if backend == "source":
            if source_copy.suffix.lower() != ".svg":
                raise PipelineError("source backend currently requires an SVG source")
            svg_root, recovery = source_svg_candidate(root, source_copy, item["id"], width, height)
        else:
            reference = active_reference(root, state)
            rgb = load_rgb(reference)
            bbox = bbox_values(item, canvas)
            seed = parse_point(args.seed) if args.seed else None
            if backend == "vtracer":
                if carrier not in {"filled-silhouette", "outlined-silhouette"}:
                    raise PipelineError("VTracer is allowed only for object-level silhouette carriers")
                svg_root, recovery = vtracer_candidate(rgb, bbox, seed, args.color_tolerance, item["id"], width, height)
            else:
                svg_root, group = svg_document(width, height, item["id"])
                if carrier in {"filled-silhouette", "outlined-silhouette"}:
                    recovery = recover_contour(svg_root, group, rgb, bbox, seed, args.color_tolerance, carrier, item["id"])
                elif carrier == "native-primitive":
                    recovery = recover_primitive(group, rgb, bbox, seed, args.color_tolerance, item["id"])
                elif carrier in {"stroke-centerline", "relation"}:
                    recovery = recover_centerline(
                        svg_root, group, rgb, bbox, [parse_point(value) for value in args.point], item["id"], args.marker, args.dashed
                    )
                elif carrier == "editable-text":
                    recovery = recover_text(group, root, bbox, item["id"])
                elif carrier == "local-raster":
                    recovery = recover_local_raster(group, rgb, bbox, canvas, item["id"])
                else:
                    raise PipelineError(f"no deterministic recovery route for carrier {carrier!r}")
        atomic_write_xml(candidate_path, svg_root)
        recovery.update(
            {
                "schema_version": 1,
                "object_id": item["id"],
                "carrier": carrier,
                "backend": backend,
                "candidate": item["candidate"],
                "created_at": utc_now(),
                "acceptance": "candidate_only; object and final QA still required",
            }
        )
        atomic_write_json(candidate_path.parent / "recovery.json", recovery)
        mark(root, item["id"], "completed")
        print(json.dumps(recovery, indent=2, ensure_ascii=False))
        return 0
    except (PipelineError, OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        if root is not None and started:
            try:
                mark(root, args.object_id, "failed", message=str(exc))
            except Exception:
                pass
        print(f"Object recovery error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
