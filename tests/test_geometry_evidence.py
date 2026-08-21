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

from _geometry_evidence import (  # noqa: E402
    file_sha256,
    validate_geometry_document,
    validate_landmark_audit,
)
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
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(data)


SHAPE_SVG = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">
  <path id="shape" d="M10 10 L70 12 L65 60 L15 55 Z" fill="#58a"/>
</svg>
"""


class GeometryEvidenceTests(unittest.TestCase):
    def make_reference(self, directory: Path) -> Path:
        path = directory / "reference.png"
        write_png(path, 100, 80)
        return path

    def evidence_document(self, directory: Path) -> dict[str, object]:
        reference = self.make_reference(directory)
        return {
            "version": 1,
            "reference": "reference.png",
            "reference_sha256": file_sha256(reference),
            "canvas": [100, 80],
            "objects": [
                {
                    "id": "shape",
                    "roi": [5, 5, 75, 60],
                    "svg_ids": ["shape"],
                    "geometry_source": "contour",
                    "source_artifacts": [
                        {"id": "crop", "path": "reference.png", "role": "reference-crop"}
                    ],
                    "features": [
                        {"name": "frame", "kind": "bbox", "reference": [10, 10, 60, 50], "artifact": "crop"},
                        {"name": "left-tip", "kind": "point", "reference": [10, 10], "artifact": "crop"},
                        {"name": "lower-tip", "kind": "point", "reference": [65, 60], "artifact": "crop"},
                    ],
                }
            ],
        }

    def test_reference_hash_and_numeric_features_are_hard_gated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            document = self.evidence_document(directory)
            report = validate_geometry_document(document, directory, required_ids={"shape"})
            self.assertTrue(report["passed"], report["blockers"])

            document["reference_sha256"] = "0" * 64
            stale = validate_geometry_document(document, directory, required_ids={"shape"})
            self.assertFalse(stale["passed"])
            self.assertTrue(any("does not match" in item for item in stale["blockers"]))

    def test_landmark_audit_recomputes_delta_and_caps_tolerance(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.make_reference(directory)
            document = {
                "roi": [0, 0, 100, 80],
                "status": "pass",
                "source_artifacts": [
                    {"id": "ref", "path": "reference.png", "role": "reference-crop"},
                    {"id": "candidate", "path": "reference.png", "role": "candidate-render"},
                    {"id": "overlay", "path": "reference.png", "role": "edge-overlay"},
                ],
                "features": [
                    {"name": "a", "kind": "point", "reference": [10, 10], "candidate": [10, 10], "tolerance_px": 4},
                    {"name": "b", "kind": "point", "reference": [70, 12], "candidate": [70, 12], "tolerance_px": 4},
                    {"name": "frame", "kind": "bbox", "reference": [10, 10, 60, 50], "candidate": [10, 10, 60, 50], "tolerance_px": 4},
                ],
            }
            passing = validate_landmark_audit(document, directory, "shape")
            self.assertTrue(passing["passed"], passing["blockers"])

            document["features"][0]["candidate"] = [25, 10]
            failing = validate_landmark_audit(document, directory, "shape")
            self.assertFalse(failing["passed"])
            self.assertTrue(any("exceeds tolerance" in item for item in failing["blockers"]))

            document["features"][0]["candidate"] = [10, 10]
            document["features"][0]["tolerance_px"] = 50
            oversized = validate_landmark_audit(document, directory, "shape")
            self.assertFalse(oversized["passed"])
            self.assertTrue(any("exceeds the ROI cap" in item for item in oversized["blockers"]))

    def test_visual_board_cannot_hide_review_required_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / "figure.svg").write_text(SHAPE_SVG, encoding="utf-8")
            evidence_document = self.evidence_document(directory)
            (directory / "geometry-evidence.json").write_text(
                json.dumps(evidence_document), encoding="utf-8"
            )
            object_dir = directory / "objects" / "shape"
            object_dir.mkdir(parents=True)
            write_png(object_dir / "audit-board.png", 100, 80)
            (object_dir / "metrics.json").write_text(
                json.dumps(
                    {
                        "audit_validity": {"status": "review_required"},
                        "review_triggers": {"required": True},
                    }
                ),
                encoding="utf-8",
            )
            ledger = {
                "svg": "figure.svg",
                "geometry_evidence": "geometry-evidence.json",
                "coverage": [
                    {
                        "id": "shape",
                        "tier": "A",
                        "reason": "identity-bearing irregular silhouette",
                        "representation": {
                            "carrier": "filled-silhouette",
                            "svg_ids": ["shape"],
                            "evidence": "the closed irregular boundary carries visual identity",
                        },
                    }
                ],
                "objects": [
                    {
                        "id": "shape",
                        "status": "pass",
                        "audit_method": "visual-object-board",
                        "critical_features": {
                            "frame": "pass",
                            "silhouette": "pass",
                            "identity": "pass",
                        },
                        "protected_surface": "pass",
                        "evidence": ["objects/shape/audit-board.png"],
                        "why_no_valid_metrics": "The attempted flat mask covered a different scope.",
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
            report = validate_ledger(ledger, directory, "final-audit.json")
            self.assertFalse(report["passed"])
            self.assertTrue(any("needs landmark_audit" in item for item in report["blockers"]))
            self.assertTrue(any("metric_resolution" in item for item in report["blockers"]))

    def test_geometry_evidence_cli_crosschecks_representation_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            document = self.evidence_document(directory)
            evidence_path = directory / "geometry-evidence.json"
            evidence_path.write_text(json.dumps(document), encoding="utf-8")
            contract_path = directory / "representation-contract.json"
            contract_path.write_text(
                json.dumps(
                    {
                        "coverage": [
                            {
                                "id": "shape",
                                "tier": "A",
                                "reason": "identity-bearing irregular silhouette",
                                "representation": {
                                    "carrier": "filled-silhouette",
                                    "svg_ids": ["shape"],
                                    "evidence": "the closed irregular boundary carries visual identity",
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
                    str(SCRIPTS / "check_geometry_evidence.py"),
                    str(evidence_path),
                    "--contract",
                    str(contract_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
