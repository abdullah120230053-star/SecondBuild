import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from workbench import WorkbenchError, Workspace

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "secondbuild.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=ROOT)


class CliSmoke(unittest.TestCase):
    def test_help_lists_existing_commands(self):
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("inspect", "build", "progress", "doctor"):
            self.assertIn(command, result.stdout)

    def test_doctor_prints_workflow_json(self):
        result = run_cli("doctor")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertIn("apk-inspect", report["workflows"])
        self.assertIn("checks", report)

    def test_help_lists_emulator_command(self):
        result = run_cli("emulator", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("create-tablet", result.stdout)


class WorkspaceMetadata(unittest.TestCase):
    def test_rejects_unknown_kind(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "workspace.json").write_text('{"kind": "bogus"}', encoding="utf-8")
            with self.assertRaises(WorkbenchError):
                Workspace.load(root)


if __name__ == "__main__":
    unittest.main()
