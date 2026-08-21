from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable, Tuple

import cv2
import numpy as np
from PIL import Image


def parse_box(text: str) -> tuple[int, int, int, int]:
    vals = [int(round(float(v.strip()))) for v in text.split(",")]
    if len(vals) != 4:
        raise ValueError("Expected x,y,w,h")
    x, y, w, h = vals
    if w <= 0 or h <= 0:
        raise ValueError("w and h must be positive")
    return x, y, w, h


def parse_point(text: str) -> tuple[int, int]:
    vals = [int(round(float(v.strip()))) for v in text.split(",")]
    if len(vals) != 2:
        raise ValueError("Expected x,y")
    return vals[0], vals[1]


def load_rgb(path: str | Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)


def median_lab_at(lab: np.ndarray, x: int, y: int, radius: int = 2) -> np.ndarray:
    h, w = lab.shape[:2]
    x0, x1 = max(0, x - radius), min(w, x + radius + 1)
    y0, y1 = max(0, y - radius), min(h, y + radius + 1)
    patch = lab[y0:y1, x0:x1].reshape(-1, 3)
    return np.median(patch, axis=0)


def select_component(mask: np.ndarray, seed_xy: tuple[int, int] | None = None) -> np.ndarray:
    m = (mask > 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 1:
        return m * 255
    chosen = None
    if seed_xy is not None:
        sx, sy = seed_xy
        if 0 <= sy < labels.shape[0] and 0 <= sx < labels.shape[1]:
            label = int(labels[sy, sx])
            if label != 0:
                chosen = label
    if chosen is None:
        areas = stats[1:, cv2.CC_STAT_AREA]
        chosen = 1 + int(np.argmax(areas))
    return (labels == chosen).astype(np.uint8) * 255


def clean_mask(mask: np.ndarray, close_px: int = 3, open_px: int = 1) -> np.ndarray:
    m = (mask > 0).astype(np.uint8) * 255
    if close_px > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * close_px + 1, 2 * close_px + 1))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, k)
    if open_px > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * open_px + 1, 2 * open_px + 1))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    return m


def largest_external_contour(mask: np.ndarray) -> np.ndarray:
    contours, _ = cv2.findContours((mask > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        raise ValueError("No contour found")
    return max(contours, key=cv2.contourArea)[:, 0, :].astype(np.float64)


def simplify_contour(contour: np.ndarray, epsilon_fraction: float = 0.006) -> np.ndarray:
    c = contour.reshape(-1, 1, 2).astype(np.float32)
    perim = cv2.arcLength(c, True)
    eps = max(0.25, epsilon_fraction * perim)
    approx = cv2.approxPolyDP(c, eps, True)[:, 0, :].astype(np.float64)
    if len(approx) < 4:
        return contour
    return approx


def polygon_path(points: np.ndarray, offset=(0.0, 0.0)) -> str:
    ox, oy = offset
    pts = points.astype(float)
    parts = [f"M {pts[0,0]+ox:.3f} {pts[0,1]+oy:.3f}"]
    for p in pts[1:]:
        parts.append(f"L {p[0]+ox:.3f} {p[1]+oy:.3f}")
    parts.append("Z")
    return " ".join(parts)


def catmull_rom_closed_path(points: np.ndarray, offset=(0.0, 0.0), tension: float = 0.16) -> str:
    """Convert a closed point ring to a compact cubic path.

    tension is deliberately lower than the classic 1/6 to reduce overshoot.
    """
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    if n < 4:
        return polygon_path(pts, offset)
    ox, oy = offset
    out = [f"M {pts[0,0]+ox:.3f} {pts[0,1]+oy:.3f}"]
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i % n]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        c1 = p1 + tension * (p2 - p0)
        c2 = p2 - tension * (p3 - p1)
        # Clamp handles to a conservative local box to avoid dramatic overshoot.
        lo = np.minimum(p1, p2) - 0.35 * np.abs(p2 - p1) - 1.0
        hi = np.maximum(p1, p2) + 0.35 * np.abs(p2 - p1) + 1.0
        c1 = np.minimum(np.maximum(c1, lo), hi)
        c2 = np.minimum(np.maximum(c2, lo), hi)
        out.append(
            f"C {c1[0]+ox:.3f} {c1[1]+oy:.3f} {c2[0]+ox:.3f} {c2[1]+oy:.3f} {p2[0]+ox:.3f} {p2[1]+oy:.3f}"
        )
    out.append("Z")
    return " ".join(out)


def contour_to_path(mask: np.ndarray, offset=(0, 0), epsilon_fraction=0.006, curve="catmull", tension=0.16):
    contour = largest_external_contour(mask)
    simp = simplify_contour(contour, epsilon_fraction)
    if curve == "line":
        d = polygon_path(simp, offset)
    else:
        d = catmull_rom_closed_path(simp, offset, tension)
    return d, contour, simp


def mask_iou(a: np.ndarray, b: np.ndarray, valid: np.ndarray | None = None) -> float:
    aa = a.astype(bool)
    bb = b.astype(bool)
    if valid is not None:
        v = valid.astype(bool)
        aa = aa & v
        bb = bb & v
    union = np.logical_or(aa, bb).sum()
    if union == 0:
        return 1.0
    return float(np.logical_and(aa, bb).sum() / union)


def binary_error(candidate: np.ndarray, target: np.ndarray, valid: np.ndarray) -> float:
    v = valid.astype(bool)
    if not np.any(v):
        return 0.0
    return float(np.mean(candidate.astype(bool)[v] != target.astype(bool)[v]))


def edge_metrics(ref_rgb: np.ndarray, cand_rgb: np.ndarray, tolerance_px: float = 2.0):
    def edges(img):
        gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
        med = np.median(gray)
        low = int(max(0, 0.66 * med))
        high = int(min(255, 1.33 * med))
        if high <= low:
            low, high = 50, 150
        return cv2.Canny(gray, low, high) > 0

    er = edges(ref_rgb)
    ec = edges(cand_rgb)
    if not er.any() or not ec.any():
        return {"edge_distance_ref_to_candidate": None, "edge_distance_candidate_to_ref": None, "edge_fscore": None}
    dr = cv2.distanceTransform((~er).astype(np.uint8), cv2.DIST_L2, 3)
    dc = cv2.distanceTransform((~ec).astype(np.uint8), cv2.DIST_L2, 3)
    d_ref_cand = float(dc[er].mean())
    d_cand_ref = float(dr[ec].mean())
    precision = float(np.mean(dr[ec] <= tolerance_px))
    recall = float(np.mean(dc[er] <= tolerance_px))
    f = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {
        "edge_distance_ref_to_candidate": d_ref_cand,
        "edge_distance_candidate_to_ref": d_cand_ref,
        "edge_fscore": f,
    }
