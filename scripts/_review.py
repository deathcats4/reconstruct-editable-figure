"""Whole-figure review receipt model and validator.

Schema v2 is authoritative for new receipts. It supports either a declared
independent review or the standard-only disclosed self-second-pass fallback.
Legacy schema v1 remains readable for standard compatibility, but audit requires
schema v2 because v1 cannot express the stronger separation contract.

The validator checks declarations plus exact artifact hashes. It cannot prove
that a runtime really created a separate reviewer, so callers must never
fabricate reviewer identities or independence metadata.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from _domain import EXECUTION_MODES
from _paths import resolve_job_member


REVIEW_MODES = set(EXECUTION_MODES) - {"light"}
REQUIRED_CHECKS = {"content", "relations", "geometry", "appearance", "editability"}
REVIEW_METHODS = {"independent", "self-second-pass"}
INDEPENDENCE_KINDS = {"separate-agent", "separate-session"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact(job: Path, value: object, label: str, blockers: list[str]) -> None:
    if not isinstance(value, dict):
        blockers.append(f"{label} must be an object with path and sha256")
        return
    try:
        path = resolve_job_member(job, value.get("path"), f"{label}.path")
    except ValueError as exc:
        blockers.append(str(exc))
        return
    if not path.is_file():
        blockers.append(f"{label} file is missing: {path}")
        return
    expected = value.get("sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        blockers.append(f"{label}.sha256 must be a SHA-256 hex digest")
        return
    try:
        int(expected, 16)
    except ValueError:
        blockers.append(f"{label}.sha256 must be a SHA-256 hex digest")
        return
    if sha256_file(path).lower() != expected.lower():
        blockers.append(f"{label} hash does not match the reviewed file")


def _independence(value: object, blockers: list[str]) -> str | None:
    if not isinstance(value, dict):
        blockers.append("independent schema-v2 review requires an independence object")
        return None
    kind = value.get("kind")
    if kind not in INDEPENDENCE_KINDS:
        blockers.append("independence.kind must be 'separate-agent' or 'separate-session'")
    if value.get("maker_assessment_withheld") is not True:
        blockers.append("independence.maker_assessment_withheld must be true")
    return str(kind) if kind in INDEPENDENCE_KINDS else None


def _review_contract(
    document: dict[str, Any],
    mode: object,
    blockers: list[str],
    warnings: list[str],
) -> tuple[str | None, str | None]:
    schema_version = document.get("schema_version")
    if schema_version == 1:
        if mode == "audit":
            blockers.append(
                "audit mode requires schema_version 2 with explicit reviewer separation; legacy schema v1 is insufficient"
            )
        else:
            warnings.append(
                "legacy schema v1 review accepted for standard compatibility; explicit reviewer separation is not recorded"
            )
        return "independent", None

    if schema_version != 2:
        blockers.append("schema_version must be 1 or 2")
        return None, None

    method = document.get("review_method")
    if method not in REVIEW_METHODS:
        blockers.append("review_method must be 'independent' or 'self-second-pass'")
        return None, None

    if method == "independent":
        return "independent", _independence(document.get("independence"), blockers)

    if mode == "audit":
        blockers.append("audit mode requires an independent reviewer; self-second-pass is not allowed")
    reason = document.get("independence_unavailable_reason")
    if not isinstance(reason, str) or not reason.strip():
        blockers.append("self-second-pass requires a non-empty independence_unavailable_reason")
    if document.get("independence") is not None:
        blockers.append("self-second-pass must not declare an independence object")
    warnings.append(
        "standard review used the disclosed self-second-pass fallback; reviewer independence was unavailable"
    )
    return "self-second-pass", None


def validate_review(
    document: dict[str, Any], job: Path, *, expected_mode: str | None = None
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []

    mode = document.get("mode")
    if mode not in REVIEW_MODES:
        blockers.append("mode must be 'standard' or 'audit'")
    if expected_mode is not None and mode != expected_mode:
        blockers.append(f"mode must match the job mode {expected_mode!r}")

    method, independence_kind = _review_contract(document, mode, blockers, warnings)

    producer = str(document.get("producer") or "").strip()
    reviewer = str(document.get("reviewer") or "").strip()
    if not producer:
        blockers.append("producer is required")
    if not reviewer:
        blockers.append("reviewer is required")
    if (
        method == "independent"
        and producer
        and reviewer
        and producer.casefold() == reviewer.casefold()
    ):
        blockers.append("independent reviewer must be different from producer")

    _artifact(job, document.get("reference"), "reference", blockers)
    _artifact(job, document.get("candidate"), "candidate", blockers)

    checks = document.get("checked")
    if not isinstance(checks, list):
        blockers.append("checked must be an array")
    else:
        missing = sorted(REQUIRED_CHECKS - {str(value) for value in checks})
        if missing:
            blockers.append("missing review areas: " + ", ".join(missing))

    if document.get("decision") != "pass":
        blockers.append("decision must be 'pass'")
    unresolved = document.get("blockers", [])
    if not isinstance(unresolved, list):
        blockers.append("blockers must be an array")
    elif unresolved:
        blockers.append("final review still contains unresolved blockers")

    notes = document.get("notes")
    if notes is not None and not isinstance(notes, str):
        warnings.append("notes should be a string when present")

    schema_version = document.get("schema_version")
    if schema_version == 2 and method == "independent":
        profile = "declared-independent-whole-figure-review-v2"
    elif schema_version == 2:
        profile = "self-second-pass-whole-figure-review-v2"
    else:
        profile = "legacy-independent-whole-figure-review-v1"

    return {
        "passed": not blockers,
        "profile": profile,
        "mode": mode,
        "review_method": method,
        "independence_kind": independence_kind,
        "blockers": blockers,
        "warnings": warnings,
    }
