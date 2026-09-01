#!/usr/bin/env python3
"""Populate text-manifest.json from source text or Tesseract TSV without guessing."""

from __future__ import annotations

import argparse
import csv
import io
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from figure_pipeline import PipelineError, atomic_write_json, job_path, load_job, load_json, record_event, resolve_job_member, save_job


def parse_tesseract_tsv(text: str, minimum_confidence: float) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    required = {"left", "top", "width", "height", "conf", "text"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise PipelineError("Tesseract TSV is missing required columns")
    items = []
    for row in reader:
        content = str(row.get("text") or "").strip()
        if not content:
            continue
        try:
            confidence = float(row["conf"])
            x, y, width, height = (float(row[key]) for key in ("left", "top", "width", "height"))
        except (TypeError, ValueError) as exc:
            raise PipelineError("Tesseract TSV contains a malformed numeric field") from exc
        if confidence < minimum_confidence or width <= 0 or height <= 0:
            continue
        items.append(
            {
                "id": f"ocr-text-{len(items) + 1}",
                "text": content,
                "bbox": [x, y, width, height],
                "baseline": y + height * 0.85,
                "font_family": None,
                "font_size": height * 0.9,
                "confidence": confidence / 100.0,
                "source": "tesseract-ocr",
                "editable": True,
                "review_required": confidence < 85,
            }
        )
    return items


def run_tesseract(reference: Path, language: str, executable: str | None) -> str:
    command = executable or shutil.which("tesseract")
    if not command:
        raise PipelineError(
            "Tesseract is not installed. Keep source-native text, provide --tsv, or install an OCR backend explicitly."
        )
    completed = subprocess.run(
        [command, str(reference), "stdout", "-l", language, "tsv"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )
    if completed.returncode != 0:
        raise PipelineError("Tesseract failed: " + (completed.stderr.strip() or "unknown error"))
    return completed.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an editable text manifest without inventing unreadable text")
    parser.add_argument("job_dir")
    parser.add_argument("--engine", choices=("auto", "source", "tesseract", "tsv"), default="auto")
    parser.add_argument("--tsv", help="existing Tesseract TSV file")
    parser.add_argument("--language", default="eng")
    parser.add_argument("--minimum-confidence", type=float, default=50.0)
    parser.add_argument("--tesseract", help="explicit Tesseract executable")
    parser.add_argument("--force-ocr", action="store_true")
    args = parser.parse_args()
    try:
        root = job_path(args.job_dir)
        state, inventory = load_job(root)
        manifest_path = root / "text-manifest.json"
        existing = load_json(manifest_path)
        source_items = [item for item in existing.get("items", []) if item.get("source") in {"pdf-native", "svg-native"}]
        engine = args.engine
        if engine == "auto":
            engine = "source" if source_items and not args.force_ocr else "tesseract"
        if engine == "source":
            if not source_items:
                raise PipelineError("no source-native text is available")
            items = source_items
            engine_name = existing.get("engine", "source-native")
        else:
            if not 0 <= args.minimum_confidence <= 100:
                raise PipelineError("--minimum-confidence must be between 0 and 100")
            if engine == "tsv":
                if not args.tsv:
                    raise PipelineError("--tsv is required for engine=tsv")
                tsv_text = Path(args.tsv).expanduser().read_text(encoding="utf-8-sig")
            else:
                reference = resolve_job_member(root, state["source"]["reference"], "working reference")
                tsv_text = run_tesseract(reference, args.language, args.tesseract)
            items = parse_tesseract_tsv(tsv_text, args.minimum_confidence)
            if not items:
                raise PipelineError("OCR returned no text above the confidence threshold")
            engine_name = "tesseract-tsv"
        manifest = {
            "schema_version": 1,
            "source": state["source"]["reference"],
            "engine": engine_name,
            "language": args.language if engine != "source" else None,
            "items": items,
            "review_required": any(item.get("review_required") for item in items),
        }
        atomic_write_json(manifest_path, manifest)
        record_event(state, "text_manifest_updated", subject=engine_name, message=f"{len(items)} items")
        save_job(root, state, inventory)
        print(f"Text manifest: {len(items)} item(s), engine={engine_name}")
        return 0
    except (PipelineError, OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        print(f"Text extraction error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
