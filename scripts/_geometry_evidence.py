from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from pathlib import Path
from typing import Any, Iterable


ALLOWED_GEOMETRY_SOURCES = {
    "contour",
    "centerline",
    "landmarks",
    "primitive-fit",
    "components",
    "master-instance",
    "text-layout",
    "raster-placement",
}
ALLOWED_COMPONENT_CARRIERS = {
    "stroke-centerline",
    "filled-silhouette",
    "outlined-silhouette",
    "native-primitive",
    "editable-text",
    "composite",
    "local-raster",
}
ALLOWED_REFERENCE_ARTIFACT_ROLES = {
    "reference-crop",
    "reference-mask",
    "reference-contour",
    "reference-centerline",
    "landmark-overlay",
    "primitive-fit",
    "text-layout",
    "relation-overlay",
}
ALLOWED_AUDIT_ARTIFACT_ROLES = {
    "reference-crop",
    "reference-mask",
    "candidate-render",
    "edge-overlay",
    "silhouette-overlay",
    "audit-board",
}
ALLOWED_FEATURE_KINDS = {
    "point",
    "bbox",
    "segment",
    "polyline",
    "angle",
    "distance",
    "count",
}
ALLOWED_AUDIT_FEATURE_KINDS = {"point", "bbox", "segment", "polyline"}
CARRIER_GEOMETRY_SOURCES = {
    "stroke-centerline": {"centerline", "landmarks"},
    "filled-silhouette": {"contour", "landmarks"},
    "outlined-silhouette": {"contour", "centerline", "landmarks"},
    "native-primitive": {"primitive-fit", "landmarks"},
    "editable-text": {"text-layout", "landmarks"},
    "multi-part": {"components"},
    "repeated-master": {"master-instance"},
    "composite": {"components", "contour", "landmarks"},
    "local-raster": {"raster-placement"},
    "relation": {"centerline", "landmarks", "components"},
}

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def nonempty_text(value: Any, minimum: int = 1) -> bool:
    return isinstance(value, str) and len(value.strip()) >= minimum


def as_string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str) and item.strip()]
    return []


def resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base_dir / path


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(32)
        if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
            return struct.unpack(">II", header[16:24])
        if header[:6] in {b"GIF87a", b"GIF89a"} and len(header) >= 10:
            return struct.unpack("<HH", header[6:10])
        if header.startswith(b"\xff\xd8"):
            handle.seek(2)
            sof_markers = {
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            }
            while True:
                byte = handle.read(1)
                if not byte:
                    break
                if byte != b"\xff":
                    continue
                while byte == b"\xff":
                    byte = handle.read(1)
                if not byte:
                    break
                marker = byte[0]
                if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
                    continue
                length_data = handle.read(2)
                if len(length_data) != 2:
                    break
                segment_length = struct.unpack(">H", length_data)[0]
                if segment_length < 2:
                    break
                if marker in sof_markers:
                    payload = handle.read(5)
                    if len(payload) != 5:
                        break
                    height, width = struct.unpack(">HH", payload[1:5])
                    return width, height
                handle.seek(segment_length - 2, 1)
    raise ValueError("unsupported or unreadable raster format; use PNG, JPEG, or GIF")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _number_list(value: Any, length: int | None = None) -> bool:
    if not isinstance(value, list) or not all(_is_number(item) for item in value):
        return False
    return length is None or len(value) == length


def _valid_roi(value: Any, canvas: tuple[float, float] | None = None) -> bool:
    if not _number_list(value, 4):
        return False
    x, y, width, height = (float(item) for item in value)
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        return False
    if canvas is not None and (x + width > canvas[0] or y + height > canvas[1]):
        return False
    return True


def _point_inside(value: list[Any], bounds: tuple[float, float, float, float]) -> bool:
    x, y = (float(item) for item in value)
    left, top, right, bottom = bounds
    return left <= x <= right and top <= y <= bottom


