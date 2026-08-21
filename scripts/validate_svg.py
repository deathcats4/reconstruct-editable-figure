#!/usr/bin/env python3
"""Validate structural safety and declared representation semantics for an SVG."""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from _representation import (
    contract_entries,
    inspect_svg_tree,
    parse_svg,
    validate_representation_entries,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Validate SVG structure and, when supplied, object-level geometry-carrier "
            "contracts."
        )
    )
    parser.add_argument("svg")
    parser.add_argument("--allow-full-raster", action="store_true")
    parser.add_argument(
        "--contract",
        help=(
            "optional JSON containing coverage or objects entries with representation "
            "contracts"
        ),
    )
    parser.add_argument("--report", help="optional path for the JSON report")
    args = parser.parse_args()

    try:
        _, root = parse_svg(args.svg)
        report = inspect_svg_tree(root, allow_full_raster=args.allow_full_raster)
        if args.contract:
            contract_path = Path(args.contract)
            document = json.loads(contract_path.read_text(encoding="utf-8"))
            entries = contract_entries(document)
            representation = validate_representation_entries(
                root, entries, tier_a_only=False
            )
            if not entries:
                representation["passed"] = False
                representation["blockers"].append(
                    "contract must contain a non-empty coverage or objects list"
                )
            elif representation["checked"] == 0:
                representation["passed"] = False
                representation["blockers"].append(
                    "contract contains no Tier A or explicitly represented entries"
                )
            report["representation_contract"] = representation
            report["issues"].extend(representation["blockers"])
    except (OSError, UnicodeError, json.JSONDecodeError, ET.ParseError) as exc:
        report = {
            "valid_xml": False,
            "viewBox": None,
            "paths": 0,
            "texts": 0,
            "images": 0,
            "uses": 0,
            "markers": 0,
            "marker_owners": 0,
            "visible_marker_owners": 0,
            "detached_or_invisible_marker_carriers": 0,
            "unresolved_references": [],
            "issues": [f"could not validate SVG or contract: {exc}"],
        }

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 1 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
