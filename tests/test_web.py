import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import urlopen

import web
from workbench import WorkbenchError


class DetectWebProject(unittest.TestCase):
    def test_detects_framework_with_build_dev_preview(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "package.json").write_text(
                json.dumps({
                    "name": "demo-web",
                    "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"},
                    "devDependencies": {"vite": "^5.0.0"},
                }),
                encoding="utf-8",
            )
            info = web.detect_web_project(root)
            self.assertEqual(info["mode"], "framework")
            self.assertEqual(info["framework"], "vite")
            self.assertEqual(info["scripts"]["build"], "vite build")
            self.assertIn("dist", info["output_candidates"])

    def test_detects_static_site_when_no_framework_scripts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "index.html").write_text("<html><body>Hello</body></html>", encoding="utf-8")
            info = web.detect_web_project(root)
            self.assertEqual(info["mode"], "static")
            self.assertEqual(info["framework"], "static")
            self.assertEqual(info["scripts"], {})

    def test_package_without_web_scripts_falls_back_to_static_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "package.json").write_text(json.dumps({"scripts": {"lint": "eslint ."}}), encoding="utf-8")
            (root / "index.html").write_text("<h1>Static</h1>", encoding="utf-8")
            info = web.detect_web_project(root)
            self.assertEqual(info["mode"], "static")

    def test_raises_on_missing_or_empty_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(WorkbenchError):
                web.detect_web_project(root)
            with self.assertRaises(WorkbenchError):
                web.detect_web_project(root / "missing")