def _validate_feature_value(
    kind: str,
    value: Any,
    bounds: tuple[float, float, float, float] | None,
) -> bool:
    if kind == "point":
        return _number_list(value, 2) and (bounds is None or _point_inside(value, bounds))
    if kind == "bbox":
        if not _valid_roi(value):
            return False
        if bounds is None:
            return True
        x, y, width, height = (float(item) for item in value)
        return _point_inside([x, y], bounds) and _point_inside([x + width, y + height], bounds)
    if kind == "segment":
        return (
            _number_list(value, 4)
            and (
                bounds is None
                or (
                    _point_inside(value[:2], bounds)
                    and _point_inside(value[2:], bounds)
                )
            )
        )
    if kind == "polyline":
        return (
            isinstance(value, list)
            and len(value) >= 2
            and all(
                _number_list(point, 2)
                and (bounds is None or _point_inside(point, bounds))
                for point in value
            )
        )
    if kind in {"angle", "distance", "count"}:
        return _is_number(value)
    return False


def _validate_artifacts(
    value: Any,
    base_dir: Path,
    prefix: str,
    allowed_roles: set[str],
) -> tuple[set[str], set[str], list[str]]:
    issues: list[str] = []
    artifact_ids: set[str] = set()
    roles: set[str] = set()
    if not isinstance(value, list) or not value:
        return artifact_ids, roles, [f"{prefix} must be a non-empty list"]
    for index, artifact in enumerate(value):
        item_prefix = f"{prefix}[{index}]"
        if not isinstance(artifact, dict):
            issues.append(f"{item_prefix} must be an object")
            continue
        artifact_id = artifact.get("id")
        if not nonempty_text(artifact_id):
            issues.append(f"{item_prefix}.id must be non-empty")
        elif artifact_id in artifact_ids:
            issues.append(f"{item_prefix}.id is duplicated: {artifact_id}")
        else:
            artifact_ids.add(artifact_id)
        role = artifact.get("role")
        if role not in allowed_roles:
            issues.append(
                f"{item_prefix}.role must be one of " + ", ".join(sorted(allowed_roles))
            )
        else:
            roles.add(role)
        path_value = artifact.get("path")
        if not nonempty_text(path_value):
            issues.append(f"{item_prefix}.path must be non-empty")
        else:
            artifact_path = resolve_path(path_value, base_dir)
            if not artifact_path.is_file():
                issues.append(f"{item_prefix}.path does not exist: {artifact_path}")
    return artifact_ids, roles, issues


def _validate_features(
    value: Any,
    prefix: str,
    artifact_ids: set[str],
    bounds: tuple[float, float, float, float],
    *,
    minimum: int,
    maximum: int = 8,
) -> list[str]:
    issues: list[str] = []
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        return [f"{prefix} must contain {minimum}-{maximum} reference-derived features"]
    names: set[str] = set()
    for index, feature in enumerate(value):
        item_prefix = f"{prefix}[{index}]"
        if not isinstance(feature, dict):
            issues.append(f"{item_prefix} must be an object")
            continue
        name = feature.get("name")
        if not nonempty_text(name):
            issues.append(f"{item_prefix}.name must be non-empty")
        elif name in names:
            issues.append(f"{item_prefix}.name is duplicated: {name}")
        else:
            names.add(name)
        kind = feature.get("kind")
        if kind not in ALLOWED_FEATURE_KINDS:
            issues.append(
                f"{item_prefix}.kind must be one of "
                + ", ".join(sorted(ALLOWED_FEATURE_KINDS))
            )
        elif not _validate_feature_value(kind, feature.get("reference"), bounds):
            issues.append(f"{item_prefix}.reference is invalid or outside the ROI")
        artifact_id = feature.get("artifact")
        if artifact_id not in artifact_ids:
            issues.append(f"{item_prefix}.artifact must name a declared source artifact")
    return issues


