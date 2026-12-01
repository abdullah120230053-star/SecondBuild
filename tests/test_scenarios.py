import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen

import devices
import emulators
import project_memory as memory
import scenarios
from workbench import WorkbenchError


SAMPLE_DEVICES_OUTPUT = """\
* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
emulator-5554          device product:sdk_gphone64_x86_64 model:Pixel_Tablet device:emu64xa transport_id:1
RF8M1234ABC            device usb:1-1 product:gts9 model:SM_X710 device:gts9wifi transport_id:2
192.168.1.50:5555      device product:panther model:Pixel_7 device:panther transport_id:3
emulator-5556          offline transport_id:4
ABCDEF123456           unauthorized usb:1-2 transport_id:5
"""

UI_XML = (
    "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"
    "<hierarchy rotation='0'>"
    "<node index='0' text='StarrNote Canvas' content-desc='' bounds='[0,0][100,40]' />"
    "<node index='1' text='' content-desc='Pen Tool' bounds='[10,50][90,130]' />"
    "</hierarchy>"
    "UI hierchary dumped to: /dev/tty"
)


def _fake_adb(root: Path) -> Path:
    adb = root / "adb.exe"
    adb.write_bytes(b"adb")
    return adb


class DevicesTests(unittest.TestCase):
    def test_adb_executable_uses_sdk_tool(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = root / "platform-tools" / "adb.exe"
            adb.parent.mkdir(parents=True)
            adb.write_bytes(b"")
            with patch("devices.emulators.sdk_root", return_value=root):
                self.assertEqual(devices.adb_executable(), adb)

    def test_parse_devices_output_labels_emulator_vs_physical_and_filters_state(self):
        parsed = devices.parse_devices_output(SAMPLE_DEVICES_OUTPUT)
        self.assertEqual(len(parsed), 3)
        self.assertEqual(parsed[0]["serial"], "emulator-5554")
        self.assertEqual(parsed[0]["label"], "emulator")
        self.assertEqual(parsed[0]["model"], "Pixel_Tablet")
        self.assertEqual(parsed[0]["transport_id"], "1")

        self.assertEqual(parsed[1]["serial"], "RF8M1234ABC")
        self.assertEqual(parsed[1]["label"], "physical")
        self.assertEqual(parsed[1]["device"], "gts9wifi")

        self.assertEqual(parsed[2]["serial"], "192.168.1.50:5555")
        self.assertEqual(parsed[2]["label"], "physical")

    def test_list_devices_enriches_properties(self):
        with tempfile.TemporaryDirectory() as temporary:
            adb = _fake_adb(Path(temporary))

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                if args == ["devices", "-l"]:
                    return SimpleNamespace(returncode=0, stdout=SAMPLE_DEVICES_OUTPUT, stderr="")
                serial = args[1]
                tail = args[3:]
                responses = {
                    ("emulator-5554", ("getprop", "ro.product.model")): "Pixel Tablet",
                    ("emulator-5554", ("getprop", "ro.build.version.release")): "16",
                    ("emulator-5554", ("getprop", "ro.build.version.sdk")): "36",
                    ("emulator-5554", ("wm", "size")): "Physical size: 2560x1600\n",
                    ("emulator-5554", ("wm", "density")): "Physical density: 320\n",
                    ("RF8M1234ABC", ("getprop", "ro.product.model")): "SM-X710",
                    ("RF8M1234ABC", ("getprop", "ro.build.version.release")): "14",
                    ("RF8M1234ABC", ("getprop", "ro.build.version.sdk")): "34",
                    ("RF8M1234ABC", ("wm", "size")): "Physical size: 2560x1600\nOverride size: 1600x1000\n",
                    ("RF8M1234ABC", ("wm", "density")): "Physical density: 320\nOverride density: 240\n",
                    ("192.168.1.50:5555", ("getprop", "ro.product.model")): "",
                    ("192.168.1.50:5555", ("getprop", "ro.build.version.release")): "15",
                    ("192.168.1.50:5555", ("getprop", "ro.build.version.sdk")): "35",
                    ("192.168.1.50:5555", ("wm", "size")): "Physical size: 1080x2400",
                    ("192.168.1.50:5555", ("wm", "density")): "Physical density: 420",
                }
                return SimpleNamespace(returncode=0, stdout=responses[(serial, tuple(tail))], stderr="")

            with patch("devices.adb_executable", return_value=adb), \
                 patch("devices.subprocess.run", side_effect=fake_run):
                result = devices.list_devices()

        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], {
            "serial": "emulator-5554",
            "label": "emulator",
            "model": "Pixel Tablet",
            "android": "16",
            "sdk": "36",
            "size": "2560x1600",
            "density": "320",
        })
        self.assertEqual(result[1]["label"], "physical")
        self.assertEqual(result[1]["size"], "1600x1000")
        self.assertEqual(result[1]["density"], "240")
        self.assertEqual(result[2]["model"], "Pixel_7")


