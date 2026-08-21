# Graphical QA

Graphical-object fidelity is the main QA target. Typography should not dominate unless the user asks for it. This process exists to prevent a false pass caused by one plausible overlay, one aggregate score, or the model remembering why it drew something.

## Correction loop

Run every meaningful repair as diagnosis, scoped intervention, and retest:

1. Inspect the reference and current render before reading the generation rationale or SVG path code. Name the largest visible mismatch in plain visual terms.
2. Open a tight object audit: reference crop, isolated candidate, classification, silhouette mismatch, and edge mismatch.
3. Reuse the object's 3-8 instance-defining features from the initial evidence packet. Mark each feature `pass`, `fail`, or `uncertain`; do not collapse them into one score.
4. Write a compact mismatch record before editing: target ID, failed feature, error class, visible error direction or extent, evidence, proposed edit, and protected IDs or regions.
5. Apply the smallest edit that can test the diagnosis.
6. Render again and repeat the same feature checks. Keep the edit only when the target improved and the protected surface stayed stable.

An attempted repair is not evidence of correctness. If the same critical feature still fails, continue with a different diagnosis or restore the prior.

## Five independent gates

Evaluate these separately. Do not average a failure away:

1. **Validity and safety:** the SVG opens, validates, resolves local fragment references, contains no active or external resource content, and has no forbidden whole-image raster.
2. **Representation semantics and editability:** every Tier A item uses the evidence-supported carrier and behaves like the expected editable object. A structural carrier mismatch fails even when its raster is close.
3. **Geometry and appearance:** important objects match position, scale, silhouette, landmarks, curvature, stroke, and fill.
4. **Relations and topology:** arrows point the right way; containment, attachment, overlap, occlusion, and layer order match the reference.
5. **Perceptual identity:** in an unaided read, each Tier A object looks like the observed instance rather than a generic category icon.

A critical `fail` in any gate blocks acceptance. `Uncertain` is not a pass; accept it only when the reference is genuinely occluded or ambiguous, the uncertainty is recorded, and no unsupported geometry was introduced.

## Coverage inventory

Create a coverage inventory before the correction loop. Give every potentially identity-bearing object or relation a stable ID, a tier, and a reason. The inventory prevents the final check from auditing only the objects that were convenient to isolate.

Every Tier A entry also needs a `representation` contract containing its carrier, owning SVG IDs, and the visible evidence for that choice. Add marker and dash expectations when the reference shows a conventional line route. Read `representation-semantics.md` for the carrier decision and exceptions.

Every Tier A entry must also have a matching object in `qa/geometry-evidence.json`. Run `check_geometry_evidence.py` against the early representation contract before detailed Tier A path emission. The final checker repeats this validation and blocks stale reference hashes, missing source artifacts, missing numeric features, aggregate child mismatches, and unsupported repeated masters.

Automatically classify an entry as Tier A when it is any of the following:

- a distinctive or irregular silhouette, regardless of size;
- a scientifically meaningful arrow, connector, attachment, containment, or overlap relation;
- a reusable master or icon whose shape carries class identity;
- a text or data object whose content or placement carries scientific meaning;
- an object or relation that appears among the largest remaining visible mismatches.

Tier B and support objects may use lighter checks. After every unaided full-figure read, update the inventory and promote newly discovered identity-bearing mismatches. Never omit an object from Tier A merely because it is small, crowded, or absent from the first plan.

## Tier A object audit

Do not treat a full-figure overlay as sufficient. For every Tier A object compare:

- bounding-box position, center, scale, and aspect ratio;
- silhouette extent and local visible-edge alignment;
- characteristic tips, notches, lobes, concavities, bends, or asymmetries;
- curve direction, trajectory, and curvature extrema;
- attachment points, overlaps, occlusion order, and layer order;
- stroke width, cap, join, dash, and outline treatment;
- fill, gradient, highlight, and internal negative space.
- declared carrier, owning SVG IDs, and the smallest expected editing behavior.

For arrows and connectors compare the start, end, intermediate bends, direction, line style, arrowhead, and what each endpoint visibly attaches to. For a conventional line arrow, confirm that the actual visible terminal route owns its marker and that dashed routes use `stroke-dasharray`; a detached or invisible marker carrier blocks acceptance. Connectivity, direction, and representation are explicit checks even when pixel similarity is high.