def _object_bounds(roi: list[Any]) -> tuple[float, float, float, float]:
    x, y, width, height = (float(item) for item in roi)
    return x, y, x + width, y + height


def validate_geometry_document(
    document: Any,
    base_dir: Path,
    *,
    required_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    results: list[dict[str, Any]] = []

    if not isinstance(document, dict):
        return {
            "passed": False,
            "checked": 0,
            "objects": [],
            "blockers": ["geometry evidence root must be a JSON object"],
            "warnings": [],
        }

    if document.get("version") != 1:
        blockers.append("geometry evidence version must be 1")

    canvas_value = document.get("canvas")
    canvas: tuple[float, float] | None = None
    if not _number_list(canvas_value, 2) or any(float(item) <= 0 for item in canvas_value or []):
        blockers.append("canvas must be [width, height] with positive numbers")
    else:
        canvas = (float(canvas_value[0]), float(canvas_value[1]))

    reference_value = document.get("reference")
    reference_path: Path | None = None
    if not nonempty_text(reference_value):
        blockers.append("reference must point to the exact raster used for reconstruction")
    else:
        reference_path = resolve_path(reference_value, base_dir)
        if not reference_path.is_file():
            blockers.append(f"reference does not exist: {reference_path}")

    expected_hash = document.get("reference_sha256")
    if not isinstance(expected_hash, str) or not _SHA256_RE.fullmatch(expected_hash):
        blockers.append("reference_sha256 must be a 64-character SHA-256 digest")
    elif reference_path is not None and reference_path.is_file():
        actual_hash = file_sha256(reference_path)
        if actual_hash.lower() != expected_hash.lower():
            blockers.append(
                "reference_sha256 does not match the reference file: "
                f"expected {expected_hash.lower()}, actual {actual_hash}"
            )

    if reference_path is not None and reference_path.is_file() and canvas is not None:
        try:
            actual_size = image_dimensions(reference_path)
            if actual_size != (round(canvas[0]), round(canvas[1])):
                blockers.append(
                    f"canvas does not match reference dimensions: declared={canvas_value}, actual={list(actual_size)}"
                )
        except (OSError, ValueError, struct.error) as exc:
            blockers.append(f"reference image dimensions are unreadable: {exc}")

    objects = document.get("objects")
    if not isinstance(objects, list) or not objects:
        blockers.append("objects must be a non-empty list")
        objects = []

    object_ids: set[str] = set()
    for index, item in enumerate(objects):
        prefix = f"objects[{index}]"
        issues: list[str] = []
        if not isinstance(item, dict):
            blockers.append(f"{prefix} must be an object")
            continue
        object_id = item.get("id")
        label = object_id if nonempty_text(object_id) else prefix
        if not nonempty_text(object_id):
            issues.append("id must be non-empty")
        elif object_id in object_ids:
            issues.append(f"duplicate object id: {object_id}")
        else:
            object_ids.add(object_id)

        roi = item.get("roi")
        if not _valid_roi(roi, canvas):
            issues.append("roi must be [x, y, width, height] inside the reference canvas")
            bounds = (0.0, 0.0, canvas[0], canvas[1]) if canvas else (0.0, 0.0, 0.0, 0.0)
        else:
            bounds = _object_bounds(roi)

        svg_ids = as_string_list(item.get("svg_ids"))
        if not svg_ids:
            issues.append("svg_ids must name the planned owning SVG object(s)")

        geometry_source = item.get("geometry_source")
        if geometry_source not in ALLOWED_GEOMETRY_SOURCES:
            issues.append(
                "geometry_source must be one of "
                + ", ".join(sorted(ALLOWED_GEOMETRY_SOURCES))
            )

        artifact_ids, _, artifact_issues = _validate_artifacts(
            item.get("source_artifacts"),
            base_dir,
            f"{prefix}.source_artifacts",
            ALLOWED_REFERENCE_ARTIFACT_ROLES,
        )
        issues.extend(artifact_issues)
        issues.extend(
            _validate_features(
                item.get("features"),
                f"{prefix}.features",
                artifact_ids,
                bounds,
                minimum=3,
            )
        )

        components = item.get("components")
        if geometry_source == "components":
            if not isinstance(components, list) or len(components) < 2:
                issues.append("components geometry requires at least two component records")
            else:
                component_ids: set[str] = set()
                for component_index, component in enumerate(components):
                    component_prefix = f"{prefix}.components[{component_index}]"
                    if not isinstance(component, dict):
                        issues.append(f"{component_prefix} must be an object")
                        continue
                    component_id = component.get("id")
                    if not nonempty_text(component_id):
                        issues.append(f"{component_prefix}.id must be non-empty")
                    elif component_id in component_ids:
                        issues.append(f"{component_prefix}.id is duplicated: {component_id}")
                    else:
                        component_ids.add(component_id)
                    carrier = component.get("carrier")
                    if carrier not in ALLOWED_COMPONENT_CARRIERS:
                        issues.append(
                            f"{component_prefix}.carrier must be a non-aggregate carrier"
                        )
                    component_source = component.get("geometry_source")
                    if component_source not in ALLOWED_GEOMETRY_SOURCES - {"components", "master-instance"}:
                        issues.append(f"{component_prefix}.geometry_source must be component-level")
                    elif carrier in CARRIER_GEOMETRY_SOURCES and component_source not in CARRIER_GEOMETRY_SOURCES[carrier]:
                        issues.append(
                            f"{component_prefix}.geometry_source {component_source!r} is incompatible with carrier {carrier!r}"
                        )
                    if not as_string_list(component.get("svg_ids")):
                        issues.append(f"{component_prefix}.svg_ids must be non-empty")
                    component_artifacts, _, component_artifact_issues = _validate_artifacts(
                        component.get("source_artifacts"),
                        base_dir,
                        f"{component_prefix}.source_artifacts",
                        ALLOWED_REFERENCE_ARTIFACT_ROLES,
                    )
                    issues.extend(component_artifact_issues)
                    issues.extend(
                        _validate_features(
                            component.get("features"),
                            f"{component_prefix}.features",
                            component_artifacts,
                            bounds,
                            minimum=1,
                        )
                    )
                    component_features = component.get("features")
                    if isinstance(component_features, list) and not any(
                        isinstance(feature, dict)
                        and feature.get("kind") in ALLOWED_AUDIT_FEATURE_KINDS
                        for feature in component_features
                    ):
                        issues.append(
                            f"{component_prefix}.features needs at least one point/bbox/segment/polyline for final comparison"
                        )
        elif components is not None:
            issues.append("components are only valid when geometry_source is 'components'")

        master = item.get("master")
        if geometry_source == "master-instance":
            if not isinstance(master, dict):
                issues.append("master-instance geometry requires a master object")
            else:
                master_svg_id = master.get("master_svg_id")
                source_instance = master.get("source_instance_svg_id")
                instances = master.get("instances")
                if not nonempty_text(master_svg_id):
                    issues.append(f"{prefix}.master.master_svg_id must be non-empty")
                if not nonempty_text(source_instance):
                    issues.append(f"{prefix}.master.source_instance_svg_id must be non-empty")
                instance_ids: set[str] = set()
                if not isinstance(instances, list) or len(instances) < 2:
                    issues.append(f"{prefix}.master.instances must contain at least two instances")
                else:
                    for instance_index, instance in enumerate(instances):
                        instance_prefix = f"{prefix}.master.instances[{instance_index}]"
                        if not isinstance(instance, dict):
                            issues.append(f"{instance_prefix} must be an object")
                            continue
                        instance_id = instance.get("svg_id")
                        if not nonempty_text(instance_id):
                            issues.append(f"{instance_prefix}.svg_id must be non-empty")
                        elif instance_id in instance_ids:
                            issues.append(f"{instance_prefix}.svg_id is duplicated: {instance_id}")
                        else:
                            instance_ids.add(instance_id)
                        if not _valid_roi(instance.get("roi"), canvas):
                            issues.append(f"{instance_prefix}.roi must be inside the reference canvas")
                        _, _, instance_artifact_issues = _validate_artifacts(
                            instance.get("source_artifacts"),
                            base_dir,
                            f"{instance_prefix}.source_artifacts",
                            ALLOWED_REFERENCE_ARTIFACT_ROLES,
                        )
                        issues.extend(instance_artifact_issues)
                if nonempty_text(source_instance) and source_instance not in instance_ids:
                    issues.append(
                        f"{prefix}.master.source_instance_svg_id must name one declared instance"
                    )
        elif master is not None:
            issues.append("master is only valid when geometry_source is 'master-instance'")

        comparable_feature_count = 0
        expectation_ids: list[str] = []
        if isinstance(item.get("features"), list):
            for feature in item["features"]:
                if (
                    isinstance(feature, dict)
                    and nonempty_text(feature.get("name"))
                    and feature.get("kind") in ALLOWED_AUDIT_FEATURE_KINDS
                ):
                    comparable_feature_count += 1
                    expectation_ids.append(feature["name"])
        if isinstance(components, list):
            for component in components:
                if not isinstance(component, dict) or not nonempty_text(component.get("id")):
                    continue
                for feature in component.get("features", []):
                    if (
                        isinstance(feature, dict)
                        and nonempty_text(feature.get("name"))
                        and feature.get("kind") in ALLOWED_AUDIT_FEATURE_KINDS
                    ):
                        comparable_feature_count += 1
                        expectation_ids.append(f"{component['id']}/{feature['name']}")
        if isinstance(master, dict) and isinstance(master.get("instances"), list):
            for instance in master["instances"]:
                if (
                    isinstance(instance, dict)
                    and nonempty_text(instance.get("svg_id"))
                    and _valid_roi(instance.get("roi"), canvas)
                ):
                    comparable_feature_count += 1
                    expectation_ids.append(f"instance/{instance['svg_id']}/frame")
        if comparable_feature_count < 3:
            issues.append(
                "geometry evidence needs at least three point/bbox/segment/polyline comparisons across the object, components, or master instances"
            )
        if comparable_feature_count > 64:
            issues.append(
                "geometry evidence cannot declare more than 64 final-comparison features"
            )
        if len(expectation_ids) != len(set(expectation_ids)):
            issues.append(
                "audit-compatible geometry evidence feature identifiers must be unique"
            )

        result = {
            "id": label,
            "geometry_source": geometry_source,
            "svg_ids": svg_ids,
            "passed": not issues,
            "issues": issues,
        }
        results.append(result)
        blockers.extend(f"geometry evidence {label!r}: {issue}" for issue in issues)

    required = {item for item in (required_ids or []) if isinstance(item, str) and item}
    for missing_id in sorted(required - object_ids):
        blockers.append(f"Tier A item {missing_id!r} has no geometry evidence")

    return {
        "passed": not blockers,
        "checked": len(results),
        "reference": str(reference_path) if reference_path else reference_value,
        "canvas": list(canvas) if canvas else canvas_value,
        "objects": results,
        "blockers": blockers,
        "warnings": warnings,
    }


def geometry_object_index(document: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(document, dict) or not isinstance(document.get("objects"), list):
        return {}
    return {
        item["id"]: item
        for item in document["objects"]
        if isinstance(item, dict) and nonempty_text(item.get("id"))
    }


def landmark_expectations(evidence: Any) -> dict[str, dict[str, Any]]:
    expected: dict[str, dict[str, Any]] = {}
    if not isinstance(evidence, dict):
        return expected
    for feature in evidence.get("features", []):
        if (
            isinstance(feature, dict)
            and nonempty_text(feature.get("name"))
            and feature.get("kind") in ALLOWED_AUDIT_FEATURE_KINDS
        ):
            expected[feature["name"]] = {
                "kind": feature["kind"],
                "reference": feature.get("reference"),
            }
    for component in evidence.get("components", []):
        if not isinstance(component, dict) or not nonempty_text(component.get("id")):
            continue
        for feature in component.get("features", []):
            if (
                isinstance(feature, dict)
                and nonempty_text(feature.get("name"))
                and feature.get("kind") in ALLOWED_AUDIT_FEATURE_KINDS
            ):
                key = f"{component['id']}/{feature['name']}"
                expected[key] = {
                    "kind": feature["kind"],
                    "reference": feature.get("reference"),
                }
    master = evidence.get("master")
    if isinstance(master, dict):
        for instance in master.get("instances", []):
            if (
                isinstance(instance, dict)
                and nonempty_text(instance.get("svg_id"))
                and _valid_roi(instance.get("roi"))
            ):
                expected[f"instance/{instance['svg_id']}/frame"] = {
                    "kind": "bbox",
                    "reference": instance["roi"],
                }
    return expected


def validate_evidence_against_coverage(
    document: Any,
    coverage: Iterable[Any],
) -> dict[str, Any]:
    blockers: list[str] = []
    results: list[dict[str, Any]] = []
    evidence_objects = geometry_object_index(document)

    for index, raw_entry in enumerate(coverage):
        if not isinstance(raw_entry, dict):
            continue
        if str(raw_entry.get("tier", "")).strip().upper() != "A":
            continue
        object_id = raw_entry.get("id")
        if not nonempty_text(object_id):
            continue
        issues: list[str] = []
        evidence = evidence_objects.get(object_id)
        representation = raw_entry.get("representation")
        if evidence is None:
            issues.append("missing geometry evidence object")
        if not isinstance(representation, dict):
            issues.append("missing representation contract")
        if evidence is not None and isinstance(representation, dict):
            carrier = representation.get("carrier")
            source = evidence.get("geometry_source")
            if carrier in CARRIER_GEOMETRY_SOURCES and source not in CARRIER_GEOMETRY_SOURCES[carrier]:
                issues.append(
                    f"geometry_source {source!r} is incompatible with carrier {carrier!r}"
                )
            representation_ids = set(as_string_list(representation.get("svg_ids")))
            evidence_ids = set(as_string_list(evidence.get("svg_ids")))
            if representation_ids != evidence_ids:
                issues.append(
                    "geometry evidence svg_ids must exactly match the representation contract"
                )

            if carrier in {"multi-part", "relation", "composite"} and source == "components":
                representation_components = representation.get("components")
                evidence_components = evidence.get("components")
                if not isinstance(representation_components, list):
                    issues.append("aggregate representation needs component contracts")
                elif not isinstance(evidence_components, list):
                    issues.append("aggregate geometry evidence needs component records")
                else:
                    rep_index = {
                        item.get("id"): item
                        for item in representation_components
                        if isinstance(item, dict) and nonempty_text(item.get("id"))
                    }
                    evidence_index = {
                        item.get("id"): item
                        for item in evidence_components
                        if isinstance(item, dict) and nonempty_text(item.get("id"))
                    }
                    if set(rep_index) != set(evidence_index):
                        issues.append(
                            "geometry evidence component ids must match representation components"
                        )
                    for component_id in sorted(set(rep_index) & set(evidence_index)):
                        rep_component = rep_index[component_id]
                        evidence_component = evidence_index[component_id]
                        if rep_component.get("carrier") != evidence_component.get("carrier"):
                            issues.append(
                                f"component {component_id!r} carrier differs between evidence and representation"
                            )
                        if set(as_string_list(rep_component.get("svg_ids"))) != set(
                            as_string_list(evidence_component.get("svg_ids"))
                        ):
                            issues.append(
                                f"component {component_id!r} svg_ids differ between evidence and representation"
                            )

            if carrier == "repeated-master" and source == "master-instance":
                master = evidence.get("master")
                if not isinstance(master, dict):
                    issues.append("repeated-master geometry evidence needs master details")
                else:
                    if representation.get("master_svg_id") != master.get("master_svg_id"):
                        issues.append("master_svg_id differs between evidence and representation")
                    if representation.get("source_instance_svg_id") != master.get(
                        "source_instance_svg_id"
                    ):
                        issues.append(
                            "source_instance_svg_id differs between evidence and representation"
                        )
                    rep_instances = set(as_string_list(representation.get("instance_svg_ids")))
                    evidence_instances = {
                        item.get("svg_id")
                        for item in master.get("instances", [])
                        if isinstance(item, dict) and nonempty_text(item.get("svg_id"))
                    }
                    if rep_instances != evidence_instances:
                        issues.append(
                            "instance_svg_ids differ between evidence and representation"
                        )

        results.append({"id": object_id, "passed": not issues, "issues": issues})
        blockers.extend(f"geometry/coverage {object_id!r}: {issue}" for issue in issues)

    return {"passed": not blockers, "checked": len(results), "objects": results, "blockers": blockers}


def _audit_delta(kind: str, reference: Any, candidate: Any) -> float | None:
    if kind == "point" and _number_list(reference, 2) and _number_list(candidate, 2):
        return math.dist([float(item) for item in reference], [float(item) for item in candidate])
    if kind == "bbox" and _number_list(reference, 4) and _number_list(candidate, 4):
        return max(abs(float(left) - float(right)) for left, right in zip(reference, candidate))
    if kind == "segment" and _number_list(reference, 4) and _number_list(candidate, 4):
        return max(
            math.dist([float(reference[0]), float(reference[1])], [float(candidate[0]), float(candidate[1])]),
            math.dist([float(reference[2]), float(reference[3])], [float(candidate[2]), float(candidate[3])]),
        )
    if (
        kind == "polyline"
        and isinstance(reference, list)
        and isinstance(candidate, list)
        and len(reference) == len(candidate)
        and len(reference) >= 2
        and all(_number_list(point, 2) for point in reference + candidate)
    ):
        return max(
            math.dist([float(item) for item in left], [float(item) for item in right])
            for left, right in zip(reference, candidate)
        )
    return None


def validate_landmark_audit(
    document: Any,
    base_dir: Path,
    label: str,
    *,
    expected_features: dict[str, dict[str, Any]] | None = None,
    expected_roi: list[Any] | None = None,
) -> dict[str, Any]:
    blockers: list[str] = []
    if not isinstance(document, dict):
        return {"passed": False, "blockers": [f"{label} must be a JSON object"]}
    roi = document.get("roi")
    if not _valid_roi(roi):
        blockers.append(f"{label}.roi must be [x, y, width, height]")
        bounds = (0.0, 0.0, 0.0, 0.0)
        tolerance_cap = 0.0
    else:
        bounds = _object_bounds(roi)
        tolerance_cap = max(3.0, 0.05 * max(float(roi[2]), float(roi[3])))
        if expected_roi is not None and roi != expected_roi:
            blockers.append(f"{label}.roi must exactly match its pre-draft geometry evidence")

    _, roles, artifact_issues = _validate_artifacts(
        document.get("source_artifacts"),
        base_dir,
        f"{label}.source_artifacts",
        ALLOWED_AUDIT_ARTIFACT_ROLES,
    )
    blockers.extend(artifact_issues)
    if not roles.intersection({"reference-crop", "reference-mask"}):
        blockers.append(f"{label} needs a reference-crop or reference-mask artifact")
    if "candidate-render" not in roles:
        blockers.append(f"{label} needs a candidate-render artifact")
    if not roles.intersection({"edge-overlay", "silhouette-overlay", "audit-board"}):
        blockers.append(f"{label} needs an overlay or audit-board artifact")

    features = document.get("features")
    if not isinstance(features, list) or not 3 <= len(features) <= 64:
        blockers.append(f"{label}.features must contain 3-64 measured comparisons")
        features = []
    names: set[str] = set()
    evidence_feature_ids: set[str] = set()
    measured: list[dict[str, Any]] = []
    for index, feature in enumerate(features):
        prefix = f"{label}.features[{index}]"
        if not isinstance(feature, dict):
            blockers.append(f"{prefix} must be an object")
            continue
        name = feature.get("name")
        if not nonempty_text(name):
            blockers.append(f"{prefix}.name must be non-empty")
        elif name in names:
            blockers.append(f"{prefix}.name is duplicated: {name}")
        else:
            names.add(name)
        evidence_feature = feature.get("evidence_feature")
        if expected_features is not None:
            if not nonempty_text(evidence_feature):
                blockers.append(f"{prefix}.evidence_feature must name the pre-draft evidence feature")
            elif evidence_feature in evidence_feature_ids:
                blockers.append(
                    f"{prefix}.evidence_feature is duplicated: {evidence_feature}"
                )
            elif evidence_feature not in expected_features:
                blockers.append(
                    f"{prefix}.evidence_feature is not declared by geometry evidence: {evidence_feature}"
                )
            else:
                evidence_feature_ids.add(evidence_feature)
        kind = feature.get("kind")
        if kind not in ALLOWED_AUDIT_FEATURE_KINDS:
            blockers.append(
                f"{prefix}.kind must be one of "
                + ", ".join(sorted(ALLOWED_AUDIT_FEATURE_KINDS))
            )
            continue
        reference = feature.get("reference")
        candidate = feature.get("candidate")
        if (
            expected_features is not None
            and evidence_feature in expected_features
            and (
                kind != expected_features[evidence_feature].get("kind")
                or reference != expected_features[evidence_feature].get("reference")
            )
        ):
            blockers.append(
                f"{prefix} kind/reference must exactly match geometry evidence {evidence_feature!r}"
            )
        if not _validate_feature_value(kind, reference, bounds):
            blockers.append(f"{prefix}.reference is invalid or outside the ROI")
            continue
        if not _validate_feature_value(kind, candidate, bounds):
            blockers.append(f"{prefix}.candidate is invalid or outside the ROI")
            continue
        tolerance = feature.get("tolerance_px")
        if not _is_number(tolerance) or float(tolerance) <= 0:
            blockers.append(f"{prefix}.tolerance_px must be positive")
            continue
        if float(tolerance) > tolerance_cap:
            blockers.append(
                f"{prefix}.tolerance_px {tolerance} exceeds the ROI cap {tolerance_cap:.3f}"
            )
        delta = _audit_delta(kind, reference, candidate)
        if delta is None:
            blockers.append(f"{prefix} reference and candidate shapes are incompatible")
            continue
        if delta > float(tolerance):
            blockers.append(
                f"{prefix} delta {delta:.3f}px exceeds tolerance {float(tolerance):.3f}px"
            )
        measured.append({"name": name, "kind": kind, "delta_px": delta, "tolerance_px": tolerance})

    if expected_features is not None:
        for missing_feature in sorted(set(expected_features) - evidence_feature_ids):
            blockers.append(
                f"{label} is missing measured geometry-evidence feature: {missing_feature}"
            )

    if document.get("status") != "pass":
        blockers.append(f"{label}.status must be 'pass'")
    return {
        "passed": not blockers,
        "roi": roi,
        "tolerance_cap_px": tolerance_cap,
        "features": measured,
        "blockers": blockers,
    }


def load_geometry_evidence(
    path: Path,
    *,
    required_ids: Iterable[str] | None = None,
) -> tuple[Any, dict[str, Any]]:
    document = load_json(path)
    return document, validate_geometry_document(
        document,
        path.parent,
        required_ids=required_ids,
    )
