import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import interview
import project_memory as memory
import release
import workbench
from workbench import (
    WorkbenchError,
    Workspace,
    build,
    build_gradle,
    bump_version_code,
    detect_project_source,
    next_build_dir,
)


class DetectProjectSource(unittest.TestCase):
    def test_detects_gradle_groovy_and_kts_and_prefers_over_web(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            groovy = root / "groovy"
            groovy.mkdir()
            (groovy / "settings.gradle").write_text("rootProject.name = 'App'\n", encoding="utf-8")
            (groovy / "index.html").write_text("<h1>Ignored</h1>", encoding="utf-8")
            self.assertEqual(detect_project_source(groovy), "gradle")

            kts = root / "kts"
            kts.mkdir()
            (kts / "settings.gradle.kts").write_text('rootProject.name = "App"\n', encoding="utf-8")
            self.assertEqual(detect_project_source(kts), "gradle")

    def test_detects_web_and_rejects_empty_or_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "site"
            site.mkdir()
            (site / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            self.assertEqual(detect_project_source(site), "web")

            empty = root / "empty"
            empty.mkdir()
            with self.assertRaises(WorkbenchError):
                detect_project_source(empty)
            with self.assertRaises(WorkbenchError):
                detect_project_source(root / "missing")


class BumpVersionCode(unittest.TestCase):
    def test_bumps_groovy_version_code_and_ignores_comments(self):
        with tempfile.TemporaryDirectory() as temporary:
            gradle_file = Path(temporary) / "build.gradle"
            content = (
                "// versionCode 99\n"
                "android {\n"
                "    defaultConfig {\n"
                "        applicationId 'com.example.note'\n"
                "        versionCode 22\n"
                "        versionName '1.0.0'\n"
                "    }\n"
                "}\n"
            )
            with gradle_file.open("w", encoding="utf-8", newline="") as handle:
                handle.write(content)

            updated_code = bump_version_code(gradle_file)
            self.assertEqual(updated_code, 23)
            with gradle_file.open("r", encoding="utf-8", newline="") as handle:
                updated_text = handle.read()
            self.assertIn("// versionCode 99\n", updated_text)
            self.assertIn("        versionCode 23\n", updated_text)
            self.assertNotIn("versionCode 22", updated_text)

    def test_bumps_kotlin_dsl_version_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            kts_file = Path(temporary) / "build.gradle.kts"
            kts_file.write_text(
                'android {\n'
                '    defaultConfig {\n'
                '        applicationId = "com.example.note"\n'
                '        versionCode = 22\n'
                '        versionName = "1.0.0"\n'
                '    }\n'
                '}\n',
                encoding="utf-8",
            )
            updated_code = bump_version_code(kts_file)
            self.assertEqual(updated_code, 23)
            text = kts_file.read_text(encoding="utf-8")
            self.assertIn("versionCode = 23", text)
            self.assertNotIn("versionCode = 22", text)

    def test_raises_when_missing_file_or_missing_version_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(WorkbenchError):
                bump_version_code(root / "missing.gradle")
            empty_gradle = root / "build.gradle"
            empty_gradle.write_text("android { compileSdk 36 }\n", encoding="utf-8")
            with self.assertRaises(WorkbenchError):
                bump_version_code(empty_gradle)


class NextBuildDir(unittest.TestCase):
    def test_sequential_numbering_ignores_hex_and_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            builds = Path(temporary) / "builds"
            num, path = next_build_dir(builds)
            self.assertEqual(num, 1)
            self.assertEqual(path, builds / "build-0001")
            self.assertFalse(path.exists())

            builds.mkdir()
            (builds / "build-0001").mkdir()
            (builds / "build-0003").mkdir()
            (builds / "build-a1b2c3d4e5f6").mkdir()
            (builds / "build-9999").write_text("not a dir", encoding="utf-8")

            num, path = next_build_dir(builds)
            self.assertEqual(num, 4)
            self.assertEqual(path, builds / "build-0004")


class ProjectBuildApprovalAndWeb(unittest.TestCase):
    def test_approval_gate_force_and_full_view_approval_on_static_web(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "static-site"
            site.mkdir()
            (site / "index.html").write_text("<html><body>Hello Web</body></html>", encoding="utf-8")
            (site / "app.css").write_text("body { margin: 0; }", encoding="utf-8")
            (site / ".git").mkdir()
            (site / ".git" / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")

            ws_root = memory.new_project(root, "WebDemo", source=site)
            ws = Workspace.load(ws_root)

            with self.assertRaises(WorkbenchError) as denied:
                build(ws, lambda _text: None)
            self.assertIn("Approve the Full View first", str(denied.exception))
            self.assertFalse((ws_root / "builds").exists())

            first_artifact = build(ws, lambda _text: None, force=True)
            self.assertEqual(first_artifact, (ws_root / "builds" / "build-0001").resolve())
            self.assertTrue((first_artifact / "index.html").is_file())
            self.assertFalse((first_artifact / ".git").exists())
            meta1 = json.loads((first_artifact / "build.json").read_text(encoding="utf-8"))
            self.assertEqual(meta1["build"], 1)
            self.assertEqual(meta1["kind"], "web")
            self.assertTrue(meta1["forced"])
            self.assertEqual(meta1["source"], str(site.resolve()))
            self.assertEqual(meta1["artifact"], str(first_artifact))

            interview.approve_full_view(ws_root, note="Approved for build")
            second_artifact = build(ws, lambda _text: None)
            self.assertEqual(second_artifact, (ws_root / "builds" / "build-0002").resolve())
            meta2 = json.loads((second_artifact / "build.json").read_text(encoding="utf-8"))
            self.assertEqual(meta2["build"], 2)
            self.assertFalse(meta2["forced"])

            rel_path = release.write_release(ws_root)
            self.assertEqual(rel_path, second_artifact / "release.md")
            rel_text = rel_path.read_text(encoding="utf-8")
            self.assertIn("Pen latency: not measured", rel_text)
            sha_first = rel_text
            rel_path_again = release.write_release(ws_root)
            self.assertEqual(rel_path_again.read_text(encoding="utf-8"), sha_first)


class GradleBuildMockedAndRelease(unittest.TestCase):
    def test_mocked_gradle_build_and_release_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "NoteGradle"
            (source / "app").mkdir(parents=True)
            (source / "settings.gradle").write_text("rootProject.name = 'NoteGradle'\n", encoding="utf-8")
            (source / "gradlew.bat").write_text("@echo off\r\n", encoding="utf-8")
            gradle_file = source / "app" / "build.gradle"
            gradle_file.write_text(
                "android {\n"
                "    defaultConfig {\n"
                "        applicationId 'com.example.notegradle'\n"
                "        versionCode 22\n"
                "        versionName '1.0'\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )

            ws_root = memory.new_project(root, "NoteGradle", source=source)
            req_passed = memory.add_requirement(
                ws_root, "Notes", "2+ pages", "scroll halfway", "both pages stay visible",
                devices=("emulator", "physical"),
            )
            req_not_run = memory.add_requirement(
                ws_root, "Notes", "Fountain pen", "draw fast stroke", "taper appears",
                devices=("physical",),
            )
            interview.approve_full_view(ws_root, note="Ready")
            ws = Workspace.load(ws_root)

            fake_jdk = root / "jdk-17"
            fake_java = fake_jdk / "bin" / "java.exe"
            fake_java.parent.mkdir(parents=True)
            fake_java.write_bytes(b"exe")
            fake_sdk = root / "android-sdk"
            fake_sdk.mkdir()

            apk_payload = b"PK\x03\x04fake-apk-binary-content-v23"
            expected_sha256 = hashlib.sha256(apk_payload).hexdigest()
            calls = []

            def fake_run(command, log, cwd, **kwargs):
                calls.append((command, Path(cwd), kwargs.get("env")))
                apk_dir = Path(cwd) / "app" / "build" / "outputs" / "apk" / "debug"
                apk_dir.mkdir(parents=True, exist_ok=True)
                (apk_dir / "app-debug.apk").write_bytes(apk_payload)
                return 0

            def fake_setting(name):
                if name == "ANDROID_HOME":
                    return str(fake_sdk)
                return None

            with patch.object(workbench, "java", return_value=str(fake_java)), \
                 patch.object(workbench, "setting", side_effect=fake_setting), \
                 patch.object(workbench, "run", side_effect=fake_run):
                artifact = build(ws, lambda _text: None)

            self.assertEqual(artifact, (ws_root / "builds" / "build-0001" / "app-debug.apk").resolve())
            self.assertTrue(artifact.is_file())
            self.assertEqual(artifact.read_bytes(), apk_payload)
            self.assertIn("versionCode 23", gradle_file.read_text(encoding="utf-8"))

            self.assertEqual(len(calls), 1)
            cmd, cwd, env = calls[0]
            self.assertEqual(cmd, [str(source.resolve() / "gradlew.bat"), ":app:assembleDebug", ":app:lintDebug"])
            self.assertEqual(cwd, source.resolve())
            self.assertEqual(env["JAVA_HOME"], str(fake_jdk.resolve()))
            self.assertEqual(env["ANDROID_HOME"], str(fake_sdk))
            self.assertEqual(env["ANDROID_SDK_ROOT"], str(fake_sdk))

            build_dir = ws_root / "builds" / "build-0001"
            build_json = json.loads((build_dir / "build.json").read_text(encoding="utf-8"))
            self.assertEqual(build_json["build"], 1)
            self.assertEqual(build_json["kind"], "gradle")
            self.assertEqual(build_json["version_code"], 23)
            self.assertEqual(build_json["artifact"], str(artifact))

            # Build with bump=False should not increment versionCode again
            with patch.object(workbench, "java", return_value=str(fake_java)), \
                 patch.object(workbench, "setting", side_effect=fake_setting), \
                 patch.object(workbench, "run", side_effect=fake_run):
                second_artifact = build(ws, lambda _text: None, bump=False)

            self.assertEqual(second_artifact, (ws_root / "builds" / "build-0002" / "app-debug.apk").resolve())
            self.assertIn("versionCode 23", gradle_file.read_text(encoding="utf-8"))
            self.assertEqual(release.latest_build_dir(ws_root), (ws_root / "builds" / "build-0002").resolve())
            self.assertEqual(release.latest_build_dir(ws_root, build_num=1), build_dir.resolve())

            # Write results.json and perf.json into build-0001 and generate release.md
            (build_dir / "results.json").write_text(
                json.dumps({
                    "runs": [
                        {
                            "device": {"label": "emulator", "serial": "emulator-5558", "model": "Pixel Tablet"},
                            "requirement_id": req_passed["id"],
                            "status": "passed",
                        }
                    ]
                }),
                encoding="utf-8",
            )
            (build_dir / "perf.json").write_text(
                json.dumps({"startup_ms": 420, "device": {"label": "emulator", "serial": "emulator-5558"}}),
                encoding="utf-8",
            )

            release_path = release.write_release(ws_root, build_dir)
            self.assertEqual(release_path, build_dir / "release.md")
            text = release_path.read_text(encoding="utf-8")

            self.assertIn(expected_sha256, text)
            self.assertIn("Pen latency: not measured", text)
            self.assertIn("versionCode 23", text)
            self.assertIn("emulator", text)
            self.assertIn("Pixel Tablet", text)
            self.assertIn("physical", text)
            self.assertIn("browser", text)
            self.assertIn("**passed:** 1", text)
            self.assertIn("**failed:** 0", text)
            self.assertIn("**not-run:** 1", text)
            self.assertIn(req_not_run["id"], text)

            explicit_path = release.write_release(ws_root, build_dir, pen_latency="14.2 ms (high-speed camera)")
            explicit_text = explicit_path.read_text(encoding="utf-8")
            self.assertIn("Pen latency: 14.2 ms (high-speed camera)", explicit_text)
            self.assertNotIn("Pen latency: not measured", explicit_text)

    def test_build_gradle_fails_without_gradlew(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "MissingWrapper"
            source.mkdir()
            ws = Workspace(root, "project")
            with self.assertRaises(WorkbenchError):
                build_gradle(ws, source, root / "scratch", lambda _text: None)


if __name__ == "__main__":
    unittest.main()
