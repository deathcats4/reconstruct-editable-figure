#!/usr/bin/env python3
"""Validate the final reconstruction audit ledger and completed SVG.

The ledger combines deterministic SVG/carrier checks with a human-reviewed
completion gate. Numeric object metrics can trigger review, but they never
grant an automatic pass.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from _geometry_evidence import (
    geometry_object_index,
    landmark_expectations,
    load_geometry_evidence,
    validate_evidence_against_coverage,
    validate_landmark_audit,
)
from _representation import inspect_svg_tree, parse_svg, validate_representation_entries


ALLOWED_METHODS = {
    "object-metrics",
    "visual-object-board",
    "relation-check",
    "text-check",
}
REQUIRED_GATES = (
    "validity_editability",
    "representation_semantics",
    "geometry_appearance",
    "relations_topology",
    "perceptual_identity",
)


def nonempty_text(value: Any, minimum: int = 1) -> bool:
    return isinstance(value, str) and len(value.strip()) >= minimum


def as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    return [value]


def resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def metric_files_from_evidence(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        candidates = [path] if path.name == "metrics.json" else [path.parent / "metrics.json"]
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved.is_file() and resolved not in seen:
                found.append(resolved)
                seen.add(resolved)
    return found


def validate_ledger(ledger: Any, base_dir: Path, ledger_name: str) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    svg_report: dict[str, Any] | None = None
    representation_report: dict[str, Any] | None = None
    geometry_evidence_report: dict[str, Any] | None = None
    geometry_coverage_report: dict[str, Any] | None = None
    geometry_document: Any = None
    geometry_objects: dict[str, dict[str, Any]] = {}

    if not isinstance(ledger, dict):
        return {
            "ledger": ledger_name,
            "passed": False,
            "counts": {
                "coverage": 0,
                "tier_a": 0,
                "audited_objects": 0,
                "representation_checked": 0,
                "geometry_evidence_checked": 0,
            },
            "blockers": ["ledger root must be a JSON object"],
            "warnings": [],
        }

    coverage = ledger.get("coverage")
    if not isinstance(coverage, list) or not coverage:
        blockers.append("coverage must be a non-empty list")
        coverage = []

    coverage_ids: set[str] = set()
    tier_a_ids: set[str] = set()
    for index, item in enumerate(coverage):
        prefix = f"coverage[{index}]"
        if not isinstance(item, dict):
            blockers.append(f"{prefix} must be an object")
            continue
        object_id = item.get("id")
        if not nonempty_text(object_id):
            blockers.append(f"{prefix}.id must be non-empty")
            continue
        if object_id in coverage_ids:
            blockers.append(f"duplicate coverage id: {object_id}")
        coverage_ids.add(object_id)
        tier = str(item.get("tier", "")).strip().upper()
        if tier not in {"A", "B", "SUPPORT"}:
            blockers.append(f"{prefix}.tier must be A, B, or support")
        if tier == "A":
            tier_a_ids.add(object_id)
            if not nonempty_text(item.get("reason")):
                blockers.append(f"Tier A item {object_id!r} needs a reason")
    if coverage and not tier_a_ids:
        blockers.append("coverage must identify at least one Tier A object or relation")

    geometry_evidence_value = ledger.get("geometry_evidence")
    if not nonempty_text(geometry_evidence_value):
        blockers.append(
            "geometry_evidence must point to persistent Tier A reference-derived evidence"
        )
    else:
        geometry_evidence_path = resolve_path(geometry_evidence_value, base_dir)
        if not geometry_evidence_path.is_file():
            blockers.append(f"geometry evidence does not exist: {geometry_evidence_path}")
        else:
            try:
                geometry_document, geometry_evidence_report = load_geometry_evidence(
                    geometry_evidence_path,
                    required_ids=tier_a_ids,
                )
                geometry_objects = geometry_object_index(geometry_document)
                blockers.extend(geometry_evidence_report["blockers"])
                warnings.extend(geometry_evidence_report.get("warnings", []))
                geometry_coverage_report = validate_evidence_against_coverage(
                    geometry_document,
                    coverage,
                )
                blockers.extend(geometry_coverage_report["blockers"])
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                blockers.append(f"geometry evidence is unreadable: {exc}")

    svg_value = ledger.get("svg")
    if not nonempty_text(svg_value):
        blockers.append("svg must be a path to the completed SVG")
    else:
        svg_path = resolve_path(svg_value, base_dir)
        if not svg_path.is_file():
            blockers.append(f"completed SVG does not exist: {svg_path}")
        else:
            try:
                _, svg_root = parse_svg(svg_path)
                svg_report = inspect_svg_tree(svg_root)
                blockers.extend(
                    f"SVG structural gate: {issue}" for issue in svg_report["issues"]
                )
                representation_report = validate_representation_entries(
                    svg_root, coverage, tier_a_only=True
                )
                blockers.extend(representation_report["blockers"])
            except (OSError, UnicodeError, ET.ParseError) as exc:
                blockers.append(f"completed SVG is unreadable: {exc}")

    objects = ledger.get("objects")
    if not isinstance(objects, list):
        blockers.append("objects must be a list")
        objects = []

    audits: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(objects):
        prefix = f"objects[{index}]"
        if not isinstance(item, dict):
            blockers.append(f"{prefix} must be an object")
            continue
        object_id = item.get("id")
        if not nonempty_text(object_id):
            blockers.append(f"{prefix}.id must be non-empty")
            continue
        if object_id in audits:
            blockers.append(f"duplicate object audit id: {object_id}")
            continue
        audits[object_id] = item
        if object_id not in coverage_ids:
            warnings.append(f"audited object {object_id!r} is absent from coverage inventory")

    for object_id in sorted(tier_a_ids):
        if object_id not in audits:
            blockers.append(f"Tier A object {object_id!r} has no final audit")
            continue
        item = audits[object_id]
        if item.get("status") != "pass":
            blockers.append(f"Tier A object {object_id!r} status must be 'pass'")

        features = item.get("critical_features")
        if not isinstance(features, dict) or len(features) < 3:
            blockers.append(
                f"Tier A object {object_id!r} needs at least three named critical_features"
            )
        else:
            failed = [name for name, value in features.items() if value != "pass"]
            if failed:
                blockers.append(
                    f"Tier A object {object_id!r} has unresolved critical features: "
                    + ", ".join(sorted(failed))
                )

        if item.get("protected_surface") != "pass":
            blockers.append(f"Tier A object {object_id!r} protected_surface must be 'pass'")

        method = item.get("audit_method")
        if method not in ALLOWED_METHODS:
            blockers.append(
                f"Tier A object {object_id!r} audit_method must be one of "
                + ", ".join(sorted(ALLOWED_METHODS))
            )

        evidence = as_list(item.get("evidence"))
        resolved_evidence_paths: list[Path] = []
        if not evidence:
            blockers.append(f"Tier A object {object_id!r} needs evidence")
        for evidence_index, value in enumerate(evidence):
            if not nonempty_text(value):
                blockers.append(
                    f"Tier A object {object_id!r} evidence[{evidence_index}] must be a path"
                )
                continue
            evidence_path = resolve_path(value, base_dir)
            if not evidence_path.exists():
                blockers.append(
                    f"Tier A object {object_id!r} evidence does not exist: {evidence_path}"
                )
            else:
                resolved_evidence_paths.append(evidence_path)

        landmark_report: dict[str, Any] | None = None
        landmark_checked = False
        landmark_value = item.get("landmark_audit")

        def require_landmark_audit(reason: str) -> None:
            nonlocal landmark_checked, landmark_report
            if landmark_checked:
                return
            landmark_checked = True
            if not nonempty_text(landmark_value):
                blockers.append(
                    f"Tier A object {object_id!r} needs landmark_audit: {reason}"
                )
                return
            landmark_path = resolve_path(landmark_value, base_dir)
            if not landmark_path.is_file():
                blockers.append(
                    f"Tier A object {object_id!r} landmark audit does not exist: {landmark_path}"
                )
                return
            try:
                landmark_document = load_json(landmark_path)
                geometry_object = geometry_objects.get(object_id)
                expected_features = landmark_expectations(geometry_object)
                landmark_report = validate_landmark_audit(
                    landmark_document,
                    landmark_path.parent,
                    f"Tier A object {object_id!r} landmark audit",
                    expected_features=(
                        expected_features if geometry_object is not None else None
                    ),
                    expected_roi=(
                        geometry_object.get("roi")
                        if isinstance(geometry_object, dict)
                        else None
                    ),
                )
                blockers.extend(landmark_report["blockers"])
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                blockers.append(
                    f"Tier A object {object_id!r} landmark audit is unreadable: {exc}"
                )

        discovered_metric_issues: list[str] = []
        for discovered_metrics_path in metric_files_from_evidence(resolved_evidence_paths):
            try:
                discovered_metrics = load_json(discovered_metrics_path)
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            validity = (
                discovered_metrics.get("audit_validity")
                if isinstance(discovered_metrics, dict)
                else None
            )
            validity_status = validity.get("status") if isinstance(validity, dict) else None
            if validity_status in {"invalid", "review_required"}:
                discovered_metric_issues.append(
                    f"{discovered_metrics_path} is {validity_status}"
                )

        if method == "object-metrics":
            metrics_value = item.get("metrics")
            if not nonempty_text(metrics_value):
                blockers.append(f"Tier A object {object_id!r} needs a metrics path")
                continue
            metrics_path = resolve_path(metrics_value, base_dir)
            if not metrics_path.is_file():
                blockers.append(
                    f"Tier A object {object_id!r} metrics file does not exist: {metrics_path}"
                )
                continue
            try:
                metrics = load_json(metrics_path)
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                blockers.append(
                    f"Tier A object {object_id!r} metrics file is unreadable: {exc}"
                )
                continue
            validity = metrics.get("audit_validity") if isinstance(metrics, dict) else None
            validity_status = validity.get("status") if isinstance(validity, dict) else None
            if validity_status != "valid":
                blockers.append(
                    f"Tier A object {object_id!r} metrics audit validity is "
                    f"{validity_status!r}, not 'valid'"
                )
            triggers = metrics.get("review_triggers") if isinstance(metrics, dict) else None
            if not isinstance(triggers, dict) or not isinstance(triggers.get("required"), bool):
                blockers.append(
                    f"Tier A object {object_id!r} metrics lack review_triggers.required"
                )
            elif triggers["required"] and validity_status == "valid":
                if not nonempty_text(item.get("review_resolution"), minimum=12):
                    blockers.append(
                        f"Tier A object {object_id!r} has review triggers but no explicit review_resolution"
                    )
                else:
                    warnings.append(
                        f"Tier A object {object_id!r} passed only after explicit resolution of metric review triggers"
                    )
                require_landmark_audit(
                    "valid object metrics raised mandatory geometry review triggers"
                )
        elif method == "visual-object-board":
            if not nonempty_text(item.get("why_no_valid_metrics"), minimum=12):
                blockers.append(
                    f"Tier A object {object_id!r} needs why_no_valid_metrics for visual-only audit"
                )
            require_landmark_audit(
                "visual-only acceptance must contain measured reference/candidate landmarks"
            )
        elif method == "relation-check":
            require_landmark_audit(
                "relation acceptance must measure endpoints, bends, or attachment anchors"
            )

        if discovered_metric_issues and method != "object-metrics":
            if not nonempty_text(item.get("metric_resolution"), minimum=20):
                blockers.append(
                    f"Tier A object {object_id!r} switched away from unusable metrics without metric_resolution: "
                    + "; ".join(discovered_metric_issues)
                )
            if landmark_report is None:
                require_landmark_audit(
                    "invalid or review-required attempted metrics need structured alternative evidence"
                )

    gates = ledger.get("gates")
    if not isinstance(gates, dict):
        blockers.append("gates must be an object")
        gates = {}
    for gate in REQUIRED_GATES:
        if gates.get(gate) != "pass":
            blockers.append(f"gate {gate!r} must be 'pass'")

    if ledger.get("full_figure_recheck") != "pass":
        blockers.append("full_figure_recheck must be 'pass'")

    remaining = ledger.get("remaining_mismatches")
    if not isinstance(remaining, list):
        blockers.append("remaining_mismatches must be a list (use [] when none remain)")
        remaining = []
    for index, item in enumerate(remaining):
        prefix = f"remaining_mismatches[{index}]"
        if not isinstance(item, dict):
            blockers.append(f"{prefix} must be an object")
            continue
        if str(item.get("impact", "")).strip().lower() != "low":
            blockers.append(f"{prefix}.impact must be 'low'; medium or critical mismatches block delivery")
        if not nonempty_text(item.get("description")):
            blockers.append(f"{prefix}.description must be non-empty")
        if not nonempty_text(item.get("reason")):
            blockers.append(f"{prefix}.reason must explain why the mismatch remains")

    return {
        "ledger": ledger_name,
        "passed": not blockers,
        "counts": {
            "coverage": len(coverage),
            "tier_a": len(tier_a_ids),
            "audited_objects": len(audits),
            "representation_checked": (
                representation_report["checked"] if representation_report else 0
            ),
            "geometry_evidence_checked": (
                geometry_evidence_report["checked"] if geometry_evidence_report else 0
            ),
            "remaining_mismatches": len(remaining),
        },
        "svg": svg_report,
        "representation": representation_report,
        "geometry_evidence": geometry_evidence_report,
        "geometry_coverage": geometry_coverage_report,
        "blockers": blockers,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Hard-gate a final SVG reconstruction audit ledger."
    )
    parser.add_argument("ledger", help="final-audit.json, or - to read JSON from stdin")
    parser.add_argument("--report", help="optional path for the validator report JSON")
    args = parser.parse_args()

    try:
        if args.ledger == "-":
            ledger = json.load(sys.stdin)
            base_dir = Path.cwd()
            ledger_name = "<stdin>"
        else:
            ledger_path = Path(args.ledger).resolve()
            ledger = load_json(ledger_path)
            base_dir = ledger_path.parent
            ledger_name = str(ledger_path)
        report = validate_ledger(ledger, base_dir, ledger_name)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = {
            "ledger": args.ledger,
            "passed": False,
            "counts": {
                "coverage": 0,
                "tier_a": 0,
                "audited_objects": 0,
                "representation_checked": 0,
                "geometry_evidence_checked": 0,
            },
            "blockers": [f"could not read ledger: {exc}"],
            "warnings": [],
        }

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report:
        Path(args.report).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
