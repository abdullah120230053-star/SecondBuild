import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

import perf
import samples
from workbench import WorkbenchError

AM_START_SAMPLE = """Starting: Intent { cmp=com.example.notes/.MainActivity }
Status: ok
LaunchState: COLD
Activity: com.example.notes/.MainActivity
TotalTime: 482
WaitTime: 495
Complete
"""

GFXINFO_SAMPLE = """Applications Graphics Acceleration Info:
Uptime: 1234567 Realtime: 1234567

** Graphics info for pid 4210 [com.example.notes] **

Stats since: 987654321ns
Total frames rendered: 120
Janky frames: 6 (5.00%)
50th percentile: 7ms
90th percentile: 14ms
95th percentile: 19ms
99th percentile: 28ms
Number Missed Vsync: 2
"""

MEMINFO_SUMMARY_SAMPLE = """Applications Memory Usage (in Kilobytes):
Uptime: 1234567 Realtime: 1234567

** MEMINFO in pid 4210 [com.example.notes] **
App Summary
                       Pss(KB)                        Rss(KB)
                        ------                         ------
           Java Heap:     4512                          12340
         Native Heap:     8200                           9100
                Code:    15000                          32000
               Stack:      420                            420
            Graphics:    12000                          12000
       Private Other:     2100
              System:     3200
             Unknown:                                     500

           TOTAL PSS:    45432            TOTAL RSS:    66360      TOTAL SWAP PSS:        0
"""

MEMINFO_LEGACY_SAMPLE = """** MEMINFO in pid 3310 [com.example.notes] **
                         Pss  Private  Private  Swapped
                       Total    Dirty    Clean    Dirty
                      ------   ------   ------   ------
               TOTAL:  31240    22100     4500        0
"""


class ParseAmStartTests(unittest.TestCase):
    def test_extracts_total_time(self):
        self.assertEqual(perf.parse_am_start(AM_START_SAMPLE), 482)

    def test_falls_back_to_wait_time(self):
        text = "Status: ok\nWaitTime: 510\nComplete\n"
        self.assertEqual(perf.parse_am_start(text), 510)

    def test_returns_none_when_missing(self):
        self.assertIsNone(perf.parse_am_start("Error: Activity not started"))


class ParseGfxinfoTests(unittest.TestCase):
    def test_parses_percentiles_jank_and_total_frames(self):
        parsed = perf.parse_gfxinfo(GFXINFO_SAMPLE)
        self.assertEqual(
            parsed,
            {
                "p50_ms": 7,
                "p90_ms": 14,
                "p99_ms": 28,
                "jank_pct": 5.0,
                "total_frames": 120,
            },
        )

    def test_handles_zero_jank_and_missing_fields(self):
        text = "Total frames rendered: 40\nJanky frames: 0 (0.00%)\n50th percentile: 5ms\n"
        parsed = perf.parse_gfxinfo(text)
        self.assertEqual(parsed["total_frames"], 40)
        self.assertEqual(parsed["jank_pct"], 0.0)
        self.assertEqual(parsed["p50_ms"], 5)
        self.assertIsNone(parsed["p90_ms"])
        self.assertIsNone(parsed["p99_ms"])


class ParseMeminfoTests(unittest.TestCase):
    def test_parses_total_pss(self):
        self.assertEqual(perf.parse_meminfo(MEMINFO_SUMMARY_SAMPLE), 45432)

    def test_falls_back_to_total_colon(self):
        self.assertEqual(perf.parse_meminfo(MEMINFO_LEGACY_SAMPLE), 31240)

    def test_returns_none_when_missing(self):
        self.assertIsNone(perf.parse_meminfo("No process found for: com.missing"))


