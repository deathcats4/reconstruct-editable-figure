from __future__ import annotations

import binascii
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from _representation import (  # noqa: E402
    inspect_svg_tree,
    parse_svg,
    svg_security_issues,
    validate_representation_entries,
)
from _geometry_evidence import file_sha256  # noqa: E402
from check_final_audit import validate_ledger  # noqa: E402


def write_png(path: Path, width: int, height: int) -> None:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", binascii.crc32(kind + payload) & 0xFFFFFFFF)
        )

    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk("IHDR".encode(), struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk("IDAT".encode(), zlib.compress(rows))
        + chunk("IEND".encode(), b"")
    )
    path.write_bytes(data)


SEMANTIC_SVG = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">
  <defs>
    <marker id="head" viewBox="0 0 10 10" refX="8" refY="5"
            markerWidth="10" markerHeight="10" orient="auto">
      <path d="M0,0 L10,5 L0,10 Z" fill="#000"/>
    </marker>
    <symbol id="dot-master" viewBox="0 0 10 10">
      <circle cx="5" cy="5" r="4" fill="#d55"/>
    </symbol>
  </defs>
  <path id="route" d="M10 20 H90" fill="none" stroke="#000" stroke-width="4"
        stroke-dasharray="8 6" marker-end="url(#head)"/>
  <polygon id="block-arrow" points="10,40 75,40 75,34 95,46 75,58 75,52 10,52"
           fill="#333"/>
  <rect id="panel" x="105" y="10" width="80" height="45" rx="8" fill="#eee"/>
  <text id="label" x="110" y="38">Label</text>
  <g id="parts"><circle id="part-circle" cx="25" cy="90" r="8"/><rect id="part-rect" x="40" y="82" width="16" height="16"/></g>
  <g id="repeated"><use id="dot-a" href="#dot-master" x="75" y="82"/><use id="dot-b" href="#dot-master" x="90" y="82"/></g>
</svg>
"""


OLD_INVISIBLE_CARRIER_SVG = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">
  <defs><marker id="head" viewBox="0 0 10 10" refX="8" refY="5"
    markerWidth="10" markerHeight="10"><path d="M0 0L10 5L0 10Z"/></marker></defs>
  <path id="shaft" d="M5 20H70" fill="none" stroke="#000" stroke-width="4"/>
  <path id="detached-head-carrier" d="M88 20H89" fill="none" stroke="none"
        marker-end="url(#head)"/>
</svg>
"""


MULTI_SEGMENT_ARROW_SVG = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60">
  <defs><marker id="head" viewBox="0 0 10 10" refX="8" refY="5"
    markerWidth="10" markerHeight="10"><path d="M0 0L10 5L0 10Z"/></marker></defs>
  <g id="route-group">
    <path id="route-vertical" d="M20 5V30" fill="none" stroke="#08c"
          stroke-width="4" stroke-dasharray="6 4"/>
    <path id="route-terminal" d="M20 30H80" fill="none" stroke="#08c"
          stroke-width="4" stroke-dasharray="6 4" marker-end="url(#head)"/>
  </g>
