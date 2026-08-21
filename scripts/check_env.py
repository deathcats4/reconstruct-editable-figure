import sys
from pathlib import Path

from run_tool import (
    MINIMUM_VERSION_BY_MODULE,
    PACKAGE_BY_MODULE,
    current_runtime_failures,
)

required_modules = tuple(PACKAGE_BY_MODULE)
failures = current_runtime_failures(required_modules)

print(f"Python executable: {sys.executable}")
print(f"Python version: {sys.version.split()[0]}")

if failures:
    print("Unavailable or outdated Python packages:", file=sys.stderr)
    for module, detail in failures.items():
        package = PACKAGE_BY_MODULE[module]
        minimum = MINIMUM_VERSION_BY_MODULE[module]
        print(f"  - {package}>={minimum}: {detail}", file=sys.stderr)
    requirements = Path(__file__).resolve().parent.parent / "requirements.txt"
    print(
        f'Install with: "{sys.executable}" -m pip install -r "{requirements}"',
        file=sys.stderr,
    )
    raise SystemExit(2)
print("Environment OK")
