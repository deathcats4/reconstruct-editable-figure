#!/usr/bin/env python3
"""Block inventory completion until ROI decisions and required masks pass."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from _audit_inventory import audit_inventory, read_object
from _paths import resolve_job_member

from PIL import Image




def main() -> int:
    parser = argparse.ArgumentParser(description="Check item-by-item ROI review decisions and required target masks.")
    parser.add_argument("job_dir")
    parser.add_argument("decisions")
    parser.add_argument("--ledger", help="legacy decomposition ledger; defaults to canonical object-inventory.json")
    args = parser.parse_args()
    job = Path(args.job_dir).expanduser().resolve()
    ledger, inventory_source = audit_inventory(job, args.ledger)
    decisions = read_object(Path(args.decisions).expanduser().resolve())
    instances, items = ledger.get("instances"), decisions.get("items")
    if not isinstance(instances, list) or not isinstance(items, list):
        raise ValueError("ledger.instances and decisions.items must be arrays")
    expected = {str(item["id"]): item for item in instances if isinstance(item, dict)}
    reviewed = {str(item.get("id")): item for item in items if isinstance(item, dict)}
    manifest_path = job / "qa" / "roi-review" / "roi-review.json"
    manifest = read_object(manifest_path) if manifest_path.is_file() else {"items": []}
    manifest_items = {
        str(item.get("id")): item
        for item in manifest.get("items", [])
        if isinstance(item, dict)
    }
    failures = []
    missing, extra = sorted(set(expected) - set(reviewed)), sorted(set(reviewed) - set(expected))
    if missing: failures.append(f"missing decision records: {', '.join(missing)}")
    if extra: failures.append(f"unknown decision records: {', '.join(extra)}")
    for item_id, source in expected.items():
        record = reviewed.get(item_id)
        if record is None: continue
        if record.get("decision") != "pass": failures.append(f"{item_id}: decision is {record.get('decision')!r}, expected 'pass'")
        components = source.get("components")
        if isinstance(components, list):
            for component in components:
                if not isinstance(component, dict) or any(key not in component for key in ("id", "carrier", "bbox", "z_index", "evidence_status")):
                    failures.append(f"{item_id}: component metadata incomplete")
                    break
        mask_required = bool(
            source.get("evidence_status") == "roi-mask-required"
            or manifest_items.get(item_id, {}).get("mask_required")
        )
        if mask_required:
            declared = source.get("mask")
            mask_value = str(declared) if declared else f"objects/{item_id}/roi-mask.png"
            path = resolve_job_member(job, mask_value, "ROI mask path")
            if not path.is_file():
                failures.append(f"{item_id}: required target mask missing at {path}")
            else:
                try:
                    with Image.open(path) as opened:
                        mask = opened.convert("L")
                        histogram = mask.histogram()
                        active = sum(histogram[128:])
                        total = mask.width * mask.height
                        roi = source.get("bbox", [0, 0, 0, 0])
                        allowed_sizes = {(int(roi[2]), int(roi[3]))}
                        canvas = ledger.get("canvas")
                        if isinstance(canvas, list) and len(canvas) == 2:
                            allowed_sizes.add((int(canvas[0]), int(canvas[1])))
                        if mask.size not in allowed_sizes:
                            failures.append(f"{item_id}: mask size {mask.size} does not match ROI/canvas {sorted(allowed_sizes)}")
                        if active == 0:
                            failures.append(f"{item_id}: mask has no pixels >= 128")
                        elif active >= total * .98:
                            failures.append(f"{item_id}: mask claims at least 98% of its frame")
                except Exception as exc:
                    failures.append(f"{item_id}: mask is unreadable ({type(exc).__name__}: {exc})")
    report = {"schema_version": 1, "inventory_source": inventory_source, "status": "pass" if not failures else "blocked", "expected_count": len(expected), "reviewed_count": len(reviewed), "failures": failures}
    report_path = job / "qa" / "roi-review" / "review-check.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"ROI review gate: {report['status']} ({len(failures)} failure(s))")
    for failure in failures[:20]: print(f"- {failure}")
    if len(failures) > 20: print(f"- ... {len(failures) - 20} more")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