</svg>
"""


class RepresentationGateTests(unittest.TestCase):
    def write_svg(self, directory: Path, content: str = SEMANTIC_SVG) -> Path:
        path = directory / "figure.svg"
        path.write_text(content, encoding="utf-8")
        return path

    def test_semantic_arrow_and_non_arrow_carriers_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp))
            _, root = parse_svg(svg_path)
            structural = inspect_svg_tree(root)
            self.assertEqual(structural["issues"], [])
            entries = [
                {
                    "id": "route",
                    "tier": "A",
                    "representation": {
                        "carrier": "stroke-centerline",
                        "svg_ids": ["route"],
                        "marker": "end",
                        "dash": "dashed",
                        "evidence": "constant-width dashed route with a terminal arrowhead",
                    },
                },
                {
                    "id": "block-arrow",
                    "tier": "A",
                    "representation": {
                        "carrier": "filled-silhouette",
                        "svg_ids": ["block-arrow"],
                        "evidence": "the broad arrow body and head form one filled silhouette",
                    },
                },
                {
                    "id": "panel",
                    "tier": "A",
                    "representation": {
                        "carrier": "native-primitive",
                        "svg_ids": ["panel"],
                        "evidence": "a regular rounded rectangle controls the panel boundary",
                    },
                },
                {
                    "id": "label",
                    "tier": "A",
                    "representation": {
                        "carrier": "editable-text",
                        "svg_ids": ["label"],
                        "evidence": "the reference label is readable and should remain replaceable",
                    },
                },
                {
                    "id": "parts",
                    "tier": "A",
                    "representation": {
                        "carrier": "multi-part",
                        "svg_ids": ["parts"],
                        "evidence": "two visibly separate components carry independent geometry",
                        "components": [
                            {
                                "id": "circle",
                                "carrier": "native-primitive",
                                "svg_ids": ["part-circle"],
                                "evidence": "the left component is a true circular primitive",
                            },
                            {
                                "id": "rectangle",
                                "carrier": "native-primitive",
                                "svg_ids": ["part-rect"],
                                "evidence": "the right component is a true rectangular primitive",
                            },
                        ],
                    },
                },
                {
                    "id": "repeated",
                    "tier": "A",
                    "representation": {
                        "carrier": "repeated-master",
                        "svg_ids": ["repeated"],
                        "evidence": "the two observed instances visibly share one master shape",
                        "master_svg_id": "dot-master",
                        "instance_svg_ids": ["dot-a", "dot-b"],
                        "source_instance_svg_id": "dot-a",
                    },
                },
            ]
            report = validate_representation_entries(root, entries, tier_a_only=True)
            self.assertTrue(report["passed"], report["blockers"])
            self.assertEqual(report["checked"], 6)

    def test_invisible_detached_marker_carrier_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp), OLD_INVISIBLE_CARRIER_SVG)
            _, root = parse_svg(svg_path)
            report = inspect_svg_tree(root)
            self.assertEqual(report["detached_or_invisible_marker_carriers"], 1)
            self.assertTrue(
                any("marker owner is not a visible stroked element" in issue for issue in report["issues"])
            )

    def test_fill_only_arrow_cannot_claim_centerline_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp))
            _, root = parse_svg(svg_path)
            entry = {
                "id": "wrong-carrier",
                "tier": "A",
                "representation": {
                    "carrier": "stroke-centerline",
                    "svg_ids": ["block-arrow"],
                    "marker": "end",
                    "evidence": "the reference shows a selectable line and terminal head",
                },
            }
            report = validate_representation_entries(root, [entry], tier_a_only=True)
            self.assertFalse(report["passed"])
            self.assertTrue(any("no visible stroked" in item for item in report["blockers"]))

    def test_multi_segment_arrow_declares_actual_marker_owner(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp), MULTI_SEGMENT_ARROW_SVG)
            _, root = parse_svg(svg_path)
            entry = {
                "id": "route-group",
                "tier": "A",
                "representation": {
                    "carrier": "stroke-centerline",
                    "svg_ids": ["route-group"],
                    "marker": "end",
                    "dash": "dashed",
                    "evidence": "two visible dashed segments form one bent terminal route",
                },
            }
            missing_owner = validate_representation_entries(
                root, [entry], tier_a_only=True
            )
            self.assertFalse(missing_owner["passed"])
            self.assertTrue(
                any("marker_owner_svg_id" in item for item in missing_owner["blockers"])
            )

            entry["representation"]["marker_owner_svg_id"] = "route-terminal"
            with_owner = validate_representation_entries(root, [entry], tier_a_only=True)
            self.assertTrue(with_owner["passed"], with_owner["blockers"])

    def test_aggregate_carriers_cannot_pass_without_child_or_master_proof(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp))
            _, root = parse_svg(svg_path)
            entries = [
                {
                    "id": "parts",
                    "tier": "A",
                    "representation": {
                        "carrier": "multi-part",
                        "svg_ids": ["parts"],
                        "evidence": "separate visible components form one scientific object",
                    },
                },
                {
                    "id": "repeated",
                    "tier": "A",
                    "representation": {
                        "carrier": "repeated-master",
                        "svg_ids": ["repeated"],
                        "evidence": "two observed units appear visually equivalent",
                    },
                },
            ]
            report = validate_representation_entries(root, entries, tier_a_only=True)
            self.assertFalse(report["passed"])
            self.assertTrue(any("child contracts" in item for item in report["blockers"]))
            self.assertTrue(any("master_svg_id" in item for item in report["blockers"]))

    def test_relation_carrier_cannot_hide_route_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            svg_path = self.write_svg(Path(temp), MULTI_SEGMENT_ARROW_SVG)
            _, root = parse_svg(svg_path)
            entry = {
                "id": "route-relation",
                "tier": "A",
                "representation": {
                    "carrier": "relation",
                    "svg_ids": ["route-group"],
                    "evidence": "a visible bent dashed route encodes direction",
                },
            }
            report = validate_representation_entries(root, [entry], tier_a_only=True)
            self.assertFalse(report["passed"])
            self.assertTrue(any("child contracts" in item for item in report["blockers"]))

    def test_final_audit_enforces_svg_contract_and_fifth_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_svg(directory)
            (directory / "evidence.txt").write_text("reviewed", encoding="utf-8")
            reference_path = directory / "reference.png"
            write_png(reference_path, 200, 120)
            geometry_path = directory / "geometry-evidence.json"
            geometry_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "reference": "reference.png",
                        "reference_sha256": file_sha256(reference_path),
                        "canvas": [200, 120],
                        "objects": [
                            {
                                "id": "route",
                                "roi": [0, 0, 100, 45],
                                "svg_ids": ["route"],
                                "geometry_source": "centerline",
                                "source_artifacts": [
                                    {
                                        "id": "crop",
                                        "path": "reference.png",
                                        "role": "reference-crop",
                                    }
                                ],
                                "features": [
                                    {"name": "start", "kind": "point", "reference": [10, 20], "artifact": "crop"},
                                    {"name": "end", "kind": "point", "reference": [90, 20], "artifact": "crop"},
                                    {"name": "shaft", "kind": "segment", "reference": [10, 20, 90, 20], "artifact": "crop"},
                                ],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            landmark_path = directory / "route-landmarks.json"
            landmark_path.write_text(
                json.dumps(
                    {
                        "roi": [0, 0, 100, 45],
                        "status": "pass",
                        "source_artifacts": [
                            {"id": "ref", "path": "reference.png", "role": "reference-crop"},
                            {"id": "candidate", "path": "reference.png", "role": "candidate-render"},
                            {"id": "overlay", "path": "reference.png", "role": "edge-overlay"},
                        ],
                        "features": [
                            {"name": "start", "evidence_feature": "start", "kind": "point", "reference": [10, 20], "candidate": [10, 20], "tolerance_px": 3},
                            {"name": "end", "evidence_feature": "end", "kind": "point", "reference": [90, 20], "candidate": [90, 20], "tolerance_px": 3},
                            {"name": "shaft", "evidence_feature": "shaft", "kind": "segment", "reference": [10, 20, 90, 20], "candidate": [10, 20, 90, 20], "tolerance_px": 3},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ledger = {
                "svg": "figure.svg",
                "geometry_evidence": "geometry-evidence.json",
                "coverage": [
                    {
                        "id": "route",
                        "tier": "A",
                        "reason": "scientifically meaningful trafficking direction",
                        "representation": {
                            "carrier": "stroke-centerline",
                            "svg_ids": ["route"],
                            "marker": "end",
                            "dash": "dashed",
                            "evidence": "constant-width dashed route with a terminal arrowhead",
                        },
                    }
                ],
                "objects": [
                    {
                        "id": "route",
                        "status": "pass",
                        "audit_method": "relation-check",
                        "critical_features": {
                            "trajectory": "pass",
                            "arrowhead": "pass",
                            "anchors": "pass",
                        },
                        "protected_surface": "pass",
                        "evidence": ["evidence.txt"],
                        "landmark_audit": "route-landmarks.json",
                    }
                ],
                "gates": {
                    "validity_editability": "pass",
                    "representation_semantics": "pass",
                    "geometry_appearance": "pass",
                    "relations_topology": "pass",
                    "perceptual_identity": "pass",
                },
                "full_figure_recheck": "pass",
                "remaining_mismatches": [],
            }
            passing = validate_ledger(ledger, directory, "final-audit.json")
            self.assertTrue(passing["passed"], passing["blockers"])
            self.assertEqual(passing["counts"]["representation_checked"], 1)

            changed_landmarks = json.loads(landmark_path.read_text(encoding="utf-8"))
            changed_landmarks["features"][0]["reference"] = [11, 20]
            landmark_path.write_text(json.dumps(changed_landmarks), encoding="utf-8")
            changed_reference = validate_ledger(ledger, directory, "final-audit.json")
            self.assertFalse(changed_reference["passed"])
            self.assertTrue(
                any(
                    "must exactly match geometry evidence" in item
                    for item in changed_reference["blockers"]
                )
            )
            changed_landmarks["features"][0]["reference"] = [10, 20]
            landmark_path.write_text(json.dumps(changed_landmarks), encoding="utf-8")

            del ledger["gates"]["representation_semantics"]
            failing = validate_ledger(ledger, directory, "final-audit.json")
            self.assertFalse(failing["passed"])
            self.assertTrue(
                any("representation_semantics" in item for item in failing["blockers"])
            )

    def test_validate_svg_cli_checks_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            svg_path = self.write_svg(directory)
            contract_path = directory / "contract.json"
            contract_path.write_text(
                json.dumps(
                    {
                        "objects": [
                            {
                                "id": "route",
                                "tier": "A",
                                "representation": {
                                    "carrier": "stroke-centerline",
                                    "svg_ids": ["route"],
                                    "marker": "end",
                                    "dash": "dashed",
                                    "evidence": "constant-width dashed route with terminal arrowhead",
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "validate_svg.py"),
                    str(svg_path),
                    "--contract",
                    str(contract_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_svg_security_gate_blocks_active_and_external_content(self) -> None:
        unsafe_svg = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">
  <script>alert('x')</script>
  <image id="remote" href="https://example.invalid/reference.png" width="10" height="10"/>
  <rect id="eventful" onclick="alert('x')" width="10" height="10"/>
  <style>@import url('https://example.invalid/style.css');</style>
</svg>
"""
        with tempfile.TemporaryDirectory() as temp:
            svg_path = Path(temp) / "unsafe.svg"
            svg_path.write_text(unsafe_svg, encoding="utf-8")
            _, root = parse_svg(svg_path)
            issues = svg_security_issues(root)

        rendered = "\n".join(issues)
        self.assertIn("prohibited active-content element", rendered)
        self.assertIn("unsafe href", rendered)
        self.assertIn("event-handler attribute", rendered)
        self.assertIn("stylesheet import", rendered)

    def test_svg_security_gate_allows_embedded_rasters_only(self) -> None:
        safe_svg = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">
  <image id="embedded" href="data:image/png;base64,AAAA" x="30" y="0" width="20" height="20"/>