class EmulatorBootTests(unittest.TestCase):
    def test_boot_returns_already_booted_emulator_immediately(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = root / "platform-tools" / "adb.exe"
            emu = root / "emulator" / "emulator.exe"
            adb.parent.mkdir(parents=True)
            emu.parent.mkdir(parents=True)
            adb.write_bytes(b"")
            emu.write_bytes(b"")

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                if args == ["devices"]:
                    return SimpleNamespace(returncode=0, stdout="List of devices attached\nemulator-5554\tdevice\n", stderr="")
                if args == ["-s", "emulator-5554", "emu", "avd", "name"]:
                    return SimpleNamespace(returncode=0, stdout="SecondBuild_Tablet_API_36\r\nOK\r\n", stderr="")
                if args == ["-s", "emulator-5554", "shell", "getprop", "sys.boot_completed"]:
                    return SimpleNamespace(returncode=0, stdout="1\n", stderr="")
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=fake_run), \
                 patch("emulators.subprocess.Popen") as popen_mock:
                serial = emulators.boot("SecondBuild_Tablet_API_36")

        self.assertEqual(serial, "emulator-5554")
        popen_mock.assert_not_called()

    def test_boot_launches_emulator_and_waits_for_new_serial(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = root / "platform-tools" / "adb.exe"
            emu = root / "emulator" / "emulator.exe"
            adb.parent.mkdir(parents=True)
            emu.parent.mkdir(parents=True)
            adb.write_bytes(b"")
            emu.write_bytes(b"")

            devices_calls = {"count": 0}
            boot_calls = {"count": 0}
            popen_cmds = []

            class FakeProc:
                stdout = None

                def poll(self):
                    return None

                def terminate(self):
                    pass

            def fake_popen(cmd, **kwargs):
                popen_cmds.append(cmd)
                return FakeProc()

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                if args == ["devices"]:
                    devices_calls["count"] += 1
                    if devices_calls["count"] == 1:
                        return SimpleNamespace(returncode=0, stdout="List of devices attached\nemulator-5554\tdevice\n", stderr="")
                    return SimpleNamespace(
                        returncode=0,
                        stdout="List of devices attached\nemulator-5554\tdevice\nemulator-5556\tdevice\n",
                        stderr="",
                    )
                if args == ["-s", "emulator-5554", "emu", "avd", "name"]:
                    return SimpleNamespace(returncode=0, stdout="Other_Phone\r\nOK\r\n", stderr="")
                if args == ["-s", "emulator-5556", "shell", "getprop", "sys.boot_completed"]:
                    boot_calls["count"] += 1
                    return SimpleNamespace(returncode=0, stdout=("1\n" if boot_calls["count"] >= 2 else "0\n"), stderr="")
                raise AssertionError(f"Unexpected cmd: {cmd}")

            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=fake_run), \
                 patch("emulators.subprocess.Popen", side_effect=fake_popen), \
                 patch("emulators.time.sleep"):
                serial = emulators.boot("SecondBuild_Tablet_API_36", timeout=30)

        self.assertEqual(serial, "emulator-5556")
        self.assertEqual(popen_cmds[0], [str(emu), "-avd", "SecondBuild_Tablet_API_36", "-no-snapshot-save"])

    def test_boot_raises_on_early_exit_and_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = root / "platform-tools" / "adb.exe"
            emu = root / "emulator" / "emulator.exe"
            adb.parent.mkdir(parents=True)
            emu.parent.mkdir(parents=True)
            adb.write_bytes(b"")
            emu.write_bytes(b"")

            def empty_devices(cmd, **kwargs):
                return SimpleNamespace(returncode=0, stdout="List of devices attached\n", stderr="")

            early_proc = SimpleNamespace(stdout=None, poll=lambda: 2, terminate=lambda: None)
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=empty_devices), \
                 patch("emulators.subprocess.Popen", return_value=early_proc):
                with self.assertRaises(WorkbenchError):
                    emulators.boot("SecondBuild_Tablet_API_36")

            terminated = {"flag": False}
            hung_proc = SimpleNamespace(
                stdout=None,
                poll=lambda: None,
                terminate=lambda: terminated.__setitem__("flag", True),
            )
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=empty_devices), \
                 patch("emulators.subprocess.Popen", return_value=hung_proc), \
                 patch("emulators.time.monotonic", side_effect=[0.0, 200.0]):
                with self.assertRaises(WorkbenchError):
                    emulators.boot("SecondBuild_Tablet_API_36", timeout=10)
            self.assertTrue(terminated["flag"])


