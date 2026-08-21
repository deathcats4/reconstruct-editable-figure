# Method selection

Use the least aggressive method that reliably improves the **observed instance**.

Tools are optional. Do not assume that every object must be hand-drawn first, and do not assume that every object must be traced. Before drafting a Tier A object, decide whether its most reliable geometry source is a visible filled silhouette, an observed centerline, simple primitives, or manual landmarks.

A clean separable silhouette can be recovered before a manual draft. This avoids asking the model to estimate a long path from sight when the pixels already contain direct geometric evidence. Continue drawing directly when recovery would capture neighboring objects, text, gradients, or the wrong representation.

## 1. Reference-locked manual vector reconstruction

Best default for:

- assembly and spacing of multi-part receptors/antibodies;
- arrows and connectors;
- thin black line art;
- labels and leaders;
- small crowded details;
- shapes whose boundaries are strongly occluded.

Use aligned reference coordinates. Record Tier A IDs and ROIs before drawing. Do not start from a canonical icon and deform it unless it already matches the observed instance closely.

For a multi-part object, this method can assemble the object even when one or more clean filled components were recovered first.

## 2. Flat-color contour recovery

Use `recover_flat_object.py` when the object has a separable filled silhouette and a clear interior seed pixel.

For a high-identity flat object, this can be the first geometry candidate rather than a fallback after freehand drawing. Recover only the intended connected component, simplify it, and then restore deliberate fill, stroke, gradient, and semantic grouping.

Good candidates:

- flat protein blobs;
- simple receptor subcomponents;
- organelle fills;
- geological regions;
- colored technical components;
- simple solid-color icons.

Avoid when:

- the meaningful object is a multi-color group that should stay componentized;
- fill has heavy gradients/textures;
- text/other objects cover most of the silhouette;
- same color merges into nearby objects;
- the meaningful geometry is a stroke/centerline.

Do not accept a full-crop trace that includes background, labels, antialias bands, or neighboring objects. A close raster rendering is not enough if the result is path soup or has lost useful object boundaries.

Recover components separately for a multi-part icon; group them after fidelity QA.

## 3. Prior-assisted refinement

Use `refine_object_with_prior.py` after a reasonable first-pass path exists.

Best for:

- outlined silhouettes;
- gradients;
- antialiased edges;
- partially occluded shapes;
- objects whose visible border is informative but whose hidden border should retain the prior.

The script supports multiple object/background seeds. Use them when the same object has multiple tones or a dark outline plus a colored fill.

It classifies confident reference pixels as object/background and preserves the prior in ambiguous pixels.

## 4. Multi-part master reconstruction

Best for repeated receptors, glycoproteins, complexes, or icons made from several colored/stroked components.

Sequence:

1. pick the clearest real instance;
2. reconstruct each major component from reference geometry;
3. preserve their spacing/overlap;
4. run local QA on the complete assembled instance;
5. only then make `<symbol>`/`<use>` copies.

Do not replace it with a one-path generic icon merely to simplify the SVG.

## 5. Centerline/trajectory reconstruction

Best for:

- arrows;
- cables/pipes;
- actin-like trajectory guides;
- thin curved connectors.

Match the centerline path directly. Do not trace both antialiased outer edges and create a fat polygon unless the reference is actually a filled ribbon.

For a conventional line arrow, put the marker on the actual visible terminal path. Apply `stroke-dasharray` to visible dashed segments and preserve the observed dash phase through bends. Do not separate the head onto an invisible one-pixel carrier. A true block, tapered, or decorative arrow is an evidence-supported filled-silhouette exception; do not force it through the centerline route.

For bead/marker chains, recover the path plus one faithful repeated marker, then place markers along the observed trajectory.

## 6. Local raster preservation

Keep as raster only when pixels themselves are the information:

- microscopy;
- histology;
- photographs;
- experimental image panels;
- screenshots;
- dense continuous textures;
- data images whose source data is unavailable and cannot be faithfully reconstructed.

Keep each accepted raster as a tightly scoped `<image>` with embedded base64 raster data. Do not use file paths, network URLs, linked SVGs, or a full-canvas image; the safety validator rejects those resource references.

## Failure signs

Stop or switch methods if:

- the result looks more canonical/symmetrical than the reference;
- contour extraction captures text or neighboring objects;
- automated geometry is more generic than the prior;
- node count rises sharply without visible fidelity gain;
- occluded portions are being invented;
- repeated symbols were created before validating a faithful master;
- a conventional arrow or dashed route uses traced fill geometry, hand-placed dash blocks, or a detached/invisible marker carrier;
- a reliable label, regular primitive, or true repeated master was flattened into a less editable representation without visible justification;
- full-image similarity improves while the Tier A object worsens.
- a freehand contour keeps drifting even though the reference contains a clean separable silhouette that could supply the geometry directly.

Use object-level comparison and the improvement gate instead.

For a difficult Tier A object, trying one materially different candidate can expose a mistaken assumption. Avoid exhaustive parameter sweeps or many near-identical variants; they consume attention without improving visual judgment.
