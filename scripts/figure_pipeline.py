#!/usr/bin/env python3
"""Manage a resumable, object-level editable-figure reconstruction job.

The pipeline layer intentionally uses only the Python standard library. It owns
job state, object checkpoints, and deterministic SVG assembly. Reconstruction
helpers remain separate so review machinery cannot become a second drawing
workflow.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _domain import (
    CARRIERS,
    DEFAULT_MODE,
    EXECUTION_MODES,
    OBJECT_STATUSES,
    SCHEMA_VERSION,
    STAGE_ORDER,
    STAGE_STATUSES,
    TIERS,
    mode_policy,
)
from _representation import assert_safe_svg, inspect_svg_tree, local_name
from _paths import resolve_job_member as _resolve_job_member
from _review import validate_review
from _geometry_evidence import load_geometry_evidence


ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


class PipelineError(RuntimeError):
    """A user-correctable pipeline error."""


def resolve_job_member(root: Path, value: str | Path, description: str) -> Path:
    try:
        return _resolve_job_member(root, value, description)
    except ValueError as exc:
        raise PipelineError(str(exc)) from exc


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def atomic_write_xml(path: Path, root: ET.Element) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as handle:
            tree.write(handle, encoding="utf-8", xml_declaration=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PipelineError(f"could not read {path}: {exc}") from exc


def job_path(value: str | Path) -> Path:
    root = Path(value).expanduser().resolve()
    if not (root / "job-state.json").is_file():
        raise PipelineError(f"not a pipeline job directory: {root}")
    return root


def _migrate_v1_state(state: dict[str, Any], inventory: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Normalize legacy v1 jobs into the smaller v2 lifecycle in memory."""
    if state.get("schema_version") != 1 or inventory.get("schema_version") != 1:
        return state, inventory
    legacy = state.get("stages", {})
    timestamp = state.get("updated_at") or utc_now()
    reconstruction = legacy.get("reconstruction", {"status": "ready"})
    qa = legacy.get("qa", {"status": "pending"})
    delivery = legacy.get("delivery", {"status": "pending"})
    state["schema_version"] = SCHEMA_VERSION
    state.setdefault("mode", DEFAULT_MODE)
    state["stages"] = {
        "intake": legacy.get("intake", {"status": "completed", "attempts": 1, "updated_at": timestamp, "error": None}),
        "reconstruction": reconstruction,
        "qa": qa,
        "delivery": delivery,
    }
    state.setdefault("operations", {})["assembly"] = {
        "status": legacy.get("assembly", {}).get("status", "pending"),
        "updated_at": legacy.get("assembly", {}).get("updated_at", timestamp),
    }
    inventory["schema_version"] = SCHEMA_VERSION
    return state, inventory


def load_job(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    state = load_json(root / "job-state.json")
    inventory = load_json(root / "object-inventory.json")
    state, inventory = _migrate_v1_state(state, inventory)
    if state.get("schema_version") != SCHEMA_VERSION:
        raise PipelineError("unsupported job-state schema version")
    if inventory.get("schema_version") != SCHEMA_VERSION:
        raise PipelineError("unsupported object-inventory schema version")
    mode = state.get("mode", DEFAULT_MODE)
    if mode not in EXECUTION_MODES:
        raise PipelineError(f"unsupported execution mode in job-state.json: {mode!r}")
    state["mode"] = mode
    return state, inventory


def save_job(root: Path, state: dict[str, Any], inventory: dict[str, Any]) -> None:
    timestamp = utc_now()
    state["updated_at"] = timestamp
    inventory["updated_at"] = timestamp
    atomic_write_json(root / "object-inventory.json", inventory)
    atomic_write_json(root / "job-state.json", state)


def record_event(
    state: dict[str, Any], event: str, *, subject: str | None = None, message: str | None = None
) -> None:
    item: dict[str, Any] = {"at": utc_now(), "event": event}
    if subject:
        item["subject"] = subject
    if message:
        item["message"] = message
    state.setdefault("events", []).append(item)


def parse_length(value: str | None) -> float | None:
    if value is None:
        return None
    match = re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))", value)
    if not match:
        return None
    number = float(match.group(1))
    return number if math.isfinite(number) and number > 0 else None


