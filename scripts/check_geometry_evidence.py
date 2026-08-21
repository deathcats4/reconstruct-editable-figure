#!/usr/bin/env python3
"""Validate persistent Tier A geometry evidence before SVG synthesis or delivery."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from _geometry_evidence import (
    load_geometry_evidence,
    load_json,
    validate_evidence_against_coverage,
)
from _representation import contract_entries


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Hard-gate reference-derived geometry evidence for Tier A objects."
    )
    parser.add_argument("evidence", help="qa/geometry-evidence.json")
    parser.add_argument(
        "--contract",
        help="optional representation contract or final audit used to cross-check Tier A ids and carriers",
    )
    parser.add_argument("--report", help="optional JSON report output path")
    args = parser.parse_args()

    evidence_path = Path(args.evidence).resolve()
    try:
        coverage: list[object] = []
        required_ids: set[str] = set()
        if args.contract:
            contract_path = Path(args.contract).resolve()
            coverage = contract_entries(load_json(contract_path))
            required_ids = {
                item.get("id")
                for item in coverage
                if isinstance(item, dict)
                and str(item.get("tier", "")).strip().upper() == "A"
                and isinstance(item.get("id"), str)
            }
        document, report = load_geometry_evidence(
            evidence_path,
            required_ids=required_ids,
        )
        if coverage:
            crosscheck = validate_evidence_against_coverage(document, coverage)
            report["coverage_crosscheck"] = crosscheck
            report["blockers"].extend(crosscheck["blockers"])
            report["passed"] = not report["blockers"]
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        report = {
            "passed": False,
            "checked": 0,
            "objects": [],
            "blockers": [f"could not validate geometry evidence: {exc}"],
            "warnings": [],
        }

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
