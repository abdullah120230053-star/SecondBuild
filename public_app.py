"""Optional, package-ID-only lookup of a public Google Play listing."""

import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

PACKAGE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
MAX_PAGE = 4 * 1024 * 1024
TOPICS = {
    "Document scanning": r"\b(?:document|paperwork|receipt)s?\b.{0,70}\bscan|\bscan\w*\b.{0,70}\b(?:document|paperwork|receipt)s?\b",
    "OCR and text recognition": r"\bocr\b|optical character recognition|text recognition",
    "Cloud sync or backup": r"cloud (?:sync|storage|backup|space)|sync.{0,65}(?:device|cloud|across|platform)",
    "PDF creation or editing": r"\bpdf (?:editor|maker|creation|editing)|(?:convert|export|scan).{0,60}\bpdf\b",
    "Electronic signatures": r"e[- ]?signatures?|electronic signatures?|sign documents?",
    "Fax": r"\bfax\b",
    "File sharing": r"\bshare\b.{0,55}\b(?:pdf|documents?|files?)\b",
    "Subscription or in-app purchases": r"\bsubscription\b|\bin-app purchases\b",
    "Translation": r"\btranslat(?:e|ion)\b",
    "Export and format conversion": r"\bconvert\b|\bexport\b",
    "Offline operation": r"\boffline\b",
    "Image enhancement": r"\b(?:edge detection|image enhancement|auto[- ]?crop|auto[- ]?enhance)\b",
    "Document protection": r"\b(?:password protect\w*|document security|encrypt\w*)\b",
    "Annotations": r"\b(?:annotations?|annotate|markup)\b",
}


def play_url(package):
    return "https://play.google.com/store/apps/details?" + urlencode({"id": package, "hl": "en"})


def search_url(package):
    return "https://www.google.com/search?" + urlencode({"q": f'"{package}" Android app official'})


def https_url(value):
    if not isinstance(value, str):
        return None
    parts = urlsplit(value)
    return value if parts.scheme == "https" and parts.hostname and not parts.username else None


class ListingParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonical = ""
        self.metadata = []
        self.description = []
        self.details = {}
        self.schema = None
        self.depth = 0

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href", "")
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.schema = []
        if tag == "div" and (self.depth or attrs.get("data-g-id") == "description"):
            self.depth += 1
        if tag == "br" and self.depth:
            self.description.append(" ")
        if tag == "a":
            label = attrs.get("aria-label") or ""
            if label.startswith("Privacy Policy "):
                self.details["privacy_url"] = https_url(attrs.get("href"))
            elif label.startswith("Website "):
                self.details["publisher_url"] = https_url(attrs.get("href"))

    def handle_data(self, data):
        if self.schema is not None:
            self.schema.append(data)
        elif self.depth:
            self.description.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.schema is not None:
            try:
                self.metadata.append(json.loads("".join(self.schema)))
            except ValueError:
                pass
            self.schema = None
        if tag == "div" and self.depth:
            self.depth -= 1


def extract_listing(page, package):
    parser = ListingParser()
    parser.feed(page)
    parser.close()
    canonical = urlsplit(parser.canonical)
    if canonical.hostname != "play.google.com" or parse_qs(canonical.query).get("id") != [package]:
        return None
    item = next((obj for obj in parser.metadata if isinstance(obj, dict)
                 and obj.get("@type") == "SoftwareApplication"
                 and isinstance(obj.get("url"), str)
                 and parse_qs(urlsplit(obj["url"]).query).get("id") == [package]), None)
    if not item or not isinstance(item.get("name"), str):
        return None
    author = item.get("author") or {}
    rating = item.get("aggregateRating") or {}
    description = " ".join(" ".join(parser.description).split())
    if not description:
        description = item.get("description") or ""
    return {
        "title": item["name"],
        "publisher": author.get("name"),
        "category": item.get("applicationCategory"),
        "content_rating": item.get("contentRating"),
        "rating": rating.get("ratingValue"),
        "rating_count": rating.get("ratingCount"),
        "publisher_url": parser.details.get("publisher_url") or https_url(author.get("url")),
        "privacy_url": parser.details.get("privacy_url"),
        "advertised_indicators": [name for name, pattern in TOPICS.items()
                                  if re.search(pattern, description, flags=re.IGNORECASE)],
    }


