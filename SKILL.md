---
name: reconstruct-editable-figure
description: Reconstruct a supplied scientific or technical figure as a near-1:1 editable SVG using reference-locked geometry and render/compare QA. Use for schematics, pathways, workflows, diagrams, and mixed raster/vector figures; not for redesign, loose style imitation, or photo-only vectorization.
---

# Reconstruct Editable Figure

Rebuild the supplied reference rather than redesigning it. The reference is the source of truth.

Use the lightest process that gives a faithful, editable result for Tier B and support work. Tier A geometry has one mandatory evidence gate: reference-derived constraints must be persisted and validated before detailed paths are emitted. Let the model supply semantics and assembly, but let the reference supply identity-bearing geometry.

## Runtime and path discipline

Resolve `<skill-dir>` to the directory containing this `SKILL.md`. Invoke every bundled helper through the standard-library dispatcher, using its absolute path while leaving input and output paths relative to the user's current workspace:

```bash
python "<skill-dir>/scripts/run_tool.py" <helper> [arguments]
```

The dispatcher checks the requested helper's actual imports, tries the current interpreter first, then discovers other installed Python interpreters. It prints the interpreter it selected. Do not conclude that a package is absent from the system after testing only one `python` executable, and do not silently install packages. If no compatible interpreter exists, report the checked interpreters and use `<skill-dir>/requirements.txt` only after environment changes are authorized. `RECONSTRUCT_EDITABLE_FIGURE_PYTHON` may explicitly select an absolute Python executable when needed.

Pixel-assisted helpers use CairoSVG and therefore also need the native Cairo library. On Windows this is commonly supplied by a GTK runtime; follow CairoSVG's platform installation guidance rather than assuming the Python wheel alone provides the DLL. Deterministic JSON/XML validation helpers do not require Cairo.

Treat supplied SVGs as untrusted input. The validators and render helpers reject active content, external resources, local file references, and linked stylesheets. When a genuine raster-native component must remain in the deliverable, keep it as a scoped `<image>` with embedded base64 raster data rather than a file or network URL.

## Essential invariants

- Recover the **observed instance**, not the conceptual category. A recognizable but generic receptor, organelle, protein, arrow, or icon is wrong when the reference has a distinctive shape.
- Normally lock the SVG to the reference canvas with `viewBox="0 0 W H"` and work in reference coordinates.
- Preserve content, relationships, panel structure, dominant silhouettes, scale, arrow direction, overlap, and layer order.
- Use semantics to understand and group an object, never to overwrite visible evidence with a canonical form.
- For a Tier A object, do not generate a long SVG path directly from an unstructured visual impression. First choose its geometry carrier and capture reference-locked constraints; synthesize the path from that evidence.
- For every Tier A item, persist the exact reference, ROI, geometry source, source artifacts, planned SVG IDs, and 3–8 numeric features in `qa/geometry-evidence.json`. Mental evidence is not sufficient for Tier A.
- Any required final landmark audit must bind every comparison to those pre-draft features through `evidence_feature`; it may not redefine the ROI, feature type, or reference coordinates after seeing the candidate.
- Treat the geometry carrier as a testable representation contract, not a drafting suggestion. A close raster match cannot compensate for a Tier A line encoded as a filled outline, reliable text encoded as paths, an unsupported repeated master, or another carrier mismatch.
- Preserve visible irregularity, asymmetry, awkwardness, and local variation when they contribute to the reference's identity.
- Do not invent unreadable text, hidden geometry, data, labels, or scientific relations. In ambiguous regions, prefer a modest continuation of existing geometry and do not present it as observed fact.
- Never hide the whole reference image behind the SVG or use large raster crops to fake editability.
- Do not use an image-generation model to redraw the whole figure.
- Keep major objects meaningfully editable. Editability means useful object boundaries and groups, not maximizing the number of vector nodes.
- Do not overwrite the only source file; write a new or versioned result.

## Choose what fidelity means for this figure

Adapt emphasis to the actual reference instead of applying one universal ranking:

- **Shape-first** — default for finished biological and scientific mechanism schematics. Distinctive object silhouettes and trajectories dominate.
- **Relation-first** — useful for workflows and engineering diagrams. Nodes, labels, connectors, anchors, and direction may be equally important.
- **Text/data-critical** — useful when labels, values, axes, or annotations carry essential content. Treat them as high-priority objects rather than late decoration.
- **Hybrid** — use different emphasis by panel or object in mixed figures.

