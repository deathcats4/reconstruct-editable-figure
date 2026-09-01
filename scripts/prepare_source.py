#!/usr/bin/env python3
"""Recover source-native structure and establish a stable raster reference."""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import cairosvg
import pdfplumber
import pypdfium2 as pdfium

from _representation import assert_safe_svg, local_name
from figure_pipeline import (
    PipelineError,
    atomic_write_json,
    job_path,
    load_job,
    load_json,
    record_event,
    resolve_job_member,
    save_job,
    sha256_file,
    utc_now,
)


def number(value: Any) -> float | None:
    if value is None:
        return None
    match = re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))", str(value))
    return float(match.group(1)) if match else None


def rounded_bbox(values: list[float]) -> list[float]:
    return [round(float(value), 3) for value in values]


def pdf_bbox(item: dict[str, Any], scale: float) -> list[float] | None:
    keys = ("x0", "top", "x1", "bottom")
    if not all(key in item and item[key] is not None for key in keys):
        return None
    x0, top, x1, bottom = (float(item[key]) * scale for key in keys)
    return rounded_bbox([x0, top, x1 - x0, bottom - top])


def prepare_pdf(source: Path, root: Path, page_number: int, dpi: int) -> tuple[dict[str, Any], dict[str, Any], Path]:
    if page_number < 1:
        raise PipelineError("--page is one-based and must be positive")
    scale = dpi / 72.0
    with pdfplumber.open(source) as document:
        page_count = len(document.pages)
        if page_number > page_count:
            raise PipelineError(f"PDF has {page_count} pages; requested page {page_number}")
        page = document.pages[page_number - 1]
        width, height = float(page.width) * scale, float(page.height) * scale
        objects: list[dict[str, Any]] = []
        for kind, values in (
            ("rect", page.rects),
            ("line", page.lines),
            ("curve", page.curves),
            ("image", page.images),
        ):
            for index, item in enumerate(values):
                objects.append(
                    {
                        "id": f"pdf-{kind}-{index + 1}",
                        "kind": kind,
                        "bbox": pdf_bbox(item, scale),
                        "stroke": item.get("stroking_color"),
                        "fill": item.get("non_stroking_color"),
                        "linewidth": item.get("linewidth"),
                        "source": "pdf-native",
                    }
                )
        words = page.extract_words(
            keep_blank_chars=False,
            use_text_flow=True,
            extra_attrs=["fontname", "size"],
        )
        text_items = []
        for index, word in enumerate(words):
            bbox = pdf_bbox(word, scale)
            if not bbox or not str(word.get("text", "")).strip():
                continue
            text_items.append(
                {
                    "id": f"pdf-text-{index + 1}",
                    "text": str(word["text"]),
                    "bbox": bbox,
                    "baseline": round(float(word["bottom"]) * scale, 3),
                    "font_family": word.get("fontname"),
                    "font_size": round(float(word.get("size") or 10) * scale, 3),
                    "confidence": None,
                    "source": "pdf-native",
                    "editable": True,
                }
            )

    pdf_document = pdfium.PdfDocument(str(source))
    try:
        page = pdf_document[page_number - 1]
        bitmap = page.render(scale=scale)
        image = bitmap.to_pil()
        reference = root / f"reference-page-{page_number}.png"
        image.save(reference, format="PNG")
    finally:
        pdf_document.close()
    analysis = {
        "schema_version": 1,
        "kind": "pdf",
        "source": source.name,
        "page": page_number,
        "page_count": page_count,
        "dpi": dpi,
        "canvas": [round(width), round(height)],
        "objects": objects,
        "text_count": len(text_items),
        "created_at": utc_now(),
    }
    manifest = {"schema_version": 1, "source": reference.name, "engine": "pdf-native", "items": text_items}
    return analysis, manifest, reference


def inherited_attribute(element: ET.Element, parents: dict[ET.Element, ET.Element], name: str) -> str | None:
    current: ET.Element | None = element
    while current is not None:
        if current.get(name) is not None:
            return current.get(name)
        current = parents.get(current)
    return None


def svg_bbox(element: ET.Element, parents: dict[ET.Element, ET.Element]) -> list[float] | None:
    tag = local_name(element)
    if tag == "rect" or tag == "image":
        x, y = number(element.get("x")) or 0, number(element.get("y")) or 0
        width, height = number(element.get("width")), number(element.get("height"))
        return rounded_bbox([x, y, width, height]) if width and height else None
    if tag == "circle":
        cx, cy, radius = number(element.get("cx")) or 0, number(element.get("cy")) or 0, number(element.get("r"))
        return rounded_bbox([cx - radius, cy - radius, 2 * radius, 2 * radius]) if radius else None
    if tag == "ellipse":
        cx, cy = number(element.get("cx")) or 0, number(element.get("cy")) or 0
        rx, ry = number(element.get("rx")), number(element.get("ry"))
        return rounded_bbox([cx - rx, cy - ry, 2 * rx, 2 * ry]) if rx and ry else None
    if tag == "line":
        x1, y1 = number(element.get("x1")) or 0, number(element.get("y1")) or 0
        x2, y2 = number(element.get("x2")) or 0, number(element.get("y2")) or 0
        return rounded_bbox([min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)])
    if tag == "text":
        x, y = number(element.get("x")) or 0, number(element.get("y")) or 0
        size = number(inherited_attribute(element, parents, "font-size")) or 12
        content = "".join(element.itertext()).strip()
        return rounded_bbox([x, y - size, max(size * 0.5, len(content) * size * 0.58), size * 1.2])
    return None


