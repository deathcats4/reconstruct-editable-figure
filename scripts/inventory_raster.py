#!/usr/bin/env python3
"""Suggest raster object regions without mutating the authoritative inventory."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from _geom import clean_mask, load_rgb, rgb_to_lab
from figure_pipeline import PipelineError, atomic_write_json, job_path, load_job, resolve_job_member, utc_now


def dominant_palette(rgb: np.ndarray, colors: int) -> list[dict[str, object]]:
    height, width = rgb.shape[:2]
    step = max(1, int(np.sqrt((height * width) / 50000)))
    pixels = rgb[::step, ::step].reshape(-1, 3).astype(np.float32)
    colors = max(1, min(colors, len(pixels)))
    cv2.setRNGSeed(17)
    _, labels, centers = cv2.kmeans(
        pixels,
        colors,
        None,
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.2),
        3,
        cv2.KMEANS_PP_CENTERS,
    )
    counts = np.bincount(labels[:, 0], minlength=colors)
    order = np.argsort(counts)[::-1]
    result = []
    for index in order:
        red, green, blue = np.clip(np.round(centers[index]), 0, 255).astype(int)
        result.append(
            {
                "hex": f"#{red:02x}{green:02x}{blue:02x}",
                "fraction": round(float(counts[index] / counts.sum()), 5),
            }
        )
    return result


def classify_component(mask: np.ndarray, bbox: tuple[int, int, int, int]) -> tuple[str, float, dict[str, float]]:
    x, y, width, height = bbox
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contour = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(contour))
    perimeter = float(cv2.arcLength(contour, True))
    fill_ratio = area / max(1.0, width * height)
    circularity = 4 * np.pi * area / max(1.0, perimeter * perimeter)
    aspect = max(width, height) / max(1.0, min(width, height))
    approx = cv2.approxPolyDP(contour, max(1.0, perimeter * 0.015), True)
    if aspect >= 6 and fill_ratio <= 0.45:
        carrier, confidence = "stroke-centerline", 0.72
    elif circularity >= 0.78 or (len(approx) == 4 and fill_ratio >= 0.72):
        carrier, confidence = "native-primitive", min(0.95, 0.65 + circularity * 0.25)
    else:
        carrier, confidence = "filled-silhouette", 0.68
    metrics = {
        "area": round(area, 2),
        "fill_ratio": round(fill_ratio, 4),
        "circularity": round(float(circularity), 4),
        "aspect_ratio": round(aspect, 4),
        "polygon_vertices": len(approx),
    }
    return carrier, round(confidence, 3), metrics


def component_suggestions(rgb: np.ndarray, tolerance: float, min_area: int, limit: int) -> tuple[list[dict[str, object]], np.ndarray]:
    height, width = rgb.shape[:2]
    border = np.concatenate(
        [rgb[0, :, :], rgb[-1, :, :], rgb[:, 0, :], rgb[:, -1, :]], axis=0
    )
    background_rgb = np.median(border, axis=0).astype(np.uint8)
    lab = rgb_to_lab(rgb)
    background_lab = rgb_to_lab(background_rgb.reshape(1, 1, 3))[0, 0]
    distance = np.linalg.norm(lab - background_lab[None, None, :], axis=2)
    mask = clean_mask((distance >= tolerance).astype(np.uint8) * 255, close_px=1, open_px=1)
    count, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), 8)
    ranked = sorted(range(1, count), key=lambda index: int(stats[index, cv2.CC_STAT_AREA]), reverse=True)
    suggestions = []
    for label in ranked:
        area = int(stats[label, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        x = int(stats[label, cv2.CC_STAT_LEFT])
        y = int(stats[label, cv2.CC_STAT_TOP])
        box_width = int(stats[label, cv2.CC_STAT_WIDTH])
        box_height = int(stats[label, cv2.CC_STAT_HEIGHT])
        if box_width * box_height > width * height * 0.96:
            continue
        component = (labels[y : y + box_height, x : x + box_width] == label).astype(np.uint8) * 255
        carrier, confidence, metrics = classify_component(component, (x, y, box_width, box_height))
        pixels = rgb[labels == label]
        color = np.median(pixels, axis=0).astype(int)
        suggestions.append(
            {
                "suggestion_id": f"region-{len(suggestions) + 1:03d}",
                "bbox": [x, y, box_width, box_height],
                "carrier": carrier,
                "confidence": confidence,
                "sampled_color": f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}",
                "metrics": metrics,
                "status": "review_required",
            }
        )
        if len(suggestions) >= limit:
            break
    return suggestions, background_rgb


def main() -> int:
    parser = argparse.ArgumentParser(description="Suggest object regions from the active raster reference")
    parser.add_argument("job_dir")
    parser.add_argument("--background-tolerance", type=float, default=24.0)
    parser.add_argument("--min-area", type=int, default=40)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--palette-colors", type=int, default=8)
    args = parser.parse_args()
    try:
        root = job_path(args.job_dir)
        state, _ = load_job(root)
        reference = resolve_job_member(root, state["source"]["reference"], "working reference")
        if reference.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}:
            raise PipelineError("prepare a raster working reference before raster inventory")
        if args.background_tolerance <= 0 or args.min_area <= 0 or args.limit <= 0:
            raise PipelineError("tolerance, min-area, and limit must be positive")
        rgb = load_rgb(reference)
        suggestions, background = component_suggestions(
            rgb, args.background_tolerance, args.min_area, args.limit
        )
        analysis = {
            "schema_version": 1,
            "source": reference.name,
            "canvas": [rgb.shape[1], rgb.shape[0]],
            "background": f"#{background[0]:02x}{background[1]:02x}{background[2]:02x}",
            "parameters": {
                "background_tolerance_lab": args.background_tolerance,
                "min_area": args.min_area,
                "limit": args.limit,
            },
            "palette": dominant_palette(rgb, args.palette_colors),
            "suggestions": suggestions,
            "note": "Suggestions require semantic review before add-object; they do not mutate object-inventory.json.",
            "created_at": utc_now(),
        }
        atomic_write_json(root / "raster-analysis.json", analysis)
        overlay = Image.fromarray(rgb)
        draw = ImageDraw.Draw(overlay)
        for item in suggestions:
            x, y, width, height = item["bbox"]
            draw.rectangle((x, y, x + width, y + height), outline=(255, 0, 0), width=2)
            draw.text((x + 2, y + 2), item["suggestion_id"], fill=(180, 0, 0))
        overlay.save(root / "raster-analysis.png")
        print(json.dumps({"suggestions": len(suggestions), "output": str(root / 'raster-analysis.json')}, indent=2))
        return 0
    except (PipelineError, OSError, ValueError) as exc:
        print(f"Raster inventory error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