def _fetch_html(url, *, not_found_reason, unreachable_reason, limit_reason):
    request = Request(url, headers={"User-Agent": "SecondBuild/1.0 (public app metadata lookup)",
                                    "Accept-Language": "en", "Accept": "text/html"})
    try:
        with urlopen(request, timeout=7) as response:
            raw_url = getattr(response, "geturl", lambda: url)()
            if isinstance(raw_url, str) and raw_url:
                final = urlsplit(raw_url)
                if final.scheme != "https" or final.hostname != "play.google.com":
                    return None, "Google Play redirected the request."
            body = response.read(MAX_PAGE + 1)
        if len(body) > MAX_PAGE:
            return None, limit_reason
        return body.decode("utf-8", errors="replace"), None
    except HTTPError as error:
        if error.code == 404:
            return None, not_found_reason
        return None, f"Google Play returned HTTP {error.code}."
    except (URLError, OSError, ValueError, TypeError, AttributeError):
        return None, unreachable_reason


def lookup(package):
    if not PACKAGE_ID.fullmatch(package):
        return {"state": "unavailable", "reason": "The APK did not provide a usable package ID."}
    url = play_url(package)
    context = {"source": url, "search_url": search_url(package),
               "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    html, reason = _fetch_html(
        url,
        not_found_reason="No public Google Play listing was found for this package.",
        unreachable_reason="The public listing could not be reached or read.",
        limit_reason="The public listing exceeded the lookup limit.",
    )
    if html is not None:
        listing = extract_listing(html, package)
        if listing:
            return {**context, **listing, "state": "matched"}
        reason = "Google Play returned a page without a verifiable listing for this package."
    return {**context, "state": "unavailable", "reason": reason}


