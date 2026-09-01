from __future__ import annotations

import codecs
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from _domain import CARRIERS, COMPONENT_CARRIERS, RELATION_ROUTE_CARRIERS


DRAWABLE_TAGS = {
    "path",
    "line",
    "polyline",
    "polygon",
    "rect",
    "circle",
    "ellipse",
    "text",
    "image",
    "use",
}
CENTERLINE_TAGS = {"path", "line", "polyline"}
PRIMITIVE_TAGS = {"rect", "circle", "ellipse", "line", "polyline", "polygon"}
SILHOUETTE_TAGS = {"path", "polygon", "rect", "circle", "ellipse"}
ALLOWED_MARKER_MODES = {"none", "start", "end", "both", "any"}
ALLOWED_DASH_MODES = {"solid", "dashed", "mixed"}
ALLOWED_COMPONENT_CARRIERS = COMPONENT_CARRIERS
ALLOWED_RELATION_ROUTE_CARRIERS = RELATION_ROUTE_CARRIERS

_URL_REF_RE = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)", re.I)
_ANY_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.I | re.S)
_NUMBER_RE = re.compile(r"^[\s]*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")
_WINDOWS_ABSOLUTE_RE = re.compile(r"^[A-Za-z]:[\\/]")
_SAFE_DATA_IMAGE_PREFIXES = (
    "data:image/bmp;base64,",
    "data:image/gif;base64,",
    "data:image/jpeg;base64,",
    "data:image/png;base64,",
    "data:image/tiff;base64,",
    "data:image/webp;base64,",
)
_PROHIBITED_ELEMENTS = {"foreignobject", "script"}


def _resource_issue(value: str, *, allow_embedded_raster: bool) -> str | None:
    reference = value.strip().strip("'\"")
    if not reference or reference.startswith("#"):
        return None

    lowered = reference.lower()
    if lowered.startswith("data:"):
        if allow_embedded_raster and lowered.startswith(_SAFE_DATA_IMAGE_PREFIXES):
            return None
        return "non-raster or unsupported data URI"
    if lowered.startswith("//"):
        return "protocol-relative external resource"
    if _WINDOWS_ABSOLUTE_RE.match(reference):
        return "absolute local resource"

    try:
        parsed = urlsplit(reference.replace("\\", "/"))
    except ValueError:
        return "malformed resource URI"
    if parsed.scheme:
        return f"external URI scheme {parsed.scheme!r}"

    path = parsed.path
    path_parts = [part for part in path.split("/") if part not in {"", "."}]
    if path.startswith("/") or ".." in path_parts:
        return "absolute or parent-traversing local resource"
    return "non-fragment external resource"


def svg_security_issues(root: ET.Element) -> list[str]:
    """Return active-content and external-resource issues for an SVG tree.

    Embedded raster data is allowed because the skill supports honest,
    replaceable local raster components. Active content, network URLs, local
    file references, linked SVGs, and stylesheet imports are rejected.
    """

    issues: list[str] = []
    for element in root.iter():
        element_name = local_name(element).lower()
        element_id = element.get("id") or f"<{local_name(element)}>"
        if element_name in _PROHIBITED_ELEMENTS:
            issues.append(f"prohibited active-content element on {element_id}: {element_name}")

        for raw_name, raw_value in element.attrib.items():
            attribute_name = raw_name.rsplit("}", 1)[-1].lower()
            if attribute_name.startswith("on"):
                issues.append(f"event-handler attribute on {element_id}: {attribute_name}")
            if attribute_name == "href":
                reason = _resource_issue(
                    raw_value,
                    allow_embedded_raster=element_name == "image",
                )
                if reason:
                    issues.append(f"unsafe href on {element_id}: {reason}")
            for match in _ANY_URL_RE.finditer(raw_value):
                reason = _resource_issue(match.group(2), allow_embedded_raster=False)
                if reason:
                    issues.append(f"unsafe CSS URL on {element_id}: {reason}")
            if attribute_name == "style" and "@import" in raw_value.lower():
                issues.append(f"stylesheet import on {element_id}")

        if element_name == "style" and element.text:
            if "@import" in element.text.lower():
                issues.append(f"stylesheet import on {element_id}")
            for match in _ANY_URL_RE.finditer(element.text):
                reason = _resource_issue(match.group(2), allow_embedded_raster=False)
                if reason:
                    issues.append(f"unsafe stylesheet URL on {element_id}: {reason}")

    return list(dict.fromkeys(issues))


