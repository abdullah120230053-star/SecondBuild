import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import public_app


class FakeResponse:
    def __init__(self, body: bytes, url: str):
        self._stream = io.BytesIO(body)
        self._url = url

    def read(self, size=-1):
        return self._stream.read(size)

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


SEARCH_HTML = """
<html><body>
  <a href="/store/apps/details?id=com.example.alpha"><img src="https://play-lh.googleusercontent.com/icon1"></a>
  <a href="/store/apps/details?id=com.example.alpha"><span>Alpha &amp; Notes</span><span>Example Dev</span></a>
  <a href="https://play.google.com/store/apps/details?id=com.example.beta&amp;hl=en" aria-label="Beta Reader"></a>
  <a href="/store/apps/details?id=com.example.alpha">Duplicate Alpha</a>
  <a href="/store/apps/details?id=com.example.gamma">Gamma Scan</a>
  <a href="/store/apps/details?id=invalid_pkg">Not a Package</a>
</body></html>
"""

LISTING_MEDIA_HTML = """
<html>
<head>
  <meta property="og:video:secure_url" content="https://www.youtube.com/embed/demo12345">
  <script type="application/ld+json">
  {
    "@type": "SoftwareApplication",
    "name": "Demo App",
    "screenshot": [
      "https://play-lh.googleusercontent.com/shot-1",
      "http://insecure.example.com/ignore.png"
    ]
  }
  </script>
</head>
<body>
  <img src="https://play-lh.googleusercontent.com/app-icon" alt="Icon image">
  <img src="https://play-lh.googleusercontent.com/shot-1" alt="Screenshot image">
  <img data-src="https://play-lh.googleusercontent.com/shot-2" alt="Screenshot image">
  <img srcset="https://play-lh.googleusercontent.com/shot-3 1x, https://play-lh.googleusercontent.com/shot-3-hi 2x" data-screenshot-index="2">
</body>
</html>
"""


class ParseSearchResultsTests(unittest.TestCase):
    def test_parses_deduplicates_and_respects_limit(self):
        results = public_app.parse_search_results(SEARCH_HTML, limit=5)
        self.assertEqual(results, [
            {
                "title": "Alpha & Notes Example Dev",
                "package": "com.example.alpha",
                "url": public_app.play_url("com.example.alpha"),
            },
            {
                "title": "Beta Reader",
                "package": "com.example.beta",
                "url": public_app.play_url("com.example.beta"),
            },
            {
                "title": "Gamma Scan",
                "package": "com.example.gamma",
                "url": public_app.play_url("com.example.gamma"),
            },
        ])

    def test_preserves_charrefs_without_extra_spaces(self):
        html = '<a href="/store/apps/details?id=com.example.tj">Tom&amp;Jerry</a>'
        self.assertEqual(public_app.parse_search_results(html)[0]["title"], "Tom&Jerry")

    def test_limit_caps_results(self):
        results = public_app.parse_search_results(SEARCH_HTML, limit=2)
        self.assertEqual([item["package"] for item in results], ["com.example.alpha", "com.example.beta"])

    def test_empty_html_returns_empty_list(self):
        self.assertEqual(public_app.parse_search_results(""), [])
        self.assertEqual(public_app.parse_search_results(SEARCH_HTML, limit=0), [])


class SearchTests(unittest.TestCase):
    def test_search_success(self):
        captured = {}

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            return FakeResponse(SEARCH_HTML.encode("utf-8"), request.full_url)

        with patch("public_app.urlopen", side_effect=fake_urlopen):
            result = public_app.search("alpha notes", limit=2)

        self.assertEqual(captured["url"], "https://play.google.com/store/search?q=alpha+notes&c=apps&hl=en")
        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["query"], "alpha notes")
        self.assertIsNone(result["reason"])
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(result["results"][0]["package"], "com.example.alpha")

    def test_search_handles_http_and_network_errors(self):
        http_err = HTTPError("https://play.google.com/store/search", 503, "Service Unavailable", {}, None)
        with patch("public_app.urlopen", side_effect=http_err):
            res = public_app.search("scanner")
        self.assertEqual(res["state"], "unavailable")
        self.assertEqual(res["query"], "scanner")
        self.assertEqual(res["results"], [])
        self.assertIn("503", res["reason"])

        with patch("public_app.urlopen", side_effect=URLError("offline")):
            res = public_app.search("scanner")
        self.assertEqual(res["state"], "unavailable")
        self.assertEqual(res["results"], [])
        self.assertTrue(res["reason"])

    def test_search_rejects_redirect_and_oversized_page(self):
        with patch("public_app.urlopen", return_value=FakeResponse(b"<html></html>", "https://evil.example/")):
            res = public_app.search("scanner")
        self.assertEqual(res["state"], "unavailable")

        oversized = b"x" * (public_app.MAX_PAGE + 1)
        with patch("public_app.urlopen", return_value=FakeResponse(oversized, "https://play.google.com/store/search?q=x")):
            res = public_app.search("scanner")
        self.assertEqual(res["state"], "unavailable")

    def test_search_empty_query(self):
        res = public_app.search("   ")
        self.assertEqual(res["state"], "unavailable")
        self.assertEqual(res["results"], [])