</svg>
"""
        with tempfile.TemporaryDirectory() as temp:
            svg_path = Path(temp) / "safe.svg"
            svg_path.write_text(safe_svg, encoding="utf-8")
            _, root = parse_svg(svg_path)
            issues = svg_security_issues(root)

        self.assertEqual(issues, [])

    def test_svg_security_gate_blocks_local_file_references(self) -> None:
        linked_svg = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">
  <image id="linked" href="crop.png" x="0" y="0" width="20" height="20"/>
</svg>
"""
        with tempfile.TemporaryDirectory() as temp:
            svg_path = Path(temp) / "linked.svg"
            svg_path.write_text(linked_svg, encoding="utf-8")
            _, root = parse_svg(svg_path)
            issues = svg_security_issues(root)

        self.assertTrue(any("unsafe href" in issue for issue in issues))

    def test_svg_parser_rejects_doctype(self) -> None:
        svg = """\
<!DOCTYPE svg [<!ENTITY probe "blocked">]>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><text>&probe;</text></svg>
"""
        with tempfile.TemporaryDirectory() as temp:
            svg_path = Path(temp) / "doctype.svg"
            svg_path.write_text(svg, encoding="utf-8")
            with self.assertRaises(SyntaxError):
                parse_svg(svg_path)

    def test_svg_parser_rejects_utf16_doctype(self) -> None:
        svg = """\
<!DOCTYPE svg [<!ENTITY probe "blocked">]>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><text>&probe;</text></svg>
"""
        with tempfile.TemporaryDirectory() as temp:
            svg_path = Path(temp) / "doctype-utf16.svg"
            svg_path.write_text(svg, encoding="utf-16")
            with self.assertRaises(SyntaxError):
                parse_svg(svg_path)


if __name__ == "__main__":
    unittest.main()