def assert_safe_svg(path: str | Path) -> tuple[ET.ElementTree, ET.Element]:
    tree, root = parse_svg(path)
    issues = svg_security_issues(root)
    if issues:
        raise ValueError("unsafe SVG: " + "; ".join(issues))
    return tree, root


def local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def parse_style(element: ET.Element) -> dict[str, str]:
    values: dict[str, str] = {}
    for declaration in (element.get("style") or "").split(";"):
        if ":" not in declaration:
            continue
        name, value = declaration.split(":", 1)
        name = name.strip().lower()
        if name:
            values[name] = value.strip()
    return values


def declared_property(element: ET.Element, name: str) -> str | None:
    style_value = parse_style(element).get(name)
    if style_value is not None:
        return style_value
    return element.get(name)


def effective_property(
    element: ET.Element,
    name: str,
    default: str | None = None,
    parents: dict[ET.Element, ET.Element] | None = None,
) -> str | None:
    parent_map = parents or {}
    current: ET.Element | None = element
    while current is not None:
        value = declared_property(current, name)
        if value is not None:
            return value.strip()
        current = parent_map.get(current)
    return default


def parse_number(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    match = _NUMBER_RE.match(value)
    if not match:
        return default
    try:
        return float(match.group(1))
    except ValueError:
        return default


def opacity_product(
    element: ET.Element, parents: dict[ET.Element, ET.Element] | None = None
) -> float:
    opacity = 1.0
    parent_map = parents or {}
    current: ET.Element | None = element
    while current is not None:
        declared = declared_property(current, "opacity")
        if declared is not None:
            opacity *= max(0.0, parse_number(declared, 1.0))
        current = parent_map.get(current)
    return opacity


def is_hidden(
    element: ET.Element, parents: dict[ET.Element, ET.Element] | None = None
) -> bool:
    parent_map = parents or {}
    current: ET.Element | None = element
    while current is not None:
        display = declared_property(current, "display")
        visibility = declared_property(current, "visibility")
        if display and display.strip().lower() == "none":
            return True
        if visibility and visibility.strip().lower() in {"hidden", "collapse"}:
            return True
        current = parent_map.get(current)
    return opacity_product(element, parent_map) <= 0.0


def paint_is_visible(value: str | None) -> bool:
    if value is None:
        return False
    normalized = value.strip().lower().replace(" ", "")
    if normalized in {"", "none", "transparent"}:
        return False
    if normalized.startswith("rgba(") and normalized.endswith(",0)"):
        return False
    if normalized.startswith("#") and len(normalized) in {5, 9} and normalized.endswith("00"):
        return False
    return True


def has_visible_stroke(
    element: ET.Element, parents: dict[ET.Element, ET.Element] | None = None
) -> bool:
    if local_name(element) not in DRAWABLE_TAGS or is_hidden(element, parents):
        return False
    stroke = effective_property(element, "stroke", "none", parents)
    stroke_width = parse_number(
        effective_property(element, "stroke-width", "1", parents), 1.0
    )
    stroke_opacity = parse_number(
        effective_property(element, "stroke-opacity", "1", parents), 1.0
    )
    return paint_is_visible(stroke) and stroke_width > 0 and stroke_opacity > 0


def has_visible_fill(
    element: ET.Element, parents: dict[ET.Element, ET.Element] | None = None
) -> bool:
    if local_name(element) not in SILHOUETTE_TAGS or is_hidden(element, parents):
        return False
    fill = effective_property(element, "fill", "black", parents)
    fill_opacity = parse_number(
        effective_property(element, "fill-opacity", "1", parents), 1.0
    )
    return paint_is_visible(fill) and fill_opacity > 0


def marker_value(
    element: ET.Element,
    position: str,
    parents: dict[ET.Element, ET.Element] | None = None,
) -> str | None:
    return effective_property(element, f"marker-{position}", "none", parents)


def has_marker(
    element: ET.Element,
    position: str | None = None,
    parents: dict[ET.Element, ET.Element] | None = None,
) -> bool:
    positions = (position,) if position else ("start", "mid", "end")
    return any(
        value is not None and value.strip().lower() != "none"
        for value in (marker_value(element, item, parents) for item in positions)
    )


def dash_mode(
    element: ET.Element, parents: dict[ET.Element, ET.Element] | None = None
) -> str:
    value = effective_property(element, "stroke-dasharray", "none", parents)
    if value is None:
        return "solid"
    normalized = value.strip().lower()
    if normalized in {"", "none"}:
        return "solid"
    numbers = [parse_number(part, 0.0) for part in re.split(r"[ ,]+", normalized) if part]
    return "dashed" if any(number > 0 for number in numbers) else "solid"


def graphics_under(element: ET.Element) -> list[ET.Element]:
    graphics: list[ET.Element] = []
    for candidate in element.iter():
        if local_name(candidate) in DRAWABLE_TAGS:
            graphics.append(candidate)
    return graphics


def _local_url_references(value: str | None) -> list[str]:
    if not value:
        return []
    return _URL_REF_RE.findall(value)


def _href_reference(element: ET.Element) -> str | None:
    href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href")
    if href and href.startswith("#"):
        return href[1:]
    return None


def _parse_viewbox(root: ET.Element) -> tuple[float, float, float, float] | None:
    value = root.get("viewBox")
    if not value:
        return None
    parts = [part for part in re.split(r"[ ,]+", value.strip()) if part]
    if len(parts) != 4:
        return None
    try:
        return tuple(float(part) for part in parts)  # type: ignore[return-value]
    except ValueError:
        return None


def _length_in_viewbox(value: str | None, total: float) -> float:
    if value is None:
        return 0.0
    stripped = value.strip()
    if stripped.endswith("%"):
        return total * parse_number(stripped[:-1], 0.0) / 100.0
    return parse_number(stripped, 0.0)


def inspect_svg_tree(
    root: ET.Element, *, allow_full_raster: bool = False
) -> dict[str, Any]:
    elements = list(root.iter())
    parents = {child: parent for parent in elements for child in parent}
    ids = [element.get("id") for element in elements if element.get("id")]
    id_map = {element.get("id"): element for element in elements if element.get("id")}
    issues: list[str] = svg_security_issues(root)
    unresolved_references: list[str] = []
    marker_owners: list[ET.Element] = []
    invisible_marker_owners: list[str] = []

    if len(ids) != len(set(ids)):
        issues.append("duplicate ids")
    if not root.get("viewBox"):
        issues.append("missing viewBox")
    elif _parse_viewbox(root) is None:
        issues.append("invalid viewBox")

    for element in elements:
        element_id = element.get("id") or f"<{local_name(element)}>"
        local_refs: list[str] = []
        for value in element.attrib.values():
            local_refs.extend(_local_url_references(value))
        if local_name(element) == "use":
            href_ref = _href_reference(element)
            if href_ref:
                local_refs.append(href_ref)
        for reference in local_refs:
            if reference not in id_map:
                message = f"unresolved local reference #{reference} on {element_id}"
                if message not in unresolved_references:
                    unresolved_references.append(message)

        if local_name(element) in {"path", "line", "polyline", "polygon"} and has_marker(
            element, parents=parents
        ):
            marker_owners.append(element)
            if not has_visible_stroke(element, parents):
                invisible_marker_owners.append(element_id)

    issues.extend(unresolved_references)
    for element_id in invisible_marker_owners:
        issues.append(f"marker owner is not a visible stroked element: {element_id}")

    images = [element for element in elements if local_name(element) == "image"]
    viewbox = _parse_viewbox(root)
    if viewbox and images and not allow_full_raster:
        _, _, width, height = viewbox
        if width > 0 and height > 0:
            for image in images:
                image_width = _length_in_viewbox(image.get("width"), width)
                image_height = _length_in_viewbox(image.get("height"), height)
                if image_width * image_height >= 0.90 * width * height:
                    issues.append(
                        "large raster image may cover most of canvas: "
                        f"id={image.get('id')}"
                    )

    counts = {
        "paths": sum(local_name(element) == "path" for element in elements),
        "texts": sum(local_name(element) == "text" for element in elements),
        "images": len(images),
        "uses": sum(local_name(element) == "use" for element in elements),
        "markers": sum(local_name(element) == "marker" for element in elements),
        "marker_owners": len(marker_owners),
        "visible_marker_owners": len(marker_owners) - len(invisible_marker_owners),
        "detached_or_invisible_marker_carriers": len(invisible_marker_owners),
    }
    return {
        "valid_xml": True,
        "viewBox": root.get("viewBox"),
        **counts,
        "unresolved_references": unresolved_references,
        "issues": issues,
    }


def parse_svg(path: str | Path) -> tuple[ET.ElementTree, ET.Element]:
    raw = Path(path).read_bytes()
    if raw.startswith((codecs.BOM_UTF32_LE, b"<\x00\x00\x00")):
        markup = raw.decode("utf-32-le")
    elif raw.startswith((codecs.BOM_UTF32_BE, b"\x00\x00\x00<")):
        markup = raw.decode("utf-32-be")
    elif raw.startswith((codecs.BOM_UTF16_LE, b"<\x00")):
        markup = raw.decode("utf-16-le")
    elif raw.startswith((codecs.BOM_UTF16_BE, b"\x00<")):
        markup = raw.decode("utf-16-be")
    else:
        markup = raw.decode("utf-8", errors="ignore")
    lowered = markup.lower()
    if "<!doctype" in lowered:
        raise ET.ParseError("DOCTYPE is not allowed in SVG input")
    if "<?xml-stylesheet" in lowered:
        raise ET.ParseError("external XML stylesheets are not allowed in SVG input")
    root = ET.fromstring(raw)
    return ET.ElementTree(root), root


def _as_string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str) and item.strip()]
    return []


