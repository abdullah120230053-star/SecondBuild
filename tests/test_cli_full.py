import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import secondbuild
from tests.test_cli import run_cli


def ok(*args):
    result = run_cli(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class FullCliWorkflowTests(unittest.TestCase):
    def test_end_to_end_static_web_workspace_and_help(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "notes-web"
            site.mkdir()
            (site / "index.html").write_text(
                "<!doctype html><html><body><h1>Notes</h1></body></html>\n",
                encoding="utf-8",
            )
            out_root = root / "workspaces"

            started = ok("start", site, "--output", out_root, "--role", "mine", "--offline")
            workspace = Path(started["workspace"])
            self.assertEqual(started["classification"]["type"], "web_dir")
            self.assertTrue(Path(started["discovery"]).is_file())

            first_q = ok("interview", "next", workspace)["question"]
            self.assertIsNotNone(first_q)
            qid = first_q["id"]
            answered = ok("interview", "answer", workspace, qid, first_q["options"][0])
            self.assertEqual(answered["id"], qid)

            next_q = ok("interview", "next", workspace)["question"]
            self.assertIsNotNone(next_q)
            self.assertNotEqual(next_q["id"], qid)

            fullview_res = ok("fullview", "write", workspace)
            fullview_path = Path(fullview_res["full_view"])
            self.assertTrue(fullview_path.is_file())
            self.assertIn("PENDING APPROVAL", fullview_path.read_text(encoding="utf-8"))

            unapproved_build = run_cli("build", workspace)
            self.assertEqual(unapproved_build.returncode, 1)
            self.assertIn("Approve the Full View", unapproved_build.stderr)

            approved = ok("fullview", "approve", workspace, "--note", "Ready to build")
            self.assertTrue(approved["approved"])

            built = ok("build", workspace)
            artifact_dir = Path(built["artifact"])
            self.assertTrue(artifact_dir.is_dir())
            self.assertTrue((artifact_dir / "index.html").is_file())

            nb_res = ok("sample", "generate", workspace, "--kind", "notebook", "--strokes", "100")
            self.assertEqual(nb_res["kind"], "notebook")
            nb_path = Path(nb_res["sample"])
            self.assertTrue(nb_path.is_file())
            self.assertEqual(nb_path.parent, workspace / "project" / "samples")

            epub_res = ok("sample", "generate", workspace, "--kind", "epub", "--size-kb", "32")
            self.assertEqual(epub_res["kind"], "epub")
            epub_path = Path(epub_res["sample"])
            self.assertTrue(epub_path.is_file())
            self.assertEqual(epub_path.parent, workspace / "project" / "samples")

            parity_res = ok("parity", workspace)
            parity_path = Path(parity_res["parity"])
            self.assertTrue(parity_path.is_file())

            release_res = ok("release", workspace)
            release_path = Path(release_res["release"])
            self.assertTrue(release_path.is_file())
            release_text = release_path.read_text(encoding="utf-8")
            self.assertIn("Pen latency: not measured", release_text)

        for command, expected in (
            ("device", "list"),
            ("run", "--matrix"),
            ("compare", "--progress"),
            ("perf", "--runs"),
            ("baseline", "approve"),
        ):
            help_res = run_cli(command, "--help")
            self.assertEqual(help_res.returncode, 0, help_res.stderr)
            self.assertIn(expected, help_res.stdout)

    def test_perf_auto_detects_gradle_package_and_activity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gradle_src = root / "android-app"
            main_dir = gradle_src / "app" / "src" / "main"
            main_dir.mkdir(parents=True)
            (gradle_src / "settings.gradle.kts").write_text('rootProject.name = "Demo"\n', encoding="utf-8")
            (gradle_src / "app" / "build.gradle.kts").write_text(
                'android {\n    defaultConfig {\n        applicationId = "com.example.demo"\n'
                '        versionCode = 1\n    }\n}\n',
                encoding="utf-8",
            )
            (main_dir / "AndroidManifest.xml").write_text(
                '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '  <application>\n'
                '    <activity android:name=".HomeActivity">\n'
                '      <intent-filter>\n'
                '        <action android:name="android.intent.action.MAIN" />\n'
                '      </intent-filter>\n'
                '    </activity>\n'
                '  </application>\n'
                '</manifest>\n',
                encoding="utf-8",
            )

            out_root = root / "workspaces"
            started = ok("start", gradle_src, "--output", out_root, "--role", "mine", "--offline")
            workspace = Path(started["workspace"])
            build_dir = workspace / "builds" / "build-0001"
            build_dir.mkdir(parents=True)
            (build_dir / "build.json").write_text(
                json.dumps({"build": 1, "kind": "gradle", "source": str(gradle_src)}),
                encoding="utf-8",
            )

            fake_report = {"serial": "emulator-5554", "startup_ms": 210, "pen_latency": "not measured"}
            stdout_buf = io.StringIO()
            with (
                patch.object(secondbuild.devices, "list_devices", return_value=[{"serial": "emulator-5554", "label": "emulator"}]),
                patch.object(secondbuild.perf, "measure_android", return_value=fake_report) as mock_measure,
                patch.object(sys, "argv", ["secondbuild.py", "perf", str(workspace), "--runs", "3"]),
                redirect_stdout(stdout_buf),
            ):
                rc = secondbuild.main()

            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(stdout_buf.getvalue()), fake_report)
            mock_measure.assert_called_once()
            args, kwargs = mock_measure.call_args
            self.assertEqual(args[0], "emulator-5554")
            self.assertEqual(args[1], "com.example.demo")
            self.assertEqual(args[2], ".HomeActivity")
            self.assertEqual(args[3], build_dir.resolve())
            self.assertEqual(kwargs["runs"], 3)
            self.assertEqual(kwargs["device_label"], "emulator")


if __name__ == "__main__":
    unittest.main()