def raster_dimensions(path: Path) -> tuple[int, int] | None:
    with path.open("rb") as handle:
        header = handle.read(32)
        if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
            return struct.unpack(">II", header[16:24])
        if header[:6] in {b"GIF87a", b"GIF89a"} and len(header) >= 10:
            return struct.unpack("<HH", header[6:10])
        if header.startswith(b"\xff\xd8"):
            handle.seek(2)
            sof_markers = {
                0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
            }
            while True:
                byte = handle.read(1)
                if not byte:
                    return None
                if byte != b"\xff":
                    continue
                while byte == b"\xff":
                    byte = handle.read(1)
                if not byte:
                    return None
                marker = byte[0]
                if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                    continue
                length_data = handle.read(2)
                if len(length_data) != 2:
                    return None
                segment_length = struct.unpack(">H", length_data)[0]
                if segment_length < 2:
                    return None
                if marker in sof_markers:
                    payload = handle.read(5)
                    if len(payload) != 5:
                        return None
                    height, width = struct.unpack(">HH", payload[1:5])
                    return width, height
                handle.seek(segment_length - 2, 1)


def source_dimensions(path: Path) -> tuple[float, float] | None:
    if path.suffix.lower() == ".svg":
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as exc:
            raise PipelineError(f"source SVG is not valid XML: {exc}") from exc
        view_box = root.get("viewBox")
        if view_box:
            try:
                values = [float(part) for part in re.split(r"[\s,]+", view_box.strip()) if part]
            except ValueError as exc:
                raise PipelineError(f"source SVG has an invalid viewBox: {view_box!r}") from exc
            if (
                len(values) == 4
                and all(math.isfinite(value) for value in values)
                and values[2] > 0
                and values[3] > 0
            ):
                return values[2], values[3]
        width, height = parse_length(root.get("width")), parse_length(root.get("height"))
        return (width, height) if width and height else None
    try:
        return raster_dimensions(path)
    except OSError as exc:
        raise PipelineError(f"could not inspect source dimensions: {exc}") from exc


def normalized_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def validated_dimensions(width: float, height: float) -> tuple[float, float]:
    values = (float(width), float(height))
    if any(not math.isfinite(value) or value <= 0 for value in values):
        raise PipelineError("canvas width and height must be positive finite numbers")
    return values


def parse_bbox(value: str) -> list[int | float]:
    try:
        values = [float(part.strip()) for part in value.split(",")]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("bbox must be x,y,width,height") from exc
    if len(values) != 4 or any(not math.isfinite(item) for item in values):
        raise argparse.ArgumentTypeError("bbox must contain four finite numbers")
    x, y, width, height = values
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError("bbox requires x/y >= 0 and positive width/height")
    return [normalized_number(item) for item in values]


def initial_stages(timestamp: str) -> dict[str, dict[str, Any]]:
    stages: dict[str, dict[str, Any]] = {}
    for name in STAGE_ORDER:
        if name == "intake":
            status = "completed"
        elif name == "reconstruction":
            status = "ready"
        else:
            status = "pending"
        stages[name] = {
            "status": status,
            "attempts": 1 if status == "completed" else 0,
            "updated_at": timestamp,
            "error": None,
        }
    return stages


def invalidate_after(state: dict[str, Any], stage_name: str) -> None:
    index = STAGE_ORDER.index(stage_name)
    timestamp = utc_now()
    for name in STAGE_ORDER[index + 1 :]:
        stage = state["stages"][name]
        stage.update({"status": "pending", "updated_at": timestamp, "error": None})


def set_stage_status(
    state: dict[str, Any], stage_name: str, status: str, message: str | None = None
) -> None:
    if stage_name not in STAGE_ORDER or status not in STAGE_STATUSES:
        raise PipelineError(f"invalid stage transition: {stage_name} -> {status}")
    stage = state["stages"][stage_name]
    if status == "running" and stage["status"] != "running":
        stage["attempts"] += 1
    stage.update({"status": status, "updated_at": utc_now(), "error": message if status == "failed" else None})
    if status in {"running", "failed"}:
        invalidate_after(state, stage_name)


def previous_stages_completed(state: dict[str, Any], stage_name: str) -> bool:
    index = STAGE_ORDER.index(stage_name)
    return all(state["stages"][name]["status"] == "completed" for name in STAGE_ORDER[:index])


def find_object(inventory: dict[str, Any], object_id: str) -> dict[str, Any]:
    for item in inventory["objects"]:
        if item.get("id") == object_id:
            return item
    raise PipelineError(f"unknown object id: {object_id}")


