# Helper catalog

Read this file only when choosing a bundled helper. Invoke helpers through `scripts/run_tool.py`; it selects a compatible Python interpreter and never installs packages automatically. Automated helpers support reconstruction and QA but do not replace visual acceptance.

| Helper | Use it for | Runtime class |
|---|---|---|
| `check_env` | Check whether all optional image/source dependencies meet the required versions. | optional image/source stack |
| `prepare_source` | Normalize source material, recover trustworthy native SVG/PDF structure, and establish a stable reference. | source/PDF stack |
| `inspect_figure` | Inspect basic raster canvas/content characteristics before drawing. | pixel stack |
| `inventory_raster` | Suggest candidate raster regions when coverage is hard to see; never treat suggestions as acceptance. | pixel stack |
| `extract_text` | Build/work with editable text manifests from reliable evidence. | standard library / source stack |
| `recover_flat_object` | Recover a relatively flat scoped raster object as candidate geometry. | pixel stack |
| `recover_object` | Recover a scoped object from raster evidence when manual/native recovery is insufficient. | pixel stack |
| `refine_object_with_prior` | Refine difficult local geometry from confident pixels while preserving a prior in ambiguous/occluded areas. | pixel stack |
| `render_svg` | Render SVG to raster for visual comparison. | render stack |
| `compare_figure` | Diagnose whole-figure raster mismatch; metrics are diagnostic only. | pixel/render stack |
| `compare_element` | Diagnose one scoped element/group mismatch inside a useful ROI. | pixel/render/XML stack |
| `export_editable_svg` | Convert a source/master SVG to the conservative portable editable subset; fails closed. | standard library |
| `check_editable_svg` | Validate final portable/editable SVG constraints and SVG safety. | standard library |
| `validate_svg` | Validate SVG safety/representation contracts when required. | standard library |
| `figure_pipeline` | Manage explicitly resumable standard jobs and audit jobs; not the ordinary light/standard path. | standard library |
| `check_final_review` | Validate hash-bound review receipts. Schema v2 supports strict independent declarations and a disclosed standard-only self-review fallback; audit requires schema-v2 independence. | standard library |
| `check_geometry_evidence` | Validate audit-only reference-derived geometry evidence. | standard library |
| `export_roi_atlas` | Export audit-only ROI views when target ownership needs review. | image stack |
| `check_roi_review` | Validate audit-only ROI/mask ownership decisions. | image stack |

When unsure, prefer the simplest helper that answers the current reconstruction question. Do not create helper outputs merely because a helper exists. Use `python "<skill-dir>/scripts/run_tool.py" <helper> --help` for exact arguments.
