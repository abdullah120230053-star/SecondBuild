"""Classify user targets (URLs, local APKs/projects, package IDs, or app names)."""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import public_app


def _safe_resolved_path(raw: str) -> Path | None:
    """Return resolved Path if raw points to an existing local path, else None."""
    try:
        candidate = Path(raw).expanduser()
        if candidate.exists():
            return candidate.resolve()
    except OSError:
        return None
    return None


def _has_path_separator(text: str) -> bool:
    separators = {"/", "\\", os.sep}
    if os.altsep:
        separators.add(os.altsep)
    return any(sep in text for sep in separators)


_GRADLE_MARKERS = (
    ("settings.gradle",),
    ("settings.gradle.kts",),
    ("app", "build.gradle"),
    ("app", "build.gradle.kts"),
)


def classify(text: str) -> dict:
    """Classify a target string into play_url, web_url, apk, gradle_dir, web_dir, package_id, or name."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Target input must be a non-empty string.")
    cleaned = text.strip()

    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme in ("http", "https") and parts.hostname:
        if parts.hostname.lower() == "play.google.com" and parts.path.rstrip("/") == "/store/apps/details":
            package = (parse_qs(parts.query).get("id") or [None])[0]
            if package and public_app.PACKAGE_ID.fullmatch(package):
                return {"type": "play_url", "value": cleaned, "package": package}
        return {"type": "web_url", "value": cleaned, "package": None}

    resolved = _safe_resolved_path(cleaned)
    if resolved is not None:
        if resolved.is_file() and resolved.suffix.lower() == ".apk":
            return {"type": "apk", "value": str(resolved), "package": None}
        if resolved.is_dir():
            if any(resolved.joinpath(*marker).is_file() for marker in _GRADLE_MARKERS):
                return {"type": "gradle_dir", "value": str(resolved), "package": None}
            if (resolved / "package.json").is_file() or (resolved / "index.html").is_file():
                return {"type": "web_dir", "value": str(resolved), "package": None}

    if not _has_path_separator(cleaned) and resolved is None and public_app.PACKAGE_ID.fullmatch(cleaned):
        return {"type": "package_id", "value": cleaned, "package": cleaned}

    return {"type": "name", "value": cleaned, "package": None}
