# Tier A geometry evidence gate

Use this gate for every Tier A object or relation. Its purpose is to make the reference, rather than a memorized category icon, the source of SVG coordinates. Tier B and support elements do not need this artifact unless they are promoted to Tier A.

Create `qa/geometry-evidence.json` before emitting detailed Tier A paths. It must bind the exact reference raster by SHA-256, record the reference canvas, and give each Tier A item a reference ROI, planned SVG IDs, a geometry source, source artifacts, and 3–8 numeric features. Run the checker before drafting and again during final audit:

```bash
python "<skill-dir>/scripts/run_tool.py" check_geometry_evidence qa/geometry-evidence.json \
  --contract qa/representation-contract.json
```

A passing file proves that reference-derived evidence exists and is structurally tied to the planned authoring objects. It does not prove the candidate matches; local object or landmark audits close that second gate.

## Root schema

Paths are resolved relative to `geometry-evidence.json`. Coordinates are absolute reference-image coordinates.

```json
{
  "version": 1,
  "reference": "../reference.png",
  "reference_sha256": "64 hexadecimal characters",
  "canvas": [1518, 1036],
  "objects": []
}
```

Use the exact raster used to read coordinates. If the source was PDF/PPTX, render one stable reference image and bind that image.

## Ordinary Tier A object

```json
{
  "id": "left-er",
  "roi": [10, 20, 210, 130],
  "svg_ids": ["left-er"],
  "geometry_source": "contour",
  "source_artifacts": [
    {"id": "crop", "path": "evidence/left-er-crop.png", "role": "reference-crop"},
    {"id": "mask", "path": "evidence/left-er-mask.png", "role": "reference-mask"}
  ],
  "features": [
    {"name": "frame", "kind": "bbox", "reference": [12, 23, 204, 122], "artifact": "crop"},
    {"name": "left-tip", "kind": "point", "reference": [18, 62], "artifact": "mask"},
    {"name": "lower-notch", "kind": "point", "reference": [133, 126], "artifact": "mask"}
  ]
}
```

Allowed geometry sources are `contour`, `centerline`, `landmarks`, `primitive-fit`, `components`, `master-instance`, `text-layout`, and `raster-placement`. Allowed numeric feature kinds are `point`, `bbox`, `segment`, `polyline`, `angle`, `distance`, and `count`.

Every feature must name the source artifact that supports it. Artifact roles are `reference-crop`, `reference-mask`, `reference-contour`, `reference-centerline`, `landmark-overlay`, `primitive-fit`, `text-layout`, and `relation-overlay`.

## Multi-part object or multi-route relation

Use `geometry_source: "components"`. Record overall features such as frame, spacing, or attachment plus at least two component records. Each important child receives its own non-aggregate carrier, planned SVG IDs, source artifacts, and at least one numeric feature.

```json
{
  "id": "bcr-crosslink",
  "roi": [535, 28, 525, 420],
  "svg_ids": ["bcr-crosslink"],
  "geometry_source": "components",
  "source_artifacts": [
    {"id": "crop", "path": "evidence/bcr-crop.png", "role": "reference-crop"}
  ],
  "features": [
    {"name": "whole-frame", "kind": "bbox", "reference": [548, 42, 493, 397], "artifact": "crop"},
    {"name": "antigen-center", "kind": "point", "reference": [802, 75], "artifact": "crop"},
    {"name": "stem-spacing", "kind": "distance", "reference": 41, "artifact": "crop"}
  ],
  "components": [
    {
      "id": "left-heavy-arm",
      "carrier": "filled-silhouette",
      "svg_ids": ["bcr-left-heavy-left"],
      "geometry_source": "contour",
      "source_artifacts": [
        {"id": "mask", "path": "evidence/bcr-left-heavy-mask.png", "role": "reference-mask"}
      ],
      "features": [
        {"name": "outer-tip", "kind": "point", "reference": [575, 102], "artifact": "mask"}
      ]
    },
    {
      "id": "antigen",
      "carrier": "filled-silhouette",
      "svg_ids": ["crosslinking-antigen"],
      "geometry_source": "contour",
      "source_artifacts": [
        {"id": "mask", "path": "evidence/antigen-mask.png", "role": "reference-mask"}
      ],
      "features": [
        {"name": "frame", "kind": "bbox", "reference": [751, 41, 108, 75], "artifact": "mask"}
      ]
    }
  ]
}
```

