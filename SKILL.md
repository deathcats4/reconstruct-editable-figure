---
name: reconstruct-editable-figure
description: Reconstruct a supplied scientific or technical figure as a one-to-one faithful, portable, meaningfully editable SVG. Use when the user provides or references a PNG, JPEG, WebP, PDF, or SVG figure/diagram and asks to recreate, redraw, trace, vectorize, reproduce, or make it editable. Preserve the observed geometry of each visible instance rather than redesigning from semantic meaning or cloning a template. Do not use for designing a new figure from prose when there is no reference to reconstruct.
license: MIT
---

# Reconstruct Editable Figure

Rebuild the supplied reference on its original canvas as an editable SVG. The reference is the source of truth. Preserve visible content, scientific or technical relations, distinctive silhouettes, panel structure, scale, direction, overlap, z-order, color, appearance, and readable text to the limit of what the source actually reveals.

## Scope

- Reconstruct an existing visual. Do not use this skill to design a new figure from prose alone.
- If a PDF contains multiple plausible target pages, a source contains multiple unrelated figures, or the intended region cannot be inferred safely, identify the ambiguity rather than silently choosing one.
- If the user requests one panel or region, preserve that region's observed geometry and enough surrounding context to keep its relations understandable.
- Prefer trustworthy source-native SVG/PDF vectors and editable text when available.
- If text, hidden geometry, data, labels, or relations cannot be recovered reliably, preserve the uncertainty rather than guessing.
- The primary deliverable is `editable.svg`. Create a raster preview only when it helps inspection or the user requests one.

## Fidelity rules

Use an object's name only to locate what to inspect. Do not use its category, familiar iconography, another occurrence, or domain convention to decide its geometry.

- Reconstruct every visible instance from that instance's own contour, pose, size, spacing, overlap, internal parts, attachments, and irregularities.
- Shared identity does not imply shared final geometry. Reuse construction methods when useful, but do not mechanically clone final shapes unless the reference actually shows matching geometry.
- Efficiency may reduce overhead, not observation or fidelity.
- Do not invent unreadable text, hidden geometry, data, labels, or scientific/technical relations.
- Do not hide the full reference raster behind nominal vector geometry and call the result editable.
- Do not use image generation to redraw the whole figure.

## Runtime and safety

Requires Python 3.10+. Core SVG and review checks use the standard library; image, rendering, and PDF helpers may require packages listed in `requirements.txt`. Network access is not required.

Resolve `<skill-dir>` to the directory containing this `SKILL.md`. Run bundled helpers with:

```bash
python "<skill-dir>/scripts/run_tool.py" <helper> [arguments]
```

Do not install dependencies without authorization. Treat SVG input as untrusted. Reject active content, external resources, local file references, linked stylesheets, and other unsafe SVG features.

Read `references/helper-catalog.md` only when you need to choose a helper.

## Mode

Use `standard` by default. All modes keep the same reconstruction fidelity target.

- `light`: only for genuinely simple figures; maker review plus portable SVG validation.
- `standard`: reconstruction, portable SVG validation, and a separate final whole-figure/key-local review. Prefer an independent reviewer when available. If none exists, use a clearly disclosed `self-second-pass`; never simulate independence.
- `audit`: standard reconstruction plus explicitly authorized traceability/resumability and a genuinely independent final reviewer. Audit has no self-review fallback.

Do not choose `light` merely because the user asks for speed. If the user explicitly requests a rough or time-limited result, label it as a draft. Enter `audit` only with explicit user authorization.

Independent review is a capability, not a reviewer label. For an independent receipt, declare whether separation came from a `separate-agent` or `separate-session`, and state that the maker's assessment was withheld only when true.

Read `references/execution-modes.md` only when the mode or review receipt needs clarification.

## Reconstruction workflow

For difficult figures, read `references/reconstruction-core.md` before drawing.

1. Inspect the full reference. Establish the canvas, major regions, primary shapes, text blocks, relations, overlap, and z-order. Recover trustworthy source-native material first when available.
2. Make a short working plan covering major regions, practical drawing groups, important layer dependencies, and the intended construction method for each group.
3. Establish only enough whole-figure layout to place later work correctly. Do not default to a polished one-shot draft.
4. Reconstruct by practical drawing group. Complex identity-bearing structures may stand alone; simple repeated marks, connectors, text, or legend elements may be batched only when each final occurrence remains individually observed.
5. Use native primitives for genuinely regular geometry, centerlines for constant-width routes and ordinary line arrows, filled paths for distinctive silhouettes, separate editable parts for visible boundaries, and `<text>`/`<tspan>` for reliable labels.
6. Place each important group into the whole figure promptly and compare it in context. Correct scale, position, spacing, overlap, z-order, relations, contour, pose, and internal structure from the reference.
7. If an interpretation is clearly wrong, re-inspect the evidence and redraw or regroup it. Use crops, overlays, measurements, masks, or pixel comparisons only when they answer a specific unresolved question.
8. Review the completed figure at whole-figure and useful local scales. Correct material visible mismatches that the source allows you to resolve; document source or tool limitations that prevent reliable recovery.
9. Export `editable.svg`, run the portable gate, fix every blocker, and rerun it after any later visual edit.
10. Complete the selected mode's final review truthfully and report any material source or review limitation.

## Portable editable SVG

`editable.svg` must be broadly portable and meaningfully editable:

- explicit `viewBox` matching the reference canvas;
- ordinary SVG 1.1-compatible elements and presentation attributes;
- meaningful visible objects in named groups with unique IDs;
- repeated visible objects separately selectable;
- no `<use>` or `<symbol>` in the portable file;
- arrowheads as ordinary path/polygon geometry grouped with the shaft;
- no stylesheet dependency, scripts, `foreignObject`, linked assets, external fonts, filters, masks, or clip paths;
- editable text retained when reliable;
- raster content embedded only when it is honestly raster-native and vectorization would destroy meaning.

If the working SVG uses reusable definitions or CSS, export and validate with:

```bash
python "<skill-dir>/scripts/run_tool.py" export_editable_svg source.svg editable.svg
python "<skill-dir>/scripts/run_tool.py" check_editable_svg editable.svg
```

If an unavoidable local raster is embedded, validate with `--allow-embedded-raster`. Read `references/portable-editable-svg.md` for the supported subset.

## Final review

For pipeline-based `standard` or `audit` work, bind final review to the exact reference and candidate hashes in `qa/final-review.json` and validate it with `check_final_review`.

Use review receipt schema version 2. An independent receipt must declare `independence.kind` as `separate-agent` or `separate-session`, set `maker_assessment_withheld` truthfully, and use a reviewer identity distinct from the producer. Standard may instead use `review_method: self-second-pass` with a non-empty reason why independence was unavailable. Audit requires an independent review and rejects self-review.

Audit-only evidence belongs in `references/audit-mode.md` and `references/geometry-evidence.md`. Do not create audit artifacts in ordinary light/standard work merely to make the process look complete.

## Delivery

Before claiming the selected mode passed, verify that visible reference content is represented or conservatively documented as unrecoverable; reconstructed geometry comes from observed instances; relations and arrow directions are correct; important contour, structure, scale, placement, spacing, overlap, z-order, color, and appearance mismatches have been addressed; and `editable.svg` passes the portable gate after the last visual edit.

Deliver the SVG with concise notes about material source limitations, explicit draft constraints, or reduced review assurance. Do not hide those limitations behind a generic success claim.