class MeasureAndroidTests(unittest.TestCase):
    def test_measures_median_startup_frames_memory_and_writes_perf_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake_adb = root / "adb.exe"
            fake_adb.write_bytes(b"")
            out_dir = root / "perf-out"

            startup_times = iter([510, 420, 480, 460, 440])
            events: list[str] = []

            def fake_sub_run(cmd, **kwargs):
                shell_args = cmd[3:]
                events.append(" ".join(shell_args))
                if shell_args[:3] == ["shell", "am", "force-stop"]:
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                if shell_args[:3] == ["shell", "am", "start"]:
                    elapsed = next(startup_times)
                    return SimpleNamespace(
                        returncode=0,
                        stdout=f"Status: ok\nTotalTime: {elapsed}\nWaitTime: {elapsed + 12}\n",
                        stderr="",
                    )
                if shell_args == ["shell", "dumpsys", "gfxinfo", "com.example.notes", "reset"]:
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                if shell_args == ["shell", "dumpsys", "gfxinfo", "com.example.notes"]:
                    return SimpleNamespace(returncode=0, stdout=GFXINFO_SAMPLE, stderr="")
                if shell_args == ["shell", "dumpsys", "meminfo", "com.example.notes"]:
                    return SimpleNamespace(returncode=0, stdout=MEMINFO_SUMMARY_SAMPLE, stderr="")
                if shell_args == ["shell", "getprop", "ro.product.model"]:
                    return SimpleNamespace(returncode=0, stdout="Pixel Tablet\n", stderr="")
                if shell_args == ["shell", "getprop", "ro.build.version.sdk"]:
                    return SimpleNamespace(returncode=0, stdout="36\n", stderr="")
                raise AssertionError(f"Unexpected adb command: {cmd}")

            def scenario():
                events.append("scenario_fn")

            logs: list[str] = []
            with patch("perf.emulators.sdk_root", return_value=root), \
                 patch("perf.emulators.sdk_tool", return_value=fake_adb), \
                 patch("perf.subprocess.run", side_effect=fake_sub_run):
                result = perf.measure_android(
                    "emulator-5554",
                    "com.example.notes",
                    ".MainActivity",
                    out_dir,
                    logs.append,
                    runs=5,
                    device_label="physical",
                    scenario_fn=scenario,
                )

            perf_file = out_dir / "perf.json"
            self.assertTrue(perf_file.is_file())
            written = json.loads(perf_file.read_text(encoding="utf-8"))
            self.assertEqual(result, written)

            self.assertEqual(written["device_label"], "physical")
            self.assertEqual(written["serial"], "emulator-5554")
            self.assertEqual(written["model"], "Pixel Tablet")
            self.assertEqual(written["sdk"], 36)
            self.assertEqual(written["startup_runs_ms"], [510, 420, 480, 460, 440])
            self.assertEqual(written["startup_ms"], 460)
            self.assertEqual(written["frames"]["p50_ms"], 7)
            self.assertEqual(written["frames"]["p90_ms"], 14)
            self.assertEqual(written["frames"]["p99_ms"], 28)
            self.assertEqual(written["frames"]["jank_pct"], 5.0)
            self.assertEqual(written["frames"]["total_frames"], 120)
            self.assertEqual(written["memory_pss_kb"], 45432)
            self.assertEqual(written["pen_latency"], "not measured")

            reset_idx = events.index("shell dumpsys gfxinfo com.example.notes reset")
            scenario_idx = events.index("scenario_fn")
            collect_idx = events.index("shell dumpsys gfxinfo com.example.notes")
            self.assertLess(reset_idx, scenario_idx)
            self.assertLess(scenario_idx, collect_idx)

    def test_raises_when_adb_command_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake_adb = root / "adb.exe"
            fake_adb.write_bytes(b"")
            with patch("perf.emulators.sdk_root", return_value=root), \
                 patch("perf.emulators.sdk_tool", return_value=fake_adb), \
                 patch("perf.subprocess.run", return_value=SimpleNamespace(returncode=1, stdout="", stderr="device offline")):
                with self.assertRaises(WorkbenchError):
                    perf.measure_android("emulator-5554", "com.example.notes", ".MainActivity", root / "out", None)