def validate_candidate(path: Path, object_id: str) -> tuple[ET.Element, ET.Element | None]:
    try:
        _, root = assert_safe_svg(path)
    except (OSError, UnicodeError, ET.ParseError, ValueError) as exc:
        raise PipelineError(f"candidate for {object_id!r} is not a safe SVG: {exc}") from exc
    if local_name(root) != "svg":
        raise PipelineError(f"candidate for {object_id!r} must have an <svg> root")
    report = inspect_svg_tree(root, allow_full_raster=False)
    if report["issues"]:
        raise PipelineError(
            f"candidate for {object_id!r} failed standalone validation: "
            + "; ".join(report["issues"])
        )
    groups = [child for child in root if local_name(child) == "g" and child.get("id") == object_id]
    if len(groups) != 1:
        raise PipelineError(
            f"candidate must contain exactly one top-level <g id=\"{object_id}\">"
        )
    permitted = {"defs", "title", "desc", "metadata", "g"}
    unexpected = [local_name(child) for child in root if local_name(child) not in permitted]
    if unexpected:
        raise PipelineError(
            f"candidate {object_id!r} has unsupported top-level elements: {', '.join(unexpected)}"
        )
    defs = next((child for child in root if local_name(child) == "defs"), None)
    return groups[0], defs


