# Reconstruction core

The target is a one-to-one faithful editable reconstruction to the limit of what the supplied reference makes visible. Spend effort on observing, drawing, comparing, and correcting the figure rather than producing process artifacts.

Use an object's name only to identify what to inspect. Never use its name, category, familiar iconography, domain convention, or another occurrence to decide its shape. Each visible instance must be reconstructed from how that exact instance appears in the reference.

## Plan around drawing groups

Establish the original canvas and major layout: panel bounds, main visible shapes, text blocks, arrows/relations, repeated motifs, overlap, and z-order. Then form a short working plan around practical regions, drawing groups, layer dependencies, and construction methods.

The plan is not an inventory or approval artifact. Split or merge groups whenever closer inspection shows a better construction strategy. If a legend exists, use it as a visual dictionary for recurring styles, not as a geometry template for other occurrences.

Do not default to a polished disposable whole-figure draft. Establish only enough layout to give later groups the correct destination.

## Reconstruct practical groups

Choose a group size that matches the visual problem:

- handle a complex, identity-bearing, occluded, or visually critical structure alone when it needs focused inspection;
- batch repeated or similar shapes only when each final occurrence remains individually observed;
- draw straightforward connectors after their endpoints are stable;
- handle related text together when common typography and alignment matter;
- treat a legend as one coherent group unless its structure requires subdivision.

For each group, inspect the relevant source region, reconstruct the observed geometry or text, place it into the whole figure, and check scale, position, spacing, overlap, z-order, relations, contour, pose, and internal arrangement in context. If the interpretation is wrong, return to the source evidence and redraw or regroup it.

## Prefer observed geometry

Recover visible irregularities instead of replacing them with idealized semantic icons.

Use:

- native primitives for genuinely regular rectangles, circles, ellipses, lines, and simple polygons;
- centerlines for constant-width routes and ordinary line arrows;
- filled paths for distinctive silhouettes;
- separate grouped parts when fill, stroke, gap, overlap, or meaning establishes a real editable boundary;
- editable text for readable labels;
- a scoped embedded raster only when the source is intrinsically raster and vectorization would destroy information.

When SVG/PDF input contains trustworthy native text or vector geometry, reuse or extract it before pixel recovery.

## Repeated structures

Treat repetition as a shared construction approach, not shared final geometry. Preserve visible differences in contour, pose, orientation, size, spacing, overlap, internal parts, and irregularities. The portable output must leave occurrences separately selectable.

A legend may define style vocabulary, but its geometry must not replace the observed geometry of a figure occurrence.

## Compare in whole context

Inspect important groups both locally and in the whole figure. Give priority to missing/extra content, scientific or technical relations, major silhouette/topology, scale and placement, overlap/z-order, repeated-instance fidelity, text placement, and remaining visible style differences.

Use crops, isolation views, overlays, measurements, masks, or pixel metrics only when visual inspection cannot resolve a specific drawing question. Stop using the diagnostic when that question is answered. Diagnostic scores compare scoped candidates; they do not establish scientific correctness or perceptual identity.

## Proportionate engineering

Keep named editable groups and final portability checks in every job. Save recoverable checkpoints only when the task is lengthy, interruption-prone, or spans sessions. Add object inventories, masks, geometry evidence, representation records, or review receipts only when they address a concrete drawing, recovery, verification, or audit need.

## Conservative ambiguity

When text, hidden geometry, or a relation cannot be recovered reliably, preserve the uncertainty rather than inventing content or inferring it from convention.
