#!/usr/bin/env python3
"""CLI wrapper for compact whole-figure review receipts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from _review import REVIEW_MODES, validate_review


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a whole-figure review receipt and enforce audit reviewer independence.")
    parser.add_argument("review", help="qa/final-review.json")
    parser.add_argument("--expected-mode", choices=sorted(REVIEW_MODES))
    parser.add_argument("--report")
    args = parser.parse_args()
    path = Path(args.review).expanduser().resolve()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise ValueError("review document must be a JSON object")
        job = path.parent.parent.resolve()
        report = validate_review(document, job, expected_mode=args.expected_mode)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        report = {
            "passed": False,
            "profile": "whole-figure-review",
            "blockers": [f"could not validate final review: {exc}"],
            "warnings": [],
        }
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
