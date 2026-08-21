# Reconstruct Editable Figure

A Codex skill for rebuilding scientific and technical figures as instance-faithful, meaningfully editable SVGs. It combines reference-locked geometry evidence, representation contracts, pixel-assisted helpers, and explicit final QA gates.

The reference remains the source of truth: the workflow is for reconstruction, not redesign, generic icon substitution, or hiding the source image behind a nominal SVG.

## Highlights

- Preserves distinctive silhouettes, relationships, arrows, labels, overlap, and layer order.
- Requires persistent geometry evidence for identity-bearing Tier A objects before detailed drafting.
- Validates SVG structure and semantic carriers such as centerlines, editable text, native primitives, multi-part objects, and repeated masters.
- Provides optional raster inspection, rendering, recovery, comparison, and refinement helpers.
- Blocks whole-image raster shortcuts and requires a structured final audit.

## Install

Clone the repository into your Codex skills directory:

```bash
git clone https://github.com/deathcats4/reconstruct-editable-figure.git ~/.codex/skills/reconstruct-editable-figure
python ~/.codex/skills/reconstruct-editable-figure/scripts/run_tool.py check_env
```

The pixel-assisted helpers require Python 3.10 or newer and the packages in `requirements.txt`:

```bash
python -m pip install -r ~/.codex/skills/reconstruct-editable-figure/requirements.txt
```

CairoSVG also needs the native Cairo library. Linux runners normally provide it; on macOS, install `cairo` and `libffi` (for example with Homebrew), and on Windows install Cairo through a GTK runtime before running the pixel-assisted helpers. See the [CairoSVG installation documentation](https://cairosvg.org/documentation/index.html) for current platform instructions.

The deterministic JSON/XML gates can still run without the optional image packages. The dispatcher searches installed Python interpreters and only invokes an allowlisted helper; it never installs packages automatically.

## Use

Invoke the skill in Codex with a reference figure attached or available in the current workspace:

```text
Use $reconstruct-editable-figure to rebuild this reference as an editable SVG.
```

The complete workflow and helper commands are in [`SKILL.md`](SKILL.md). Detailed schemas and decision guides are under [`references/`](references/).

## Security and privacy

- The repository contains no API keys, user data, reference figures, telemetry, analytics, or upload code.
- Helpers operate on local paths supplied by the user and write only to explicitly selected output locations.
- SVG inputs are preflighted before rendering. DOCTYPE declarations, external XML stylesheets, scripts, `foreignObject`, event handlers, network URLs, local file references, linked SVGs, and CSS imports are rejected. Embedded base64 raster images are allowed for honest local raster components.
- The dispatcher uses argument arrays without a shell and accepts only helper names in its fixed allowlist.
- Python bytecode, caches, QA outputs, and virtual environments are excluded from version control.

SVG and raster parsers still process complex, potentially large files. Use normal resource limits when accepting untrusted uploads in a shared or server environment.

## Copyright responsibility

This project provides reconstruction tooling; it does not grant rights to source figures. Only reproduce, adapt, or distribute material when you have the necessary permission or a valid legal basis. No third-party reference artwork or paper figure is included in this repository.

## Development

Run the tests from the repository root:

```bash
python -m unittest discover -s tests -v
```

CI exercises the complete helper environment on Ubuntu and Python-level compatibility on Windows. Windows jobs compile all sources, run the unit suite, and exercise a deterministic SVG helper without assuming a system-wide GTK/Cairo installation.

Validate the skill metadata with Codex's `skill-creator` validator when available:

```bash
python /path/to/skill-creator/scripts/quick_validate.py .
```

Runtime dependencies and their licenses are listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## License

Released under the [MIT License](LICENSE).