When uncertain, preserve content and relationships first, then ask which visible mismatch would make a viewer say “this is not the same figure.”

## The reconstruction loop

### 1. Orient to the reference

- Read the exact width and height and notice panel boundaries, large empty regions, and the overall visual rhythm.
- If the source is a PDF, PPTX, or existing SVG, quickly check whether usable vector objects or text can be recovered before tracing pixels.
- Identify the few graphical objects or relations that carry most of the figure's identity. Usually this is 3–8 objects for a simple figure; use more only when the reference genuinely requires it.
- Start a coverage inventory with stable object/relation IDs and classify each entry as Tier A, Tier B, or support. Promote any distinctive silhouette, scientifically meaningful connector or attachment, identity-bearing repeated master, scientifically meaningful text/data object, or current largest mismatch to Tier A even when it is small.
- Write the Tier A representation contracts to `qa/representation-contract.json` early enough to cross-check geometry evidence before drafting.
- Run `scripts/inspect_figure.py` when dimensions or palette are unclear. Do not run it by habit when direct inspection is sufficient.

### 2. Read each important object as evidence

Before drawing a difficult object, notice:

- its bounding box, aspect ratio, orientation, and center of mass;
- 3–8 characteristic features such as tips, notches, lobes, necks, concavities, bends, crossings, or asymmetric spacing;
- which boundaries are visible, occluded, antialiased, or uncertain;
- its stroke character, fill behavior, component spacing, and overlap with neighbors.
- whether its meaningful geometry is a filled silhouette, a centerline/trajectory, a set of primitives, or a multi-part assembly.

Before emitting the first SVG for a difficult Tier A object, turn these observations into a compact evidence packet:

- **frame** — canvas, ROI, placement, scale, and orientation;
- **identity** — semantic group and component boundaries;
- **geometry** — isolated contour candidate, centerline, supported primitive parameters, or observed landmarks;
- **representation** — primary carrier, owning SVG IDs, and the visible evidence supporting that choice;
- **relations** — anchors, crossings, occlusion, and layer order;
- **style** — fill, stroke, gradient, and text treatment;
- **uncertainty** — which geometry is directly observed and which part is only a conservative continuation.

Persist every Tier A packet in `qa/geometry-evidence.json`; only Tier B and support observations may remain mental or live in brief scratch notes. Run `scripts/check_geometry_evidence.py` before emitting detailed Tier A paths. The first draft must be synthesized from this evidence, not guessed from an overall visual impression.

Read `references/geometry-evidence.md` for the required schema, multi-part and repeated-master rules, and the structured landmark audit used when flat object metrics are unsuitable.

Use `references/reconstruction-plan.md` only for dense, multi-panel, or easily confused figures; no separate planning schema is required for ordinary work. Every Tier A item must still receive a compact representation contract in the final coverage ledger. Read `references/representation-semantics.md` when pixels could plausibly be reproduced by different SVG structures, especially for strokes, arrows, dashes, text, primitives, repeated units, effects, or raster/vector boundaries. Read `references/first-draft-synthesis.md` when first-pass geometry is likely to drift, especially for irregular, multi-part, repeated, or mixed-representation Tier A objects.

### 3. Choose the geometry source, then build from the outside in

Before writing a high-identity path, make an object-level routing decision. The routing decision and its evidence record are mandatory for Tier A; the specific recovery technique remains adaptive:

- for a clean, color-separable filled component, use `scripts/recover_flat_object.py` once as the initial geometry candidate instead of first inventing the contour by eye;
- for a stroke, arrow, cable, chain, or trajectory, reconstruct the observed centerline and apply stroke styling rather than tracing both outer edges;
- for genuinely regular circles, ellipses, rounded rectangles, and polygons, recover their parameters and use native primitives rather than preserving antialias noise as path nodes;
- for reliably readable labels, keep editable text; for visibly equivalent repeated instances, approve one real master before using `<symbol>`/`<use>`;
- for a multi-part object, route components separately and recover only the parts whose pixels are genuinely separable;
- for occluded, crowded, low-contrast, or ambiguous geometry, draw from observed landmarks and preserve a simple prior.

Treat recovered geometry as a compact drafting scaffold, not automatically as finished artwork. Keep it only when its characteristic tips, notches, bends, and proportions survive simplification.

