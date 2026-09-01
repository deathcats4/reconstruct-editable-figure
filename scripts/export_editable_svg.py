#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from _portable_svg import check_portable_svg, export_portable_svg, write_svg


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Expand local SVG instances, inline simple CSS, and check the portable delivery profile."
    )
    parser.add_argument("source")
    parser.add_argument("output")
    parser.add_argument("--allow-embedded-raster", action="store_true")
    parser.add_argument("--report")
    args = parser.parse_args()

    try:
        tree, root, conversion = export_portable_svg(args.source)
        report = {
            **conversion,
            **check_portable_svg(
                root,
                allow_embedded_raster=args.allow_embedded_raster,
            ),
        }
        report["blockers"] = list(
            dict.fromkeys(
                [*conversion["conversion_blockers"], *report["blockers"]]
            )
        )
        report["passed"] = not report["blockers"]
        if not conversion["conversion_blockers"]:
            write_svg(tree, args.output)
            report["output"] = str(Path(args.output))
        else:
            report["output"] = None
    except (OSError, UnicodeError, ET.ParseError) as exc:
        report = {
            "passed": False,
            "profile": "portable-editable-svg-v1",
            "expanded_uses": 0,
            "output": None,
            "blockers": [f"could not export SVG: {exc}"],
            "warnings": [],
        }

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
