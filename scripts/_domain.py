"""Shared domain vocabulary for editable-figure reconstruction.

Reconstruction is the primary workflow. Execution modes only add the amount of
review and traceability that is justified for the job; they do not select a
different drawing engine.
"""

from __future__ import annotations

from dataclasses import dataclass


SCHEMA_VERSION = 2
EXECUTION_MODES = ("light", "standard", "audit")
DEFAULT_MODE = "standard"

# Assembly is an idempotent operation that may run repeatedly while objects are
# reconstructed. It is deliberately not a lifecycle phase.
STAGE_ORDER = ("intake", "reconstruction", "qa", "delivery")
STAGE_STATUSES = {"pending", "ready", "running", "completed", "failed"}
OBJECT_STATUSES = {"pending", "running", "completed", "failed"}
TIERS = {"A", "B", "support"}

CARRIERS = {
    "stroke-centerline",
    "filled-silhouette",
    "outlined-silhouette",
    "native-primitive",
    "editable-text",
    "multi-part",
    "repeated-master",
    "composite",
    "local-raster",
    "relation",
}

COMPONENT_CARRIERS = CARRIERS - {"multi-part", "repeated-master", "relation"}
RELATION_ROUTE_CARRIERS = {
    "stroke-centerline",
    "filled-silhouette",
    "outlined-silhouette",
}


@dataclass(frozen=True)
class ModePolicy:
    mode: str
    requires_final_review: bool
    requires_independent_review: bool
    requires_audit_evidence: bool
    description: str


MODE_POLICIES = {
    "light": ModePolicy(
        mode="light",
        requires_final_review=False,
        requires_independent_review=False,
        requires_audit_evidence=False,
        description="Whole-figure reconstruction with a maker visual check and portable SVG gate.",
    ),
    "standard": ModePolicy(
        mode="standard",
        requires_final_review=True,
        requires_independent_review=False,
        requires_audit_evidence=False,
        description="Default reconstruction with a separate final review; independent when runtime capability exists, otherwise a disclosed clean self-review.",
    ),
    "audit": ModePolicy(
        mode="audit",
        requires_final_review=True,
        requires_independent_review=True,
        requires_audit_evidence=True,
        description="Standard reconstruction plus selective evidence and a genuinely independent final reviewer.",
    ),
}


def mode_policy(mode: str) -> ModePolicy:
    try:
        return MODE_POLICIES[mode]
    except KeyError as exc:
        raise ValueError(f"unsupported execution mode: {mode!r}") from exc
