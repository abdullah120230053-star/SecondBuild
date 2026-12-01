import os
import tempfile
import unittest
from pathlib import Path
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
                captured["env"] = kwargs.get("env", {})
                class Result:
                    stdout = "INFO    | Storing crashdata\nWARNING | something\nSecondBuild_Tablet_API_36\n"
                return Result()

            with patch.dict(os.environ, {"ANDROID_AVD_HOME": str(root / "avds")}), \
                 patch("emulators.sdk_root", return_value=root), \
                 patch("emulators.subprocess.run", side_effect=fake_run):
                self.assertEqual(emulators.list_avds(), ["SecondBuild_Tablet_API_36"])
            self.assertEqual(captured["env"]["ANDROID_AVD_HOME"], str(root / "avds"))

    def test_create_tablet_rejects_invalid_name(self):
        with self.assertRaises(WorkbenchError):
            emulators.create_tablet(lambda _: None, name="bad name/with space")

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
                 patch("emulators.avd_home", return_value=home):
                returned = emulators.create_tablet(lambda _: None, path=avd_dir)
            self.assertEqual(returned, avd_dir.resolve())
            ini = home / "SecondBuild_Tablet_API_36.ini"
            self.assertTrue(ini.is_file())
            self.assertIn(f"path={avd_dir.resolve()}", ini.read_text(encoding="utf-8"))

    def test_boot_waits_for_still_booting_matching_avd(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for rel in ("platform-tools/adb.exe", "emulator/emulator.exe"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"exe")
            calls = {"dev": 0, "boot": 0}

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
                serial = emulators.boot("SecondBuild_Tablet_API_36", timeout=10)
            self.assertEqual(serial, "emulator-5554")
            popen_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
