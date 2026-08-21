# Representation semantics and geometry-carrier gate

Use this reference when an editable reconstruction contains arrows, connectors, dashed routes, regular primitives, reliable text, repeated units, mixed vector effects, or any Tier A object whose pixels could be reproduced by more than one SVG structure.

## Governing rule

Recover the smallest editable authoring structure that explains the visible reference without erasing instance-specific evidence. Do not merely reproduce the final pixels.

The SVG tag name alone does not decide correctness. A `<path>` can correctly carry an irregular filled silhouette or a stroked trajectory. The question is whether its geometry, fill/stroke behavior, grouping, and reuse model match the way the observed object behaves.

A representation mismatch is an independent failure. High raster similarity cannot compensate for a line reconstructed as a filled outline, reliable text converted to glyph paths, truly identical repeated units duplicated without a master, or a photograph converted into meaningless path soup.

## Decide the carrier from visible evidence

For each Tier A item ask:

1. Is identity carried by a centerline/trajectory or by the outer silhouette?
2. Does the reference support a regular parameterized primitive, or is its irregularity identity-bearing?
3. Is it one object, several independently meaningful parts, or a relation between objects?
4. Are repeated instances visibly equivalent, or only members of the same conceptual category?
5. Is text reliably readable and therefore expected to remain editable?
6. Are gradients, stripes, clipping, or occlusion rendering effects rather than separate geometry?
7. Are continuous pixels themselves the information, as in microscopy or photography?

Declare the answer before detailed tracing. Change it when the rendered evidence disproves the initial hypothesis.

| Visible evidence | Primary carrier | Preserve |
|---|---|---|
| Constant-width line, connector, route, cable, or conventional line arrow | `stroke-centerline` | endpoints, bends, stroke, caps/joins, dash phase, markers |
| Closed irregular area whose boundary carries identity | `filled-silhouette` | contour landmarks, fill, outline, negative space |
| Closed boundary with no meaningful filled interior | `outlined-silhouette` | boundary trajectory, stroke treatment, irregularity |
| True circle, ellipse, rectangle, rounded rectangle, line, or regular polygon | `native-primitive` | fitted parameters and transforms |
| Reliably readable label | `editable-text` | content, baseline, alignment, font metrics, spans |
| Receptor, organelle, or icon made of independently meaningful components | `multi-part` | component boundaries, offsets, overlap, colors |
| Visibly equivalent repeated instances | `repeated-master` | one faithful master plus supported transforms/variants |
| Layered gradient, pattern, clipping, mask, or mixed rendering assembly | `composite` | semantic base geometry and rendering relationships |
| Photography, microscopy, screenshot, or irreducible continuous texture | `local-raster` | honest crop, placement, replaceability |
| Attachment, direction, containment, or other relation audited separately | `relation` | anchors, direction, topology, layer order |

Do not select a carrier because it is easier to code. Do not force a primitive onto an irregular observed instance, force `<use>` onto materially different instances, or vectorize raster-native information.

## Lines, arrows, and dashed routes

When the reference shows an ordinary selectable line arrow:

- make the actual visible centerline own `marker-start` or `marker-end`;
- keep the owner visibly stroked with nonzero width and opacity;
- use `orient="auto"` or another reference-supported marker orientation;
- place `refX`/`refY` so the shaft enters the head cleanly without protruding through the tip;
- express dashes with `stroke-dasharray` on the visible route, not hand-placed rectangles;
- adjust dash phase or the final gap so a terminal dash does not collide with the marker;
- for a bent dashed route, use one path when its phase is continuous, or multiple visible centerline segments when the reference visibly resets phase at a corner; only the terminal visible segment owns the terminal marker.

Never use an invisible one-pixel path merely to carry a marker, a detached marker carrier separated from the route, or a traced two-edge polygon for a conventional constant-width line. Those structures may render plausibly at one size but fail ordinary edits, scaling, rotation, dash changes, and endpoint changes.

Exceptions are evidence-driven. A true block arrow is a filled silhouette. A hand-drawn, calligraphic, tapered, or decorative arrow may need a custom filled shape or a centerline plus a separate irregular head. Declare that carrier instead of pretending it is a conventional line arrow.

## Other common representation failures