def command_init(args: argparse.Namespace) -> int:
    source = Path(args.source).expanduser().resolve()
    if not source.is_file():
        raise PipelineError(f"source file does not exist: {source}")
    root = Path(args.job_dir).expanduser().resolve()
    if root.exists() and any(root.iterdir()):
        raise PipelineError(f"job directory must be absent or empty: {root}")
    if (args.width is None) != (args.height is None):
        raise PipelineError("--width and --height must be supplied together")
    dimensions = (
        validated_dimensions(args.width, args.height)
        if args.width is not None
        else source_dimensions(source)
    )

    root.mkdir(parents=True, exist_ok=True)
    (root / "objects").mkdir()
    (root / "qa").mkdir()
    reference_name = f"reference{source.suffix.lower()}"
    reference = root / reference_name
    shutil.copy2(source, reference)
    timestamp = utc_now()
    canvas = None
    if dimensions:
        canvas = {
            "width": normalized_number(dimensions[0]),
            "height": normalized_number(dimensions[1]),
            "view_box": [0, 0, normalized_number(dimensions[0]), normalized_number(dimensions[1])],
        }
    source_inventory = {
        "schema_version": SCHEMA_VERSION,
        "original": str(source),
        "reference": reference_name,
        "sha256": sha256_file(reference),
        "bytes": reference.stat().st_size,
        "extension": source.suffix.lower(),
        "canvas": canvas,
        "created_at": timestamp,
    }
    inventory = {
        "schema_version": SCHEMA_VERSION,
        "source": "source-inventory.json",
        "canvas": canvas,
        "objects": [],
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    mode = getattr(args, "mode", None) or DEFAULT_MODE
    if mode not in EXECUTION_MODES:
        raise PipelineError(f"unsupported execution mode: {mode!r}")
    state = {
        "schema_version": SCHEMA_VERSION,
        "job_id": root.name,
        "mode": mode,
        "source": {"reference": reference_name, "sha256": source_inventory["sha256"]},
        "stages": initial_stages(timestamp),
        "operations": {"assembly": {"status": "pending", "updated_at": timestamp}},
        "created_at": timestamp,
        "updated_at": timestamp,
        "outputs": {"figure_svg": "figure.svg"},
        "events": [],
    }
    record_event(state, "job_initialized", subject=reference_name, message=f"mode={mode}")
    atomic_write_json(root / "source-inventory.json", source_inventory)
    atomic_write_json(root / "text-manifest.json", {"schema_version": 1, "source": reference_name, "items": []})
    save_job(root, state, inventory)
    print(f"Initialized pipeline job: {root}")
    print(f"Mode: {mode}")
    if canvas:
        print(f"Canvas: {canvas['width']} x {canvas['height']}")
    else:
        print("Canvas: unresolved (supply --width/--height before assembly)")
    return 0


def command_set_mode(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    state, inventory = load_job(root)
    current = state["mode"]
    target = args.mode
    if target == current:
        print(f"Mode unchanged: {current}")
        return 0
    order = {name: index for index, name in enumerate(EXECUTION_MODES)}
    if order[target] < order[current]:
        raise PipelineError(
            f"mode cannot be downgraded from {current!r} to {target!r}; start a new job if less traceability is desired"
        )
    state["mode"] = target
    if state["stages"]["qa"]["status"] == "completed":
        set_stage_status(state, "qa", "ready")
        invalidate_after(state, "qa")
    record_event(state, "mode_promoted", subject=target, message=f"from={current}")
    save_job(root, state, inventory)
    print(f"Mode: {current} -> {target}")
    return 0


def command_add_object(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    state, inventory = load_job(root)
    if not ID_RE.fullmatch(args.id):
        raise PipelineError("object id must start with a letter and contain only letters, digits, ., _, or -")
    if any(item.get("id") == args.id for item in inventory["objects"]):
        raise PipelineError(f"object id already exists: {args.id}")
    if args.tier == "A" and not args.reason:
        raise PipelineError("Tier A objects require --reason")
    canvas = inventory.get("canvas")
    if args.bbox and canvas:
        x, y, width, height = (float(value) for value in args.bbox)
        if x + width > float(canvas["width"]) or y + height > float(canvas["height"]):
            raise PipelineError("bbox extends outside the source canvas")
    object_dir = root / "objects" / args.id
    object_dir.mkdir(parents=True, exist_ok=False)
    timestamp = utc_now()
    item = {
        "id": args.id,
        "label": args.label or args.id,
        "tier": args.tier,
        "reason": args.reason,
        "carrier": args.carrier,
        "bbox": args.bbox,
        "z_index": args.z_index,
        "status": "pending",
        "attempts": 0,
        "candidate": f"objects/{args.id}/candidate.svg",
        "preview": f"objects/{args.id}/preview.png",
        "error": None,
        "updated_at": timestamp,
    }
    inventory["objects"].append(item)
    inventory["objects"].sort(key=lambda value: (value["z_index"], value["id"]))
    if state["stages"]["reconstruction"]["status"] != "running":
        set_stage_status(state, "reconstruction", "running")
    record_event(state, "object_added", subject=args.id)
    save_job(root, state, inventory)
    print(f"Added object {args.id!r}; fragment: {item['candidate']}")
    return 0


def command_import_ledger(args: argparse.Namespace) -> int:
    """Atomically seed an empty job from an instance-first decomposition ledger."""

    root = job_path(args.job_dir)
    state, inventory = load_job(root)
    if state.get("mode") != "audit":
        raise PipelineError("import-ledger is audit-mode only; standard mode reconstructs directly from the reference")
    if inventory["objects"]:
        raise PipelineError("import-ledger requires an empty object inventory")

    ledger_path = Path(args.ledger).expanduser().resolve()
    ledger = load_json(ledger_path)
    if not isinstance(ledger, dict) or ledger.get("schema_version") != 1:
        raise PipelineError("unsupported decomposition-ledger schema version")
    instances = ledger.get("instances")
    if not isinstance(instances, list) or not instances:
        raise PipelineError("decomposition ledger requires a non-empty instances array")

    canvas = inventory.get("canvas")
    seen_ids: set[str] = set()
    seen_component_ids: set[str] = set()
    prepared: list[dict[str, Any]] = []
    leaf_count = 0
    for index, raw in enumerate(instances):
        prefix = f"instances[{index}]"
        if not isinstance(raw, dict):
            raise PipelineError(f"{prefix} must be an object")
        object_id = raw.get("id")
        if not isinstance(object_id, str) or not ID_RE.fullmatch(object_id):
            raise PipelineError(f"{prefix}.id is invalid")
        if object_id in seen_ids:
            raise PipelineError(f"duplicate instance id: {object_id}")
        seen_ids.add(object_id)
        tier = raw.get("tier")
        carrier = raw.get("carrier")
        if tier not in TIERS:
            raise PipelineError(f"{prefix}.tier is invalid: {tier!r}")
        if carrier not in CARRIERS:
            raise PipelineError(f"{prefix}.carrier is invalid: {carrier!r}")
        bbox = raw.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise PipelineError(f"{prefix}.bbox must contain x,y,width,height")
        try:
            x, y, width, height = (float(value) for value in bbox)
        except (TypeError, ValueError) as exc:
            raise PipelineError(f"{prefix}.bbox must contain finite numbers") from exc
        if any(not math.isfinite(value) for value in (x, y, width, height)):
            raise PipelineError(f"{prefix}.bbox must contain finite numbers")
        if x < 0 or y < 0 or width <= 0 or height <= 0:
            raise PipelineError(f"{prefix}.bbox requires x/y >= 0 and positive width/height")
        if canvas and (
            x + width > float(canvas["width"]) or y + height > float(canvas["height"])
        ):
            raise PipelineError(f"{prefix}.bbox extends outside the source canvas")
        z_index = raw.get("z_index")
        if not isinstance(z_index, int):
            raise PipelineError(f"{prefix}.z_index must be an integer")

        components = raw.get("components")
        if components is None:
            leaf_count += 1
        else:
            if not isinstance(components, list) or not components:
                raise PipelineError(f"{prefix}.components must be a non-empty array")
            leaf_count += len(components)
            for component_index, component in enumerate(components):
                component_prefix = f"{prefix}.components[{component_index}]"
                if not isinstance(component, dict):
                    raise PipelineError(f"{component_prefix} must be an object")
                component_id = component.get("id")
                component_carrier = component.get("carrier")
                if not isinstance(component_id, str) or not ID_RE.fullmatch(component_id):
                    raise PipelineError(f"{component_prefix}.id is invalid")
                if component_id in seen_ids or component_id in seen_component_ids:
                    raise PipelineError(f"duplicate instance/component id: {component_id}")
                if component_carrier not in CARRIERS - {"multi-part", "repeated-master", "relation"}:
                    raise PipelineError(
                        f"{component_prefix}.carrier is invalid: {component_carrier!r}"
                    )
                seen_component_ids.add(component_id)

        reason = raw.get("reason") or (
            "independently inventoried observed instance" if tier == "A" else None
        )
        timestamp = utc_now()
        item = {
            "id": object_id,
            "label": raw.get("label") or object_id,
            "tier": tier,
            "reason": reason,
            "carrier": carrier,
            "bbox": [normalized_number(value) for value in (x, y, width, height)],
            "z_index": z_index,
            "context": raw.get("context"),
            "family": raw.get("family"),
            "review_number": raw.get("review_number"),
            "evidence_status": raw.get("evidence_status"),
            "mask": raw.get("mask"),
            "risk_flags": raw.get("risk_flags"),
            "components": components,
            "status": "pending",
            "attempts": 0,
            "candidate": f"objects/{object_id}/candidate.svg",
            "preview": f"objects/{object_id}/preview.png",
            "error": None,
            "updated_at": timestamp,
        }
        prepared.append(item)

    gate = ledger.get("gate")
    if isinstance(gate, dict):
        declared_instances = gate.get("observed_instance_count")
        declared_leaves = gate.get("leaf_editable_component_count")
        if declared_instances != len(prepared):
            raise PipelineError(
                f"declared observed_instance_count {declared_instances!r} differs from {len(prepared)}"
            )
        if declared_leaves != leaf_count:
            raise PipelineError(
                f"declared leaf_editable_component_count {declared_leaves!r} differs from {leaf_count}"
            )

    for item in prepared:
        (root / "objects" / item["id"]).mkdir(parents=True, exist_ok=False)
    inventory["objects"] = sorted(prepared, key=lambda value: (value["z_index"], value["id"]))
    inventory["import_provenance"] = {
        "kind": "decomposition-ledger-v1",
        "sha256": sha256_file(ledger_path),
        "imported_at": utc_now(),
        "observed_instance_count": len(prepared),
        "leaf_editable_component_count": leaf_count,
    }
    set_stage_status(state, "reconstruction", "running")
    record_event(
        state,
        "legacy_inventory_imported",
        subject=ledger_path.name,
        message=f"{len(prepared)} observed instances; {leaf_count} leaf editable components",
    )
    save_job(root, state, inventory)
    print(
        f"Imported {len(prepared)} observed instances and {leaf_count} leaf editable components; "
        "audit reconstruction is ready for evidence review"
    )
    return 0


def copy_candidate(source: Path, destination: Path) -> None:
    source = source.expanduser().resolve()
    if not source.is_file():
        raise PipelineError(f"candidate file does not exist: {source}")
    validate_candidate(source, destination.parent.name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source != destination.resolve():
        shutil.copy2(source, destination)


def update_reconstruction_stage(state: dict[str, Any], inventory: dict[str, Any]) -> None:
    objects = inventory["objects"]
    if not objects:
        set_stage_status(state, "reconstruction", "ready")
        return
    statuses = {item["status"] for item in objects}
    if statuses == {"completed"}:
        set_stage_status(state, "reconstruction", "completed")
        if state["stages"]["qa"]["status"] == "pending":
            set_stage_status(state, "qa", "ready")
    elif "failed" in statuses:
        set_stage_status(state, "reconstruction", "failed", "one or more objects failed")
    elif "running" in statuses or "completed" in statuses:
        set_stage_status(state, "reconstruction", "running")
    else:
        set_stage_status(state, "reconstruction", "ready")


def set_object_status(
    root: Path,
    object_id: str,
    status: str,
    *,
    candidate: Path | None = None,
    message: str | None = None,
) -> dict[str, Any]:
    if status not in OBJECT_STATUSES:
        raise PipelineError(f"invalid object status: {status!r}")
    state, inventory = load_job(root)
    item = find_object(inventory, object_id)
    previous = item["status"]
    if status == "completed":
        destination = resolve_job_member(root, item["candidate"], "candidate path")
        if candidate is not None:
            copy_candidate(candidate, destination)
        validate_candidate(destination, object_id)
    if status == "running" and previous != "running":
        item["attempts"] += 1
    item["status"] = status
    item["error"] = message if status == "failed" else None
    item["updated_at"] = utc_now()
    if status in {"pending", "running", "failed"} or previous == "completed":
        invalidate_after(state, "reconstruction")
        state.setdefault("operations", {}).setdefault("assembly", {}).update(
            {"status": "stale", "updated_at": utc_now()}
        )
    update_reconstruction_stage(state, inventory)
    record_event(state, f"object_{status}", subject=object_id, message=message)
    save_job(root, state, inventory)
    return {"id": object_id, "previous": previous, "status": status, "attempts": item["attempts"]}


def command_object(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    result = set_object_status(
        root,
        args.id,
        args.status,
        candidate=Path(args.candidate) if args.candidate else None,
        message=args.message,
    )
    print(
        f"Object {args.id!r}: {result['previous']} -> {result['status']} "
        f"(attempts={result['attempts']})"
    )
    return 0


def run_audit_evidence_gates(root: Path, inventory: dict[str, Any]) -> None:
    required_ids = {
        str(item["id"])
        for item in inventory.get("objects", [])
        if isinstance(item, dict) and str(item.get("tier", "")).upper() == "A"
    }
    if required_ids:
        evidence = root / "qa" / "geometry-evidence.json"
        if not evidence.is_file():
            raise PipelineError(
                "audit mode has Tier A objects but qa/geometry-evidence.json is missing"
            )
        try:
            _, report = load_geometry_evidence(evidence, required_ids=required_ids)
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            raise PipelineError(f"could not validate audit geometry evidence: {exc}") from exc
        atomic_write_json(root / "qa" / "geometry-evidence-report.json", report)
        if not report["passed"]:
            raise PipelineError(
                "audit geometry evidence failed: " + "; ".join(report["blockers"])
            )

    roi_required = any(
        isinstance(item, dict) and item.get("evidence_status") == "roi-mask-required"
        for item in inventory.get("objects", [])
    )
    if roi_required:
        review_check = root / "qa" / "roi-review" / "review-check.json"
        if not review_check.is_file():
            raise PipelineError(
                "audit inventory marks ROI-mask-required objects but ROI review has not been checked"
            )
        report = load_json(review_check)
        if not isinstance(report, dict) or report.get("status") != "pass":
            raise PipelineError("audit ROI review is not in pass state")


def run_required_review(root: Path, state: dict[str, Any]) -> None:
    policy = mode_policy(state["mode"])
    if not policy.requires_final_review:
        return
    receipt = root / "qa" / "final-review.json"
    if not receipt.is_file():
        raise PipelineError(
            f"{state['mode']} mode requires qa/final-review.json before completing QA"
        )
    try:
        document = load_json(receipt)
        if not isinstance(document, dict):
            raise PipelineError("qa/final-review.json must contain a JSON object")
        report = validate_review(document, root, expected_mode=state["mode"])
    except (OSError, UnicodeError, ValueError) as exc:
        raise PipelineError(f"could not validate final review: {exc}") from exc
    atomic_write_json(root / "qa" / "final-review-report.json", report)
    if not report["passed"]:
        raise PipelineError("final review failed: " + "; ".join(report["blockers"]))


def command_stage(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    state, inventory = load_job(root)
    if args.status in {"running", "completed"} and not previous_stages_completed(state, args.name):
        raise PipelineError(f"cannot {args.status} {args.name}: earlier stages are incomplete")
    if args.name == "reconstruction" and args.status == "completed":
        if not inventory["objects"]:
            raise PipelineError("reconstruction cannot complete without at least one reconstructed object")
        incomplete = [item["id"] for item in inventory["objects"] if item["status"] != "completed"]
        if incomplete:
            raise PipelineError("reconstruction has incomplete objects: " + ", ".join(incomplete))
    if args.name == "qa" and args.status == "completed":
        output_value = state.get("outputs", {}).get("figure_svg", "figure.svg")
        output_path = Path(output_value)
        if not output_path.is_absolute():
            output_path = resolve_job_member(root, output_value, "figure output path")
        if not output_path.is_file():
            raise PipelineError("assemble the current figure before completing QA")
        if mode_policy(state["mode"]).requires_audit_evidence:
            run_audit_evidence_gates(root, inventory)
        run_required_review(root, state)
    set_stage_status(state, args.name, args.status, args.message)
    if args.status == "completed":
        index = STAGE_ORDER.index(args.name)
        if index + 1 < len(STAGE_ORDER):
            next_name = STAGE_ORDER[index + 1]
            if state["stages"][next_name]["status"] == "pending":
                set_stage_status(state, next_name, "ready")
    record_event(state, f"stage_{args.status}", subject=args.name, message=args.message)
    save_job(root, state, inventory)
    print(f"Stage {args.name!r} -> {args.status}")
    return 0


def collect_ids(element: ET.Element) -> list[str]:
    return [value for node in element.iter() if (value := node.get("id"))]


def assemble_job(
    root: Path,
    *,
    output: Path | None = None,
    require_complete: bool = False,
    width: float | None = None,
    height: float | None = None,
) -> Path:
    """Assemble all completed fragments. Safe to call repeatedly during reconstruction."""
    state, inventory = load_job(root)
    objects = inventory["objects"]
    completed_objects = [item for item in objects if item["status"] == "completed"]
    incomplete = [item["id"] for item in objects if item["status"] != "completed"]
    if not completed_objects:
        raise PipelineError("no completed object fragments are available")
    if require_complete and incomplete:
        raise PipelineError("incomplete objects: " + ", ".join(incomplete))
    canvas = inventory.get("canvas")
    if not canvas:
        if width is None or height is None:
            raise PipelineError("canvas is unresolved; supply --width and --height")
        resolved_width, resolved_height = validated_dimensions(width, height)
        canvas = {
            "width": normalized_number(resolved_width),
            "height": normalized_number(resolved_height),
            "view_box": [0, 0, normalized_number(resolved_width), normalized_number(resolved_height)],
        }
        inventory["canvas"] = canvas
        source_inventory = load_json(root / "source-inventory.json")
        source_inventory["canvas"] = canvas
        atomic_write_json(root / "source-inventory.json", source_inventory)

    master = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "width": str(canvas["width"]),
            "height": str(canvas["height"]),
            "viewBox": " ".join(str(value) for value in canvas["view_box"]),
            "role": "img",
        },
    )
    title = ET.SubElement(master, f"{{{SVG_NS}}}title")
    title.text = f"Editable reconstruction: {state['job_id']}"
    merged_defs = ET.SubElement(master, f"{{{SVG_NS}}}defs")
    seen_ids: set[str] = set()
    for item in completed_objects:
        candidate = resolve_job_member(root, item["candidate"], "candidate path")
        group, defs = validate_candidate(candidate, item["id"])
        additions = list(defs) if defs is not None else []
        fragment_ids = collect_ids(group) + [value for node in additions for value in collect_ids(node)]
        duplicate = next((value for value in fragment_ids if value in seen_ids), None)
        if duplicate or len(fragment_ids) != len(set(fragment_ids)):
            raise PipelineError(f"duplicate SVG id while assembling {item['id']!r}: {duplicate or 'within fragment'}")
        seen_ids.update(fragment_ids)
        for definition in additions:
            merged_defs.append(definition)
        master.append(group)
    if not list(merged_defs):
        master.remove(merged_defs)
    report = inspect_svg_tree(master, allow_full_raster=False)
    if report["issues"]:
        raise PipelineError("assembled SVG failed validation: " + "; ".join(report["issues"]))

    output_path = output.resolve() if output is not None else root / "figure.svg"
    atomic_write_xml(output_path, master)
    try:
        recorded_output = str(output_path.relative_to(root))
    except ValueError:
        recorded_output = str(output_path)
    state.setdefault("outputs", {})["figure_svg"] = recorded_output
    operation = state.setdefault("operations", {}).setdefault("assembly", {})
    operation.update({
        "status": "partial" if incomplete else "complete",
        "updated_at": utc_now(),
        "object_count": len(completed_objects),
        "pending": incomplete,
    })
    if incomplete:
        if state["stages"]["reconstruction"]["status"] != "failed":
            set_stage_status(state, "reconstruction", "running")
        message = "partial assembly; pending: " + ", ".join(incomplete)
    else:
        update_reconstruction_stage(state, inventory)
        message = "complete assembly"
    record_event(state, "figure_assembled", subject=str(output_path), message=message)
    save_job(root, state, inventory)
    return output_path


def command_assemble(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    output = Path(args.output).expanduser().resolve() if args.output else None
    result = assemble_job(
        root,
        output=output,
        require_complete=args.require_complete,
        width=args.width,
        height=args.height,
    )
    _, inventory = load_job(root)
    completed_count = sum(item["status"] == "completed" for item in inventory["objects"])
    incomplete = [item["id"] for item in inventory["objects"] if item["status"] != "completed"]
    print(f"Assembled {completed_count} object(s): {result}")
    if incomplete:
        print("Partial output; pending objects: " + ", ".join(incomplete))
    return 0


def next_action(state: dict[str, Any], inventory: dict[str, Any]) -> str:
    failed = [item["id"] for item in inventory["objects"] if item["status"] == "failed"]
    if failed:
        return "retry failed object(s): " + ", ".join(failed)
    if not inventory["objects"]:
        return "identify the visible editable objects and start reconstructing them"
    pending = [item["id"] for item in inventory["objects"] if item["status"] != "completed"]
    if pending:
        return "reconstruct next object: " + pending[0]
    assembly = state.get("operations", {}).get("assembly", {}).get("status")
    if assembly != "complete":
        return "assemble the complete figure"
    if state["stages"]["qa"]["status"] != "completed":
        return "review the whole figure and complete QA"
    if state["stages"]["delivery"]["status"] != "completed":
        return "export/validate editable.svg and complete delivery"
    return "job complete"


def status_payload(root: Path, state: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    counts = {status: 0 for status in sorted(OBJECT_STATUSES)}
    for item in inventory["objects"]:
        counts[item["status"]] += 1
    return {
        "job": str(root),
        "job_id": state["job_id"],
        "mode": state["mode"],
        "updated_at": state["updated_at"],
        "stages": {name: state["stages"][name]["status"] for name in STAGE_ORDER},
        "assembly": state.get("operations", {}).get("assembly", {}).get("status", "pending"),
        "objects": {"total": len(inventory["objects"]), **counts},
        "next_action": next_action(state, inventory),
    }


def command_status(args: argparse.Namespace) -> int:
    root = job_path(args.job_dir)
    state, inventory = load_job(root)
    payload = status_payload(root, state, inventory)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    print(f"Job: {payload['job_id']} ({root})")
    print(f"Mode: {payload['mode']}")
    print("Stages:")
    for name, status in payload["stages"].items():
        print(f"  {name:14} {status}")
    print(f"Assembly: {payload['assembly']}")
    counts = payload["objects"]
    print(
        "Objects: "
        f"{counts['completed']}/{counts['total']} completed, "
        f"{counts['running']} running, {counts['failed']} failed"
    )
    print(f"Next: {payload['next_action']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Resumable editable-figure reconstruction pipeline")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="create a self-contained pipeline job")
    init.add_argument("source")
    init.add_argument("--job-dir", required=True)
    init.add_argument("--width", type=float)
    init.add_argument("--height", type=float)
    init.add_argument("--mode", choices=EXECUTION_MODES, default=DEFAULT_MODE)
    init.set_defaults(function=command_init)

    set_mode = subparsers.add_parser("set-mode", help="promote a job to a heavier execution mode")
    set_mode.add_argument("job_dir")
    set_mode.add_argument("mode", choices=EXECUTION_MODES)
    set_mode.set_defaults(function=command_set_mode)

    add = subparsers.add_parser("add-object", help="add one independently rebuildable object")
    add.add_argument("job_dir")
    add.add_argument("--id", required=True)
    add.add_argument("--label")
    add.add_argument("--tier", choices=sorted(TIERS), default="B")
    add.add_argument("--reason")
    add.add_argument("--carrier", choices=sorted(CARRIERS), required=True)
    add.add_argument("--bbox", type=parse_bbox)
    add.add_argument("--z-index", type=int, default=0)
    add.set_defaults(function=command_add_object)

    import_ledger = subparsers.add_parser(
        "import-ledger", help="seed an empty job from an instance-first decomposition ledger"
    )
    import_ledger.add_argument("job_dir")
    import_ledger.add_argument("ledger")
    import_ledger.set_defaults(function=command_import_ledger)

    object_command = subparsers.add_parser("object", help="checkpoint one object's state")
    object_command.add_argument("job_dir")
    object_command.add_argument("id")
    object_command.add_argument("--status", choices=sorted(OBJECT_STATUSES), required=True)
    object_command.add_argument("--candidate", help="candidate SVG to copy into the object directory")
    object_command.add_argument("--message")
    object_command.set_defaults(function=command_object)

    stage = subparsers.add_parser("stage", help="checkpoint a pipeline stage")
    stage.add_argument("job_dir")
    stage.add_argument("name", choices=STAGE_ORDER)
    stage.add_argument("--status", choices=("running", "completed", "failed"), required=True)
    stage.add_argument("--message")
    stage.set_defaults(function=command_stage)

    assemble = subparsers.add_parser("assemble", help="merge completed object fragments")
    assemble.add_argument("job_dir")
    assemble.add_argument("--output")
    assemble.add_argument("--require-complete", action="store_true")
    assemble.add_argument("--width", type=float)
    assemble.add_argument("--height", type=float)
    assemble.set_defaults(function=command_assemble)

    status = subparsers.add_parser("status", help="show progress and the next resumable action")
    status.add_argument("job_dir")
    status.add_argument("--json", action="store_true")
    status.set_defaults(function=command_status)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.function(args)
    except PipelineError as exc:
        print(f"Pipeline error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
