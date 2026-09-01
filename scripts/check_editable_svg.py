#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from _portable_svg import check_portable_svg
from _representation import parse_svg


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the portable editable SVG delivery profile.")
    parser.add_argument("svg")
    parser.add_argument("--allow-embedded-raster", action="store_true")
    parser.add_argument("--report")
    args = parser.parse_args()

    try:
        _, root = parse_svg(args.svg)
        report = check_portable_svg(
            root,
            allow_embedded_raster=args.allow_embedded_raster,
        )
    except (OSError, UnicodeError, ET.ParseError) as exc:
        report = {
            "passed": False,
            "profile": "portable-editable-svg-v2",
            "viewBox": None,
            "counts": {},
            "blockers": [f"could not inspect SVG: {exc}"],
            "warnings": [],
        }

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
