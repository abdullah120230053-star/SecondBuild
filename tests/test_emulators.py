import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from workbench import WorkbenchError
import emulators


def make_image(root, api, tag):
    folder = root / "system-images" / f"android-{api}" / tag / "x86_64"
    folder.mkdir(parents=True)
    (folder / "system.img").write_bytes(b"img")
    return folder


class SystemImage(unittest.TestCase):
    def test_prefers_highest_api_then_play_store_tag(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 35, "google_apis_playstore")
            make_image(root, 36, "default")
            make_image(root, 36, "google_apis")
            package, folder = emulators.newest_system_image(root)
            self.assertEqual(package, "system-images;android-36;google_apis;x86_64")
            self.assertTrue(folder.is_dir())

    def test_api_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 35, "default")
            make_image(root, 36, "default")
            package, _ = emulators.newest_system_image(root, api=35)
            self.assertEqual(package, "system-images;android-35;default;x86_64")

    def test_missing_image_raises(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(WorkbenchError):
                emulators.newest_system_image(Path(temporary), api=36)

    def test_ignores_folder_without_system_img(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "system-images" / "android-36" / "default" / "x86_64").mkdir(parents=True)
            with self.assertRaises(WorkbenchError):
                emulators.newest_system_image(root)


class CmdlineTools(unittest.TestCase):
    def test_prefers_latest_then_highest_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for version in ("11.0", "12.0"):
                jar = root / "cmdline-tools" / version / "lib" / "avdmanager-classpath.jar"
                jar.parent.mkdir(parents=True)
                jar.write_bytes(b"jar")
            self.assertEqual(emulators.cmdline_tools_dir(root).name, "12.0")
            latest = root / "cmdline-tools" / "latest" / "lib" / "avdmanager-classpath.jar"
            latest.parent.mkdir(parents=True)
            latest.write_bytes(b"jar")
            self.assertEqual(emulators.cmdline_tools_dir(root).name, "latest")


class ConfigPatch(unittest.TestCase):
    def test_replaces_existing_and_appends_missing(self):
        text = "hw.ramSize=2048\nhw.lcd.width=2560\nhw.keyboard = no\n"
        patched = emulators.patch_config(text, {"hw.ramSize": "4096", "hw.keyboard": "yes",
                                                "hw.initialOrientation": "landscape"})
        lines = patched.splitlines()
        self.assertIn("hw.ramSize=4096", lines)
        self.assertIn("hw.lcd.width=2560", lines)
        self.assertIn("hw.keyboard=yes", lines)
        self.assertIn("hw.initialOrientation=landscape", lines)
        self.assertEqual(len(lines), 4)
        self.assertTrue(patched.endswith("\n"))

    def test_tablet_profile_is_landscape_with_keyboard(self):
        self.assertEqual(emulators.TABLET_PROFILE["hw.initialOrientation"], "landscape")
        self.assertEqual(emulators.TABLET_PROFILE["hw.keyboard"], "yes")
        self.assertEqual(emulators.TABLET_DEVICE, "pixel_tablet")


class AvdFolder(unittest.TestCase):
    def test_explicit_path_wins_over_configured_and_default(self):
        with tempfile.TemporaryDirectory() as temporary:
            explicit = Path(temporary) / "custom.avd"
            with patch.dict(os.environ, {"ARB_AVD_DIR": str(Path(temporary) / "env")}):
                self.assertEqual(emulators.avd_folder("Tab", explicit), explicit.resolve())

    def test_configured_avd_dir_is_used_when_path_omitted(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"ARB_AVD_DIR": temporary}):
                self.assertEqual(emulators.avd_folder("Tab"),
                                 (Path(temporary) / "Tab.avd").resolve())

    def test_falls_back_to_avd_home_when_unset(self):
        with patch("emulators.setting", return_value=None):
            expected = Path(os.environ["USERPROFILE"]) / ".android" / "avd" / "Tab.avd"
            self.assertEqual(emulators.avd_folder("Tab"), expected)