- Establish canvas, panels, large placements, and major relationships before fine contour work.
- Reconstruct high-identity objects from observed coordinates and landmarks, not from a newly invented layout.
- Start with a compact, understandable vector shape. Add control points only when they preserve a visible feature.
- When the reference shows a conventional selectable line arrow, make its actual visible terminal centerline own the marker. Put dashes on the same visible route with `stroke-dasharray`; do not use a detached or invisible marker carrier. Use a filled silhouette only when the reference actually shows a block, tapered, calligraphic, or otherwise non-line arrow.
- For repeated units, reconstruct the clearest real instance first. Reuse it only if the other instances truly support the same master; otherwise use small variants.
- A Tier A `multi-part`, `relation`, or `composite` contract must identify its meaningful child carriers and SVG IDs. A Tier A `repeated-master` contract must identify the master, the observed source instance, and every claimed equivalent instance.
- Keep multi-part objects componentized when their spacing, color, or overlap matters.

Read `references/instance-fidelity.md` for dense biological or technical schematics where category reconstruction is a serious risk.

### 4. Use assistance selectively

Pixel assistance does not need to wait for a failed manual draft when a clean visible silhouette already provides better geometry. Otherwise choose the least aggressive method likely to improve the specific object:

- direct manual path adjustment for clear geometry, arrows, small crowded details, and strongly occluded shapes;
- `scripts/recover_flat_object.py` for a clean separable filled silhouette, including an initial high-identity candidate;
- `scripts/refine_object_with_prior.py` when a reasonable path already exists and visible pixels can refine it;
- a local replaceable raster only when pixels themselves carry the information or vectorization would become meaningless clutter.

Do not trace an entire crop containing text, neighboring objects, gradients, and antialiasing merely because the rendered result looks close. Recover the intended component, then restore semantic strokes, fills, grouping, and layer order explicitly.

For an uncertain high-identity object, it can be useful to make one alternate candidate and compare them. Do not create branches for every element or keep a candidate merely because it was generated automatically.

Read `references/method-selection.md` before using pixel-assisted recovery on an ambiguous object.

### 5. Render, look, and correct

Render at the exact reference dimensions, then correct through a diagnosis-intervention-retest loop. Do not pass a figure merely because the global overlay looks plausible or one repair attempt was made.

1. Perform an unaided full-figure read, name the largest remaining mismatch, and update the coverage inventory. A newly noticed identity-bearing mismatch becomes Tier A and cannot be omitted because it is small or was missed in the first plan.
2. Audit the affected Tier A object in a tight crop. Reuse its 3-8 characteristic features from the evidence packet and mark each `pass`, `fail`, or `uncertain`.
3. Before editing, record the target ID, failed feature, error class, visible direction of error, evidence, and the smallest proposed change. Also name the IDs or regions that must remain unchanged.
4. Change only the target or the smallest supporting relation. Do not rewrite unrelated objects during a local correction.
5. Render again and repeat the same object checks. Keep the change only if the failed feature improves and the protected objects or regions remain stable.

Judge five gates independently: SVG validity/safety, representation semantics/editability, object geometry and appearance, relations/topology, and unaided perceptual identity. A critical failure in one gate cannot be averaged away by strong scores in another. In particular, pixel metrics never repair a carrier mismatch. A global overlay is useful for registration; it is not sufficient evidence that an important object is correct.

Use `scripts/compare_figure.py` for global registration and `scripts/compare_element.py` for an object audit board and local diagnostics. Read `audit_validity.status` before interpreting any number: `invalid` blocks metric use, `review_required` demands a scope/coverage resolution, and `valid` only means the numbers are usable evidence. Review triggers are signals to inspect, not universal pass thresholds. Numerical metrics never grant an automatic pass.

Do not switch an `invalid` or `review_required` object audit to `visual-object-board` and close it with prose. Visual-only and relation audits require a structured landmark audit; valid metrics with mandatory review triggers require the same measured resolution.

Read `references/qa.md` before accepting or rejecting a correction, especially when visual comparison and a metric disagree.

## Improvement gate

Accept an automated or pixel-assisted candidate only when, in context, it:

- better preserves the target object's silhouette, landmarks, trajectory, or visible edges;
- does not erase characteristic irregularities or make the object more generic;
- does not make unsupported changes in occluded or ambiguous regions;
- preserves neighboring objects, relationships, and geometry outside the intended ROI;
- remains reasonably understandable and editable.

