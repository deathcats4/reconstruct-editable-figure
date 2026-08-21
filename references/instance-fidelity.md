# Instance fidelity protocol

Use this protocol when the reference is a finished schematic where the graphical objects themselves matter more than typography.

## The failure to avoid

A reconstruction can be semantically correct and still visually wrong. Common examples:

- a distinctive BCR or antibody becomes a generic Y shape;
- a receptor becomes a standard membrane-protein icon;
- an irregular protein becomes a generic blob;
- an ER/Golgi is redrawn from biological convention instead of the observed contour;
- actin/cytoskeleton becomes a decorative sine wave or uniform bead chain;
- repeated motifs become cleaner/symmetrical but stop matching the reference instance.

This is **category reconstruction**. The required behavior is **instance reconstruction**.

## Tier A selection

Choose the few objects that dominate the visual identity of the figure. Three to eight is a useful range for an ordinary single-panel figure, not a quota. Dense multi-panel figures may need a few per panel; simple figures may need fewer.

Prefer objects that are:

- large;
- unique in silhouette;
- centrally placed;
- repeated many times;
- visually unusual;
- responsible for the mechanism's visual identity.

Examples: central receptor, antibody/BCR, CEACAM chain, ER/Golgi, distinctive protein blobs, actin strands, major arrows.

## Tier A requirements

For every Tier A object:

1. Persist a tight ROI/bounding box and bind the exact reference raster in `qa/geometry-evidence.json`.
2. Observe actual width, height, aspect ratio, rotation, and major extremal points.
3. Identify 3–8 characteristic geometry features: tips, notches, lobes, necks, concavities, bends, crossings.
4. Choose the geometry source: recover a clean separable filled silhouette before freehanding it; otherwise build from observed landmarks, centerlines, or primitives.
5. Render and compare that object locally before global cleanup.
6. If the chosen first method remains uncertain, test one materially different candidate.
7. Keep the candidate only if it beats the prior without becoming unnecessarily complex.

Run `scripts/check_geometry_evidence.py` before detailed Tier A path emission. A semantic description such as “long narrow arms” is not enough by itself; the record must include reference artifacts and numeric coordinates or fitted parameters.

A useful internal hypothesis is one short sentence: “this instance is recognizable because of these bends, proportions, and asymmetries.” Use that sentence to guide drawing and comparison, but revise it if the rendered evidence disagrees.

## Repeated objects

Do not create a generic symbol first.

Correct sequence:

1. choose the clearest real instance;
2. reconstruct that instance faithfully;
3. locally compare it with the reference;
4. once accepted, make it the master symbol;
5. reuse with position/scale/rotation/mirror only where the reference supports that equivalence.

Record the master SVG ID, the audited source instance, every claimed equivalent instance, and a reference crop for each instance. Structural reuse without this evidence is not an accepted master.

If instances differ materially, use variants rather than forcing one symbol.

## Multi-part scientific icons

For receptors, glycoproteins, antibodies, complexes, or other multi-color icons:

- reconstruct components separately when they have distinct fills/strokes;
- preserve component spacing and overlap;
- group only after component geometry is faithful;
- do not collapse the object into a simplified one-path icon merely for convenience.

## Cytoskeleton / chains / repeated markers

Recover the actual trajectory first, then place repeated motifs along it.

Do not substitute a generic sine wave when the reference path has asymmetric amplitude, phase, spacing, crossings, or local bends.

If the reference uses repeated beads/hexagons/markers:

- build one faithful marker master;
- match marker spacing and local orientation;
- preserve strand crossings and phase relationships.

## Arrows

Treat arrow geometry as a graphical object, not merely a semantic relation.

First decide whether the observed arrow is a conventional stroked centerline, a filled block/tapered arrow, or an irregular composite. For a conventional line arrow, the visible route owns the marker and any dash pattern; an invisible or detached marker carrier is a representation failure even when the raster looks close.

Match:

- start/end anchors;
- main bend/curvature;
- arrowhead position and shape;
- stroke width;
- solid/dashed style;
- overlap/occlusion.

## Stop conditions

Do not keep refining because a numerical metric changes by a tiny amount. Stop when:

- Tier A silhouettes are no longer obviously generic;
- bounding boxes and characteristic features are visually aligned;
- local overlays no longer show large double edges;
- the remaining mismatch is mostly typography/antialiasing/minor decoration.
