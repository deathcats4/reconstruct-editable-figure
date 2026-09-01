"""Run a skill helper with an interpreter that satisfies its dependencies.

The dispatcher itself uses only the Python standard library. This lets a bare
``python`` command start here even when that interpreter lacks the optional
image/SVG packages used by the requested helper.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import locale
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable


SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
REQUIREMENTS_FILE = SKILL_DIR / "requirements.txt"
PYTHON_OVERRIDE = "RECONSTRUCT_EDITABLE_FIGURE_PYTHON"

PACKAGE_BY_MODULE = {
    "numpy": "numpy",
    "PIL": "Pillow",
    "cv2": "opencv-python-headless",
    "lxml": "lxml",
    "cairosvg": "CairoSVG",
    "pdfplumber": "pdfplumber",
    "pypdfium2": "pypdfium2",
}

MINIMUM_VERSION_BY_MODULE = {
    "numpy": "2.0",
    "PIL": "12.3.0",
    "cv2": "5.0.0.93",
    "lxml": "6.1.2",
    "cairosvg": "2.9.0",
    "pdfplumber": "0.11.7",
    "pypdfium2": "4.30.0",
}

PIXEL_MODULES = ("numpy", "PIL", "cv2", "lxml", "cairosvg")

# Keep the deterministic JSON/XML gates usable without optional packages.
TOOL_REQUIREMENTS = {
    "check_env": tuple(PACKAGE_BY_MODULE),
    "inspect_figure": ("cv2", "numpy", "PIL"),
    "inventory_raster": ("cv2", "numpy", "PIL"),
    "recover_flat_object": ("cv2", "numpy", "PIL"),
    "recover_object": ("cv2", "numpy", "PIL"),
    "render_svg": ("PIL", "cairosvg"),
    "compare_figure": ("cv2", "numpy", "PIL", "cairosvg"),
    "compare_element": PIXEL_MODULES,
    "refine_object_with_prior": PIXEL_MODULES,
    "check_geometry_evidence": (),
    "check_final_review": (),
    "figure_pipeline": (),
    "extract_text": (),
    "export_roi_atlas": ("PIL",),
    "check_roi_review": ("PIL",),
    "prepare_source": ("PIL", "cairosvg", "pdfplumber", "pypdfium2"),
    "validate_svg": (),
    "check_editable_svg": (),
    "export_editable_svg": (),
}


def normalize_tool_name(value: str) -> str:
    name = value[:-3] if value.endswith(".py") else value
    if name not in TOOL_REQUIREMENTS:
        choices = ", ".join(sorted(TOOL_REQUIREMENTS))
        raise ValueError(f"Unknown helper {value!r}. Choose one of: {choices}")
    return name


def _release_tuple(value: str) -> tuple[int, ...]:
    match = re.match(r"^\s*(\d+(?:\.\d+)*)", value)
    if not match:
        raise ValueError(f"version has no numeric release segment: {value!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def version_at_least(installed: str, minimum: str) -> bool:
    installed_release = _release_tuple(installed)
    minimum_release = _release_tuple(minimum)
    width = max(len(installed_release), len(minimum_release))
    return installed_release + (0,) * (width - len(installed_release)) >= (
        minimum_release + (0,) * (width - len(minimum_release))
    )


def current_runtime_failures(modules: tuple[str, ...]) -> dict[str, str]:
    failures: dict[str, str] = {}
    for module in modules:
        package = PACKAGE_BY_MODULE[module]
        minimum = MINIMUM_VERSION_BY_MODULE[module]
        try:
            importlib.import_module(module)
            installed = importlib.metadata.version(package)
            if not version_at_least(installed, minimum):
                failures[module] = (
                    f"{package} {installed} is below the required {minimum}"
                )
        except Exception as exc:
            failures[module] = f"{type(exc).__name__}: {exc}"
    return failures


def tool_path(name: str) -> Path:
    path = (SCRIPT_DIR / f"{name}.py").resolve()
    if path.parent != SCRIPT_DIR or not path.is_file():
        raise ValueError(f"Helper script is missing or outside the skill: {path}")
    return path


def _parse_py_launcher(output: str) -> Iterable[str]:
    for line in output.splitlines():
        match = re.match(r"^\s*-V:\S+\s+\*?\s*(.+?)\s*$", line)
        if match:
            yield match.group(1).strip().strip('"')


def _decode_process_output(data: bytes | None) -> str:
    """Decode Windows launcher output without assuming the active ANSI code page."""
    if not data:
        return ""
    encodings = ("utf-8", locale.getpreferredencoding(False))
    for encoding in dict.fromkeys(encodings):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode(encodings[-1], errors="replace")


def _deduplicate(candidates: Iterable[str]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for raw in candidates:
        if not raw:
            continue
        expanded = os.path.expandvars(os.path.expanduser(raw.strip().strip('"')))
        path = Path(expanded)
        try:
            resolved = path.resolve()
        except OSError:
            continue
        key = os.path.normcase(str(resolved))
        if key in seen or not resolved.is_file():
            continue
        seen.add(key)
        result.append(resolved)
    return result


def python_candidates() -> list[Path]:
    override = os.environ.get(PYTHON_OVERRIDE)
    if override:
        candidates = _deduplicate([override])
        if not candidates:
            raise RuntimeError(
                f"{PYTHON_OVERRIDE} does not point to an executable file: {override}"
            )
        return candidates

    raw: list[str] = [sys.executable]
    launcher = shutil.which("py")
    if launcher:
        completed = subprocess.run(
            [launcher, "-0p"],
            capture_output=True,
            timeout=10,
            check=False,
        )
        if completed.returncode == 0:
            output = _decode_process_output(completed.stdout + completed.stderr)
            raw.extend(_parse_py_launcher(output))

    for command in ("python3", "python"):
        executable = shutil.which(command)
        if executable:
            raw.append(executable)

    if os.name == "nt":
        where = shutil.which("where.exe")
        if where:
            completed = subprocess.run(
                [where, "python"],
                capture_output=True,
                timeout=10,
                check=False,
            )
            if completed.returncode == 0:
                raw.extend(_decode_process_output(completed.stdout).splitlines())

    return _deduplicate(raw)


def probe_python(executable: Path, modules: tuple[str, ...]) -> tuple[bool, dict[str, str]]:
    if not modules:
        return True, {}
    probe = """