## Mismatch record and edit scope

Classify the leading error as one or more of: `representation`, `transform`, `shape`, `topology`, `layer-order`, `style`, or `text`. Describe the visible direction when possible, for example “right edge 8-12 px too far left,” “arrowhead attaches to the wrong membrane,” or “constant-width dashed route was encoded as fill fragments.” Avoid vague records such as “still a bit off.”

Before a local correction, define:

- the target SVG ID or minimal set of target IDs;
- the crop or relation being repaired;
- the IDs or regions that must not move or change appearance;
- the expected visible result if the diagnosis is correct.

After the edit, compare the before/after render outside the target region and recheck protected relationships. Rewriting a large group or the whole SVG is a failed local correction unless the unrelated content is demonstrably unchanged.

## Object audit outputs and metrics

`scripts/compare_element.py` isolates one SVG element and creates `audit-board.png` with the reference crop, isolated candidate, confident classification, candidate silhouette, silhouette mismatch, and edge alignment. It also preserves individual PNGs, writes `metrics.json` with the crop, seeds, thresholds, validity, and review signals, and summarizes the gate in `audit-status.txt`.

Read the banner and `audit_validity.status` before reading IoU or edge scores:

- **`invalid`:** the reference or candidate mask is absent, nearly empty, clipped by the crop, or otherwise unusable. Do not use its numeric diagnostics to close the object. Expand the crop, move seeds, change the target ID, or use another audit method.
- **`review_required`:** the masks may represent different scopes or the classifier has weak coverage. Resolve the mismatch by viewing the reference crop, classification, and isolated candidate before metrics can support acceptance.
- **`valid`:** the masks are sufficiently comparable for diagnostic use. This is not a pass; complete the object's characteristic-feature and perceptual-identity checks.

The target scope must match the classified reference scope. A group silhouette compared with one colored component, a whole organelle compared with one cisterna, or a gradient object represented by a tiny flat-color patch is not a valid acceptance comparison. When no valid pixel audit is possible, use a visual object board or relation/text check and record why. A visual object board or relation check must also provide a structured `landmark_audit`; prose and an image path alone cannot close geometry.

Useful diagnostics include:

- confident-pixel error and confident-region IoU;
- reference and candidate bounding boxes, centers, aspect ratios, and deltas;
- connected-component counts as a topology warning;
- bidirectional edge distance and edge F-score;
- the fraction of the crop that the reference classifier can judge confidently.

These outputs are diagnostic only and never generate an automatic pass. If classification is sparse because of occlusion, gradients, labels, or mixed colors, rely more on the original crop and visible-edge overlays. Preserve the prior in ambiguous regions rather than inventing hidden geometry.

The configurable IoU, edge, bounding-box, and center thresholds in `compare_element.py` are mandatory-review triggers, not universal quality thresholds. If a valid audit trips one, inspect and resolve the named discrepancy explicitly. Absence of triggers still does not grant acceptance.

If an attempted audit is `invalid` or `review_required`, disclose and resolve it. Do not omit its sibling `metrics.json`, switch method, and declare a pass. When a final audit cites an audit board whose sibling metrics have either status, the checker requires both `metric_resolution` and a passing structured landmark audit.

When a metric and the rendered comparison disagree, diagnose what drives the number. Prefer the visually stronger candidate only when the discrepancy is explained by text, background, antialiasing, sparse classification, or an irrelevant crop region, and record that reason.

## Full-figure checks

`compare_figure.py` reports MAE/RMSE and edge metrics. Use them for global registration, canvas proportion, and major-layout checks. They do not decide whether one receptor, protein, organelle, arrow, or other instance-specific object is faithful.

After local edits, perform one full-figure read to detect collateral movement, changed layer order, or a locally improved object that now reads incorrectly in context.

## Final audit ledger

Before delivery, create `qa/final-audit.json`. It is a compact record of the completed SVG, coverage and carrier contracts, human feature judgments, evidence, protected-surface checks, the five independent gates, and the final unaided full-figure read. A minimal shape is:

```json
{
  "svg": "../figure.svg",
  "geometry_evidence": "geometry-evidence.json",
  "coverage": [
    {
      "id": "wild-type-er",
      "tier": "A",
      "reason": "dominant irregular silhouette",
      "representation": {
        "carrier": "filled-silhouette",
        "svg_ids": ["wild-type-er"],
        "evidence": "the closed irregular outer boundary carries the organelle identity"
      }
    },
    {"id": "panel-frame", "tier": "support", "reason": "layout support"}
  ],
  "objects": [
    {
      "id": "wild-type-er",
      "status": "pass",
      "audit_method": "object-metrics",
      "metrics": "objects/wild-type-er/metrics.json",
      "critical_features": {
        "frame": "pass",
        "silhouette": "pass",
        "landmarks": "pass",
        "relations": "pass",
        "identity": "pass"
      },
      "protected_surface": "pass",
      "evidence": ["objects/wild-type-er/audit-board.png"],
      "landmark_audit": "objects/wild-type-er/landmarks.json",
      "review_resolution": "The width trigger was inspected against the original crop and corrected."
    }
  ],
  "gates": {
    "validity_editability": "pass",
    "representation_semantics": "pass",
    "geometry_appearance": "pass",
    "relations_topology": "pass",
    "perceptual_identity": "pass"
  },
  "full_figure_recheck": "pass",
  "remaining_mismatches": [
    {"description": "minor font-metric difference", "impact": "low", "reason": "source font unavailable"}
  ]
}
```

Allowed Tier A audit methods are `object-metrics`, `visual-object-board`, `relation-check`, and `text-check`. An `object-metrics` record must reference new-format metrics whose audit validity is `valid`. If its review triggers fire, add a concrete `review_resolution` and a passing `landmark_audit`. A `visual-object-board` record must include `why_no_valid_metrics` and a passing `landmark_audit`. A `relation-check` also needs a landmark audit of endpoints, bends, or attachment anchors. Evidence paths must exist.

The landmark file schema is defined in `geometry-evidence.md`. Each measured feature must name its pre-draft `evidence_feature`; the checker rejects a changed ROI, feature kind, or reference coordinate, recomputes reference/candidate deltas, and rejects oversized self-selected tolerances. When an audit board reveals invalid or review-required sibling metrics, add a concrete `metric_resolution`; the landmark file is the structured alternative evidence, not a decorative attachment.

The `svg` path is resolved relative to the ledger. For every Tier A coverage item, the checker requires a representation contract, resolves its `svg_ids`, and applies carrier-specific checks. It also blocks unresolved local references, full-canvas raster substitution, and marker owners that are not visible stroked elements. These checks cover deterministic structure; the human `representation_semantics` gate covers evidence-dependent choices and expected editing behavior.

Run:

```bash
python "<skill-dir>/scripts/run_tool.py" check_final_audit qa/final-audit.json
```

The checker blocks delivery when the completed SVG, Tier A geometry evidence, or a Tier A representation contract is missing; the reference hash or a source artifact is stale; aggregate child contracts or repeated-master proof are incomplete; a declared SVG ID or deterministic carrier check fails; a Tier A audit or required landmark audit is missing; attempted invalid/review-required metrics are concealed or unresolved; a critical feature or protected surface is unresolved; any independent gate fails; the full-figure recheck is absent; or a remaining mismatch is not explicitly low-impact. Do not call the work done until it exits successfully.

## Improvement and stopping gate

Accept a patch only when it improves the named failed feature, passes the same recheck that exposed the problem, and does not create uncontrolled change elsewhere.

Reject a candidate when:

- the numerical gain is tiny but the path is much more complex;
- the object becomes more generic, symmetrical, or smoothed;
- characteristic features disappear;
- ambiguous or occluded regions change substantially without evidence;
- the candidate improves background or text pixels more than target geometry;
- an unrelated object, connector, label, or layer changes during a scoped repair.

Stop only when Tier A audit cards have no unresolved critical failures, relationships read correctly, the largest remaining errors are explicitly identified as low-impact typography, antialiasing, tiny color shifts, or minor decoration, and the final audit ledger passes `scripts/check_final_audit.py`.
