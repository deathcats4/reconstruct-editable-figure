# Portable editable SVG

Apply this profile to the primary `editable.svg` deliverable.

## Required structure

- root `<svg>` with explicit `viewBox`;
- ordinary groups, paths, primitives, and text;
- unique IDs;
- meaningful object grouping;
- inline presentation attributes;
- real geometry for every visible repeated instance;
- ordinary path or polygon arrowheads;
- embedded raster data only when explicitly allowed.

## Blocked structures

- `<use>` and `<symbol>`;
- `<marker>` and marker attributes;
- `<style>` dependencies;
- `mask`, `clipPath`, and `filter`;
- scripts, event handlers, and `foreignObject`;
- file, network, and parent-traversing references;
- linked fonts and stylesheets;
- unresolved fragment references;
- duplicate IDs.

## Production master

Keep reusable masters, symbols, marker definitions, complex effects, and authoring conveniences in `source.svg` only.

Before export:

- replace marker-based arrows with grouped shaft and arrowhead geometry;
- reduce masks, clips, and filters to ordinary visible geometry;
- keep each visible instance named;
- keep simple CSS selectors when automatic inlining is required.

Run:

```bash
python "<skill-dir>/scripts/run_tool.py" export_editable_svg source.svg editable.svg
python "<skill-dir>/scripts/run_tool.py" check_editable_svg editable.svg
```

The exporter expands local `<use>` references and inlines simple tag, class, and ID selectors. It reports unsupported selectors, unresolved references, symbol viewBox scaling, markers, masks, clips, filters, and other remaining blockers.

## Text

Primary file:

- retain `<text>`/`<tspan>`;
- use common font families and fallbacks;
- preserve alignment, baseline, size, weight, and style;
- avoid external fonts.

Optional outlined file:

- duplicate the accepted primary file;
- convert text to paths with a vector editor or an approved local converter;
- preserve grouping and IDs where the converter allows;
- label the result `outlined.svg`.

## Raster components

Use raster only for microscopy, photography, screenshots, continuous texture, or other irreducible pixel content.

- crop to the component;
- embed as a data URI;
- keep it in a named group;
- keep vector labels, borders, and annotations separate;
- run `check_editable_svg --allow-embedded-raster`.

## Compatibility check

Open the final file in at least one independent vector editor when available. Confirm:

- every visible object renders;
- repeated objects are independently selectable;
- arrows render and remain grouped with their routes;
- fills, strokes, gradients, and opacity remain intact;
- text remains editable in the primary file;
- no hidden full-canvas image supplies the visible figure.
