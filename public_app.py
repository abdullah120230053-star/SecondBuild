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


def lookup(package):
    if not PACKAGE_ID.fullmatch(package):
        return {"state": "unavailable", "reason": "The APK did not provide a usable package ID."}
    url = play_url(package)
    context = {"source": url, "search_url": search_url(package),
               "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    try:
        request = Request(url, headers={"User-Agent": "SecondBuild/1.0 (public app metadata lookup)",
                                       "Accept-Language": "en", "Accept": "text/html"})
        with urlopen(request, timeout=7) as response:
            final = urlsplit(response.geturl())
            if final.scheme != "https" or final.hostname != "play.google.com":
                return {**context, "state": "unavailable", "reason": "Google Play redirected the request."}
            body = response.read(MAX_PAGE + 1)
        if len(body) > MAX_PAGE:
            return {**context, "state": "unavailable", "reason": "The public listing exceeded the lookup limit."}
        listing = extract_listing(body.decode("utf-8", errors="replace"), package)
        if listing:
            return {**context, **listing, "state": "matched"}
        reason = "Google Play returned a page without a verifiable listing for this package."
    except HTTPError as error:
        reason = ("No public Google Play listing was found for this package."
                  if error.code == 404 else f"Google Play returned HTTP {error.code}.")
    except (URLError, OSError, ValueError, TypeError, AttributeError):
        reason = "The public listing could not be reached or read."
    return {**context, "state": "unavailable", "reason": reason}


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
