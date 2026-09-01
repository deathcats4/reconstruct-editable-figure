"""Expose the canonical object inventory to audit-only tools.

`object-inventory.json` is the job source of truth. A legacy decomposition
ledger may still be supplied explicitly for compatibility or one-time import,
but audit reports should not require a second object database.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from _paths import resolve_job_member


def read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def audit_inventory(job: Path, legacy_ledger: str | None = None) -> tuple[dict[str, Any], str]:
    """Return a ledger-shaped view backed by the canonical job inventory."""
    if legacy_ledger:
        path = resolve_job_member(job, legacy_ledger, "ledger path")
        return read_object(path), path.relative_to(job).as_posix()

    inventory_path = job / "object-inventory.json"
    source_path = job / "source-inventory.json"
    if inventory_path.is_file() and source_path.is_file():
        inventory = read_object(inventory_path)
        source = read_object(source_path)
        objects = inventory.get("objects")
        if not isinstance(objects, list):
            raise ValueError("object-inventory.json objects must be an array")
        canvas = inventory.get("canvas") or source.get("canvas")
        canvas_pair = None
        if isinstance(canvas, dict):
            width, height = canvas.get("width"), canvas.get("height")
            if width is not None and height is not None:
                canvas_pair = [width, height]
        return {
            "schema_version": inventory.get("schema_version"),
            "reference": source.get("reference"),
            "canvas": canvas_pair,
            "instances": objects,
        }, "object-inventory.json"

    # Compatibility with pre-refactor audit folders that were never initialized
    # with figure_pipeline.
    fallback = job / "decomposition-ledger.json"
    if fallback.is_file():
        return read_object(fallback), "decomposition-ledger.json"
    raise ValueError("job has no object-inventory.json or decomposition-ledger.json")
