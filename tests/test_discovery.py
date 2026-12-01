import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import discovery
import project_memory as memory
from workbench import WorkbenchError


class FindLocalApks(unittest.TestCase):
    def test_finds_case_insensitive_substrings_and_ignores_build_noise(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "releases").mkdir()
            (root / "other").mkdir()
            (root / "node_modules" / "ignored").mkdir(parents=True)
            (root / ".git").mkdir()

            exact = root / "other" / "StarrNote.apk"
            prefixed = root / "releases" / "StarrNote-1.0.0.apk"
            contains = root / "releases" / "beta-starrnote-debug.apk"
            unrelated = root / "other" / "Calculator.apk"
            ignored = root / "node_modules" / "ignored" / "StarrNote-old.apk"
            not_apk = root / "releases" / "StarrNote.txt"

            for file_path in (exact, prefixed, contains, unrelated, ignored, not_apk):
                file_path.write_bytes(b"data")

            found = discovery.find_local_apks("starrnote", roots=[root, root / "missing"])
            self.assertEqual(found, [exact.resolve(), prefixed.resolve(), contains.resolve()])

    def test_empty_query_returns_empty_list(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(discovery.find_local_apks("   ", roots=[Path(temporary)]), [])


class PullFromDevice(unittest.TestCase):
    def test_pulls_base_and_split_apks(self):
        with tempfile.TemporaryDirectory() as temporary:
            dest = Path(temporary) / "pulled"
            fake_adb = Path(temporary) / "adb.exe"
            fake_adb.write_bytes(b"")
            commands = []

            def fake_sub_run(cmd, **kwargs):
                commands.append(cmd)
                return SimpleNamespace(
                    returncode=0,
                    stdout="package:/data/app/base.apk\npackage:/data/app/split_config.arm64_v8a.apk\n",
                    stderr="",
                )

            def fake_pull_run(cmd, log, cwd, **kwargs):
                commands.append([str(c) for c in cmd])
                Path(cmd[-1]).write_bytes(b"apk")
                return 0

            with patch("discovery.emulators.sdk_root", return_value=Path(temporary)), \
                 patch("discovery.emulators.sdk_tool", return_value=fake_adb), \
                 patch("discovery.subprocess.run", side_effect=fake_sub_run), \
                 patch("discovery.run", side_effect=fake_pull_run):
                pulled = discovery.pull_from_device("emulator-5558", "app.starrnote.android", dest, lambda _: None)

            self.assertEqual([p.name for p in pulled], ["base.apk", "split_config.arm64_v8a.apk"])
            self.assertTrue(all(p.is_file() for p in pulled))
            self.assertEqual(commands[0][-3:], ["shell", "pm", "path", "app.starrnote.android"][-3:])

    def test_raises_when_package_missing_on_device(self):
        with tempfile.TemporaryDirectory() as temporary:
            fake_adb = Path(temporary) / "adb.exe"
            fake_adb.write_bytes(b"")
            with patch("discovery.emulators.sdk_root", return_value=Path(temporary)), \
                 patch("discovery.emulators.sdk_tool", return_value=fake_adb), \
                 patch("discovery.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")):
                with self.assertRaises(WorkbenchError):
                    discovery.pull_from_device("emulator-5558", "com.missing.app", Path(temporary), lambda _: None)