class ListAndCreateTablet(unittest.TestCase):
    def test_list_avds_strips_info_warning_and_passes_avd_home_env(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            emu = root / "emulator" / "emulator.exe"
            emu.parent.mkdir(parents=True)
            emu.write_bytes(b"exe")
            captured = {}

            def fake_run(cmd, **kwargs):
                captured["cmd"] = cmd
                captured["kwargs"] = kwargs
                return SimpleNamespace(
                    returncode=0,
                    stdout="INFO    | Storing crashdata\nWARNING | something\n\n  SecondBuild_Tablet_API_36  \n",
                    stderr="",
                )

            with patch.dict(os.environ, {"ANDROID_AVD_HOME": str(root / "avds")}), \
                 patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=fake_run):
                self.assertEqual(emulators.list_avds(), ["SecondBuild_Tablet_API_36"])
            self.assertEqual(captured["cmd"], [str(emu), "-list-avds"])
            self.assertEqual(captured["kwargs"]["encoding"], "utf-8")
            self.assertEqual(captured["kwargs"]["errors"], "replace")
            self.assertEqual(captured["kwargs"]["env"]["ANDROID_AVD_HOME"], str(root / "avds"))
            self.assertEqual(captured["kwargs"]["env"]["ANDROID_HOME"], str(root))
            self.assertEqual(captured["kwargs"]["env"]["ANDROID_SDK_ROOT"], str(root))

    def test_list_avds_uses_existing_avd_home_when_setting_unset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            emu = root / "emulator" / "emulator.exe"
            emu.parent.mkdir(parents=True)
            emu.write_bytes(b"exe")
            existing_home = root / "default-avd"
            existing_home.mkdir()
            captured = {}

            def fake_run(cmd, **kwargs):
                captured["env"] = kwargs.get("env", {})
                return SimpleNamespace(returncode=0, stdout="Tab\n", stderr="")

            env_without_avd_home = {k: v for k, v in os.environ.items() if k != "ANDROID_AVD_HOME"}
            with patch.dict(os.environ, env_without_avd_home, clear=True), \
                 patch("emulators.setting", return_value=None), \
                 patch("emulators.avd_home", return_value=existing_home), \
                 patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=fake_run):
                self.assertEqual(emulators.list_avds(), ["Tab"])
            self.assertEqual(captured["env"]["ANDROID_AVD_HOME"], str(existing_home))

    def test_create_tablet_rejects_invalid_name(self):
        with self.assertRaises(WorkbenchError):
            emulators.create_tablet(lambda _: None, name="bad name/with space")
        with self.assertRaises(WorkbenchError):
            emulators.create_tablet(lambda _: None, name="")

    def test_create_tablet_repairs_missing_ini_when_config_exists(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 36, "default")
            jar = root / "cmdline-tools" / "latest" / "lib" / "avdmanager-classpath.jar"
            jar.parent.mkdir(parents=True)
            jar.write_bytes(b"jar")
            avd_dir = root / "custom" / "SecondBuild_Tablet_API_36.avd"
            avd_dir.mkdir(parents=True)
            (avd_dir / "config.ini").write_text("hw.ramSize=2048\n", encoding="utf-8")
            home = root / "avd-home"
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.avd_home", return_value=home), \
                 patch("emulators.subprocess.run") as run_mock:
                returned = emulators.create_tablet(lambda _: None, api=None, path=avd_dir)
            run_mock.assert_not_called()
            self.assertEqual(returned, avd_dir.resolve())
            ini = home / "SecondBuild_Tablet_API_36.ini"
            self.assertTrue(ini.is_file())
            self.assertEqual(
                ini.read_text(encoding="utf-8"),
                f"avd.ini.encoding=UTF-8\npath={avd_dir.resolve()}\ntarget=android-36\n",
            )
            patched = (avd_dir / "config.ini").read_text(encoding="utf-8")
            self.assertIn("hw.ramSize=4096", patched)
            self.assertIn("hw.initialOrientation=landscape", patched)

    def test_create_tablet_runs_avdmanager_with_path_and_avd_home_env(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 36, "google_apis_playstore")
            jar = root / "cmdline-tools" / "latest" / "lib" / "avdmanager-classpath.jar"
            jar.parent.mkdir(parents=True)
            jar.write_bytes(b"jar")
            avd_home_dir = root / "avd-home"
            avd_dir = root / "custom" / "MyTablet.avd"
            captured = {}

            def fake_run(cmd, **kwargs):
                captured["cmd"] = cmd
                captured["env"] = kwargs.get("env", {})
                avd_dir.mkdir(parents=True, exist_ok=True)
                (avd_dir / "config.ini").write_text("hw.ramSize=1536\n", encoding="utf-8")
                return SimpleNamespace(returncode=0, stdout="Created AVD\n", stderr="")

            def fake_setting(key):
                return str(avd_home_dir) if key == "ANDROID_AVD_HOME" else None

            logs = []
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.java", return_value="C:\\jdk\\bin\\java.exe"), \
                 patch("emulators.setting", side_effect=fake_setting), \
                 patch("emulators.subprocess.run", side_effect=fake_run):
                returned = emulators.create_tablet(logs.append, name="MyTablet", api=36, path=avd_dir)

            self.assertEqual(returned, avd_dir.resolve())
            self.assertIn("com.android.sdklib.tool.AvdManagerCli", captured["cmd"])
            self.assertIn("--path", captured["cmd"])
            path_index = captured["cmd"].index("--path")
            self.assertEqual(captured["cmd"][path_index + 1], str(avd_dir.resolve()))
            self.assertEqual(captured["env"]["ANDROID_AVD_HOME"], str(avd_home_dir))
            self.assertEqual(captured["env"]["ANDROID_HOME"], str(root))
            self.assertEqual(captured["env"]["ANDROID_SDK_ROOT"], str(root))
            self.assertIn("hw.ramSize=4096", (avd_dir / "config.ini").read_text(encoding="utf-8"))