The matching representation contract must list the same component IDs, carriers, and SVG IDs. A broad `multi-part`, `relation`, or `composite` label cannot substitute for child contracts.

## Repeated master

Use `geometry_source: "master-instance"`. The source instance must be one observed instance that was reconstructed and locally checked before reuse. Include every claimed equivalent instance with its own ROI and reference crop.

```json
{
  "id": "ceacam1-receptors",
  "roi": [115, 118, 1250, 472],
  "svg_ids": ["ceacam1-receptors"],
  "geometry_source": "master-instance",
  "source_artifacts": [
    {"id": "overview", "path": "evidence/ceacam-overview.png", "role": "reference-crop"}
  ],
  "features": [
    {"name": "master-frame", "kind": "bbox", "reference": [305, 125, 61, 457], "artifact": "overview"},
    {"name": "top-hook", "kind": "point", "reference": [330, 245], "artifact": "overview"},
    {"name": "membrane-crossing", "kind": "point", "reference": [337, 365], "artifact": "overview"}
  ],
  "master": {
    "master_svg_id": "ceacam1-receptor-master",
    "source_instance_svg_id": "ceacam1-left-b",
    "instances": [
      {
        "svg_id": "ceacam1-left-a",
        "roi": [150, 120, 75, 470],
        "source_artifacts": [
          {"id": "crop", "path": "evidence/ceacam-left-a.png", "role": "reference-crop"}
        ]
      },
      {
        "svg_id": "ceacam1-left-b",
        "roi": [295, 120, 80, 470],
        "source_artifacts": [
          {"id": "crop", "path": "evidence/ceacam-left-b.png", "role": "reference-crop"}
        ]
      }
    ]
  }
}
```

If an instance is not visibly equivalent, do not list it under one repeated master. Create an explicit variant or use instance-specific geometry.

## Structured landmark audit

`visual-object-board` and `relation-check` need a measured `landmark_audit` file. Valid object metrics with mandatory review triggers also need one. This prevents a board from passing through prose alone.

```json
{
  "roi": [535, 28, 525, 420],
  "status": "pass",
  "source_artifacts": [
    {"id": "ref", "path": "reference-crop.png", "role": "reference-crop"},
    {"id": "candidate", "path": "candidate-render.png", "role": "candidate-render"},
    {"id": "overlay", "path": "edge-overlay.png", "role": "edge-overlay"}
  ],
  "features": [
    {"name": "whole-frame-check", "evidence_feature": "whole-frame", "kind": "bbox", "reference": [548, 42, 493, 397], "candidate": [551, 44, 491, 396], "tolerance_px": 8},
    {"name": "antigen-center-check", "evidence_feature": "antigen-center", "kind": "point", "reference": [802, 75], "candidate": [804, 76], "tolerance_px": 8},
    {"name": "left-tip-check", "evidence_feature": "left-heavy-arm/outer-tip", "kind": "point", "reference": [575, 102], "candidate": [578, 104], "tolerance_px": 8},
    {"name": "antigen-frame-check", "evidence_feature": "antigen/frame", "kind": "bbox", "reference": [751, 41, 108, 75], "candidate": [753, 43, 106, 76], "tolerance_px": 8}
  ]
}
```

Every measured feature must use `evidence_feature` to name a point, box, segment, or polyline already persisted in that object's pre-draft geometry evidence. Component features use `component-id/feature-name`; repeated-master instance frames use `instance/svg-id/frame`. The audit ROI, feature kind, and reference coordinates must match that evidence exactly, and every comparable evidence feature must be measured.

The checker recomputes deltas. Per-feature tolerances cannot exceed 5% of the larger ROI dimension, with a 3 px minimum cap. Invalid or review-required attempted metrics must be disclosed and resolved through this structured alternative; `why_no_valid_metrics` alone is not acceptance evidence.