class ExtractMediaTests(unittest.TestCase):
    def test_extracts_deduped_https_screenshots_and_video(self):
        media = public_app.extract_media(LISTING_MEDIA_HTML)
        self.assertEqual(media, {
            "screenshots": [
                "https://play-lh.googleusercontent.com/shot-1",
                "https://play-lh.googleusercontent.com/shot-2",
                "https://play-lh.googleusercontent.com/shot-3",
            ],
            "video": "https://www.youtube.com/embed/demo12345",
        })

    def test_extracts_trailer_attribute_and_no_video_case(self):
        html = """
        <button data-trailer-url="https://www.youtube.com/embed/trailer99">Play</button>
        <img src="https://play-lh.googleusercontent.com/icon" alt="Icon image">
        <img src="https://play-lh.googleusercontent.com/s1">
        """
        media = public_app.extract_media(html)
        self.assertEqual(media["screenshots"], ["https://play-lh.googleusercontent.com/s1"])
        self.assertEqual(media["video"], "https://www.youtube.com/embed/trailer99")

        no_video = public_app.extract_media('<img src="https://play-lh.googleusercontent.com/s2" alt="Screenshot">')
        self.assertEqual(no_video, {
            "screenshots": ["https://play-lh.googleusercontent.com/s2"],
            "video": None,
        })


class ListingMediaTests(unittest.TestCase):
    def test_listing_media_success(self):
        pkg = "com.example.demo"
        expected_url = public_app.play_url(pkg)
        captured = {}

        def fake_urlopen(request, timeout=0):
            captured["url"] = request.full_url
            return FakeResponse(LISTING_MEDIA_HTML.encode("utf-8"), expected_url)

        with patch("public_app.urlopen", side_effect=fake_urlopen):
            res = public_app.listing_media(pkg)

        self.assertEqual(captured["url"], expected_url)
        self.assertEqual(res["state"], "ok")
        self.assertEqual(res["package"], pkg)
        self.assertEqual(len(res["screenshots"]), 3)
        self.assertEqual(res["video"], "https://www.youtube.com/embed/demo12345")
        self.assertIsNone(res["reason"])

    def test_listing_media_invalid_package_and_errors(self):
        invalid = public_app.listing_media("not-a-package")
        self.assertEqual(invalid["state"], "unavailable")
        self.assertEqual(invalid["screenshots"], [])
        self.assertIsNone(invalid["video"])

        not_found = HTTPError("https://play.google.com/store/apps/details", 404, "Not Found", {}, None)
        with patch("public_app.urlopen", side_effect=not_found):
            res = public_app.listing_media("com.example.missing")
        self.assertEqual(res["state"], "unavailable")
        self.assertEqual(res["package"], "com.example.missing")
        self.assertEqual(res["screenshots"], [])
        self.assertIsNone(res["video"])
        self.assertIn("No public Google Play listing", res["reason"])


class ExistingLookupTests(unittest.TestCase):
    def test_existing_lookup_matched_and_show_rows(self):
        pkg = "com.example.existing"
        html = f"""
        <html><head>
          <link rel="canonical" href="https://play.google.com/store/apps/details?id={pkg}">
          <script type="application/ld+json">
          {{"@type": "SoftwareApplication", "name": "Existing App",
            "url": "https://play.google.com/store/apps/details?id={pkg}",
            "author": {{"name": "Dev Co", "url": "https://dev.example.com"}},
            "applicationCategory": "Productivity",
            "aggregateRating": {{"ratingValue": 4.5, "ratingCount": 120}}}}
          </script>
        </head><body>
          <div data-g-id="description">Scan documents to PDF offline.</div>
        </body></html>
        """
        with patch("public_app.urlopen", return_value=FakeResponse(html.encode("utf-8"), public_app.play_url(pkg))):
            res = public_app.lookup(pkg)
        self.assertEqual(res["state"], "matched")
        self.assertEqual(res["title"], "Existing App")
        self.assertIn("Offline operation", res["advertised_indicators"])
        rows = public_app.show_rows(res)
        self.assertTrue(any(row[0] == "Existing App" for row in rows))


if __name__ == "__main__":
    unittest.main()
