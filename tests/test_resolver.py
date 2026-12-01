import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import resolver


class ClassifyUrls(unittest.TestCase):
    def test_google_play_url(self):
        url = "https://play.google.com/store/apps/details?id=com.example.scanner&hl=en"
        result = resolver.classify(f"  {url}  ")
        self.assertEqual(result, {
            "type": "play_url",
            "value": url,
            "package": "com.example.scanner",
        })

    def test_google_play_non_details_url_is_web_url(self):
        url = "https://play.google.com/store/apps/category/PRODUCTIVITY"
        result = resolver.classify(url)
        self.assertEqual(result, {"type": "web_url", "value": url, "package": None})

    def test_other_http_and_https_urls(self):
        for url in ("https://example.com/app", "http://localhost:8080/preview"):
            with self.subTest(url=url):
                self.assertEqual(resolver.classify(url), {
                    "type": "web_url",
                    "value": url,
                    "package": None,
                })


class ClassifyLocalPaths(unittest.TestCase):
    def test_existing_apk_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            apk = Path(temporary) / "sample.apk"
            apk.write_bytes(b"PK\x03\x04")
            result = resolver.classify(str(apk))
            self.assertEqual(result, {
                "type": "apk",
                "value": str(apk.resolve()),
                "package": None,
            })

    def test_existing_gradle_dir_with_groovy_and_kts(self):
        for marker in ("settings.gradle", "settings.gradle.kts", "app/build.gradle", "app/build.gradle.kts"):
            with self.subTest(marker=marker):
                with tempfile.TemporaryDirectory() as temporary:
                    project = Path(temporary)
                    marker_path = project / marker
                    marker_path.parent.mkdir(parents=True, exist_ok=True)
                    marker_path.write_text("android {}\n", encoding="utf-8")
                    result = resolver.classify(str(project))
                    self.assertEqual(result, {
                        "type": "gradle_dir",
                        "value": str(project.resolve()),
                        "package": None,
                    })

    def test_gradle_dir_takes_precedence_over_web_markers(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            (project / "app").mkdir()
            (project / "app" / "build.gradle.kts").write_text("", encoding="utf-8")
            (project / "package.json").write_text("{}", encoding="utf-8")
            result = resolver.classify(str(project))
            self.assertEqual(result["type"], "gradle_dir")

    def test_existing_web_dir_with_package_json_or_index_html(self):
        for marker in ("package.json", "index.html"):
            with self.subTest(marker=marker):
                with tempfile.TemporaryDirectory() as temporary:
                    project = Path(temporary)
                    (project / marker).write_text("", encoding="utf-8")
                    result = resolver.classify(str(project))
                    self.assertEqual(result, {
                        "type": "web_dir",
                        "value": str(project.resolve()),
                        "package": None,
                    })

    def test_existing_folder_named_like_package_without_project_markers_is_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "com.example.folder"
            folder.mkdir()
            previous = Path.cwd()
            try:
                os.chdir(temporary)
                result = resolver.classify("com.example.folder")
            finally:
                os.chdir(previous)
            self.assertEqual(result, {
                "type": "name",
                "value": "com.example.folder",
                "package": None,
            })


class ClassifyPackageAndName(unittest.TestCase):
    def test_package_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            previous = Path.cwd()
            try:
                os.chdir(temporary)
                result = resolver.classify("  com.example.reader_app  ")
            finally:
                os.chdir(previous)
            self.assertEqual(result, {
                "type": "package_id",
                "value": "com.example.reader_app",
                "package": "com.example.reader_app",
            })

    def test_path_separator_prevents_package_id_match(self):
        for raw in ("apps/com.example.reader", "apps\\com.example.reader", "./missing.apk"):
            with self.subTest(raw=raw):
                result = resolver.classify(raw)
                self.assertEqual(result, {"type": "name", "value": raw, "package": None})

    def test_fallback_app_name(self):
        result = resolver.classify("  Simple PDF Scanner  ")
        self.assertEqual(result, {
            "type": "name",
            "value": "Simple PDF Scanner",
            "package": None,
        })

    def test_empty_or_whitespace_raises_value_error(self):
        for bad in ("", "   ", "\t\r\n"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    resolver.classify(bad)


if __name__ == "__main__":
    unittest.main()
