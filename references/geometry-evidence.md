# Tier A geometry evidence

Use this only in `audit` mode for identity-bearing or scientifically sensitive geometry. Its purpose is narrow: bind reconstruction coordinates to the observed reference before deterministic recovery, so the drawing is not silently replaced by a memorized category icon.

Do not create this artifact for routine text, frames, simple primitives, or low-risk decoration.

Create `qa/geometry-evidence.json` and validate it before deterministic Tier A recovery:

```bash
python "<skill-dir>/scripts/run_tool.py" check_geometry_evidence qa/geometry-evidence.json
```

A passing file proves that reference-derived evidence exists. It does not prove the final candidate looks correct.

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

Use the exact stable raster from which coordinates were read.

## Object record

```json
{
  "id": "main-shape",
  "roi": [10, 20, 210, 130],
  "svg_ids": ["main-shape"],
  "geometry_source": "contour",
  "source_artifacts": [
    {"id": "crop", "path": "evidence/main-shape-crop.png", "role": "reference-crop"},
    {"id": "mask", "path": "evidence/main-shape-mask.png", "role": "reference-mask"}
  ],
  "features": [
    {"name": "frame", "kind": "bbox", "reference": [12, 23, 204, 122], "artifact": "crop"},
    {"name": "left-tip", "kind": "point", "reference": [18, 62], "artifact": "mask"},
    {"name": "lower-notch", "kind": "point", "reference": [133, 126], "artifact": "mask"}
  ]
}
```

Allowed geometry sources are `contour`, `centerline`, `landmarks`, `primitive-fit`, `components`, `master-instance`, `text-layout`, and `raster-placement`.

Allowed feature kinds are `point`, `bbox`, `segment`, `polyline`, `angle`, `distance`, and `count`. Every feature names the source artifact that supports it.

## Multi-part objects

Use `geometry_source: "components"` when independently meaningful children carry separate geometry. Record the overall frame/attachments and then child records with stable IDs, non-aggregate carriers, source artifacts, and numeric features.

Do not duplicate a separate representation database merely to repeat those IDs. The canonical carrier and object identity remain in the job's object inventory; geometry evidence records only the extra reference-derived geometry needed for audit traceability.

## Repeated objects

Use `geometry_source: "master-instance"` only when visible occurrences are genuinely equivalent enough to justify a source prototype. Bind the observed source instance and the visible instance ROIs. If an occurrence differs materially, treat it as a variant or instance-specific object instead.

## Landmark comparison

When a difficult object needs a measured post-draft check, a landmark record may compare candidate coordinates with previously persisted evidence features. Reference coordinates in that record must match the pre-draft evidence; tolerances must remain local and reasonable.

This mechanism is for difficult geometry, not a mandatory second approval path for every object.
