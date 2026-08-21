# Reconstruction fidelity plan

Use a compact internal plan only when the figure is dense enough that relationships, variants, or QA status are easy to lose track of. This optional plan is separate from the mandatory Tier A geometry evidence in `geometry-evidence.md`; Tier B/support planning may remain mental.

Start with one perceptual question: **which mismatches would make a viewer say this is not the same figure?** Those objects or relations deserve the precision budget.

For each important object record:

- id
- tier: A / B / support
- ROI: x,y,w,h
- representation contract: carrier / SVG IDs / visible evidence / optional marker and dash behavior
- distinctive features
- reconstruction method
- repeated-master status
- QA status

Optional internal form when structured notes genuinely help:

```json
{
  "canvas": [1500, 1024],
  "objects": [
    {
      "id": "bcr-left",
      "tier": "A",
      "roi": [520, 70, 230, 390],
      "type": "multi-part-icon",
      "representation": {
        "carrier": "multi-part",
        "svg_ids": ["bcr-left"],
        "evidence": "separate arms and stems have independent fills, strokes, spacing, and overlap"
      },
      "features": ["long narrow arms", "angled tips", "lower vertical stems", "asymmetric spacing"],
      "method": "reference-locked manual + local pixel refinement",
      "master": false,
      "qa": "pending"
    }
  ]
}
```

## Tier meanings

- **A**: shape mismatch makes the whole figure look wrong. Must receive local QA.
- **B**: important supporting geometry. Refine after Tier A.
- **support**: labels, minor decoration, and low-impact details that do not carry scientific meaning. Do not consume precision budget before A/B geometry is stable.

Every Tier A entry must have a representation contract and a matching record in `qa/geometry-evidence.json` before detailed path emission. Choose the carrier from `representation-semantics.md`; do not infer it from the implementation after drawing. The contract travels into the final coverage ledger so the validators can check the declared SVG IDs and geometry provenance.

## Method choices

- `flat-fill`: color-guided silhouette recovery is likely useful.
- `prior-refine`: current path is reasonable but visible edge can be improved.
- `manual-centerline`: arrow/thin line/trajectory.
- `multi-part-master`: reconstruct parts from a clear instance, then group/reuse.
- `local-raster`: only true continuous-pixel content.

## Gate discipline

A method choice is a hypothesis, not a command. If local QA shows it is worse than the prior, reject it and switch method.

Keep the plan disposable. Update it when direct visual evidence contradicts the initial classification; do not force the reconstruction to follow an early plan that turned out to be wrong.