import json
import sys

sys.path.insert(0, %r)
from run_tool import current_runtime_failures

failures = current_runtime_failures(%r)
print(json.dumps(failures))
raise SystemExit(1 if failures else 0)
""" % (str(SCRIPT_DIR), modules)
    try:
        completed = subprocess.run(
            [str(executable), "-c", probe],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, {"<interpreter>": str(exc)}

    try:
        failures = json.loads(completed.stdout.strip() or "{}")
    except json.JSONDecodeError:
        detail = completed.stderr.strip() or completed.stdout.strip() or "probe failed"
        failures = {"<interpreter>": detail}
    return completed.returncode == 0 and not failures, failures


def select_python(modules: tuple[str, ...]) -> tuple[Path, list[tuple[Path, dict[str, str]]]]:
    attempts: list[tuple[Path, dict[str, str]]] = []
    for candidate in python_candidates():
        ok, failures = probe_python(candidate, modules)
        if ok:
            return candidate, attempts
        attempts.append((candidate, failures))
    raise LookupError(attempts)


def _missing_runtime_message(
    modules: tuple[str, ...], attempts: list[tuple[Path, dict[str, str]]]
) -> str:
    packages = [
        f"{PACKAGE_BY_MODULE[module]}>={MINIMUM_VERSION_BY_MODULE[module]}"
        for module in modules
    ]
    lines = [
        "No discovered Python interpreter can run this helper.",
        "Required packages: " + ", ".join(packages),
    ]
    if attempts:
        lines.append("Checked interpreters:")
        for executable, failures in attempts:
            details = (
                "; ".join(
                    f"{PACKAGE_BY_MODULE.get(module, module)}: {detail}"
                    for module, detail in failures.items()
                )
                if failures
                else "probe failed"
            )
            lines.append(f"  - {executable}: {details}")
        install_target = attempts[0][0]
    else:
        install_target = Path(sys.executable)
    lines.extend(
        [
            "Install only after the user authorizes environment changes:",
            f'  "{install_target}" -m pip install -r "{REQUIREMENTS_FILE}"',
            f"Or set {PYTHON_OVERRIDE} to an absolute Python executable path.",
        ]
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a reconstruction helper with a compatible Python interpreter."
    )
    parser.add_argument("tool", help="Helper name, with or without the .py suffix")
    parser.add_argument("tool_args", nargs=argparse.REMAINDER, help="Arguments for the helper")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        name = normalize_tool_name(args.tool)
        helper = tool_path(name)
        required = TOOL_REQUIREMENTS[name]
        runtime, _ = select_python(required)
    except (ValueError, RuntimeError) as exc:
        print(f"Runtime error: {exc}", file=sys.stderr)
        return 2
    except LookupError as exc:
        attempts = exc.args[0] if exc.args else []
        print(_missing_runtime_message(required, attempts), file=sys.stderr)
        return 2

    package_text = ", ".join(
        f"{PACKAGE_BY_MODULE[module]}>={MINIMUM_VERSION_BY_MODULE[module]}"
        for module in required
    )
    requirement_text = package_text or "standard library only"
    print(f"[reconstruct-editable-figure] Python: {runtime}", file=sys.stderr)
    print(f"[reconstruct-editable-figure] Requirements: {requirement_text}", file=sys.stderr)
    completed = subprocess.run(
        [str(runtime), str(helper), *args.tool_args],
        check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