class BuildWeb(unittest.TestCase):
    def test_build_static_ignores_git_and_node_modules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "site"
            source.mkdir()
            (source / "index.html").write_text("<h1>Hi</h1>", encoding="utf-8")
            (source / "assets").mkdir()
            (source / "assets" / "app.css").write_text("body{}", encoding="utf-8")
            (source / ".git").mkdir()
            (source / ".git" / "config").write_text("secret", encoding="utf-8")
            (source / "node_modules" / "pkg").mkdir(parents=True)
            (source / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")

            scratch = root / "scratch"
            result = web.build_web(source, scratch, lambda _: None)
            self.assertEqual(result, scratch.resolve())
            self.assertTrue((scratch / "index.html").is_file())
            self.assertTrue((scratch / "assets" / "app.css").is_file())
            self.assertFalse((scratch / ".git").exists())
            self.assertFalse((scratch / "node_modules").exists())

    def test_build_framework_runs_npm_build_and_copies_dist(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "app"
            source.mkdir()
            (source / "package.json").write_text(
                json.dumps({"scripts": {"build": "vite build"}, "devDependencies": {"vite": "^5.0.0"}}),
                encoding="utf-8",
            )
            scratch = root / "scratch"
            calls = []

            def fake_run(command, log, cwd, **kwargs):
                calls.append((command, cwd))
                dist = Path(cwd) / "dist"
                dist.mkdir(exist_ok=True)
                (dist / "index.html").write_text("built", encoding="utf-8")
                return 0

            with patch("web.shutil.which", return_value="C:\\node\\npm.cmd"), \
                 patch("web.run", side_effect=fake_run):
                result = web.build_web(source, scratch, lambda _: None)

            self.assertEqual(result, scratch.resolve())
            self.assertEqual(calls[0][0], ["C:\\node\\npm.cmd", "run", "build"])
            self.assertEqual((scratch / "index.html").read_text(encoding="utf-8"), "built")

    def test_build_framework_without_build_script_raises(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "app"
            source.mkdir()
            (source / "package.json").write_text(
                json.dumps({"scripts": {"dev": "vite"}}),
                encoding="utf-8",
            )
            with self.assertRaises(WorkbenchError):
                web.build_web(source, root / "scratch", lambda _: None)


class ServeStatic(unittest.TestCase):
    def test_serves_directory_and_shuts_down_cleanly(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "index.html").write_text("Hello SecondBuild", encoding="utf-8")
            with web.serve_static(root) as (url, server):
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                self.assertGreater(server.server_address[1], 0)
                with urlopen(url + "index.html", timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read().decode("utf-8"), "Hello SecondBuild")

            with self.assertRaises(URLError):
                urlopen(url + "index.html", timeout=1)


def _fake_sync_api(page_factory):
    fake_browser = SimpleNamespace(
        new_context=lambda **kwargs: SimpleNamespace(new_page=page_factory),
        close=lambda: None,
    )

    class FakeSyncPW:
        def __enter__(self):
            return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: fake_browser))

        def __exit__(self, *args):
            return False

    return SimpleNamespace(sync_playwright=lambda: FakeSyncPW())


class PlaywrightMissingAndMocked(unittest.TestCase):
    def test_crawl_and_replay_raise_workbench_error_when_playwright_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
                with self.assertRaises(WorkbenchError) as crawl_err:
                    web.crawl("http://127.0.0.1:8000/", out)
                self.assertIn("Playwright is not installed", str(crawl_err.exception))

                with self.assertRaises(WorkbenchError) as replay_err:
                    web.replay_web("http://127.0.0.1:8000/", {"steps": []}, out, lambda _: None)
                self.assertIn("Playwright is not installed", str(replay_err.exception))

    def test_crawl_enforces_same_origin_robots_viewports_and_gate_stop(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "site"
            site.mkdir()
            (site / "robots.txt").write_text("User-agent: *\nDisallow: /private\n", encoding="utf-8")
            (site / "index.html").write_text("<h1>Home</h1>", encoding="utf-8")
            out = root / "out"

            with web.serve_static(site) as (base_url, _server):
                viewports_seen = []
                visited_urls = []
                saved_shots = []

                class FakePage:
                    def __init__(self):
                        self.url = base_url

                    def set_viewport_size(self, size):
                        viewports_seen.append((size["width"], size["height"]))

                    def goto(self, target, **kwargs):
                        self.url = target
                        visited_urls.append(target)
                        return SimpleNamespace(status=200)

                    def evaluate(self, script):
                        if "hasCaptchaEl" in script:
                            if self.url.endswith("/login"):
                                return {"captcha": False, "login": True, "title": "Sign In"}
                            return {"captcha": False, "login": False, "title": "Home"}
                        return {
                            "title": "Home",
                            "outline": {"headings": [{"level": "h1", "text": "Home"}], "landmarks": [], "controls": []},
                            "tokens": {"body": {"fontSize": "16px"}},
                            "timing": {"domContentLoadedMs": 12.5},
                            "links": [
                                base_url + "private",
                                "https://external.example.com/offsite",
                                base_url + "login",
                            ],
                        }

                    def screenshot(self, path, **kwargs):
                        Path(path).write_bytes(b"PNG")
                        saved_shots.append(Path(path).name)

                fake_sync_api = _fake_sync_api(FakePage)
                with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_sync_api}):
                    report = web.crawl(base_url, out, max_pages=10)

            self.assertEqual(len(report["pages"]), 1)
            self.assertEqual(report["skipped_robots"], [base_url + "private"])
            self.assertNotIn("https://external.example.com/offsite", visited_urls)
            self.assertIsNotNone(report["gate"])
            self.assertIn("Login", report["gate"]["reason"])
            for vp in ((1440, 900), (834, 1112), (390, 844)):
                self.assertIn(vp, viewports_seen)
            self.assertEqual(len(saved_shots), 3)
            crawl_json = json.loads((out / "crawl.json").read_text(encoding="utf-8"))
            self.assertEqual(
                crawl_json["pages"][0]["links"],
                [base_url + "private", "https://external.example.com/offsite", base_url + "login"],
            )

    def test_extract_js_collects_box_shadow_margin_gap_and_crawl_uses_user_agent_robots(self):
        for prop in ("boxShadow", "margin", "gap"):
            self.assertIn(prop, web._EXTRACT_JS)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "site"
            site.mkdir()
            (site / "robots.txt").write_text(
                "User-agent: SecondBuild\nDisallow: /agent-blocked\n\nUser-agent: *\nAllow: /\n",
                encoding="utf-8",
            )
            (site / "index.html").write_text("<h1>Home</h1>", encoding="utf-8")
            out = root / "out"

            with web.serve_static(site) as (base_url, _server):
                class FakePage:
                    def __init__(self):
                        self.url = base_url

                    def set_viewport_size(self, size):
                        pass

                    def goto(self, target, **kwargs):
                        self.url = target
                        return SimpleNamespace(status=200)

                    def evaluate(self, script):
                        if "hasCaptchaEl" in script:
                            return {"captcha": False, "login": False, "title": "Home"}
                        return {
                            "title": "Home",
                            "outline": {"headings": [], "landmarks": [], "controls": []},
                            "tokens": {"body": {"margin": "0px", "gap": "8px", "boxShadow": "none"}},
                            "timing": {"domContentLoadedMs": 5.0},
                            "links": [base_url + "agent-blocked"],
                        }

                    def screenshot(self, path, **kwargs):
                        Path(path).write_bytes(b"PNG")

                fake_sync_api = _fake_sync_api(FakePage)
                with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_sync_api}):
                    report = web.crawl(base_url, out, max_pages=5)

            self.assertEqual(report["skipped_robots"], [base_url + "agent-blocked"])

    def test_crawl_and_replay_convert_browser_launch_errors_to_workbench_error(self):
        class BrokenPW:
            def __enter__(self):
                def fail_launch(**kwargs):
                    raise RuntimeError("Executable doesn't exist at chromium")

                return SimpleNamespace(chromium=SimpleNamespace(launch=fail_launch))

            def __exit__(self, *args):
                return False

        broken_api = SimpleNamespace(sync_playwright=lambda: BrokenPW())
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": broken_api}):
                with self.assertRaises(WorkbenchError) as crawl_err:
                    web.crawl("http://127.0.0.1:8000/", out)
                self.assertIn("Chromium", str(crawl_err.exception))

                with self.assertRaises(WorkbenchError) as replay_err:
                    web.replay_web("http://127.0.0.1:8000/", {"steps": []}, out)
                self.assertIn("Chromium", str(replay_err.exception))

    def test_replay_web_executes_steps_and_reports_assertions(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "replay"
            events = []

            class FakeLocator:
                def __init__(self, text_value):
                    self._text = text_value

                @property
                def first(self):
                    return self

                def click(self):
                    events.append("locator_click")

                def inner_text(self):
                    return self._text

            class FakeMouse:
                def click(self, x, y):
                    events.append(("click", x, y))

                def move(self, x, y, **kwargs):
                    events.append(("move", x, y))

                def down(self):
                    events.append("down")

                def up(self):
                    events.append("up")

            class FakePage:
                def __init__(self):
                    self.mouse = FakeMouse()

                def on(self, event, cb):
                    pass

                def goto(self, url, **kwargs):
                    events.append(("goto", url))

                def wait_for_timeout(self, ms):
                    events.append(("wait_ms", ms))

                def locator(self, sel):
                    return FakeLocator("Ready Canvas")

                def get_by_text(self, text):
                    return FakeLocator(text)

                def screenshot(self, path, **kwargs):
                    Path(path).write_bytes(b"PNG")
                    events.append(("screenshot", Path(path).name))

            fake_sync_api = _fake_sync_api(FakePage)
            scenario = {
                "device": "tablet",
                "steps": [
                    {"action": "wait_ms", "ms": 150},
                    {"action": "tap", "x": 100, "y": 200},
                    {"action": "stroke", "points": [[10, 20], [50, 60]]},
                    {"action": "screenshot", "name": "after-stroke"},
                    {"action": "assert_text", "text": "Ready Canvas"},
                ],
            }
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_sync_api}):
                result = web.replay_web("http://127.0.0.1:9999/", scenario, out, lambda _: None)

            self.assertTrue(result["passed"])
            self.assertEqual(result["viewport"], {"width": 834, "height": 1112})
            self.assertEqual(len(result["screenshots"]), 1)
            self.assertTrue((out / "after-stroke.png").is_file())
            self.assertIn(("wait_ms", 150), events)
            self.assertIn(("click", 100.0, 200.0), events)
            self.assertIn("down", events)
            self.assertIn("up", events)

    def test_replay_web_assert_text_failure_sets_passed_false(self):
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / "replay"

            class FakePage:
                def on(self, event, cb):
                    pass

                def goto(self, url, **kwargs):
                    pass

                def locator(self, sel):
                    node = SimpleNamespace(inner_text=lambda: "Actual text")
                    return SimpleNamespace(first=node, inner_text=node.inner_text)

            fake_sync_api = _fake_sync_api(FakePage)
            scenario = {"steps": [{"action": "assert_text", "text": "Missing text"}]}
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_sync_api}):
                result = web.replay_web("http://127.0.0.1:9999/", scenario, out, lambda _: None)

            self.assertFalse(result["passed"])
            self.assertEqual(len(result["failures"]), 1)
            self.assertEqual(result["failures"][0]["expected"], "Missing text")


