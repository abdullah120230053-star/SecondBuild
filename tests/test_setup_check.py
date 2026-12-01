import importlib.machinery
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import setup_check
import secondbuild
import verify
from workbench import WorkbenchError

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_WORKFLOWS = {
    "apk-inspect",
    "apk-build",
    "dotnet",
    "rea",
    "drag-drop",
    "gradle",
    "emulator",
    "compare",
    "web",
}


class SetupCheckTests(unittest.TestCase):
    def test_check_setup_includes_all_nine_workflows_and_compare_found(self):
        report = setup_check.check_setup()
        self.assertEqual(set(setup_check.WORKFLOWS), EXPECTED_WORKFLOWS)
        self.assertEqual(set(report["workflows"]), EXPECTED_WORKFLOWS)
        self.assertEqual(report["workflows"]["compare"]["requires"], ("pillow",))
        self.assertTrue(report["workflows"]["compare"]["paths_found"])
        self.assertTrue(report["checks"]["pillow"]["found"])

        self.assertEqual(report["workflows"]["gradle"]["requires"], ("java", "android-sdk"))
        self.assertEqual(report["workflows"]["emulator"]["requires"], ("adb", "emulator", "avdmanager"))
        self.assertEqual(report["workflows"]["web"]["requires"], ("playwright",))
        for key in ("android-sdk", "adb", "emulator", "avdmanager", "pillow", "playwright"):
            self.assertIn(key, report["checks"])

    def test_playwright_optional_message_when_missing_and_true_when_present(self):
        real_find_spec = setup_check.find_spec

        def missing_playwright(name, *args, **kwargs):
            if name == "playwright":
                return None
            return real_find_spec(name, *args, **kwargs)

        with patch("setup_check.find_spec", side_effect=missing_playwright):
            report = setup_check.check_setup()
        self.assertFalse(report["checks"]["playwright"]["found"])
        self.assertEqual(
            report["checks"]["playwright"]["detail"],
            "Optional for website crawl and replay: pip install playwright && playwright install chromium.",
        )
        self.assertFalse(report["workflows"]["web"]["paths_found"])

        fake_spec = importlib.machinery.ModuleSpec("playwright", None, origin="C:\\fake\\playwright\\__init__.py")

        def present_playwright(name, *args, **kwargs):
            if name == "playwright":
                return fake_spec
            return real_find_spec(name, *args, **kwargs)

        with patch("setup_check.find_spec", side_effect=present_playwright):
            report = setup_check.check_setup()
        self.assertTrue(report["checks"]["playwright"]["found"])
        self.assertEqual(report["checks"]["playwright"]["location"], "C:\\fake\\playwright\\__init__.py")
        self.assertTrue(report["workflows"]["web"]["paths_found"])

    def test_gradle_and_emulator_workflows_with_mocked_sdk(self):
        with tempfile.TemporaryDirectory() as temporary:
            sdk = Path(temporary) / "AndroidSdk"
            adb_path = sdk / "platform-tools" / "adb.exe"
            emu_path = sdk / "emulator" / "emulator.exe"
            cmdline_dir = sdk / "cmdline-tools" / "latest"
            for file_path in (adb_path, emu_path, cmdline_dir / "lib" / "avdmanager-classpath.jar"):
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_bytes(b"stub")

            def fake_sdk_tool(root, relative):
                target = Path(root) / relative
                if not target.is_file():
                    raise WorkbenchError(f"Missing {target}")
                return target

            with patch("setup_check.java", return_value="C:\\jdk\\bin\\java.exe"), \
                 patch("setup_check.emulators.sdk_root", return_value=sdk), \
                 patch("setup_check.emulators.sdk_tool", side_effect=fake_sdk_tool), \
                 patch("setup_check.emulators.cmdline_tools_dir", return_value=cmdline_dir), \
                 patch("setup_check.devices.adb_executable", return_value=adb_path):
                report = setup_check.check_setup()

            self.assertTrue(report["workflows"]["gradle"]["paths_found"])
            self.assertTrue(report["workflows"]["emulator"]["paths_found"])
            self.assertEqual(report["checks"]["android-sdk"]["location"], str(sdk))
            self.assertEqual(report["checks"]["adb"]["location"], str(adb_path))
            self.assertEqual(report["checks"]["emulator"]["location"], str(emu_path))
            self.assertEqual(report["checks"]["avdmanager"]["location"], str(cmdline_dir))

            with patch("setup_check.emulators.sdk_root", side_effect=WorkbenchError("No SDK")), \
                 patch("setup_check.devices.adb_executable", side_effect=WorkbenchError("No ADB")):
                missing_report = setup_check.check_setup()

            self.assertFalse(missing_report["workflows"]["gradle"]["paths_found"])
            self.assertFalse(missing_report["workflows"]["emulator"]["paths_found"])
            self.assertFalse(missing_report["checks"]["android-sdk"]["found"])
            self.assertFalse(missing_report["checks"]["adb"]["found"])

    def test_doctor_workflow_exit_codes(self):
        real_find_spec = setup_check.find_spec

        def missing_playwright(name, *args, **kwargs):
            if name == "playwright":
                return None
            return real_find_spec(name, *args, **kwargs)

        with patch.object(sys, "argv", ["secondbuild.py", "doctor", "--workflow", "compare"]), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(secondbuild.main(), 0)

        with patch("setup_check.find_spec", side_effect=missing_playwright), \
             patch.object(sys, "argv", ["secondbuild.py", "doctor", "--workflow", "web"]), \
             redirect_stdout(io.StringIO()):
            self.assertEqual(secondbuild.main(), 1)


class VerifyWorkflowTests(unittest.TestCase):
    def test_verify_web_passes_directly(self):
        with redirect_stdout(io.StringIO()):
            verify.verify_web()

    def test_verify_android_project_passes_directly(self):
        with redirect_stdout(io.StringIO()):
            verify.verify_android_project()

    def test_verify_cli_web_and_android_project(self):
        for workflow in ("web", "android-project"):
            result = subprocess.run(
                [sys.executable, str(ROOT / "verify.py"), workflow],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=ROOT,
            )
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == "__main__":
    unittest.main()
