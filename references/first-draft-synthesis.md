# Evidence-led first SVG synthesis

Use this guide when the first SVG would otherwise depend on estimating a complex path from an overall visual impression. The purpose is to let the model remain the semantic author and SVG programmer while grounding its coordinates in compact reference evidence.

This is model-independent. It does not require an image-to-SVG checkpoint or external service. A tracer, segmentation method, or external model may supply a replaceable candidate, but none of them owns the final object structure or acceptance decision.

## The core move

Treat first-draft reconstruction as code generation from a short visual evidence sequence:

1. canvas and panel frame;
2. object registry and component boundaries;
3. geometry-carrier contract and reference-locked coordinates;
4. anchors, crossings, occlusion, and layer order;
5. style and editable text;
6. uncertainty and conservative continuations.

For Tier A, persist the sequence in `qa/geometry-evidence.json` and validate it before detailed path emission. Tier B and support sequences may remain mental or live in scratch notes. Its value is the forced transition from “this looks like a receptor” to “these observed contours, landmarks, offsets, and relations define this receptor.”

Use the schema in `geometry-evidence.md` for Tier A. Do not invent a parallel evidence format.

## Route each object to its geometry carrier

| Observed object | First-draft evidence | SVG representation |
|---|---|---|
| Clean separable flat fill | isolated component mask plus simplified contour | one compact path per meaningful component |
| Thin line, arrow, cable, or branch | observed centerline, endpoints, bends, and width | stroked path plus separate head/markers |
| Truly circular, elliptical, rectangular, or polygonal part | fitted center, extent, angle, and radii/corners | native SVG primitive |
| Irregular protein or organelle | contour candidate plus distinctive landmarks | instance-specific path, not a generic blob |
| Multi-part receptor or complex | separate component evidence plus offsets and overlaps | grouped editable components, not one merged path |
| Repeated chain or motif | one faithful observed master plus trajectory/transforms | `<symbol>`/`<use>` only where equivalence is visible |
| Occluded or low-contrast form | visible landmarks and explicit uncertain spans | simple prior with conservative bridges |
| Reliable label | text content, baseline, alignment, and approximate font metrics | editable `<text>` |

Choose a primitive because the observed geometry supports it, not because primitives are easier to write. Semantic understanding selects and groups the evidence; it must not standardize an irregular observed instance.

For every Tier A item, carry the chosen representation forward as `carrier`, `svg_ids`, and a short visible-evidence statement, then cross-check it against the persisted geometry evidence. Add `marker` and `dash` expectations for a conventional line route. See `representation-semantics.md` for the allowed carriers and contract shape.

## What pixel and contour tools contribute

Raw crop tracing can achieve strong edge similarity while producing path soup from antialiasing, labels, gradients, and neighboring objects. Isolation is the important step: select the semantic component first, then ask the contour tool only for that component's geometry.

Use the returned contour as a drafting scaffold:

- preserve characteristic tips, notches, bends, and proportions during simplification;
- reconstruct dark branches, connectors, and other stroke-like parts as separate centerlines;
- correct joins and ambiguous tips from visible landmarks;
- reject small protrusions or gaps that lack reference evidence;
- restore intentional grouping, fills, strokes, gradients, and layer order in SVG code.

A successful trace proves only that a contour candidate exists. It does not prove correct semantics, representation, editability, or occlusion.

## Synthesize the SVG

- Establish the reference `viewBox`, panels, major anchors, and object placements before fine details.
- Emit stable IDs and meaningful groups so major objects and components remain editable.
- Generate high-identity geometry from its evidence carrier; do not replace it with a memorized category icon.
- Preserve separate paths when components differ in meaning, color, stroke behavior, or overlap.
- Keep arrows, leaders, labels, and markers independent from unrelated filled silhouettes. For a conventional line arrow, the actual visible centerline owns its marker; never create a detached or invisible marker carrier.
- Mark uncertainty internally through conservative geometry or scratch notes; do not turn inferred hidden structure into asserted scientific detail.
- Render at exact reference dimensions immediately after the first Tier A objects are assembled.

## Candidate discipline

Create one primary first draft. For an uncertain Tier A object, create at most one materially different alternative when the uncertainty concerns representation or geometry source—for example, contour evidence versus landmark construction. Random coordinate jitter and many near-identical samples do not add useful evidence.

Compare candidates locally in context. Prefer the one that preserves the observed silhouette, landmarks, relations, and editability. Compactness is a tie-breaker only after fidelity is comparable.

## Separate acceptance gates

Judge the first draft on four independent questions:

1. **Validity** — does the SVG parse, render, and use valid structure?
2. **Representation semantics** — does each Tier A item use the evidence-supported carrier and expected editing behavior?
3. **Perceptual fidelity** — does it match the observed instance, placement, silhouette, and relations?
4. **Semantic editability** — are meaningful objects, components, strokes, and text still independently editable?

Passing one gate does not imply passing the others. Continue with the ordinary local render/compare loop only after the first draft has a defensible evidence source for every Tier A object.
