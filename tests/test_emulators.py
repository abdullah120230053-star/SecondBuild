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


if __name__ == "__main__":
    unittest.main()