class ScenarioValidationTests(unittest.TestCase):
    def test_load_scenario_validates_all_supported_steps(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "full.json"
            payload = {
                "name": "Full Note Flow",
                "screen": "Notes",
                "steps": [
                    {"action": "launch"},
                    {"action": "wait_ms", "ms": 250},
                    {"action": "tap", "x": 100, "y": 200},
                    {"action": "swipe", "x1": 100, "y1": 800, "x2": 100, "y2": 200, "duration_ms": 300},
                    {"action": "stroke", "points": [[10, 20], [30, 40], [50, 60]], "duration_ms": 150},
                    {"action": "rotate", "orientation": "landscape"},
                    {"action": "screenshot", "name": "after-stroke"},
                    {"action": "assert_text", "text": "StarrNote Canvas"},
                ],
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            loaded = scenarios.load_scenario(path)
            self.assertEqual(loaded, payload)

    def test_load_scenario_rejects_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(WorkbenchError):
                scenarios.load_scenario(root / "missing.json")

            bad_json = root / "bad.json"
            bad_json.write_text("{bad", encoding="utf-8")
            with self.assertRaises(WorkbenchError):
                scenarios.load_scenario(bad_json)

            invalid_cases = [
                [],
                {"screen": "Notes", "steps": []},
                {"name": "Flow", "steps": []},
                {"name": "Flow", "screen": "Notes", "steps": "not-a-list"},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "explode"}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "wait_ms", "ms": -5}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "tap"}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "swipe", "x1": 0}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "stroke", "points": [[1, 2]]}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "rotate", "orientation": "diagonal"}]},
                {"name": "Flow", "screen": "Notes", "steps": [{"action": "assert_text", "text": "  "}]},
            ]
            for index, case in enumerate(invalid_cases):
                candidate = root / f"invalid-{index}.json"
                candidate.write_text(json.dumps(case), encoding="utf-8")
                with self.assertRaises(WorkbenchError, msg=f"Case {index} did not fail: {case!r}"):
                    scenarios.load_scenario(candidate)


class StrokeCommandsTests(unittest.TestCase):
    def test_generates_down_move_up_sequence(self):
        cmds = scenarios.stroke_commands([[10, 20], [30, 40], [50, 60]], duration_ms=200)
        self.assertEqual(
            cmds,
            [
                ["shell", "input", "motionevent", "DOWN", "10", "20"],
                ["shell", "input", "motionevent", "MOVE", "30", "40"],
                ["shell", "input", "motionevent", "MOVE", "50", "60"],
                ["shell", "input", "motionevent", "UP", "50", "60"],
            ],
        )

    def test_two_point_stroke_includes_move_between_down_and_up(self):
        cmds = scenarios.stroke_commands([[10, 20], [50, 60]])
        self.assertEqual([cmd[3] for cmd in cmds], ["DOWN", "MOVE", "UP"])

    def test_rejects_fewer_than_two_points_or_negative_duration(self):
        with self.assertRaises(WorkbenchError):
            scenarios.stroke_commands([[10, 20]])
        with self.assertRaises(WorkbenchError):
            scenarios.stroke_commands([[10, 20], [30, 40]], duration_ms=-1)


class CrashDetectionTests(unittest.TestCase):
    def test_detects_fatal_exception_for_package_and_anr_lines(self):
        logcat = "\n".join([
            "12-01 08:30:01.000  100  100 E AndroidRuntime: FATAL EXCEPTION: main",
            "12-01 08:30:01.000  100  100 E AndroidRuntime: Process: com.other.app, PID: 100",
            "12-01 08:30:01.000  100  100 E AndroidRuntime: java.lang.RuntimeException: ignore me",
            "12-01 08:30:02.000  200  200 E AndroidRuntime: FATAL EXCEPTION: main",
            "12-01 08:30:02.000  200  200 E AndroidRuntime: Process: com.starrnote.app, PID: 200",
            "12-01 08:30:02.000  200  200 E AndroidRuntime: java.lang.IllegalStateException: boom",
            "12-01 08:30:02.000  200  200 E AndroidRuntime: \tat com.starrnote.app.NoteView.draw(NoteView.java:42)",
            "12-01 08:30:02.050  500  550 W ActivityManager:   Force finishing activity com.starrnote.app/.MainActivity",
            "12-01 08:30:05.000  500  550 E ActivityManager: ANR in com.starrnote.app.pro (com.starrnote.app.pro/.Main)",
            "12-01 08:30:06.000  500  550 E ActivityManager: ANR in com.starrnote.app (com.starrnote.app/.MainActivity)",
        ])
        crashes = scenarios.detect_crashes(logcat, "com.starrnote.app")
        self.assertEqual(len(crashes), 2)
        self.assertIn("IllegalStateException: boom", crashes[0])
        self.assertNotIn("Force finishing", crashes[0])
        self.assertNotIn("com.other.app", crashes[0])
        self.assertIn("ANR in com.starrnote.app (com.starrnote.app/.MainActivity)", crashes[1])

    def test_clean_logcat_returns_empty_list(self):
        logcat = "12-01 08:30:00.000  200  200 I StarrNote: Drawn stroke cleanly\n"
        self.assertEqual(scenarios.detect_crashes(logcat, "com.starrnote.app"), [])


