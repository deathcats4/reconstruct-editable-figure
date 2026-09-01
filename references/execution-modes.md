# Execution modes

All modes use the same one-to-one reconstruction target. Additional review or traceability does not change the fidelity standard.

| Concern | light | standard | audit |
|---|---|---|---|
| One-to-one reconstruction target | required | required | required |
| Portable SVG gate | required | required | required |
| Separate final whole-figure review | maker check only | required | required |
| Independent reviewer | no | preferred when available | required |
| Disclosed `self-second-pass` fallback | no receipt | allowed if independence is unavailable | not allowed |
| Pipeline final-review receipt | no | required when pipeline is used | required |
| Audit evidence | no | no | proportionate to concrete risks |

## Light

Use only for genuinely simple figures. Reconstruct the observed instances, inspect the result, run the portable gate, and deliver. Do not choose light merely because the user asks for speed. An explicitly rough or time-limited result is a draft.

Do not create audit artifacts or a final-review receipt.

## Standard

Standard is the default. Reconstruct by practical drawing groups and place important groups into the whole figure promptly so scale, placement, spacing, overlap, z-order, relations, and local geometry can be checked in context. Do not mechanically clone repeated final geometry.

After export, run the portable gate. Then perform a separate final review:

- Prefer a genuinely separate reviewer agent/session when the runtime provides one. Withhold the maker's self-assessment and proposed fixes.
- If no independent reviewer capability exists, perform a clean second-pass self-review with maker notes/proposed fixes withheld where possible. Label it `self-second-pass`, record why independence was unavailable, and disclose the reduced assurance. Never invent a separate reviewer.

Ordinary standard work does not require `figure_pipeline`. Use the pipeline only when resumability is requested or genuinely useful. A standard pipeline job records final review in `qa/final-review.json`.

## Audit

Audit is standard plus explicitly authorized, proportionate traceability and resumability. Use stable object IDs, geometry evidence, masks, ROI review, or representation contracts only when they address a concrete risk.

Audit requires a genuinely independent reviewer. There is no self-review fallback. If the runtime cannot supply one, complete feasible reconstruction/evidence work but report the audit review gate as unmet.

## Review receipt

Use `"schema_version": 2` for standard/audit pipeline receipts.

Independent review:

```json
{
  "schema_version": 2,
  "mode": "standard",
  "review_method": "independent",
  "producer": "maker-agent",
  "reviewer": "review-agent",
  "independence": {
    "kind": "separate-agent",
    "maker_assessment_withheld": true
  },
  "reference": {"path": "reference.png", "sha256": "<64 hex>"},
  "candidate": {"path": "editable.svg", "sha256": "<64 hex>"},
  "checked": ["content", "relations", "geometry", "appearance", "editability"],
  "decision": "pass",
  "blockers": []
}
```

Allowed `independence.kind` values are `separate-agent` and `separate-session`. A different reviewer string alone is not proof of separation.

Standard-only fallback:

```json
{
  "schema_version": 2,
  "mode": "standard",
  "review_method": "self-second-pass",
  "producer": "maker-agent",
  "reviewer": "maker-agent",
  "independence_unavailable_reason": "runtime exposes no separate reviewer",
  "reference": {"path": "reference.png", "sha256": "<64 hex>"},
  "candidate": {"path": "editable.svg", "sha256": "<64 hex>"},
  "checked": ["content", "relations", "geometry", "appearance", "editability"],
  "decision": "pass",
  "blockers": []
}
```

Do not include an `independence` declaration on a `self-second-pass` receipt. Audit rejects this method.

Validate with:

```bash
python "<skill-dir>/scripts/run_tool.py" check_final_review qa/final-review.json --expected-mode standard
```

The validator checks the declared separation, maker-assessment withholding, producer/reviewer identity, required review areas, mode, and exact file hashes. It cannot independently prove how the runtime created the reviewer, so declarations must be truthful.