Reject it when the apparent gain comes mainly from background, text, antialiasing, excessive smoothing, or a large increase in meaningless nodes. When evidence is mixed, keep the simpler prior and adjust it manually.

## Practical priorities

Unless the chosen fidelity emphasis says otherwise:

1. content and relationship correctness;
2. high-identity object shape, position, scale, and aspect ratio;
3. major arrows, trajectories, overlap, and layer order;
4. repeated-master fidelity and supporting geometry;
5. stroke, fill, gradients, internal decoration, and typography.

Typography moves upward whenever it carries scientific, technical, or data meaning. Do not spend time matching a font while a dominant object is visibly wrong, but do not treat important text as decoration.

## Useful commands

```bash
python "<skill-dir>/scripts/run_tool.py" check_env
python "<skill-dir>/scripts/run_tool.py" inspect_figure reference.png
python "<skill-dir>/scripts/run_tool.py" check_geometry_evidence qa/geometry-evidence.json --contract qa/representation-contract.json
python "<skill-dir>/scripts/run_tool.py" render_svg figure.svg --reference reference.png --output preview.png
python "<skill-dir>/scripts/run_tool.py" compare_figure reference.png figure.svg --output-dir qa/full
python "<skill-dir>/scripts/run_tool.py" validate_svg figure.svg --contract qa/representation-contract.json
```

For a difficult object:

```bash
python "<skill-dir>/scripts/run_tool.py" recover_flat_object reference.png \
  --crop 110,80,90,130 --seed 150,120 --seed 150,180 \
  --output recovered.svg --preview recovered-preview.png

python "<skill-dir>/scripts/run_tool.py" compare_element reference.png figure.svg \
  --element-id bcr-left --crop 520,70,230,390 \
  --object-seed 640,160 --background-seed 540,90 \
  --output-dir qa/bcr-left

python "<skill-dir>/scripts/run_tool.py" refine_object_with_prior reference.png figure.svg \
  --element-id left-er --crop 10,20,210,130 \
  --object-seed 70,55 --background-seed 25,35 \
  --output figure-refined.svg --qa-dir qa/left-er

python "<skill-dir>/scripts/run_tool.py" check_final_audit qa/final-audit.json
```

All coordinates are absolute reference-image coordinates. Put seeds in clearly visible interiors or backgrounds, not on antialiased borders, labels, highlights, or unrelated occluders. The refinement crop must fully contain the target path.

## Stop and deliver

Stop when the high-identity objects and relations read as the observed instance, the largest remaining differences are low-impact, and another pass is unlikely to create a meaningful improvement. Do not chase tiny metric gains or typography pixels indefinitely.

Before calling the result final, create `qa/final-audit.json` from the completed coverage inventory and run `scripts/check_final_audit.py`. The ledger must name the completed SVG and `geometry_evidence`, give every Tier A item a representation contract, and provide measured landmark audits where required. The checker resolves SVG IDs, cross-checks geometry provenance, and applies the carrier and audit gates. A nonzero exit blocks delivery; do not describe the reconstruction as done merely because audits were attempted. Use the schema and rules in `references/qa.md`.

Before delivery, verify:

- the SVG opens and passes `scripts/validate_svg.py`;
- no whole-image raster is hidden inside it;
- `qa/geometry-evidence.json` passes independently against the representation contract and binds the exact reference hash;
- important objects are separate, instance-specific, and reasonably editable;
- every Tier A carrier is supported by visible reference evidence and matches its declared SVG structure;
- conventional arrows/connectors use visible centerlines that own their markers; no invisible or detached marker carrier remains;
- text is editable when reliably known;
- raster content is scoped, honest, replaceable, and embedded without a file or network URL;
- the preview preserves the reference proportions;
- every Tier A object has a completed object audit, with no critical feature left failed or unjustifiably uncertain;
- visual-only or relation audits have passing measured landmark files, and unusable attempted metrics have an explicit structured resolution;
- every major mismatch was resolved or explicitly accepted as low-impact, rather than merely receiving one correction attempt;
- local correction passes preserved the objects and regions declared outside the edit scope;
- the final audit ledger covers every Tier A item, all five gates and the full-figure recheck pass, and `scripts/check_final_audit.py qa/final-audit.json` exits successfully.