def contract_entries(document: Any) -> list[Any]:
    if isinstance(document, list):
        return document
    if not isinstance(document, dict):
        return []
    if isinstance(document.get("coverage"), list):
        return document["coverage"]
    if isinstance(document.get("objects"), list):
        return document["objects"]
    return []


def _representation_for(entry: dict[str, Any]) -> dict[str, Any] | None:
    representation = entry.get("representation")
    if isinstance(representation, dict):
        return representation
    return None


def _is_within_targets(
    element: ET.Element,
    targets: list[ET.Element],
    parents: dict[ET.Element, ET.Element],
) -> bool:
    current: ET.Element | None = element
    while current is not None:
        if current in targets:
            return True
        current = parents.get(current)
    return False


def _validate_nested_contracts(
    root: ET.Element,
    label: str,
    value: Any,
    field_name: str,
    allowed_carriers: set[str],
    id_map: dict[str, ET.Element],
    parents: dict[ET.Element, ET.Element],
    targets: list[ET.Element],
    *,
    minimum: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[str] = []
    if not isinstance(value, list) or len(value) < minimum:
        return [], [f"{field_name} must contain at least {minimum} child contracts"]

    child_ids: set[str] = set()
    nested_entries: list[dict[str, Any]] = []
    for index, child in enumerate(value):
        prefix = f"{field_name}[{index}]"
        if not isinstance(child, dict):
            issues.append(f"{prefix} must be an object")
            continue
        child_id = child.get("id")
        if not isinstance(child_id, str) or not child_id.strip():
            issues.append(f"{prefix}.id must be non-empty")
            continue
        if child_id in child_ids:
            issues.append(f"{prefix}.id is duplicated: {child_id}")
            continue
        child_ids.add(child_id)
        carrier = child.get("carrier")
        if carrier not in allowed_carriers:
            issues.append(
                f"{prefix}.carrier must be one of "
                + ", ".join(sorted(allowed_carriers))
            )
        child_svg_ids = _as_string_list(child.get("svg_ids", child.get("svg_id")))
        if not child_svg_ids:
            issues.append(f"{prefix}.svg_ids must identify the child SVG object")
        for svg_id in child_svg_ids:
            element = id_map.get(svg_id)
            if element is not None and targets and not _is_within_targets(
                element, targets, parents
            ):
                issues.append(
                    f"{prefix}.svg_ids contains {svg_id!r}, which is outside the owning aggregate"
                )
        nested_entries.append(
            {
                "id": f"{label}/{child_id}",
                "tier": "A",
                "representation": child,
            }
        )

    nested_report = validate_representation_entries(
        root,
        nested_entries,
        tier_a_only=True,
    )
    issues.extend(f"child contract: {item}" for item in nested_report["blockers"])
    return nested_report["objects"], issues


def validate_representation_entries(
    root: ET.Element,
    entries: Iterable[Any],
    *,
    tier_a_only: bool = False,
) -> dict[str, Any]:
    id_map = {
        element.get("id"): element
        for element in root.iter()
        if element.get("id") is not None
    }
    parents = {child: parent for parent in root.iter() for child in parent}
    results: list[dict[str, Any]] = []
    blockers: list[str] = []

    for index, raw_entry in enumerate(entries):
        if not isinstance(raw_entry, dict):
            if not tier_a_only:
                blockers.append(f"representation entry[{index}] must be an object")
            continue
        tier = str(raw_entry.get("tier", "")).strip().upper()
        representation = _representation_for(raw_entry)
        if tier_a_only and tier != "A":
            continue
        if not tier_a_only and representation is None and tier != "A":
            continue

        object_id = raw_entry.get("id")
        label = object_id if isinstance(object_id, str) and object_id.strip() else f"entry[{index}]"
        issues: list[str] = []
        child_results: list[dict[str, Any]] = []
        if representation is None:
            issues.append("missing representation contract")
            representation = {}

        carrier = representation.get("carrier")
        if carrier not in CARRIERS:
            issues.append(
                "carrier must be one of " + ", ".join(sorted(CARRIERS))
            )

        evidence = representation.get("evidence")
        if not isinstance(evidence, str) or len(evidence.strip()) < 12:
            issues.append("representation.evidence must explain the visible carrier evidence")

        svg_ids = _as_string_list(
            representation.get("svg_ids", representation.get("svg_id"))
        )
        if carrier != "relation" and not svg_ids:
            issues.append("representation.svg_ids must identify the editable SVG object")

        missing_ids = [svg_id for svg_id in svg_ids if svg_id not in id_map]
        for svg_id in missing_ids:
            issues.append(f"SVG id does not exist: {svg_id}")
        targets = [id_map[svg_id] for svg_id in svg_ids if svg_id in id_map]
        graphics: list[ET.Element] = []
        seen_graphics: set[int] = set()
        for target in targets:
            for graphic in graphics_under(target):
                identity = id(graphic)
                if identity not in seen_graphics:
                    graphics.append(graphic)
                    seen_graphics.add(identity)

        if carrier == "stroke-centerline" and targets:
            centerlines = [
                item
                for item in graphics
                if local_name(item) in CENTERLINE_TAGS and has_visible_stroke(item, parents)
            ]
            if not centerlines:
                issues.append("stroke-centerline has no visible stroked path/line/polyline")
            for item in centerlines:
                if local_name(item) in {"path", "polyline"} and has_visible_fill(item, parents):
                    issues.append(
                        "stroke-centerline path/polyline must not rely on a visible fill: "
                        + (item.get("id") or f"<{local_name(item)}>")
                    )

            marker_mode = representation.get("marker")
            if marker_mode is not None and marker_mode not in ALLOWED_MARKER_MODES:
                issues.append(
                    "representation.marker must be one of "
                    + ", ".join(sorted(ALLOWED_MARKER_MODES))
                )
            elif marker_mode == "none" and any(
                has_marker(item, parents=parents) for item in centerlines
            ):
                issues.append("marker='none' but the centerline owns a marker")
            elif marker_mode == "any" and not any(
                has_marker(item, parents=parents) for item in centerlines
            ):
                issues.append("marker='any' but no visible centerline owns a marker")
            elif marker_mode in {"start", "end"} and not any(
                has_marker(item, marker_mode, parents) for item in centerlines
            ):
                issues.append(
                    f"marker='{marker_mode}' but no visible centerline owns marker-{marker_mode}"
                )
            elif marker_mode == "both" and not (
                any(has_marker(item, "start", parents) for item in centerlines)
                and any(has_marker(item, "end", parents) for item in centerlines)
            ):
                issues.append("marker='both' requires visible marker-start and marker-end owners")

            marker_owner_id = representation.get("marker_owner_svg_id")
            if (
                marker_mode in {"start", "end", "both"}
                and len(centerlines) > 1
                and not isinstance(marker_owner_id, str)
            ):
                issues.append(
                    "multi-segment marked centerline requires marker_owner_svg_id"
                )
            if marker_owner_id is not None:
                if not isinstance(marker_owner_id, str) or not marker_owner_id.strip():
                    issues.append("marker_owner_svg_id must be a non-empty SVG id")
                elif marker_owner_id not in id_map:
                    issues.append(f"marker owner SVG id does not exist: {marker_owner_id}")
                else:
                    owner = id_map[marker_owner_id]
                    if owner not in centerlines:
                        issues.append(
                            "marker_owner_svg_id must name a visible centerline in svg_ids"
                        )
                    else:
                        required_positions = {
                            "start": ("start",),
                            "end": ("end",),
                            "both": ("start", "end"),
                        }.get(marker_mode, ())
                        for position in required_positions:
                            if not has_marker(owner, position, parents):
                                issues.append(
                                    f"marker_owner_svg_id lacks marker-{position}: {marker_owner_id}"
                                )

            expected_dash = representation.get("dash")
            if expected_dash is not None and expected_dash not in ALLOWED_DASH_MODES:
                issues.append(
                    "representation.dash must be one of "
                    + ", ".join(sorted(ALLOWED_DASH_MODES))
                )
            elif expected_dash == "dashed" and centerlines and not all(
                dash_mode(item, parents) == "dashed" for item in centerlines
            ):
                issues.append("dash='dashed' but a visible centerline segment is not dashed")
            elif expected_dash == "solid" and any(
                dash_mode(item, parents) == "dashed" for item in centerlines
            ):
                issues.append("dash='solid' but a visible centerline segment is dashed")

        elif carrier == "filled-silhouette" and targets:
            if not any(has_visible_fill(item, parents) for item in graphics):
                issues.append("filled-silhouette has no visible filled vector geometry")
            if any(local_name(item) == "image" for item in graphics):
                issues.append("filled-silhouette must not be represented by an image")

        elif carrier == "outlined-silhouette" and targets:
            outlined = [
                item
                for item in graphics
                if local_name(item) in SILHOUETTE_TAGS and has_visible_stroke(item, parents)
            ]
            if not outlined:
                issues.append("outlined-silhouette has no visible stroked boundary geometry")

        elif carrier == "native-primitive" and targets:
            primitives = [item for item in graphics if local_name(item) in PRIMITIVE_TAGS]
            if not primitives:
                issues.append("native-primitive has no rect/circle/ellipse/line/polyline/polygon")
            if any(local_name(item) == "path" for item in graphics):
                issues.append("native-primitive contract contains path geometry")

        elif carrier == "editable-text" and targets:
            if not any(local_name(item) == "text" for item in graphics):
                issues.append("editable-text has no <text> element")
            if any(local_name(item) == "image" for item in graphics):
                issues.append("editable-text must not be represented by an image")

        elif carrier == "multi-part" and targets:
            if len(graphics) < 2:
                issues.append("multi-part must contain at least two editable graphic parts")
            nested, nested_issues = _validate_nested_contracts(
                root,
                label,
                representation.get("components"),
                "components",
                ALLOWED_COMPONENT_CARRIERS,
                id_map,
                parents,
                targets,
                minimum=2,
            )
            child_results.extend(nested)
            issues.extend(nested_issues)

        elif carrier == "composite" and targets:
            has_effect_reference = any(
                _local_url_references(value)
                for target in targets
                for element in target.iter()
                for value in element.attrib.values()
            )
            if len(graphics) < 2 and not has_effect_reference:
                issues.append(
                    "composite must contain multiple editable parts or a referenced effect"
                )
            if representation.get("components") is not None:
                nested, nested_issues = _validate_nested_contracts(
                    root,
                    label,
                    representation.get("components"),
                    "components",
                    ALLOWED_COMPONENT_CARRIERS,
                    id_map,
                    parents,
                    targets,
                    minimum=1,
                )
                child_results.extend(nested)
                issues.extend(nested_issues)

        elif carrier == "repeated-master" and targets:
            if not any(local_name(item) == "use" for item in graphics):
                issues.append("repeated-master has no <use> instance")
            master_svg_id = representation.get("master_svg_id")
            source_instance_id = representation.get("source_instance_svg_id")
            instance_svg_ids = _as_string_list(representation.get("instance_svg_ids"))
            if not isinstance(master_svg_id, str) or not master_svg_id.strip():
                issues.append("repeated-master requires master_svg_id")
            elif master_svg_id not in id_map:
                issues.append(f"master SVG id does not exist: {master_svg_id}")
            if len(instance_svg_ids) < 2:
                issues.append("repeated-master requires at least two instance_svg_ids")
            if len(instance_svg_ids) != len(set(instance_svg_ids)):
                issues.append("repeated-master instance_svg_ids must be unique")
            if not isinstance(source_instance_id, str) or not source_instance_id.strip():
                issues.append("repeated-master requires source_instance_svg_id")
            elif source_instance_id not in instance_svg_ids:
                issues.append("source_instance_svg_id must name one declared instance")
            for instance_svg_id in instance_svg_ids:
                instance = id_map.get(instance_svg_id)
                if instance is None:
                    issues.append(f"instance SVG id does not exist: {instance_svg_id}")
                    continue
                if local_name(instance) != "use":
                    issues.append(
                        f"repeated-master instance must be a <use>: {instance_svg_id}"
                    )
                    continue
                if targets and not _is_within_targets(instance, targets, parents):
                    issues.append(
                        f"repeated-master instance is outside the owning aggregate: {instance_svg_id}"
                    )
                referenced_master = _href_reference(instance)
                if isinstance(master_svg_id, str) and referenced_master != master_svg_id:
                    issues.append(
                        f"instance {instance_svg_id!r} references #{referenced_master}, not #{master_svg_id}"
                    )
            if isinstance(master_svg_id, str) and master_svg_id.strip():
                actual_instance_ids: list[str] = []
                anonymous_instances = 0
                for element in root.iter():
                    if local_name(element) != "use" or _href_reference(element) != master_svg_id:
                        continue
                    element_id = element.get("id")
                    if element_id:
                        actual_instance_ids.append(element_id)
                    else:
                        anonymous_instances += 1
                if anonymous_instances:
                    issues.append(
                        f"repeated-master has {anonymous_instances} anonymous <use> instance(s) referencing #{master_svg_id}"
                    )
                undeclared = sorted(set(actual_instance_ids) - set(instance_svg_ids))
                if undeclared:
                    issues.append(
                        "undeclared <use> instance(s) reference the master: "
                        + ", ".join(undeclared)
                    )

        elif carrier == "local-raster" and targets:
            if not any(local_name(item) == "image" for item in graphics):
                issues.append("local-raster has no <image> element")

        elif carrier == "relation" and targets:
            nested, nested_issues = _validate_nested_contracts(
                root,
                label,
                representation.get("components"),
                "components",
                ALLOWED_RELATION_ROUTE_CARRIERS,
                id_map,
                parents,
                targets,
                minimum=1,
            )
            child_results.extend(nested)
            issues.extend(nested_issues)

        result = {
            "id": label,
            "carrier": carrier,
            "svg_ids": svg_ids,
            "passed": not issues,
            "issues": issues,
        }
        if child_results:
            result["children"] = child_results
        results.append(result)
        blockers.extend(f"representation {label!r}: {issue}" for issue in issues)

    return {
        "passed": not blockers,
        "checked": len(results),
        "objects": results,
        "blockers": blockers,
    }