class InspectGradleSource(unittest.TestCase):
    def test_parses_groovy_gradle_manifest_activities_and_readme(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "DemoApp"
            java_dir = source / "app" / "src" / "main" / "java" / "com" / "demo"
            java_dir.mkdir(parents=True)
            (source / "settings.gradle").write_text("rootProject.name = 'DemoApp'\n", encoding="utf-8")
            (source / "app" / "build.gradle").write_text(
                """
                // https://example.com comment should not break parsing
                /* versionCode 999 */
                android {
                    namespace 'com.demo.notes'
                    defaultConfig {
                        applicationId 'com.demo.notes.app'
                        minSdk 26
                        targetSdk 35
                        versionCode 22
                        versionName '1.4.2'
                    }
                }
                """,
                encoding="utf-8",
            )
            (source / "app" / "src" / "main" / "AndroidManifest.xml").write_text(
                """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
                  <application>
                    <activity android:name=".MainActivity" />
                    <activity android:name="com.demo.notes.SettingsActivity" />
                  </application>
                </manifest>""",
                encoding="utf-8",
            )
            (java_dir / "MainActivity.java").write_text("public class MainActivity extends Activity {}", encoding="utf-8")
            (java_dir / "CanvasScreen.java").write_text("public class CanvasScreen {}", encoding="utf-8")
            (java_dir / "BrushHelper.java").write_text("public class BrushHelper {}", encoding="utf-8")
            (source / "README.md").write_text(
                "# DemoApp\n\n![badge](docs/tour.gif)\n\nDemoApp is a fast note editor for Android tablets.\n",
                encoding="utf-8",
            )

            info = discovery.inspect_gradle_source(source)
            self.assertEqual(info["gradle_file"], "app/build.gradle")
            self.assertEqual(info["applicationId"], "com.demo.notes.app")
            self.assertEqual(info["namespace"], "com.demo.notes")
            self.assertEqual(info["versionCode"], 22)
            self.assertEqual(info["versionName"], "1.4.2")
            self.assertEqual(info["minSdk"], 26)
            self.assertEqual(info["targetSdk"], 35)
            self.assertEqual(info["activities"], ["CanvasScreen", "MainActivity", "SettingsActivity"])
            self.assertIn("DemoApp is a fast note editor for Android tablets.", info["readme_summary"])
            self.assertNotIn("tour.gif", info["readme_summary"])

    def test_parses_kotlin_dsl_build_gradle_kts(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "KotlinApp"
            kt_dir = source / "app" / "src" / "main" / "kotlin" / "com" / "kt"
            kt_dir.mkdir(parents=True)
            (source / "app" / "build.gradle.kts").write_text(
                """
                android {
                    namespace = "com.kt.app"
                    defaultConfig {
                        applicationId = "com.kt.app.debug"
                        minSdkVersion(24)
                        targetSdkVersion(36)
                        versionCode = 7
                        versionName = "2.0"
                    }
                }
                """,
                encoding="utf-8",
            )
            (kt_dir / "EditorActivity.kt").write_text("class EditorActivity : ComponentActivity()", encoding="utf-8")

            info = discovery.inspect_gradle_source(source)
            self.assertEqual(info["gradle_file"], "app/build.gradle.kts")
            self.assertEqual(info["applicationId"], "com.kt.app.debug")
            self.assertEqual(info["namespace"], "com.kt.app")
            self.assertEqual(info["versionCode"], 7)
            self.assertEqual(info["versionName"], "2.0")
            self.assertEqual(info["minSdk"], 24)
            self.assertEqual(info["targetSdk"], 36)
            self.assertEqual(info["activities"], ["EditorActivity"])


class WriteDiscoveryAndStartProject(unittest.TestCase):
    def test_write_discovery_creates_json_and_markdown_with_links_and_gaps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ws = memory.new_project(root, "StarrNote")
            shot = root / "notes.png"
            shot.write_bytes(b"PNG")
            memory.add_reference(ws, shot, "Notes", "target", note="Toolbar right")

            md_path = discovery.write_discovery(
                ws,
                {
                    "name": "StarrNote",
                    "evidence": [{"label": "Play Store", "link": "https://play.google.com/store/apps/details?id=app.starrnote.android"}],
                    "gaps": ["Missing Planner target screenshot", "No physical pen measurement"],
                },
            )
            self.assertEqual(md_path, (ws / memory.PROJECT / "discovery.md").resolve())
            self.assertTrue(md_path.is_file())
            json_path = ws / memory.PROJECT / "discovery.json"
            self.assertTrue(json_path.is_file())

            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["gaps"], ["Missing Planner target screenshot", "No physical pen measurement"])
            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("## Evidence", md_text)
            self.assertIn("[Reference (Notes · target)](references/notes-target.png)", md_text)
            self.assertIn("## Gap List", md_text)
            self.assertIn("- Missing Planner target screenshot", md_text)

    def test_start_project_with_gradle_dir_offline_role_mine_links_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "SampleNote"
            (source / "app" / "src" / "main" / "java" / "com" / "sample").mkdir(parents=True)
            (source / "settings.gradle").write_text("rootProject.name = 'SampleNote'\n", encoding="utf-8")
            (source / "app" / "build.gradle").write_text(
                "android { namespace 'com.sample.note'\n defaultConfig { applicationId 'com.sample.note'\n minSdk 26\n targetSdk 34\n versionCode 5\n versionName '0.5.0' } }\n",
                encoding="utf-8",
            )
            (source / "app" / "src" / "main" / "java" / "com" / "sample" / "MainActivity.java").write_text(
                "public class MainActivity extends Activity {}",
                encoding="utf-8",
            )
            (source / "README.md").write_text("# SampleNote\n\nOffline note editor.\n", encoding="utf-8")
            (source / "SampleNote-0.5.0.apk").write_bytes(b"apk")

            output = root / "workspaces"
            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "gradle_dir", "value": str(source), "package": None}
            )
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]):
                result = discovery.start_project(
                    str(source),
                    output,
                    role="mine",
                    offline=True,
                )

            ws = Path(result["workspace"])
            self.assertTrue(ws.is_dir())
            ws_meta = json.loads((ws / "workspace.json").read_text(encoding="utf-8"))
            self.assertEqual(ws_meta["source"], str(source.resolve()))
            self.assertTrue(Path(result["discovery"]).is_file())
            self.assertIn("Offline mode enabled; skipped online Play Store lookup.", result["gaps"])
            discovery_data = json.loads((ws / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertEqual(discovery_data["gradle"]["applicationId"], "com.sample.note")
            self.assertEqual(discovery_data["local_apks"], [str((source / "SampleNote-0.5.0.apk").resolve())])

    def test_start_project_with_gradle_dir_reference_does_not_link_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "RefNote"
            (source / "app").mkdir(parents=True)
            (source / "settings.gradle").write_text("", encoding="utf-8")
            (source / "app" / "build.gradle").write_text("android { defaultConfig { applicationId 'com.ref.note' } }", encoding="utf-8")

            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "gradle_dir", "value": str(source), "package": None}
            )
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]):
                result = discovery.start_project(str(source), root / "out", role="reference", offline=True)

            ws_meta = json.loads((Path(result["workspace"]) / "workspace.json").read_text(encoding="utf-8"))
            self.assertEqual(ws_meta["source"], "")
            self.assertTrue(any("reference" in gap.lower() for gap in result["gaps"]))

    def test_start_project_reuses_existing_project_and_fetches_listing_media_when_online(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ws = memory.new_project(root, "ExistingApp")
            listing_shot = root / "play-shot.png"
            listing_shot.write_bytes(b"\x89PNG fake")

            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "package_id", "value": "com.example.note", "package": "com.example.note"}
            )
            fake_lookup = {
                "state": "matched",
                "title": "Example Note",
                "publisher": "Example Inc",
                "source": "https://play.google.com/store/apps/details?id=com.example.note&hl=en",
            }
            fake_media = {"screenshots": [str(listing_shot)], "video": None}

            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.public_app.lookup", return_value=fake_lookup), \
                 patch("discovery.public_app.listing_media", return_value=fake_media, create=True):
                result = discovery.start_project(
                    "com.example.note",
                    root / "unused",
                    project=ws,
                    offline=False,
                )

            self.assertEqual(Path(result["workspace"]), ws.resolve())
            refs = memory.list_references(ws)
            self.assertEqual(len(refs), 1)
            self.assertEqual(refs[0]["note"], "Google Play listing")
            md_text = Path(result["discovery"]).read_text(encoding="utf-8")
            self.assertIn("Example Note", md_text)
            self.assertIn("references/listing-target.png", md_text)

    def test_write_discovery_auto_findings_and_web_url_without_playwright(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ws = memory.new_project(root, "AutoSite")
            md_path = discovery.write_discovery(ws)
            data = json.loads((ws / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertIn("No local project source folder is linked yet.", data["gaps"])
            self.assertTrue(md_path.is_file())

            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "web_url", "value": "https://example.com/", "package": None}
            )
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
                result = discovery.start_project("https://example.com/", root / "out", offline=False)

            self.assertTrue(any("Playwright is not installed" in gap for gap in result["gaps"]))

    def test_start_project_handles_public_app_search_dict_response(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "name", "value": "StarrNote", "package": None}
            )
            fake_search = {
                "state": "ok",
                "query": "StarrNote",
                "results": [
                    {"title": "StarrNote", "package": "app.starrnote.android", "url": "https://play.google.com/store/apps/details?id=app.starrnote.android"},
                    {"title": "Other Note", "package": "com.other.note", "url": "https://play.google.com/store/apps/details?id=com.other.note"},
                ],
                "reason": None,
            }
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.public_app.search", return_value=fake_search, create=True):
                result = discovery.start_project("StarrNote", root / "out", offline=False)

            data = json.loads((Path(result["workspace"]) / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertEqual(len(data["search_results"]), 2)
            self.assertEqual(result["search_results"], fake_search["results"])
            self.assertTrue(any("2 candidate" in gap for gap in result["gaps"]))


class KeyframesAndLocalProjects(unittest.TestCase):
    def test_extract_keyframes_handles_missing_ffmpeg_failure_and_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "tour.mp4"
            video.write_bytes(b"fake-mp4")
            out_dir = root / "kf"

            with patch("discovery.shutil.which", return_value=None):
                self.assertEqual(discovery.extract_keyframes(video, out_dir), [])

            with patch("discovery.shutil.which", return_value="ffmpeg.exe"), \
                 patch("discovery.subprocess.run", return_value=SimpleNamespace(returncode=1, stdout="", stderr="err")):
                self.assertEqual(discovery.extract_keyframes(video, out_dir), [])

            def fake_ffmpeg(cmd, **kwargs):
                Path(cmd[-1]).parent.mkdir(parents=True, exist_ok=True)
                (Path(cmd[-1]).parent / "frame-001.png").write_bytes(b"PNG1")
                (Path(cmd[-1]).parent / "frame-002.png").write_bytes(b"PNG2")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("discovery.shutil.which", return_value="ffmpeg.exe"), \
                 patch("discovery.subprocess.run", side_effect=fake_ffmpeg):
                frames = discovery.extract_keyframes(video, out_dir, max_frames=1)

            self.assertEqual([p.name for p in frames], ["frame-001.png"])

    def test_extract_reference_keyframes_and_write_discovery_integration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ws = memory.new_project(root, "VideoDemo")
            memory.upsert_screen(ws, "Canvas", questions=["Preserve pressure curve?"])
            video = root / "demo.mp4"
            video.write_bytes(b"video")
            img = root / "other.png"
            img.write_bytes(b"PNG")
            ref_video = memory.add_reference(ws, video, "Canvas", "target", note="Scroll tour")
            memory.add_reference(ws, img, "Home", "target")

            def fake_ffmpeg(cmd, **kwargs):
                out_pattern = Path(cmd[-1])
                (out_pattern.parent / "frame-001.png").write_bytes(b"PNG1")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("discovery.shutil.which", return_value="ffmpeg.exe"), \
                 patch("discovery.subprocess.run", side_effect=fake_ffmpeg):
                kf_map = discovery.extract_reference_keyframes(ws)
                self.assertEqual(
                    kf_map,
                    {ref_video["id"]: [f"references/keyframes/{ref_video['id']}/frame-001.png"]},
                )
                md_path = discovery.write_discovery(
                    ws,
                    {
                        "name": "VideoDemo",
                        "public_app": {
                            "state": "matched",
                            "title": "VideoDemo",
                            "publisher": "Demo Co",
                            "category": "Productivity",
                            "rating": 4.7,
                            "rating_count": 320,
                            "publisher_url": "https://demo.example.com",
                            "privacy_url": "https://demo.example.com/privacy",
                            "source": "https://play.google.com/store/apps/details?id=com.demo.video",
                            "advertised_indicators": ["Offline operation"],
                        },
                        "crawl": {
                            "url": "https://demo.example.com/",
                            "skipped_robots": ["https://demo.example.com/private"],
                            "pages": [
                                {
                                    "url": "https://demo.example.com/",
                                    "status": 200,
                                    "title": "Home",
                                    "screenshots": {"desktop": "d.png", "tablet": "t.png", "phone": "p.png"},
                                    "design_tokens": {
                                        "body": {"fontFamily": "Inter", "fontSize": "16px", "margin": "0px", "boxShadow": "none"},
                                        "customProperties": {"--accent": "#2563eb"},
                                    },
                                    "performance": {"ttfbMs": 12.0, "domContentLoadedMs": 35.0, "loadMs": 50.0},
                                }
                            ],
                        },
                        "gaps": [],
                    },
                )

            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("## Website Crawl", md_text)
            self.assertIn("skipped_robots", md_text)
            self.assertIn("https://demo.example.com/private", md_text)
            self.assertIn("domContentLoadedMs=35.0ms", md_text)
            self.assertIn("--accent=#2563eb", md_text)
            self.assertIn("**Category:** Productivity", md_text)
            self.assertIn("**Rating:** 4.7", md_text)
            self.assertIn("https://demo.example.com/privacy", md_text)
            self.assertIn("## Reference Keyframes", md_text)
            self.assertIn(f"references/keyframes/{ref_video['id']}/frame-001.png", md_text)
            self.assertIn("Open question on Canvas: Preserve pressure curve?", md_text)
            memory.upsert_screen(ws, "Settings")
            discovery.write_discovery(ws, {"name": "VideoDemo", "gaps": []})
            data = json.loads((ws / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertIn("Screen 'Settings' has no target reference screenshot.", data["gaps"])

    def test_find_local_projects_top_two_levels_and_start_project_name_match(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            exact = root / "MyNote"
            (exact / "app").mkdir(parents=True)
            (exact / "app" / "build.gradle").write_text("android { defaultConfig { applicationId 'com.my.note' } }", encoding="utf-8")

            lvl2 = root / "clients" / "MyNoteWeb"
            lvl2.mkdir(parents=True)
            (lvl2 / "package.json").write_text(json.dumps({"scripts": {"build": "vite build"}}), encoding="utf-8")

            too_deep = root / "a" / "b" / "MyNoteDeep"
            too_deep.mkdir(parents=True)
            (too_deep / "index.html").write_text("<h1>Deep</h1>", encoding="utf-8")

            ignored = root / "node_modules" / "MyNoteIgnored"
            ignored.mkdir(parents=True)
            (ignored / "index.html").write_text("<h1>Ignored</h1>", encoding="utf-8")

            found = discovery.find_local_projects("MyNote", roots=[root])
            self.assertEqual(found, [exact.resolve(), lvl2.resolve()])

            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "name", "value": "MyNote", "package": None}
            )
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[root]), \
                 patch("discovery.find_local_projects", return_value=[exact.resolve()]):
                res = discovery.start_project("MyNote", root / "out", role="mine", offline=True)

            ws_meta = json.loads((Path(res["workspace"]) / "workspace.json").read_text(encoding="utf-8"))
            self.assertEqual(ws_meta["source"], str(exact.resolve()))


class Phase2AuditFixes(unittest.TestCase):
    def test_start_project_seeds_screens_avoids_duplicate_media_populates_features_aapt2_and_device_pull(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            # 1) Gradle activities seed screens (stripping trailing Activity, preserving bare 'Activity')
            gradle_src = root / "NotesApp"
            java_dir = gradle_src / "app" / "src" / "main" / "java" / "com" / "notes"
            java_dir.mkdir(parents=True)
            (gradle_src / "settings.gradle").write_text("", encoding="utf-8")
            (gradle_src / "app" / "build.gradle").write_text(
                "android { defaultConfig { applicationId 'com.notes.app' } }",
                encoding="utf-8",
            )
            (java_dir / "MainActivity.java").write_text("class MainActivity extends Activity {}", encoding="utf-8")
            (java_dir / "EditorScreen.java").write_text("class EditorScreen {}", encoding="utf-8")
            (java_dir / "Activity.java").write_text("class Activity {}", encoding="utf-8")

            listing_shot = root / "shot.png"
            listing_shot.write_bytes(b"\x89PNG fake")
            fake_lookup = {
                "state": "matched",
                "title": "Notes App",
                "publisher": "Notes Dev",
                "category": "Productivity",
                "rating": 4.8,
                "rating_count": 500,
                "publisher_url": "https://notes.example.com",
                "privacy_url": "https://notes.example.com/privacy",
                "source": "https://play.google.com/store/apps/details?id=com.notes.app&hl=en",
                "advertised_indicators": ["Offline operation", "PDF creation or editing"],
            }
            fake_media = {"state": "ok", "screenshots": [str(listing_shot)], "video": None}

            fake_resolver = SimpleNamespace(
                classify=lambda text: {"type": "gradle_dir", "value": str(gradle_src), "package": None}
            )
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.devices.list_devices", return_value=[]), \
                 patch("discovery.public_app.lookup", return_value=fake_lookup), \
                 patch("discovery.public_app.listing_media", return_value=fake_media) as mock_media:
                first = discovery.start_project(str(gradle_src), root / "out", role="mine", offline=False)

            ws = Path(first["workspace"])
            screen_names = [s["name"] for s in memory.list_screens(ws)]
            self.assertEqual(screen_names, ["Activity", "EditorScreen", "Main"])
            disc_data = json.loads((ws / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertEqual(
                disc_data["features"],
                [
                    {"name": "Offline operation", "status": "missing"},
                    {"name": "PDF creation or editing", "status": "missing"},
                ],
            )
            self.assertEqual(len(memory.list_references(ws)), 1)
            self.assertEqual(mock_media.call_count, 1)

            # Re-run on same project should NOT download duplicate Google Play listing screenshots
            with patch.object(discovery, "resolver", fake_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.devices.list_devices", return_value=[]), \
                 patch("discovery.public_app.lookup", return_value=fake_lookup), \
                 patch("discovery.public_app.listing_media", return_value=fake_media) as mock_media_again:
                discovery.start_project(str(gradle_src), root / "out", project=ws, role="mine", offline=False)
            self.assertEqual(len(memory.list_references(ws)), 1)
            self.assertEqual(mock_media_again.call_count, 0)

            # 2) APK aapt2 badging package detection
            apk_file = root / "sample.apk"
            apk_file.write_bytes(b"PK\x03\x04")
            tools_dir = root / "build-tools"
            tools_dir.mkdir()
            (tools_dir / "aapt2.exe").write_bytes(b"")
            apk_resolver = SimpleNamespace(
                classify=lambda text: {"type": "apk", "value": str(apk_file), "package": None}
            )
            with patch.object(discovery, "resolver", apk_resolver), \
                 patch("discovery.workbench.tool_directory", return_value=tools_dir), \
                 patch("discovery.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="package: name='com.apk.detected' versionCode='1'\n", stderr="")):
                apk_res = discovery.start_project(str(apk_file), root / "out", offline=True)
            self.assertEqual(apk_res["classification"]["package"], "com.apk.detected")

            # 3) Device pull when package has no local APK
            pkg_resolver = SimpleNamespace(
                classify=lambda text: {"type": "package_id", "value": "com.device.app", "package": "com.device.app"}
            )
            with patch.object(discovery, "resolver", pkg_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.devices.list_devices", return_value=[{"serial": "emulator-5558", "label": "emulator"}]), \
                 patch("discovery.pull_from_device", side_effect=lambda s, p, dest, log=None: [dest / "base.apk"]) as mock_pull:
                pulled_res = discovery.start_project("com.device.app", root / "out", offline=True)
            mock_pull.assert_called_once()
            pulled_disc = json.loads((Path(pulled_res["workspace"]) / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
            self.assertTrue(any(p.endswith("pulled-apk\\base.apk") or p.endswith("pulled-apk/base.apk") for p in pulled_disc["local_apks"]))

            # Device pull failure goes cleanly into gaps
            with patch.object(discovery, "resolver", pkg_resolver), \
                 patch("discovery._default_apk_roots", return_value=[]), \
                 patch("discovery.devices.list_devices", return_value=[{"serial": "emulator-5558", "label": "emulator"}]), \
                 patch("discovery.pull_from_device", side_effect=WorkbenchError("Package com.device.app was not found on device emulator-5558.")):
                fail_res = discovery.start_project("com.device.app", root / "out", offline=True)
            self.assertTrue(any("not found on device" in g for g in fail_res["gaps"]))

            # 4) Web crawl seeds screens.json
            shot_file = root / "home-desktop.png"
            shot_file.write_bytes(b"PNG")
            web_resolver = SimpleNamespace(
                classify=lambda text: {"type": "web_url", "value": "https://example.com/", "package": None}
            )
            fake_crawl = {
                "url": "https://example.com/",
                "pages": [
                    {
                        "url": "https://example.com/",
                        "status": 200,
                        "title": "Landing Page",
                        "screenshots": {"desktop": str(shot_file)},
                        "design_tokens": {},
                        "performance": {},
                    }
                ],
                "gate": None,
                "skipped_robots": [],
            }
            with patch.object(discovery, "resolver", web_resolver), \
                 patch("discovery.web.crawl", return_value=fake_crawl):
                web_res = discovery.start_project("https://example.com/", root / "out", offline=False)
            self.assertEqual([s["name"] for s in memory.list_screens(Path(web_res["workspace"]))], ["Landing Page"])


if __name__ == "__main__":
    unittest.main()
