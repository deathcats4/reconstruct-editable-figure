import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_tool.py"
SPEC = importlib.util.spec_from_file_location("runtime_dispatch", SCRIPT)
runtime_dispatch = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(runtime_dispatch)


class RuntimeDispatchTests(unittest.TestCase):
    def test_accepts_tool_name_with_or_without_suffix(self):
        self.assertEqual(runtime_dispatch.normalize_tool_name("render_svg"), "render_svg")
        self.assertEqual(runtime_dispatch.normalize_tool_name("render_svg.py"), "render_svg")

    def test_rejects_unknown_or_path_like_tool(self):
        with self.assertRaises(ValueError):
            runtime_dispatch.normalize_tool_name("../render_svg.py")
        with self.assertRaises(ValueError):
            runtime_dispatch.normalize_tool_name("unknown")

    def test_deterministic_gates_need_only_standard_library(self):
        for name in (
            "check_geometry_evidence",
            "check_final_audit",
            "validate_svg",
        ):
            self.assertEqual(runtime_dispatch.TOOL_REQUIREMENTS[name], ())

    def test_pixel_helpers_declare_their_imports(self):
        self.assertEqual(
            set(runtime_dispatch.TOOL_REQUIREMENTS["compare_element"]),
            set(runtime_dispatch.PACKAGE_BY_MODULE),
        )
        self.assertEqual(
            set(runtime_dispatch.TOOL_REQUIREMENTS["render_svg"]),
            {"PIL", "cairosvg"},
        )

    def test_every_optional_module_has_a_minimum_version(self):
        self.assertEqual(
            set(runtime_dispatch.MINIMUM_VERSION_BY_MODULE),
            set(runtime_dispatch.PACKAGE_BY_MODULE),
        )

    def test_numeric_release_comparison(self):
        self.assertTrue(runtime_dispatch.version_at_least("2.0", "2.0.0"))
        self.assertTrue(runtime_dispatch.version_at_least("12.3.1", "12.3.0"))
        self.assertFalse(runtime_dispatch.version_at_least("6.0.2", "6.1.2"))

    def test_tool_path_stays_inside_scripts_directory(self):
        path = runtime_dispatch.tool_path("validate_svg")
        self.assertEqual(path.parent, SCRIPT.parent)
        self.assertTrue(path.is_file())

    def test_every_public_helper_has_a_runtime_contract(self):
        helpers = {
            path.stem
            for path in SCRIPT.parent.glob("*.py")
            if not path.name.startswith("_") and path.stem != "run_tool"
        }
        self.assertEqual(set(runtime_dispatch.TOOL_REQUIREMENTS), helpers)


if __name__ == "__main__":
    unittest.main()
