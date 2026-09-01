# Audit mode

Audit mode adds proportionate traceability and resumability around the normal one-to-one reconstruction. It is the most structured mode, but it must not create a second reconstruction process, a second object database, or artifacts that address no concrete risk.

Keep a stable audit backbone: a resumable job directory, canonical tracked-object inventory, portable SVG validation, and an independent final review receipt. Add the remaining controls selectively when they prevent a specific error, resolve ownership or geometry ambiguity, support recovery, or provide evidence the user actually needs.

## Canonical object inventory

`object-inventory.json` is the source of truth for tracked object identity, bbox, carrier, z-order, components, and reconstruction status. Track objects whose coverage, ownership, geometry, or status genuinely benefits from stable records. Do not create full records for every trivial mark merely to maximize inventory coverage; the SVG may still keep those visible marks separately editable.

## Tier A geometry evidence

Before deterministic Tier A recovery, create `qa/geometry-evidence.json` and validate it:

```bash
python "<skill-dir>/scripts/run_tool.py" check_geometry_evidence qa/geometry-evidence.json
```

Evidence binds the exact reference hash, ROI, and measurable reference-derived geometry. Use it when a durable basis is needed to prevent identity-bearing or scientifically sensitive geometry from being drawn from convention instead of the observed source.

Do not require this evidence for ordinary labels, simple frames, or low-risk decoration just to increase record count.

## ROI/mask review

Use ROI review only when ownership is genuinely ambiguous: overlapping same-color objects, crowded composites, multi-part objects, or relation geometry that cannot be isolated by a rectangle alone.

```bash
python "<skill-dir>/scripts/run_tool.py" export_roi_atlas figure-job
python "<skill-dir>/scripts/run_tool.py" check_roi_review figure-job qa/roi-review/roi-decisions.json
```

All job-controlled paths must stay inside the job directory. A mask should isolate the target rather than merely restating its bounding box.

## Representation contracts

Use a representation contract only when a consequential semantic carrier choice needs proof: centerline vs silhouette, editable text, multi-part ownership, repeated-master identity, or relation routes.

Validate with:

```bash
python "<skill-dir>/scripts/run_tool.py" validate_svg source.svg --contract qa/representation-contract.json
```

Do not require a representation record for a self-evident or trivial object.

## Diagnostics

Use `compare_figure` or `compare_element` only when a visual mismatch needs measurement or a local candidate needs comparison. Scores are diagnostic only; they never accept an object or figure automatically. Keep drawing decisions in the reconstruction workflow instead of creating a second QA process.

## Independent final review

Use the compact receipt in `references/execution-modes.md` with `"mode": "audit"`, bind the exact reference and `editable.svg` hashes, and review both the whole figure and locally enlarged complex or identity-bearing groups.

Do not create a second final ledger that repeats geometry, carriers, object coverage, ROI decisions, and evidence already stored elsewhere.