class ReplayAndRunWorkspaceTests(unittest.TestCase):
    def test_replay_android_executes_steps_offline_toggle_and_restores_on_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            out = root / "evidence"
            recorded_cmds = []

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                recorded_cmds.append(args)
                if args == ["-s", "emulator-5554", "exec-out", "screencap", "-p"]:
                    return SimpleNamespace(returncode=0, stdout=b"\x89PNG\r\n\x1a\nFAKE", stderr=b"")
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    return SimpleNamespace(returncode=0, stdout=UI_XML, stderr="")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(returncode=0, stdout="I/StarrNote(12): ok\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            scenario = {
                "name": "Draw stroke",
                "screen": "Notes",
                "steps": [
                    {"action": "launch"},
                    {"action": "wait_ms", "ms": 50},
                    {"action": "tap", "x": 120, "y": 240},
                    {"action": "swipe", "x1": 10, "y1": 500, "x2": 10, "y2": 100, "duration_ms": 200},
                    {"action": "stroke", "points": [[50, 50], [150, 150]], "duration_ms": 100},
                    {"action": "rotate", "orientation": "landscape"},
                    {"action": "screenshot", "name": "canvas"},
                    {"action": "assert_text", "text": "StarrNote Canvas"},
                ],
            }

            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.subprocess.run", side_effect=fake_run), \
                 patch("scenarios.time.sleep"):
                result = scenarios.replay_android(
                    "emulator-5554", "com.starrnote.app", scenario, out, lambda _: None, offline=True
                )

        self.assertTrue(result["passed"])
        self.assertEqual(len(result["screenshots"]), 1)
        self.assertTrue(result["screenshots"][0].endswith("canvas.png"))
        self.assertEqual(result["assertions"], [{"step": 8, "expected": "StarrNote Canvas", "passed": True}])
        self.assertEqual(result["crashes"], [])
        self.assertIn(["-s", "emulator-5554", "logcat", "-c"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "disable"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "svc", "data", "disable"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "enable"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "svc", "data", "enable"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "input", "motionevent", "DOWN", "50", "50"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "input", "motionevent", "UP", "150", "150"], recorded_cmds)
        self.assertIn(["-s", "emulator-5554", "shell", "settings", "put", "system", "user_rotation", "1"], recorded_cmds)

    def test_replay_android_fails_on_missing_text_or_crash_and_always_restores_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            recorded_cmds = []

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                recorded_cmds.append(args)
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    return SimpleNamespace(returncode=0, stdout=UI_XML, stderr="")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(
                        returncode=0,
                        stdout="E/AndroidRuntime(99): FATAL EXCEPTION: main\nE/AndroidRuntime(99): Process: com.starrnote.app, PID: 99\nE/AndroidRuntime(99): Boom\n",
                        stderr="",
                    )
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            scenario = {
                "name": "Missing text check",
                "screen": "Notes",
                "steps": [{"action": "assert_text", "text": "Does Not Exist"}],
            }
            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.subprocess.run", side_effect=fake_run):
                result = scenarios.replay_android(
                    "emulator-5554", "com.starrnote.app", scenario, root / "out", lambda _: None, offline=True
                )

            self.assertFalse(result["passed"])
            self.assertFalse(result["assertions"][0]["passed"])
            self.assertEqual(len(result["crashes"]), 1)
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "enable"], recorded_cmds)
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "data", "enable"], recorded_cmds)

    def test_run_workspace_installs_pushes_samples_respects_offline_and_updates_requirements(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            source = root / "StarNote"
            (source / "app").mkdir(parents=True)
            (source / "settings.gradle.kts").write_text('rootProject.name = "StarNote"\n', encoding="utf-8")
            (source / "app" / "build.gradle.kts").write_text(
                'android { defaultConfig { applicationId = "com.starrnote.app" } }\n',
                encoding="utf-8",
            )

            ws = memory.new_project(root, "StarrNote", source)
            memory.add_preference(ws, "Launch fully offline", scope="global")
            req_pass = memory.add_requirement(
                ws, "Notes", "2+ pages", "drag half a page", "both pages remain visible",
                devices=("emulator",), scenario="notes-scroll",
            )
            req_fail = memory.add_requirement(
                ws, "Notes", "Library open", "tap missing button", "dialog opens",
                devices=("emulator",), scenario="missing-dialog",
            )
            req_physical = memory.add_requirement(
                ws, "Notes", "Fountain pen", "draw stroke", "tapered edges",
                devices=("physical",), scenario="notes-scroll",
            )

            samples_dir = ws / "project" / "samples"
            samples_dir.mkdir(parents=True)
            (samples_dir / "dense.pdf").write_bytes(b"%PDF-1.4")

            scenarios_dir = ws / "project" / "scenarios"
            scenarios_dir.mkdir(parents=True)
            (scenarios_dir / "notes-scroll.json").write_text(
                json.dumps({
                    "name": "Notes Scroll",
                    "screen": "Notes",
                    "steps": [
                        {"action": "launch"},
                        {"action": "screenshot", "name": "scrolled"},
                        {"action": "assert_text", "text": "StarrNote Canvas"},
                    ],
                }),
                encoding="utf-8",
            )
            (scenarios_dir / "missing-dialog.json").write_text(
                json.dumps({
                    "name": "Missing Dialog",
                    "screen": "Notes",
                    "steps": [
                        {"action": "assert_text", "text": "Unreachable Dialog"},
                    ],
                }),
                encoding="utf-8",
            )

            build_old = ws / "builds" / "build-0001"
            build_new = ws / "builds" / "build-0002"
            build_old.mkdir(parents=True)
            build_new.mkdir(parents=True)
            apk = build_new / "app-debug.apk"
            apk.write_bytes(b"APK")

            recorded_cmds = []

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                recorded_cmds.append(args)
                if args == ["-s", "emulator-5554", "exec-out", "screencap", "-p"]:
                    return SimpleNamespace(returncode=0, stdout=b"\x89PNG\r\n\x1a\nSHOT", stderr=b"")
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    return SimpleNamespace(returncode=0, stdout=UI_XML, stderr="")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.devices.list_devices", return_value=[{
                     "serial": "emulator-5554",
                     "label": "emulator",
                     "model": "SecondBuild_Tablet_API_36",
                     "android": "16",
                     "sdk": "36",
                     "size": "2560x1600",
                     "density": "320",
                 }]), \
                 patch("scenarios.subprocess.run", side_effect=fake_run):
                report = scenarios.run_workspace(ws)

            self.assertFalse(report["passed"])
            self.assertTrue(report["offline"])
            self.assertEqual(report["package"], "com.starrnote.app")
            self.assertEqual(report["build"], str(build_new.resolve()))
            self.assertIn(["-s", "emulator-5554", "install", "-r", str(apk.resolve())], recorded_cmds)
            self.assertIn(
                ["-s", "emulator-5554", "push", str((samples_dir / "dense.pdf").resolve()), "/sdcard/Download/SecondBuildSamples/dense.pdf"],
                recorded_cmds,
            )
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "disable"], recorded_cmds)

            evidence_root = build_new / "evidence" / "emulator-emulator-5554"
            self.assertTrue((evidence_root / "notes-scroll" / "scrolled.png").is_file())
            self.assertTrue((evidence_root / "notes-scroll" / "logcat.txt").is_file())

            results_file = build_new / "results.json"
            self.assertTrue(results_file.is_file())
            saved_results = json.loads(results_file.read_text(encoding="utf-8"))
            self.assertEqual(len(saved_results["runs"]), 2)

            updated = {item["id"]: item["status"] for item in memory.list_requirements(ws)}
            self.assertEqual(updated[req_pass["id"]], "passed")
            self.assertEqual(updated[req_fail["id"]], "failed")
            self.assertEqual(updated[req_physical["id"]], "not-run")

    def test_run_workspace_matrix_produces_four_labeled_evidence_folders(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            ws = memory.new_project(root, "MatrixApp")
            scenarios_dir = ws / "project" / "scenarios"
            scenarios_dir.mkdir(parents=True)
            (scenarios_dir / "smoke.json").write_text(
                json.dumps({
                    "name": "Smoke",
                    "screen": "Home",
                    "package": "com.matrix.app",
                    "steps": [{"action": "screenshot", "name": "home"}],
                }),
                encoding="utf-8",
            )
            build_dir = ws / "builds" / "build-0001"
            build_dir.mkdir(parents=True)

            fake_devices = [
                {"serial": "emulator-5554", "label": "emulator", "model": "Pixel 7", "android": "15", "sdk": "35", "size": "1080x2400", "density": "420"},
                {"serial": "emulator-5556", "label": "emulator", "model": "Pixel Tablet", "android": "16", "sdk": "36", "size": "2560x1600", "density": "320"},
            ]

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                if "screencap" in args:
                    return SimpleNamespace(returncode=0, stdout=b"\x89PNG\r\n\x1a\nM", stderr=b"")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.devices.list_devices", return_value=fake_devices), \
                 patch("scenarios.subprocess.run", side_effect=fake_run):
                report = scenarios.run_workspace(ws, matrix=True)

            self.assertTrue(report["passed"])
            self.assertEqual(len(report["runs"]), 4)
            folders = sorted(p.name for p in (build_dir / "evidence").iterdir() if p.is_dir())
            self.assertEqual(folders, [
                "emulator-phone-landscape-emulator-5554",
                "emulator-phone-portrait-emulator-5554",
                "emulator-tablet-landscape-emulator-5556",
                "emulator-tablet-portrait-emulator-5556",
            ])

    def test_latest_build_dir_sorts_numerically_before_mtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            ws = Path(temporary)
            b1 = ws / "builds" / "build-0001"
            b2 = ws / "builds" / "build-0002"
            b_hex = ws / "builds" / "build-deadbeef"
            b1.mkdir(parents=True)
            b2.mkdir(parents=True)
            b_hex.mkdir(parents=True)
            # Make build-0001 and build-deadbeef newer than build-0002.
            os.utime(b2, (1000, 1000))
            os.utime(b1, (2000, 2000))
            os.utime(b_hex, (3000, 3000))
            self.assertEqual(scenarios._latest_build_dir(ws), b2.resolve())

    def test_audit_accessibility_flags_missing_label_and_tiny_touch_target(self):
        xml = (
            "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"
            "<hierarchy rotation='0'>"
            "<node index='0' clickable='true' text='' content-desc='' bounds='[0,0][120,120]' />"
            "<node index='1' clickable='true' text='Tiny' content-desc='' bounds='[0,0][60,60]' />"
            "<node index='2' clickable='true' text='' content-desc='Pen Tool' bounds='[0,0][100,100]' />"
            "<node index='3' clickable='false' text='' content-desc='' bounds='[0,0][10,10]' />"
            "</hierarchy>"
        )
        issues_320 = scenarios.audit_accessibility(xml, density_dpi=320)
        self.assertEqual(len(issues_320), 2)
        self.assertEqual(issues_320[0]["issue"], "missing_label")
        self.assertEqual(issues_320[1]["issue"], "tiny_touch_target")
        self.assertEqual(issues_320[1]["min_target_px"], 96)

        issues_160 = scenarios.audit_accessibility(xml, density_dpi=160)
        self.assertEqual([item["issue"] for item in issues_160], ["missing_label"])

    def test_replay_android_normalizes_activities_saves_dumps_rotation_screenrecord_and_recovers_on_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            out_ok = root / "out-ok"
            recorded_ok = []
            pulled_files = []

            class FakeRecordProc:
                def __init__(self):
                    self.running = True

                def poll(self):
                    return None if self.running else 0

                def wait(self, timeout=None):
                    return 0

                def terminate(self):
                    self.running = False

            rec_proc = FakeRecordProc()

            def fake_popen(cmd, **kwargs):
                self.assertIn("screenrecord", cmd)
                return rec_proc

            def fake_run_ok(cmd, **kwargs):
                args = cmd[1:]
                recorded_ok.append(args)
                if args == ["-s", "emulator-5554", "shell", "settings", "get", "system", "accelerometer_rotation"]:
                    return SimpleNamespace(returncode=0, stdout="1\n", stderr="")
                if args == ["-s", "emulator-5554", "shell", "settings", "get", "system", "user_rotation"]:
                    return SimpleNamespace(returncode=0, stdout="0\n", stderr="")
                if args == ["-s", "emulator-5554", "shell", "pkill", "-INT", "screenrecord"]:
                    rec_proc.running = False
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                if len(args) >= 4 and args[:3] == ["-s", "emulator-5554", "pull"]:
                    dest_file = Path(args[4])
                    dest_file.write_bytes(b"MP4DATA")
                    pulled_files.append(dest_file)
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    a11y_xml = (
                        "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"
                        "<hierarchy rotation='0'>"
                        "<node index='0' clickable='true' text='' content-desc='' bounds='[0,0][50,50]' />"
                        "</hierarchy>"
                    )
                    return SimpleNamespace(returncode=0, stdout=a11y_xml, stderr="")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(returncode=0, stdout="I/App(1): clean\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            scenario_ok = {
                "name": "Rotation and Launch",
                "screen": "Note",
                "steps": [
                    {"action": "launch", "activity": "ui.NoteActivity"},
                    {"action": "launch", "activity": "com.starrnote.app.ui.EditorActivity"},
                    {"action": "launch", "activity": "SettingsActivity"},
                    {"action": "rotate", "orientation": "landscape"},
                ],
            }
            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.subprocess.Popen", side_effect=fake_popen), \
                 patch("scenarios.subprocess.run", side_effect=fake_run_ok):
                res = scenarios.replay_android("emulator-5554", "com.starrnote.app", scenario_ok, out_ok)

            self.assertTrue(res["passed"])
            self.assertIn(["-s", "emulator-5554", "shell", "am", "start", "-W", "-n", "com.starrnote.app/.ui.NoteActivity"], recorded_ok)
            self.assertIn(["-s", "emulator-5554", "shell", "am", "start", "-W", "-n", "com.starrnote.app/com.starrnote.app.ui.EditorActivity"], recorded_ok)
            self.assertIn(["-s", "emulator-5554", "shell", "am", "start", "-W", "-n", "com.starrnote.app/.SettingsActivity"], recorded_ok)
            self.assertIn(["-s", "emulator-5554", "shell", "settings", "put", "system", "user_rotation", "0"], recorded_ok)
            self.assertIn(["-s", "emulator-5554", "shell", "settings", "put", "system", "accelerometer_rotation", "1"], recorded_ok)
            self.assertTrue((out_ok / "ui-dump.xml").is_file())
            self.assertTrue((out_ok / "accessibility.json").is_file())
            a11y = json.loads((out_ok / "accessibility.json").read_text(encoding="utf-8"))
            self.assertEqual(a11y["issue_count"], 2)
            self.assertTrue((out_ok / "screenrecord.mp4").is_file())
            self.assertEqual(res["screenrecord"], str((out_ok / "screenrecord.mp4").resolve()))

            # Now test failure inside step (and inside svc data disable) still restores wifi/data, rotation, and captures logcat!
            out_err = root / "out-err"
            recorded_err = []

            def fake_run_err(cmd, **kwargs):
                args = cmd[1:]
                recorded_err.append(args)
                if args == ["-s", "emulator-5554", "shell", "settings", "get", "system", "accelerometer_rotation"]:
                    return SimpleNamespace(returncode=0, stdout="1\n", stderr="")
                if args == ["-s", "emulator-5554", "shell", "settings", "get", "system", "user_rotation"]:
                    return SimpleNamespace(returncode=0, stdout="0\n", stderr="")
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    return SimpleNamespace(returncode=0, stdout=UI_XML, stderr="")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(returncode=0, stdout="E/AndroidRuntime(1): FATAL EXCEPTION: main\nProcess: com.starrnote.app, PID: 1\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            scenario_err = {
                "name": "Tap Failure",
                "screen": "Note",
                "steps": [
                    {"action": "rotate", "orientation": "landscape"},
                    {"action": "tap", "text": "NonExistentButton"},
                ],
            }
            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.subprocess.Popen", side_effect=OSError("no screenrecord")), \
                 patch("scenarios.subprocess.run", side_effect=fake_run_err):
                with self.assertRaises(WorkbenchError):
                    scenarios.replay_android("emulator-5554", "com.starrnote.app", scenario_err, out_err, offline=True)

            self.assertTrue((out_err / "logcat.txt").is_file())
            self.assertIn("FATAL EXCEPTION", (out_err / "logcat.txt").read_text(encoding="utf-8"))
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "enable"], recorded_err)
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "data", "enable"], recorded_err)
            self.assertIn(["-s", "emulator-5554", "shell", "settings", "put", "system", "accelerometer_rotation", "1"], recorded_err)

    def test_run_workspace_continues_on_scenario_error_and_marks_partial_multi_device_reqs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            ws = memory.new_project(root, "PartialAndError")
            req_multi = memory.add_requirement(
                ws, "Notes", "open", "draw", "ink appears",
                devices=("emulator", "physical"), scenario="02-passes",
            )
            req_broken = memory.add_requirement(
                ws, "Notes", "open", "tap", "never runs",
                devices=("emulator",), scenario="01-broken",
            )
            scenarios_dir = ws / "project" / "scenarios"
            scenarios_dir.mkdir(parents=True)
            (scenarios_dir / "01-broken.json").write_text(
                json.dumps({
                    "name": "01-broken",
                    "screen": "Notes",
                    "package": "com.example.app",
                    "steps": [{"action": "tap", "text": "MissingButton"}],
                }),
                encoding="utf-8",
            )
            (scenarios_dir / "02-passes.json").write_text(
                json.dumps({
                    "name": "02-passes",
                    "screen": "Notes",
                    "package": "com.example.app",
                    "steps": [{"action": "assert_text", "text": "StarrNote Canvas"}],
                }),
                encoding="utf-8",
            )
            build_dir = ws / "builds" / "build-0001"
            build_dir.mkdir(parents=True)

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                if args == ["-s", "emulator-5554", "exec-out", "uiautomator", "dump", "/dev/tty"]:
                    return SimpleNamespace(returncode=0, stdout=UI_XML, stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.devices.list_devices", return_value=[{"serial": "emulator-5554", "label": "emulator", "density": "320"}]), \
                 patch("scenarios.subprocess.Popen", side_effect=OSError("no screenrecord")), \
                 patch("scenarios.subprocess.run", side_effect=fake_run):
                report = scenarios.run_workspace(ws)

            self.assertFalse(report["passed"])
            self.assertEqual(len(report["runs"]), 2)
            self.assertFalse(report["runs"][0]["passed"])
            self.assertIn("MissingButton", report["runs"][0]["error"])
            self.assertTrue(report["runs"][1]["passed"])
            self.assertTrue((build_dir / "results.json").is_file())

            statuses = {item["id"]: item["status"] for item in memory.list_requirements(ws)}
            self.assertEqual(statuses[req_multi["id"]], "partial")
            self.assertEqual(statuses[req_broken["id"]], "failed")

            # Verify _update_requirements marks passed only when ALL required devices pass, and failed if any fails.
            sc_pass_file = str((scenarios_dir / "02-passes.json").resolve())
            sc_lookup = {sc_pass_file: (Path(sc_pass_file), {"name": "02-passes", "screen": "Notes", "steps": []})}
            both_pass = [
                {"scenario_file": sc_pass_file, "label": "emulator", "passed": True},
                {"scenario_file": sc_pass_file, "label": "physical", "passed": True},
            ]
            scenarios._update_requirements(ws, both_pass, sc_lookup)
            self.assertEqual(
                next(r for r in memory.list_requirements(ws) if r["id"] == req_multi["id"])["status"],
                "passed",
            )
            one_fails = [
                {"scenario_file": sc_pass_file, "label": "emulator", "passed": True},
                {"scenario_file": sc_pass_file, "label": "physical", "passed": False},
            ]
            scenarios._update_requirements(ws, one_fails, sc_lookup)
            self.assertEqual(
                next(r for r in memory.list_requirements(ws) if r["id"] == req_multi["id"])["status"],
                "failed",
            )

    def test_replay_android_restores_wifi_and_captures_logcat_if_svc_data_disable_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adb = _fake_adb(root)
            cmds = []

            def fake_run(cmd, **kwargs):
                args = cmd[1:]
                cmds.append(args)
                if args == ["-s", "emulator-5554", "shell", "svc", "data", "disable"]:
                    return SimpleNamespace(returncode=1, stdout="", stderr="svc data failed")
                if args == ["-s", "emulator-5554", "logcat", "-d"]:
                    return SimpleNamespace(returncode=0, stdout="I/App(1): captured\n", stderr="")
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            scenario = {"name": "Offline Failure", "screen": "Home", "steps": [{"action": "wait_ms", "ms": 0}]}
            out_dir = root / "out"
            with patch("scenarios.devices.adb_executable", return_value=adb), \
                 patch("scenarios.subprocess.Popen", side_effect=OSError("no screenrecord")), \
                 patch("scenarios.subprocess.run", side_effect=fake_run):
                with self.assertRaises(WorkbenchError):
                    scenarios.replay_android("emulator-5554", "com.example.app", scenario, out_dir, offline=True)

            self.assertIn(["-s", "emulator-5554", "shell", "svc", "wifi", "enable"], cmds)
            self.assertIn(["-s", "emulator-5554", "shell", "svc", "data", "enable"], cmds)
            self.assertTrue((out_dir / "logcat.txt").is_file())

    def test_run_workspace_web_serves_build_runs_replay_web_and_updates_browser_requirements(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "web-src"
            site.mkdir()
            (site / "index.html").write_text("<h1>Web Canvas</h1>", encoding="utf-8")

            ws = memory.new_project(root, "WebRunApp", source=site)
            req_web = memory.add_requirement(
                ws, "Canvas", "page loads", "click draw", "Web Canvas visible",
                devices=("browser",), scenario="web-draw",
            )
            scenarios_dir = ws / "project" / "scenarios"
            scenarios_dir.mkdir(parents=True)
            (scenarios_dir / "web-draw.json").write_text(
                json.dumps({
                    "name": "Web Draw",
                    "screen": "Canvas",
                    "steps": [
                        {"action": "click", "selector": "#draw-btn"},
                        {"action": "screenshot", "name": "canvas"},
                        {"action": "assert_text", "text": "Web Canvas"},
                    ],
                }),
                encoding="utf-8",
            )

            build_dir = ws / "builds" / "build-0001"
            build_dir.mkdir(parents=True)
            (build_dir / "index.html").write_text("<h1>Built Web Canvas</h1>", encoding="utf-8")
            (build_dir / "build.json").write_text(
                json.dumps({"build": 1, "kind": "web", "source": str(site)}),
                encoding="utf-8",
            )

            observed = {}

            class FakePage:
                def on(self, event, cb):
                    pass

                def goto(self, url, **kwargs):
                    with urlopen(url, timeout=5) as resp:
                        observed["served_html"] = resp.read().decode("utf-8")

                def locator(self, sel):
                    return SimpleNamespace(
                        first=SimpleNamespace(
                            click=lambda: observed.__setitem__("clicked", sel),
                            inner_text=lambda: observed.get("served_html", ""),
                        )
                    )

                def screenshot(self, path, **kwargs):
                    Path(path).write_bytes(b"PNG")

            fake_browser = SimpleNamespace(
                new_context=lambda **kwargs: SimpleNamespace(new_page=FakePage),
                close=lambda: None,
            )

            class FakeSyncPW:
                def __enter__(self):
                    return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kwargs: fake_browser))

                def __exit__(self, *args):
                    return False

            fake_sync_api = SimpleNamespace(sync_playwright=lambda: FakeSyncPW())
            with patch.dict(sys.modules, {"playwright": SimpleNamespace(), "playwright.sync_api": fake_sync_api}):
                report = scenarios.run_workspace(ws)

            self.assertTrue(report["passed"])
            self.assertEqual(report["kind"], "web")
            self.assertIn("Built Web Canvas", observed["served_html"])
            self.assertEqual(observed["clicked"], "#draw-btn")
            self.assertEqual(report["runs"][0]["label"], "browser")
            self.assertTrue((build_dir / "evidence" / "browser" / "web-draw" / "canvas.png").is_file())
            saved = json.loads((build_dir / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["runs"][0]["label"], "browser")
            self.assertEqual(saved["updated_requirements"], [{"id": req_web["id"], "status": "passed"}])
            req_status = {item["id"]: item["status"] for item in memory.list_requirements(ws)}
            self.assertEqual(req_status[req_web["id"]], "passed")

    def test_generate_pressure_test_renders_stroke_points_package_and_activity(self):
        with tempfile.TemporaryDirectory() as temporary:
            out_dir = Path(temporary) / "androidTest"
            scenario = {
                "name": "Fountain Pen",
                "screen": "Notes",
                "steps": [
                    {"action": "launch", "package": "com.starrnote.app", "activity": ".ui.NoteActivity"},
                    {
                        "action": "stroke",
                        "duration_ms": 120,
                        "points": [
                            {"x": 100, "y": 200, "pressure": 0.2, "size": 0.25, "offsetMs": 0},
                            {"x": 250, "y": 240, "pressure": 0.85, "size": 0.65, "offsetMs": 60},
                            [400, 280],
                        ],
                    },
                ],
            }

            java_path = scenarios.generate_pressure_test(scenario, out_dir)
            self.assertEqual(java_path, (out_dir / "StrokeReplayTest.java").resolve())
            self.assertTrue(java_path.is_file())
            code = java_path.read_text(encoding="utf-8")
            self.assertIn("package com.starrnote.app;", code)
            self.assertIn("TARGET_ACTIVITY = com.starrnote.app.ui.NoteActivity.class;", code)
            self.assertIn("new StrokePoint(100f, 200f, 0.20f, 0.25f, 0L)", code)
            self.assertIn("new StrokePoint(250f, 240f, 0.85f, 0.65f, 60L)", code)
            self.assertIn("new StrokePoint(400f, 280f,", code)
            self.assertIn("120L)", code)


if __name__ == "__main__":
    unittest.main()