class BootEmulator(unittest.TestCase):
    def _make_sdk(self, root: Path) -> tuple[Path, Path]:
        adb = root / "platform-tools" / "adb.exe"
        emu = root / "emulator" / "emulator.exe"
        adb.parent.mkdir(parents=True, exist_ok=True)
        emu.parent.mkdir(parents=True, exist_ok=True)
        adb.write_bytes(b"exe")
        emu.write_bytes(b"exe")
        return adb, emu

    def test_boot_returns_already_booted_without_spawning(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_sdk(root)
            logs = []
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators._adb_devices", return_value=[("emulator-5554", "device")]), \
                 patch("emulators._emu_avd_name", return_value="SecondBuild_Tablet_API_36"), \
                 patch("emulators._boot_completed", return_value=True), \
                 patch("emulators.subprocess.Popen") as popen_mock:
                serial = emulators.boot("SecondBuild_Tablet_API_36", log=logs.append)
            self.assertEqual(serial, "emulator-5554")
            popen_mock.assert_not_called()
            self.assertIn("already booted", "".join(logs))

    def test_boot_waits_for_already_booting_offline_matching_avd(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_sdk(root)
            calls = {"dev": 0, "boot": 0}
            logs = []

            def fake_devices(_adb):
                calls["dev"] += 1
                return [("emulator-5554", "offline")] if calls["dev"] == 1 else [("emulator-5554", "device")]

            def fake_boot_done(_adb, _serial):
                calls["boot"] += 1
                return calls["boot"] >= 2

            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators._adb_devices", side_effect=fake_devices), \
                 patch("emulators._emu_avd_name", return_value="SecondBuild_Tablet_API_36"), \
                 patch("emulators._boot_completed", side_effect=fake_boot_done), \
                 patch("emulators.time.sleep"), \
                 patch("emulators.subprocess.Popen") as popen_mock:
                serial = emulators.boot("SecondBuild_Tablet_API_36", log=logs.append, timeout=10)
            self.assertEqual(serial, "emulator-5554")
            popen_mock.assert_not_called()
            self.assertIn("still booting", "".join(logs))

    def test_boot_waits_for_online_but_incomplete_matching_avd_and_times_out(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._make_sdk(root)
            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators._adb_devices", return_value=[("emulator-5554", "device")]), \
                 patch("emulators._emu_avd_name", return_value="SecondBuild_Tablet_API_36"), \
                 patch("emulators._boot_completed", return_value=False), \
                 patch("emulators.time.monotonic", side_effect=[0.0, 200.0]), \
                 patch("emulators.subprocess.Popen") as popen_mock:
                with self.assertRaises(WorkbenchError):
                    emulators.boot("SecondBuild_Tablet_API_36", timeout=10)
            popen_mock.assert_not_called()

    def test_boot_launches_fresh_emulator_when_no_matching_avd(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, emu = self._make_sdk(root)
            avd_home_dir = root / "avds"
            avd_home_dir.mkdir()
            dev_calls = {"count": 0}
            popen_calls = []

            class FakeProc:
                stdout = None

                def poll(self):
                    return None

                def terminate(self):
                    pass

            def fake_devices(_adb):
                dev_calls["count"] += 1
                if dev_calls["count"] == 1:
                    return [("emulator-5554", "device")]
                return [("emulator-5554", "device"), ("emulator-5556", "device")]

            def fake_boot_done(_adb, serial):
                return serial == "emulator-5556"

            def fake_popen(cmd, **kwargs):
                popen_calls.append((cmd, kwargs))
                return FakeProc()

            with patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.setting", side_effect=lambda k: str(avd_home_dir) if k == "ANDROID_AVD_HOME" else None), \
                 patch("emulators._adb_devices", side_effect=fake_devices), \
                 patch("emulators._emu_avd_name", return_value="Other_Phone"), \
                 patch("emulators._boot_completed", side_effect=fake_boot_done), \
                 patch("emulators.time.sleep"), \
                 patch("emulators.subprocess.Popen", side_effect=fake_popen):
                serial = emulators.boot("SecondBuild_Tablet_API_36", timeout=30)

            self.assertEqual(serial, "emulator-5556")
            self.assertEqual(len(popen_calls), 1)
            cmd, kwargs = popen_calls[0]
            self.assertEqual(cmd, [str(emu), "-avd", "SecondBuild_Tablet_API_36", "-no-snapshot-save"])
            self.assertEqual(kwargs["env"]["ANDROID_AVD_HOME"], str(avd_home_dir))


if __name__ == "__main__":
    unittest.main()