- **Regular frames and pills:** prefer `rect`, `circle`, or `ellipse` when the reference is genuinely regular; do not preserve antialias noise as path nodes.
- **Text:** keep reliable content in `<text>`/`<tspan>`. Outline text only when glyph shape itself is required and editability loss is explicitly accepted.
- **Repeated units:** reconstruct and approve a real instance before defining a master. Use variants when visible geometry differs materially.
- **Patterns and gradients:** apply them to semantic base geometry with gradients, patterns, clips, or masks. Do not explode a simple effect into many unrelated fragments.
- **Occlusion:** prefer intact objects plus layer order or a clip/mask when doing so preserves honest editability. Do not invent hidden scientific geometry; use conservative continuation.
- **Raster-native content:** preserve it as a scoped, explicit, replaceable `<image>` with embedded base64 raster data. Never use a file/network URL or a full-canvas image as a substitute for reconstruction.

## Aggregate contracts must expose their children

Aggregate carriers are not an escape from object-level semantics:

- A Tier A `multi-part` contract needs `components`, with at least two child records. Each child has an `id`, a non-aggregate `carrier`, `svg_ids`, and visible-evidence text. The checker validates each child carrier against the SVG.
- A Tier A `relation` that names visible SVG routes needs `components`, with one child contract per visible route. Conventional line routes use `stroke-centerline`; block or tapered arrows may use an evidence-supported silhouette carrier.
- A Tier A `composite` reconstructed from meaningful parts records those parts as `components`; effects alone do not erase the need to identify the semantic base geometry.
- A Tier A `repeated-master` needs `master_svg_id`, at least two `instance_svg_ids`, and `source_instance_svg_id`. Every instance must be a real `<use>` of the declared master. Geometry evidence separately supplies a reference crop for each claimed equivalent instance.

Example multi-part representation:

```json
{
  "carrier": "multi-part",
  "svg_ids": ["bcr-crosslink"],
  "evidence": "separate arms, stems, and antigen carry independent geometry",
  "components": [
    {
      "id": "left-heavy-arm",
      "carrier": "filled-silhouette",
      "svg_ids": ["bcr-left-heavy-left"],
      "evidence": "the closed blue arm has an identity-bearing outer contour"
    },
    {
      "id": "antigen",
      "carrier": "filled-silhouette",
      "svg_ids": ["crosslinking-antigen"],
      "evidence": "the central magenta closed area is independently visible"
    }
  ]
}
```

## Representation contract

For every Tier A coverage entry, add a compact `representation` contract. `evidence` describes what is visible in the reference, not why the implementation was convenient.

```json
{
  "id": "missorting-route",
  "tier": "A",
  "reason": "scientifically meaningful dashed transport route",
  "representation": {
    "carrier": "stroke-centerline",
    "svg_ids": ["route-vertical", "route-terminal"],
    "marker_owner_svg_id": "route-terminal",
    "marker": "end",
    "dash": "dashed",
    "evidence": "constant-width cyan dashes follow a centerline and terminate in one arrowhead"
  }
}
```

Allowed carriers are those in the table above. `marker` may be `none`, `start`, `end`, `both`, or `any`; `dash` may be `solid`, `dashed`, or `mixed`. For a marked route containing multiple visible centerline segments, set `marker_owner_svg_id` to the segment that actually owns the marker. Omit marker/dash declarations when they do not apply or when the reference genuinely leaves them unresolved. A `relation` may omit `svg_ids` only when no single SVG object owns the relation; explain that in its evidence and audit the topology separately.

Run the contract against the SVG before final visual acceptance:

```bash
python "<skill-dir>/scripts/run_tool.py" validate_svg figure.svg --contract qa/representation-contract.json
```

The final audit checker reads the same contracts from `coverage`, resolves their `svg_ids`, applies the deterministic checks, and requires the independent `representation_semantics` gate.

It also cross-checks every Tier A contract against `qa/geometry-evidence.json`. Aggregate child IDs/carriers/SVG IDs and repeated-master identity fields must agree across both records. Read `geometry-evidence.md` before drafting Tier A paths.

## Behavioral editability check

Static structure catches only the obvious failures. For a carrier-sensitive Tier A object, also ask whether the smallest expected edit behaves correctly:

- change a route's stroke, dash, bend, or terminal marker without rebuilding its silhouette;
- resize a primitive by changing its parameters rather than editing many nodes;
- replace a reliable label as text;
- edit one accepted master and have its true instances update;
- recolor or move one meaningful component without disturbing its neighbors;
- keep a gradient, pattern, or clip attached when the base object moves.

Record this as part of the human `representation_semantics` gate. Do not require artificial mutation artifacts when direct SVG inspection makes the behavior unambiguous.
