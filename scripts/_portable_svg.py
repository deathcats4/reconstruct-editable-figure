from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

from _representation import parse_svg, svg_security_issues


SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
HREF_KEYS = ("href", f"{{{XLINK_NS}}}href")
URL_FRAGMENT_RE = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)", re.I)
CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.S)
CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
SIMPLE_SELECTOR_RE = re.compile(
    r"^(?P<tag>[A-Za-z_][\w-]*)?(?P<parts>(?:[.#][\w-]+)*)$"
)
SELECTOR_PART_RE = re.compile(r"([.#])([\w-]+)")
BLOCKED_ELEMENTS = {
    "use",
    "symbol",
    "marker",
    "style",
    "mask",
    "clippath",
    "filter",
    "script",
    "foreignobject",
}
BLOCKED_ATTRIBUTES = {"marker-start", "marker-mid", "marker-end", "mask", "clip-path", "filter"}
DRAWABLE_ELEMENTS = {
    "path",
    "line",
    "polyline",
    "polygon",
    "rect",
    "circle",
    "ellipse",
    "text",
    "image",
}


def local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def href_value(element: ET.Element) -> str | None:
    for key in HREF_KEYS:
        value = element.get(key)
        if value is not None:
            return value
    return None


def parent_map(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def id_map(root: ET.Element) -> tuple[dict[str, ET.Element], list[str]]:
    result: dict[str, ET.Element] = {}
    duplicates: list[str] = []
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        if element_id in result:
            duplicates.append(element_id)
        else:
            result[element_id] = element
    return result, duplicates


def parse_declarations(value: str) -> dict[str, str]:
    declarations: dict[str, str] = {}
    for item in value.split(";"):
        if ":" not in item:
            continue
        name, raw = item.split(":", 1)
        name = name.strip().lower()
        raw = raw.strip()
        if name and raw:
            declarations[name] = raw
    return declarations


def parse_simple_selector(selector: str) -> tuple[str | None, str | None, set[str], int] | None:
    selector = selector.strip()
    match = SIMPLE_SELECTOR_RE.fullmatch(selector)
    if not match or not selector:
        return None
    tag = match.group("tag")
    selector_id: str | None = None
    classes: set[str] = set()
    specificity = 1 if tag else 0
    for prefix, value in SELECTOR_PART_RE.findall(match.group("parts")):
        if prefix == "#":
            if selector_id is not None:
                return None
            selector_id = value
            specificity += 100
        else:
            classes.add(value)
            specificity += 10
    return tag.lower() if tag else None, selector_id, classes, specificity


def selector_matches(
    element: ET.Element,
    selector: tuple[str | None, str | None, set[str], int],
) -> bool:
    tag, selector_id, classes, _ = selector
    if tag and local_name(element).lower() != tag:
        return False
    if selector_id and element.get("id") != selector_id:
        return False
    element_classes = set((element.get("class") or "").split())
    return classes.issubset(element_classes)


def inline_styles(root: ET.Element) -> list[str]:
    issues: list[str] = []
    if any(
        "!important" in ((element.text or "") if local_name(element).lower() == "style" else (element.get("style") or "")).lower()
        for element in root.iter()
    ):
        return ["stylesheet uses !important, which cannot be flattened safely"]
    rules: list[tuple[tuple[str | None, str | None, set[str], int], dict[str, str], int]] = []
    styles = [element for element in root.iter() if local_name(element).lower() == "style"]
    order = 0
    for style in styles:
        text = CSS_COMMENT_RE.sub("", style.text or "")
        if "@" in text:
            issues.append("stylesheet contains an unsupported at-rule")
            continue
        consumed = "".join(match.group(0) for match in CSS_RULE_RE.finditer(text))
        if re.sub(r"\s+", "", consumed) != re.sub(r"\s+", "", text):
            issues.append("stylesheet contains unsupported syntax")
            continue
        for match in CSS_RULE_RE.finditer(text):
            declarations = parse_declarations(match.group(2))
            for raw_selector in match.group(1).split(","):
                selector = parse_simple_selector(raw_selector)
                if selector is None:
                    issues.append(f"unsupported CSS selector: {raw_selector.strip()!r}")
                    continue
                rules.append((selector, declarations, order))
                order += 1
    if issues:
        return list(dict.fromkeys(issues))

    for element in root.iter():
        winners: dict[str, tuple[int, int, str]] = {}
        for selector, declarations, rule_order in rules:
            if not selector_matches(element, selector):
                continue
            specificity = selector[3]
            for name, value in declarations.items():
                current = winners.get(name)
                candidate = (specificity, rule_order, value)
                if current is None or candidate[:2] >= current[:2]:
                    winners[name] = candidate
        for name, (_, _, value) in winners.items():
            element.set(name, value)
        for name, value in parse_declarations(element.get("style") or "").items():
            element.set(name, value)
        element.attrib.pop("style", None)

    parents = parent_map(root)
    for style in styles:
        parent = parents.get(style)
        if parent is not None:
            parent.remove(style)
    return []


def replace_fragment_references(element: ET.Element, replacements: dict[str, str]) -> None:
    for item in element.iter():
        for key, value in list(item.attrib.items()):
            if key.rsplit("}", 1)[-1] == "href" and value.startswith("#"):
                target = value[1:]
                if target in replacements:
                    item.set(key, f"#{replacements[target]}")
            item.set(
                key,
                URL_FRAGMENT_RE.sub(
                    lambda match: f"url(#{replacements.get(match.group(1), match.group(1))})",
                    item.get(key, ""),
                ),
            )


def prefix_clone_ids(clone: ET.Element, prefix: str, reserved: set[str]) -> None:
    replacements: dict[str, str] = {}
    for element in clone.iter():
        old_id = element.get("id")
        if not old_id:
            continue
        base = f"{prefix}__{old_id}"
        candidate = base
        suffix = 2
        while candidate in reserved:
            candidate = f"{base}-{suffix}"
            suffix += 1
        replacements[old_id] = candidate
        reserved.add(candidate)
        element.set("id", candidate)
    replace_fragment_references(clone, replacements)


def _under_defs(element: ET.Element, parents: dict[ET.Element, ET.Element]) -> bool:
    current = parents.get(element)
    while current is not None:
        if local_name(current).lower() == "defs":
            return True
        current = parents.get(current)
    return False


def expand_uses(root: ET.Element) -> tuple[int, list[str]]:
    expanded = 0
    issues: list[str] = []
    referenced_master_ids: set[str] = set()
    reserved = set(id_map(root)[0])
    generated = 1

    while True:
        uses = [element for element in root.iter() if local_name(element).lower() == "use"]
        if not uses:
            break
        if expanded > 10000:
            issues.append("use expansion exceeded 10000 instances")
            break
        identifiers, _ = id_map(root)
        parents = parent_map(root)
        made_progress = False
        for use in uses:
            href = href_value(use)
            use_id = use.get("id")
            if not href or not href.startswith("#"):
                issues.append(f"use {use_id or '<anonymous>'} has a non-local or missing href")
                continue
            master_id = href[1:]
            target = identifiers.get(master_id)
            if target is None:
                issues.append(f"use {use_id or '<anonymous>'} references missing #{master_id}")
                continue
            if target is use or any(target is item for item in use.iter()):
                issues.append(f"use {use_id or '<anonymous>'} contains a recursive reference")
                continue
            if local_name(target).lower() == "symbol" and (
                target.get("viewBox") or use.get("width") or use.get("height")
            ):
                issues.append(
                    f"use {use_id or '<anonymous>'} requires symbol viewBox scaling; flatten it in the source editor"
                )
                continue

            wrapper_id = use_id
            if not wrapper_id:
                while f"expanded-use-{generated:04d}" in reserved:
                    generated += 1
                wrapper_id = f"expanded-use-{generated:04d}"
                generated += 1
            reserved.add(wrapper_id)
            clone = copy.deepcopy(target)
            if local_name(clone).lower() == "symbol":
                clone.tag = svg_tag("g")
                clone.attrib.pop("viewBox", None)
                clone.attrib.pop("preserveAspectRatio", None)
            prefix_clone_ids(clone, wrapper_id, reserved)

            wrapper = ET.Element(svg_tag("g"), {"id": wrapper_id})
            for key, value in use.attrib.items():
                plain = key.rsplit("}", 1)[-1]
                if plain not in {"id", "href", "x", "y", "width", "height", "transform"}:
                    wrapper.set(key, value)
            transform_parts: list[str] = []
            if use.get("transform"):
                transform_parts.append(use.get("transform", ""))
            x = use.get("x", "0")
            y = use.get("y", "0")
            if x not in {"", "0", "0.0"} or y not in {"", "0", "0.0"}:
                transform_parts.append(f"translate({x} {y})")
            if transform_parts:
                wrapper.set("transform", " ".join(transform_parts))
            wrapper.append(clone)

            parent = parents.get(use)
            if parent is None:
                issues.append("root <use> cannot be expanded")
                continue
            index = list(parent).index(use)
            parent.remove(use)
            parent.insert(index, wrapper)
            referenced_master_ids.add(master_id)
            expanded += 1
            made_progress = True
        if issues or not made_progress:
            break

    parents = parent_map(root)
    identifiers, _ = id_map(root)
    for master_id in referenced_master_ids:
        target = identifiers.get(master_id)
        if target is None or not _under_defs(target, parents):
            continue
        parent = parents.get(target)
        if parent is not None and local_name(target).lower() in {"g", "symbol"}:
            parent.remove(target)
    for element in list(root.iter()):
        if local_name(element).lower() != "symbol":
            continue
        parent = parent_map(root).get(element)
        if parent is not None:
            parent.remove(element)
    return expanded, list(dict.fromkeys(issues))


def referenced_fragments(root: ET.Element) -> Iterable[tuple[str, str]]:
    for element in root.iter():
        owner = element.get("id") or f"<{local_name(element)}>"
        for key, value in element.attrib.items():
            if key.rsplit("}", 1)[-1] == "href" and value.startswith("#"):
                yield owner, value[1:]
            for match in URL_FRAGMENT_RE.finditer(value):
                yield owner, match.group(1)


def _editable_structure_issues(root: ET.Element) -> tuple[list[str], list[str]]:
    """Check basic selectability without pretending to infer semantic correctness."""
    blockers: list[str] = []
    warnings: list[str] = []
    parents = parent_map(root)
    drawables = [
        element for element in root.iter()
        if local_name(element).lower() in DRAWABLE_ELEMENTS and not _under_defs(element, parents)
    ]
    named_groups = [
        element for element in root.iter()
        if local_name(element).lower() == "g" and element.get("id") and not _under_defs(element, parents)
    ]
    anonymous = []
    for element in drawables:
        if element.get("id"):
            continue
        current = parents.get(element)
        while current is not None and current is not root:
            if local_name(current).lower() == "g" and current.get("id"):
                break
            current = parents.get(current)
        else:
            anonymous.append(element)
    if anonymous:
        blockers.append(
            f"{len(anonymous)} drawable element(s) are not individually named or contained in a named group"
        )
    if len(drawables) > 1 and not named_groups:
        blockers.append("multiple drawable elements require named object groups for practical editing")
    if drawables and len(named_groups) > len(drawables):
        warnings.append("SVG contains more named groups than drawable elements; check for unnecessary wrapper nesting")
    return blockers, warnings


def check_portable_svg(
    root: ET.Element,
    *,
    allow_embedded_raster: bool = False,
) -> dict[str, object]:
    blockers = list(svg_security_issues(root))
    warnings: list[str] = []
    identifiers, duplicates = id_map(root)
    blockers.extend(f"duplicate id: {value}" for value in sorted(set(duplicates)))

    counts: dict[str, int] = {}
    for element in root.iter():
        name = local_name(element).lower()
        counts[name] = counts.get(name, 0) + 1
        owner = element.get("id") or f"<{local_name(element)}>"
        if name in BLOCKED_ELEMENTS:
            blockers.append(f"blocked element on {owner}: {local_name(element)}")
        for key in element.attrib:
            plain = key.rsplit("}", 1)[-1].lower()
            if plain in BLOCKED_ATTRIBUTES:
                blockers.append(f"blocked attribute on {owner}: {plain}")
        if name == "image":
            href = href_value(element) or ""
            if not allow_embedded_raster:
                blockers.append(f"embedded raster requires --allow-embedded-raster: {owner}")
            elif not href.lower().startswith("data:image/"):
                blockers.append(f"raster image is not embedded as a data URI: {owner}")
            else:
                warnings.append(f"embedded raster remains a pixel object: {owner}")

    if local_name(root).lower() != "svg":
        blockers.append("root element must be <svg>")
    if not root.get("viewBox"):
        blockers.append("root SVG requires an explicit viewBox")
    if not any(local_name(item).lower() in DRAWABLE_ELEMENTS for item in root.iter()):
        blockers.append("SVG contains no drawable elements")

    for owner, target in referenced_fragments(root):
        if target not in identifiers:
            blockers.append(f"unresolved fragment reference on {owner}: #{target}")

    structure_blockers, structure_warnings = _editable_structure_issues(root)
    blockers.extend(structure_blockers)
    warnings.extend(structure_warnings)

    return {
        "passed": not blockers,
        "profile": "portable-editable-svg-v2",
        "viewBox": root.get("viewBox"),
        "counts": counts,
        "blockers": list(dict.fromkeys(blockers)),
        "warnings": list(dict.fromkeys(warnings)),
    }


def export_portable_svg(source: str | Path) -> tuple[ET.ElementTree, ET.Element, dict[str, object]]:
    tree, root = parse_svg(source)
    security = svg_security_issues(root)
    if security:
        return tree, root, {"expanded_uses": 0, "conversion_blockers": security}
    css_issues = inline_styles(root)
    expanded, use_issues = expand_uses(root)
    blockers = css_issues + use_issues
    return tree, root, {
        "expanded_uses": expanded,
        "conversion_blockers": list(dict.fromkeys(blockers)),
    }


def write_svg(tree: ET.ElementTree, output: str | Path) -> None:
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
