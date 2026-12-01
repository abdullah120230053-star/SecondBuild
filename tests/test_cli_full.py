import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen

from PIL import Image

import project_memory as memory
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

    def test_perf_scenario_flag_loads_scenario_and_passes_replay_callback(self):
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
                '  <application><activity android:name=".HomeActivity" /></application>\n'
                '</manifest>\n',
                encoding="utf-8",
            )

            workspace = memory.new_project(root / "workspaces", "Demo", source=gradle_src)
            build_dir = workspace / "builds" / "build-0001"
            build_dir.mkdir(parents=True)
            (build_dir / "build.json").write_text(
                json.dumps({"build": 1, "kind": "gradle", "source": str(gradle_src)}),
                encoding="utf-8",
            )

            scenarios_dir = workspace / "project" / "scenarios"
            scenarios_dir.mkdir(parents=True, exist_ok=True)
            scenario_payload = {
                "name": "Scroll Notes",
                "screen": "Notes",
                "steps": [{"action": "launch"}],
            }
            (scenarios_dir / "scroll-notes.json").write_text(
                json.dumps(scenario_payload),
                encoding="utf-8",
            )

            direct_scenario = root / "direct-scenario.json"
            direct_payload = {
                "name": "Direct Replay",
                "screen": "Home",
                "steps": [{"action": "wait_ms", "ms": 50}],
            }
            direct_scenario.write_text(json.dumps(direct_payload), encoding="utf-8")

            for flag_value, expected_payload, expected_slug in (
                ("Scroll Notes", scenario_payload, "perf-scroll-notes"),
                (str(direct_scenario), direct_payload, "perf-direct-replay"),
            ):
                stdout_buf = io.StringIO()
                with (
                    patch.object(secondbuild.devices, "list_devices", return_value=[{"serial": "emulator-5554", "label": "emulator"}]),
                    patch.object(secondbuild.perf, "measure_android", return_value={"startup_ms": 180}) as mock_measure,
                    patch.object(secondbuild.scenarios, "replay_android", return_value={"passed": True}) as mock_replay,
                    patch.object(sys, "argv", ["secondbuild.py", "perf", str(workspace), "--scenario", flag_value]),
                    redirect_stdout(stdout_buf),
                ):
                    rc = secondbuild.main()
                    self.assertEqual(rc, 0)
                    _, kwargs = mock_measure.call_args
                    scenario_fn = kwargs["scenario_fn"]
                    self.assertIsNotNone(scenario_fn)
                    scenario_fn()
                    mock_replay.assert_called_once_with(
                        "emulator-5554",
                        "com.example.demo",
                        expected_payload,
                        build_dir.resolve() / "evidence" / expected_slug,
                        secondbuild.stderr_log,
                    )

    def test_perf_web_build_serves_static_and_calls_measure_web(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "site"
            site.mkdir()
            (site / "index.html").write_text("<h1>Web Perf</h1>", encoding="utf-8")

            started = ok("start", site, "--output", root / "workspaces", "--role", "mine", "--offline")
            workspace = Path(started["workspace"])
            ok("fullview", "approve", workspace)
            ok("build", workspace)
            build_dir = (workspace / "builds" / "build-0001").resolve()

            observed = {}

            def fake_measure_web(url, out, log=None):
                observed["url"] = url
                observed["out"] = out
                with urlopen(url + "index.html", timeout=5) as resp:
                    observed["body"] = resp.read().decode("utf-8")
                return {
                    "device_label": "browser",
                    "url": url,
                    "domContentLoadedMs": 12.0,
                    "loadMs": 20.0,
                    "lcpMs": 25.0,
                    "pen_latency": "not measured",
                }

            stdout_buf = io.StringIO()
            with (
                patch.object(secondbuild.perf, "measure_web", side_effect=fake_measure_web),
                patch.object(sys, "argv", ["secondbuild.py", "perf", str(workspace)]),
                redirect_stdout(stdout_buf),
            ):
                rc = secondbuild.main()

            self.assertEqual(rc, 0)
            payload = json.loads(stdout_buf.getvalue())
            self.assertEqual(payload["device_label"], "browser")
            self.assertEqual(payload["pen_latency"], "not measured")
            self.assertTrue(observed["url"].startswith("http://127.0.0.1:"))
            self.assertEqual(observed["out"], build_dir)
            self.assertIn("Web Perf", observed["body"])

    def test_compare_and_baseline_cli_and_progress_summary_emission(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "site"
            site.mkdir()
            (site / "index.html").write_text("<h1>Home</h1>", encoding="utf-8")

            started = ok("start", site, "--output", root / "workspaces", "--role", "mine", "--offline")
            workspace = Path(started["workspace"])
            ok("fullview", "approve", workspace)
            ok("build", workspace)
            build_dir = workspace / "builds" / "build-0001"

            ref_img = root / "home-target.png"
            ev_img = build_dir / "evidence" / "home.png"
            ev_img.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 64), (20, 40, 60)).save(ref_img, "PNG")
            Image.new("RGB", (64, 64), (20, 40, 60)).save(ev_img, "PNG")
            ok("ref", "add", workspace, ref_img, "--screen", "Home", "--role", "target")

            baseline_res = ok("baseline", "approve", workspace, "--screen", "Home")
            self.assertEqual(baseline_res["screen"], "Home")
            self.assertTrue(Path(baseline_res["baseline"]).is_file())

            compare_res = ok("compare", workspace)
            self.assertTrue(Path(compare_res["compare_md"]).is_file())
            self.assertTrue(Path(compare_res["compare_json"]).is_file())
            self.assertEqual(len(compare_res["pairs"]), 2)
            self.assertEqual(compare_res["regressions"], [])

            journal_dir = root / "progress"
            with (
                patch.object(secondbuild.progress, "directory_path", return_value=journal_dir),
                patch.object(secondbuild.progress, "open_viewer"),
            ):
                journal = secondbuild.progress.start("Verify summary")
                run_opts = SimpleNamespace(
                    command="run",
                    workspace=workspace,
                    build=None,
                    device=None,
                    scenario=None,
                    offline=False,
                    matrix=False,
                    progress=journal,
                )
                with patch.object(
                    secondbuild.scenarios,
                    "run_workspace",
                    return_value={
                        "workspace": str(workspace),
                        "passed": False,
                        "runs": [{"passed": True}, {"passed": False}],
                    },
                ):
                    secondbuild.run_operation(run_opts)

                cmp_opts = SimpleNamespace(
                    command="compare",
                    workspace=workspace,
                    build=None,
                    progress=journal,
                )
                secondbuild.run_operation(cmp_opts)

            events = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
            run_done = next(e for e in events if e.get("operation") == "run" and e.get("state") == "failed")
            cmp_done = next(e for e in events if e.get("operation") == "compare" and e.get("state") == "succeeded")
            self.assertEqual(run_done["summary"], "1/2 passed")
            self.assertEqual(cmp_done["summary"], "2 compared, 0 regressions")


if __name__ == "__main__":
    unittest.main()