def prepare_svg(source: Path, root: Path, canvas: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], Path]:
    _, svg_root = assert_safe_svg(source)
    width, height = int(round(float(canvas["width"]))), int(round(float(canvas["height"])))
    reference = root / "reference-render.png"
    cairosvg.svg2png(
        bytestring=source.read_bytes(),
        write_to=str(reference),
        output_width=width,
        output_height=height,
    )
    parents = {child: parent for parent in svg_root.iter() for child in parent}
    objects, text_items = [], []
    drawable = {"path", "line", "polyline", "polygon", "rect", "circle", "ellipse", "image", "use"}
    for index, element in enumerate(svg_root.iter()):
        tag = local_name(element)
        element_id = element.get("id") or f"svg-{tag}-{index + 1}"
        if tag in drawable:
            objects.append(
                {
                    "id": element_id,
                    "kind": tag,
                    "bbox": svg_bbox(element, parents),
                    "fill": inherited_attribute(element, parents, "fill"),
                    "stroke": inherited_attribute(element, parents, "stroke"),
                    "source": "svg-native",
                }
            )
        if tag == "text":
            content = "".join(element.itertext()).strip()
            bbox = svg_bbox(element, parents)
            if content and bbox:
                text_items.append(
                    {
                        "id": element_id,
                        "text": content,
                        "bbox": bbox,
                        "baseline": number(element.get("y")) or bbox[1] + bbox[3],
                        "font_family": inherited_attribute(element, parents, "font-family"),
                        "font_size": number(inherited_attribute(element, parents, "font-size")) or 12,
                        "confidence": None,
                        "source": "svg-native",
                        "editable": True,
                    }
                )
    analysis = {
        "schema_version": 1,
        "kind": "svg",
        "source": source.name,
        "canvas": [width, height],
        "objects": objects,
        "text_count": len(text_items),
        "created_at": utc_now(),
    }
    manifest = {"schema_version": 1, "source": reference.name, "engine": "svg-native", "items": text_items}
    return analysis, manifest, reference


def prepare_raster(source: Path, source_inventory: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], Path]:
    canvas = source_inventory.get("canvas")
    analysis = {
        "schema_version": 1,
        "kind": "raster",
        "source": source.name,
        "canvas": [canvas["width"], canvas["height"]] if canvas else None,
        "objects": [],
        "text_count": 0,
        "created_at": utc_now(),
    }
    manifest = {"schema_version": 1, "source": source.name, "engine": "none", "items": []}
    return analysis, manifest, source


def main() -> int:
    parser = argparse.ArgumentParser(description="Recover native source structure and create a stable raster reference")
    parser.add_argument("job_dir")
    parser.add_argument("--page", type=int, default=1, help="one-based PDF page")
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()
    try:
        root = job_path(args.job_dir)
        if args.dpi < 72 or args.dpi > 600:
            raise PipelineError("--dpi must be between 72 and 600")
        state, inventory = load_job(root)
        source_inventory = load_json(root / "source-inventory.json")
        source_name = source_inventory.get("source_copy") or source_inventory["reference"]
        source = resolve_job_member(root, source_name, "source copy")
        source_inventory.setdefault("source_copy", source_name)
        suffix = source.suffix.lower()
        if suffix == ".pdf":
            analysis, manifest, reference = prepare_pdf(source, root, args.page, args.dpi)
        elif suffix == ".svg":
            if not inventory.get("canvas"):
                raise PipelineError("SVG canvas is unresolved")
            analysis, manifest, reference = prepare_svg(source, root, inventory["canvas"])
        else:
            analysis, manifest, reference = prepare_raster(source, source_inventory)
        canvas_values = analysis.get("canvas")
        if canvas_values:
            width, height = canvas_values
            canvas = {"width": width, "height": height, "view_box": [0, 0, width, height]}
            inventory["canvas"] = canvas
            source_inventory["canvas"] = canvas
        source_inventory["working_reference"] = reference.name
        source_inventory["working_sha256"] = sha256_file(reference)
        state["source"] = {"reference": reference.name, "sha256": source_inventory["working_sha256"]}
        atomic_write_json(root / "source-analysis.json", analysis)
        atomic_write_json(root / "text-manifest.json", manifest)
        atomic_write_json(root / "source-inventory.json", source_inventory)
        record_event(state, "source_prepared", subject=reference.name, message=analysis["kind"])
        save_job(root, state, inventory)
        print(f"Prepared {analysis['kind']} source: {reference}")
        print(f"Recovered {len(analysis['objects'])} source object(s) and {analysis['text_count']} text item(s)")
        return 0
    except (PipelineError, OSError, ValueError, ET.ParseError) as exc:
        print(f"Source preparation error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
