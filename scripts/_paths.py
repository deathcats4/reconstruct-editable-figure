"""Path containment helpers shared by job-oriented tools."""

from __future__ import annotations

from pathlib import Path


def resolve_under(root: Path, value: str | Path, description: str) -> Path:
    """Resolve a relative path and reject empty, absolute, or parent-traversing values."""
    root = root.resolve()
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError(f"{description} must be a non-empty relative path")
    relative = Path(value)
    if relative.is_absolute():
        raise ValueError(f"{description} must be relative to {root}")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{description} escapes {root}: {value}") from exc
    return resolved


def resolve_job_member(job: Path, value: str | Path, description: str) -> Path:
    job = job.resolve()
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ValueError(f"{description} must be a non-empty relative path")
    relative = Path(value)
    if relative.is_absolute():
        raise ValueError(f"{description} must be relative to the job directory")
    resolved = (job / relative).resolve()
    try:
        resolved.relative_to(job)
    except ValueError as exc:
        raise ValueError(f"{description} escapes the job directory: {value}") from exc
    return resolved