class MeasureWebTests(unittest.TestCase):
    def test_measure_web_raises_when_playwright_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            out_dir = Path(temporary) / "out"
            with patch.dict(sys.modules, {"playwright": None, "playwright.sync_api": None}):
                with self.assertRaises(WorkbenchError) as err:
                    perf.measure_web("http://127.0.0.1:8080/", out_dir)
                self.assertIn(
                    "Playwright is not installed. Run pip install playwright and playwright install chromium.",
                    str(err.exception),
                )

    def test_measure_web_wraps_launch_errors_as_workbench_error(self):
        class BrokenPW:
            def __enter__(self):
                def fail_launch(**kwargs):
                    raise RuntimeError("Chromium binary missing")

                return SimpleNamespace(chromium=SimpleNamespace(launch=fail_launch))

            def __exit__(self, *args):
                return False

        broken_api = SimpleNamespace(sync_playwright=lambda: BrokenPW())
        with tempfile.TemporaryDirectory() as temporary:
            out_dir = Path(temporary) / "out"
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": broken_api}):
                with self.assertRaises(WorkbenchError) as err:
                    perf.measure_web("http://127.0.0.1:8080/", out_dir)
                self.assertIn("Chromium", str(err.exception))

    def test_measure_web_writes_perf_json_with_browser_timing_and_lcp(self):
        with tempfile.TemporaryDirectory() as temporary:
            out_dir = Path(temporary) / "build-0001"
            visited = []
            closed = {"value": False}

            class FakePage:
                def goto(self, url, **kwargs):
                    visited.append(url)
                    return SimpleNamespace(status=200)

                def evaluate(self, script):
                    self.last_script = script
                    return {
                        "domContentLoadedMs": 42.5,
                        "loadMs": 95.25,
                        "ttfbMs": 12.1,
                        "durationMs": 96.0,
                        "lcpMs": 110.4,
                    }

            fake_browser = SimpleNamespace(
                new_context=lambda **kwargs: SimpleNamespace(new_page=lambda: FakePage()),
                close=lambda: closed.__setitem__("value", True),
            )

            class FakeSyncPW:
                def __enter__(self):
                    return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: fake_browser))

                def __exit__(self, *args):
                    return False

            fake_api = SimpleNamespace(sync_playwright=lambda: FakeSyncPW())
            logs = []
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_api}):
                result = perf.measure_web("http://127.0.0.1:4173/", out_dir, logs.append)

            self.assertTrue(closed["value"])
            self.assertEqual(visited, ["http://127.0.0.1:4173/"])
            perf_file = out_dir / "perf.json"
            self.assertTrue(perf_file.is_file())
            written = json.loads(perf_file.read_text(encoding="utf-8"))
            self.assertEqual(result, written)
            self.assertEqual(written["device_label"], "browser")
            self.assertEqual(written["url"], "http://127.0.0.1:4173/")
            self.assertEqual(written["domContentLoadedMs"], 42.5)
            self.assertEqual(written["loadMs"], 95.25)
            self.assertEqual(written["ttfbMs"], 12.1)
            self.assertEqual(written["durationMs"], 96.0)
            self.assertEqual(written["lcpMs"], 110.4)
            self.assertEqual(written["pen_latency"], "not measured")


class SamplesTests(unittest.TestCase):
    def test_generate_dense_notebook_deterministic_2000_strokes(self):
        with tempfile.TemporaryDirectory() as temporary:
            out_a = Path(temporary) / "a" / "nested"
            out_b = Path(temporary) / "b"
            path_a = samples.generate_dense_notebook(out_a, strokes=2000)
            path_b = samples.generate_dense_notebook(out_b, strokes=2000)

            self.assertEqual(path_a.name, "dense-notebook.json")
            self.assertTrue(path_a.is_file())
            self.assertEqual(path_a.read_bytes(), path_b.read_bytes())

            data = json.loads(path_a.read_text(encoding="utf-8"))
            self.assertEqual(data["stroke_count"], 2000)
            self.assertEqual(len(data["strokes"]), 2000)
            self.assertGreater(data["page_width"], 0)
            self.assertGreater(data["page_height"], 0)
            self.assertGreaterEqual(len(data["strokes"][0]["points"]), 2)
            self.assertIn("x", data["strokes"][0]["points"][0])
            self.assertIn("y", data["strokes"][0]["points"][0])

    def test_generate_large_epub_valid_structure_and_size(self):
        with tempfile.TemporaryDirectory() as temporary:
            out_dir = Path(temporary) / "samples"
            target_kb = 1024
            epub_path = samples.generate_large_epub(out_dir, target_kb=target_kb)

            self.assertEqual(epub_path, out_dir / "large-sample.epub")
            self.assertTrue(epub_path.is_file())
            self.assertGreaterEqual(epub_path.stat().st_size, target_kb * 1024)

            with ZipFile(epub_path, "r") as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertGreater(len(names), 3)
                self.assertEqual(names[0], "mimetype")

                mimetype_info = archive.getinfo("mimetype")
                self.assertEqual(mimetype_info.compress_type, ZIP_STORED)
                self.assertEqual(archive.read("mimetype"), b"application/epub+zip")

                self.assertIn("META-INF/container.xml", names)
                container = ET.fromstring(archive.read("META-INF/container.xml"))
                rootfile = container.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
                self.assertIsNotNone(rootfile)
                opf_path = rootfile.attrib["full-path"]
                self.assertIn(opf_path, names)

                opf = ET.fromstring(archive.read(opf_path))
                manifest_items = opf.findall(".//{http://www.idpf.org/2007/opf}item")
                self.assertGreaterEqual(len(manifest_items), 2)
                for item in manifest_items:
                    self.assertIn(f"OEBPS/{item.attrib['href']}", names)


if __name__ == "__main__":
    unittest.main()