class PreviewTests(unittest.TestCase):
    def test_preview_static_workspace_serves_latest_build_and_stops_cleanly(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "site"
            source.mkdir()
            (source / "index.html").write_text("source version", encoding="utf-8")

            ws = root / "ws"
            ws.mkdir()
            (ws / "workspace.json").write_text(
                json.dumps({"kind": "project", "source": str(source)}),
                encoding="utf-8",
            )
            b1 = ws / "builds" / "build-0001"
            b2 = ws / "builds" / "build-0002"
            b1.mkdir(parents=True)
            b2.mkdir(parents=True)
            (b1 / "index.html").write_text("build 1", encoding="utf-8")
            (b2 / "index.html").write_text("build 2", encoding="utf-8")

            with web.preview(ws) as url:
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                with urlopen(url + "index.html", timeout=5) as resp:
                    self.assertEqual(resp.read().decode("utf-8"), "build 2")

            with self.assertRaises(URLError):
                urlopen(url + "index.html", timeout=1)

    def test_preview_direct_source_folder_without_workspace_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary) / "direct-site"
            site.mkdir()
            (site / "index.html").write_text("direct static", encoding="utf-8")

            with web.preview(site) as url:
                with urlopen(url + "index.html", timeout=5) as resp:
                    self.assertEqual(resp.read().decode("utf-8"), "direct static")

    def test_preview_framework_without_preview_or_dev_falls_back_to_static(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            src = root / "app"
            src.mkdir()
            (src / "package.json").write_text(
                json.dumps({"scripts": {"build": "vite build"}, "devDependencies": {"vite": "^5.0.0"}}),
                encoding="utf-8",
            )
            ws = root / "ws"
            ws.mkdir()
            (ws / "workspace.json").write_text(json.dumps({"kind": "project", "source": str(src)}), encoding="utf-8")
            b1 = ws / "builds" / "build-0001"
            b1.mkdir(parents=True)
            (b1 / "index.html").write_text("built static fallback", encoding="utf-8")

            with web.preview(ws) as url:
                with urlopen(url + "index.html", timeout=5) as resp:
                    self.assertEqual(resp.read().decode("utf-8"), "built static fallback")

    def test_preview_framework_launches_npm_preview_polls_port_and_terminates(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            src = root / "vite-app"
            src.mkdir()
            (src / "package.json").write_text(
                json.dumps({"scripts": {"build": "vite build", "preview": "vite preview"}}),
                encoding="utf-8",
            )
            ws = root / "ws"
            ws.mkdir()
            (ws / "workspace.json").write_text(json.dumps({"kind": "project", "source": str(src)}), encoding="utf-8")

            # Bind a real ephemeral TCP listener to simulate the preview server accepting connections.
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.bind(("127.0.0.1", 0))
            listener.listen(2)
            chosen_port = listener.getsockname()[1]
            stop_event = threading.Event()

            def accept_loop():
                listener.settimeout(0.1)
                while not stop_event.is_set():
                    try:
                        conn, _ = listener.accept()
                        conn.close()
                    except OSError:
                        pass

            thread = threading.Thread(target=accept_loop, daemon=True)
            thread.start()

            popen_calls = []
            proc_state = {"terminated": False}

            class FakeProc:
                stdout = None

                def poll(self):
                    return 0 if proc_state["terminated"] else None

                def terminate(self):
                    proc_state["terminated"] = True

                def wait(self, timeout=None):
                    return 0

            def fake_popen(cmd, **kwargs):
                popen_calls.append((cmd, kwargs))
                return FakeProc()

            try:
                with patch("web.shutil.which", return_value="C:\\node\\npm.cmd"), \
                     patch("web._pick_free_port", return_value=chosen_port), \
                     patch("web.subprocess.Popen", side_effect=fake_popen):
                    with web.preview(ws, timeout=5.0) as url:
                        self.assertEqual(url, f"http://127.0.0.1:{chosen_port}/")
                        self.assertFalse(proc_state["terminated"])
                self.assertTrue(proc_state["terminated"])
                cmd, kwargs = popen_calls[0]
                self.assertEqual(cmd[:3], ["C:\\node\\npm.cmd", "run", "preview"])
                self.assertIn("--port", cmd)
                self.assertIn(str(chosen_port), cmd)
                self.assertEqual(Path(kwargs["cwd"]), src.resolve())
            finally:
                stop_event.set()
                listener.close()
                thread.join(timeout=2)

    def test_preview_framework_raises_on_early_exit_or_timeout_and_terminates(self):
        with tempfile.TemporaryDirectory() as temporary:
            src = Path(temporary) / "dev-app"
            src.mkdir()
            (src / "package.json").write_text(json.dumps({"scripts": {"dev": "vite"}}), encoding="utf-8")

            early_proc = SimpleNamespace(stdout=None, poll=lambda: 1, terminate=lambda: None)
            with patch("web.shutil.which", return_value="C:\\node\\npm.cmd"), \
                 patch("web._pick_free_port", return_value=45123), \
                 patch("web.subprocess.Popen", return_value=early_proc):
                with self.assertRaises(WorkbenchError):
                    with web.preview(src, timeout=2.0):
                        pass

            state = {"terminated": False}
            hung_proc = SimpleNamespace(
                stdout=None,
                poll=lambda: None,
                terminate=lambda: state.__setitem__("terminated", True),
                wait=lambda timeout=None: 0,
            )
            with patch("web.shutil.which", return_value="C:\\node\\npm.cmd"), \
                 patch("web._pick_free_port", return_value=45124), \
                 patch("web.subprocess.Popen", return_value=hung_proc), \
                 patch("web.socket.create_connection", side_effect=OSError("refused")), \
                 patch("web.time.monotonic", side_effect=[0.0, 20.0]):
                with self.assertRaises(WorkbenchError):
                    with web.preview(src, timeout=5.0):
                        pass
            self.assertTrue(state["terminated"])


if __name__ == "__main__":
    unittest.main()