class SearchResultsParser(HTMLParser):
    _SPACE_TAGS = frozenset({"span", "div", "p", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li"})

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._current = None
        self._by_pkg = {}
        self.results = []

    def _finish_current(self):
        if self._current is None:
            return
        text_title = " ".join("".join(self._current["chunks"]).split())
        title = text_title or self._current["attr_title"]
        pkg = self._current["package"]
        self._current = None
        if pkg not in self._by_pkg:
            entry = {"title": title, "package": pkg, "url": play_url(pkg)}
            self._by_pkg[pkg] = entry
            self.results.append(entry)
        elif not self._by_pkg[pkg]["title"] and title:
            self._by_pkg[pkg]["title"] = title

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "a":
            self._finish_current()
            href = attrs.get("href") or ""
            parts = urlsplit(href)
            is_play_details = (
                (not parts.netloc or (parts.hostname and parts.hostname.lower() == "play.google.com"))
                and parts.path.rstrip("/") == "/store/apps/details"
            )
            if is_play_details:
                pkg = (parse_qs(parts.query).get("id") or [None])[0]
                if pkg and PACKAGE_ID.fullmatch(pkg):
                    attr_title = (attrs.get("aria-label") or attrs.get("title") or "").strip()
                    self._current = {"package": pkg, "chunks": [], "attr_title": attr_title}
        elif self._current is not None and tag in self._SPACE_TAGS:
            self._current["chunks"].append(" ")

    def handle_data(self, data):
        if self._current is not None:
            self._current["chunks"].append(data)

    def handle_endtag(self, tag):
        if tag == "a":
            self._finish_current()
        elif self._current is not None and tag in self._SPACE_TAGS:
            self._current["chunks"].append(" ")

    def close(self):
        self._finish_current()
        super().close()


def parse_search_results(page: str, limit: int = 5) -> list[dict]:
    """Parse deduplicated Google Play search result entries from HTML."""
    if not isinstance(page, str) or not page or limit <= 0:
        return []
    parser = SearchResultsParser()
    parser.feed(page)
    parser.close()
    return parser.results[:limit]


def search(name: str, limit: int = 5) -> dict:
    """Search Google Play apps by name and return structured search results."""
    query = name.strip() if isinstance(name, str) else ""
    if not query:
        return {"state": "unavailable", "query": name, "results": [], "reason": "No search query was provided."}
    url = "https://play.google.com/store/search?" + urlencode({"q": query, "c": "apps", "hl": "en"})
    html, reason = _fetch_html(
        url,
        not_found_reason="No Google Play search results were found.",
        unreachable_reason="Google Play search could not be reached or read.",
        limit_reason="The Google Play search page exceeded the lookup limit.",
    )
    if html is None:
        return {"state": "unavailable", "query": name, "results": [], "reason": reason}
    return {"state": "ok", "query": name, "results": parse_search_results(html, limit=limit), "reason": None}


def _first_srcset_url(srcset: str | None) -> str | None:
    if not isinstance(srcset, str) or not srcset.strip():
        return None
    first = srcset.split(",")[0].strip().split()
    return first[0] if first else None


def _is_video_embed_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in {"youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com", "player.vimeo.com"}


def _is_video_link(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in {"youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}:
        return parts.path.startswith("/embed/") or parts.path == "/watch"
    if host == "youtu.be":
        return bool(parts.path.strip("/"))
    if host == "player.vimeo.com":
        return parts.path.startswith("/video/")
    return False


def _extract_ld_media(obj, explicit_screenshots: list[str], videos: list[str]):
    if not isinstance(obj, dict) or obj.get("@type") != "SoftwareApplication":
        return
    shots = obj.get("screenshot")
    if isinstance(shots, str):
        shots = [shots]
    if isinstance(shots, list):
        for entry in shots:
            raw = entry if isinstance(entry, str) else (entry.get("url") or entry.get("contentUrl") if isinstance(entry, dict) else None)
            valid = https_url(raw)
            if valid:
                explicit_screenshots.append(valid)
    for key in ("trailer", "video"):
        val = obj.get(key)
        raw = val if isinstance(val, str) else (val.get("embedUrl") or val.get("contentUrl") or val.get("url") if isinstance(val, dict) else None)
        valid = https_url(raw)
        if valid:
            videos.append(valid)


class MediaParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.explicit_screenshots = []
        self.fallback_screenshots = []
        self.videos = []
        self._schema = None
        self._in_video = False
        self._description_depth = 0

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self._schema = []
        if tag == "div" and (self._description_depth or attrs.get("data-g-id") == "description"):
            self._description_depth += 1
        if tag == "video":
            self._in_video = True

        for attr_key in ("data-trailer-url", "data-video-url"):
            valid = https_url(attrs.get(attr_key))
            if valid:
                self.videos.append(valid)

        if tag == "meta":
            prop = (attrs.get("property") or "").lower()
            itemprop = (attrs.get("itemprop") or "").lower()
            content = https_url(attrs.get("content"))
            if content:
                if itemprop == "screenshot":
                    self.explicit_screenshots.append(content)
                elif prop in ("og:video", "og:video:secure_url", "og:video:url") or itemprop in ("video", "embedurl"):
                    self.videos.append(content)
        elif tag == "link" and (attrs.get("itemprop") or "").lower() == "screenshot":
            href = https_url(attrs.get("href"))
            if href:
                self.explicit_screenshots.append(href)
        elif tag == "img":
            candidate = https_url(attrs.get("src")) or https_url(attrs.get("data-src")) or https_url(_first_srcset_url(attrs.get("srcset")))
            if candidate:
                alt = (attrs.get("alt") or "").lower()
                itemprop = (attrs.get("itemprop") or "").lower()
                cls = (attrs.get("class") or "").lower()
                aria = (attrs.get("aria-label") or "").lower()
                is_explicit = (
                    "screenshot" in alt
                    or itemprop == "screenshot"
                    or "data-screenshot-index" in attrs
                    or "screenshot" in cls
                    or "screenshot" in aria
                )
                is_excluded = itemprop == "image" or any(word in alt for word in ("icon", "avatar", "logo", "cover"))
                if is_explicit:
                    self.explicit_screenshots.append(candidate)
                elif not is_excluded and (urlsplit(candidate).hostname or "").lower() in {"play-lh.googleusercontent.com", "lh3.googleusercontent.com"}:
                    self.fallback_screenshots.append(candidate)
        elif tag == "iframe":
            src = https_url(attrs.get("src"))
            if src and _is_video_embed_host(src):
                self.videos.append(src)
        elif tag in ("video", "source") and (tag == "video" or self._in_video):
            src = https_url(attrs.get("src"))
            if src:
                self.videos.append(src)
        elif tag == "a" and not self._description_depth:
            href = https_url(attrs.get("href"))
            if href:
                hint = " ".join((attrs.get("aria-label") or "", attrs.get("title") or "", attrs.get("class") or "")).lower()
                if any(word in hint for word in ("trailer", "promo", "video")) or _is_video_link(href):
                    self.videos.append(href)

    def handle_data(self, data):
        if self._schema is not None:
            self._schema.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._schema is not None:
            try:
                obj = json.loads("".join(self._schema))
                _extract_ld_media(obj, self.explicit_screenshots, self.videos)
            except ValueError:
                pass
            self._schema = None
        if tag == "video":
            self._in_video = False
        if tag == "div" and self._description_depth:
            self._description_depth -= 1


def extract_media(page: str) -> dict:
    """Extract deduplicated screenshot HTTPS URLs and optional promo video URL from Play listing HTML."""
    if not isinstance(page, str) or not page:
        return {"screenshots": [], "video": None}
    parser = MediaParser()
    parser.feed(page)
    parser.close()
    raw_shots = parser.explicit_screenshots if parser.explicit_screenshots else parser.fallback_screenshots
    screenshots = list(dict.fromkeys(raw_shots))
    video = parser.videos[0] if parser.videos else None
    return {"screenshots": screenshots, "video": video}


def listing_media(package: str) -> dict:
    """Fetch a Google Play listing page and extract its screenshots and optional promo video."""
    if not isinstance(package, str) or not PACKAGE_ID.fullmatch(package):
        return {"state": "unavailable", "package": package, "screenshots": [], "video": None,
                "reason": "The package ID is not valid."}
    html, reason = _fetch_html(
        play_url(package),
        not_found_reason="No public Google Play listing was found for this package.",
        unreachable_reason="The public listing could not be reached or read.",
        limit_reason="The public listing exceeded the lookup limit.",
    )
    if html is None:
        return {"state": "unavailable", "package": package, "screenshots": [], "video": None, "reason": reason}
    media = extract_media(html)
    return {"state": "ok", "package": package, "screenshots": media["screenshots"], "video": media["video"], "reason": None}


def show_rows(online):
    rows = []
    if online["state"] != "matched":
        rows.append(("Lookup unavailable", online["reason"], online.get("source", "")))
    else:
        source = online["source"]
        metadata = [str(online[key]) for key in ("publisher", "category", "content_rating") if online.get(key)]
        rows.append((online["title"], " · ".join(metadata), source))
        if online.get("rating") is not None:
            try:
                rating = f'{float(online["rating"]):.1f}'
                count = f'{int(online["rating_count"]):,}'
            except (ValueError, TypeError):
                rating, count = str(online["rating"]), ""
            rows.append(("Store rating", f"{rating} out of 5" +
                         (f" · {count} ratings" if count else ""), source))
        if online.get("advertised_indicators"):
            rows.append(("Topics in the public listing", ", ".join(online["advertised_indicators"]), source))
        for key, label in (("publisher_url", "Publisher website"), ("privacy_url", "Privacy policy")):
            if online.get(key):
                rows.append((label, "", online[key]))
    if online.get("checked_at"):
        rows.append(("Lookup time", online["checked_at"], ""))
    rows.append(("Scope", "Public listings describe the published product. Features can vary by "
                 "release, region, account and subscription.", ""))
    return rows
