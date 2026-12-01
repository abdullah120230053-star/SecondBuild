"""Discovery helpers: local APK search, ADB APK pull, Gradle inspection, and project start."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import emulators
import project_memory as memory
import public_app
import web
from workbench import Log, WorkbenchError, run

try:
    import resolver  # type: ignore[import-not-found]
except ImportError:
    resolver = None  # type: ignore[assignment]

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
SKIP_WALK_DIRS = {
    ".git",
    "node_modules",
    ".gradle",
    ".avd",
    "__pycache__",
    ".venv",
    "venv",
    ".tooling",
    ".github",
    ".vscode",
    ".idea",
    ".vs",
}
_COMMENT_OR_STRING = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/',
    re.DOTALL,
)
_CLASS_DECL = re.compile(r"\b(?:class|object)\s+([A-Za-z_][A-Za-z0-9_]*)\b([^\n{]*)")
_EXTENDS_SCREEN = re.compile(
    r"(?:extends|:)\s*[A-Za-z0-9_.]*(?:Activity|Fragment|DialogFragment)\b"
)
_README_NAMES = ("readme.md", "readme.txt", "readme")
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_DOWNLOAD_BYTES = 16 * 1024 * 1024


def _default_apk_roots() -> list[Path]:
    home = os.environ.get("USERPROFILE") or str(Path.home())
    return [Path(r"D:\Skills"), Path(home) / "Downloads"]


def find_local_apks(name: str, roots: list[Path] | None = None) -> list[Path]:
    """Search root folders for .apk files matching name (case-insensitive substring)."""
    needle = memory.clean(name).casefold()
    if not needle:
        return []

    search_roots = _default_apk_roots() if roots is None else [Path(r) for r in roots]
    seen: set[Path] = set()
    matches: list[Path] = []

    for root in search_roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda _err: None):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_WALK_DIRS)
            for filename in filenames:
                if not filename.lower().endswith(".apk"):
                    continue
                if needle not in filename.casefold():
                    continue
                resolved = (Path(dirpath) / filename).resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    matches.append(resolved)

    def sort_key(path: Path) -> tuple[int, str, str]:
        stem = path.stem.casefold()
        if stem == needle:
            rank = 0
        elif stem.startswith(needle):
            rank = 1
        else:
            rank = 2
        return (rank, path.name.casefold(), str(path).casefold())

    return sorted(matches, key=sort_key)


def pull_from_device(serial: str, package: str, dest: Path, log: Log | None = None) -> list[Path]:
    """Pull all APK files (base + splits) for a package from an ADB device into dest."""
    serial = memory.clean(serial)
    package = memory.clean(package)
    if not serial:
        raise WorkbenchError("Device serial is required to pull an APK.")
    if not package:
        raise WorkbenchError("Package ID is required to pull an APK.")

    emit: Log = log if log is not None else (lambda _text: None)
    adb = emulators.sdk_tool(emulators.sdk_root(), "platform-tools/adb.exe")
    pm_cmd = [str(adb), "-s", serial, "shell", "pm", "path", package]
    emit(f"> {subprocess.list2cmdline(pm_cmd)}\n")
    result = subprocess.run(
        pm_cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=emulators.NO_WINDOW,
    )
    if result.stdout:
        emit(result.stdout)
    if result.stderr:
        emit(result.stderr)
    if result.returncode:
        raise WorkbenchError(f"adb pm path failed for {package} on {serial}.")

    remote_paths = [
        line[len("package:"):].strip()
        for line in result.stdout.splitlines()
        if line.strip().startswith("package:")
    ]
    if not remote_paths:
        raise WorkbenchError(f"Package {package} was not found on device {serial}.")

    dest_dir = Path(dest).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    pulled: list[Path] = []
    used_names: set[str] = set()

    for index, remote in enumerate(remote_paths, 1):
        filename = Path(remote).name or f"part-{index}.apk"
        if filename in used_names:
            filename = f"{index}-{filename}"
        used_names.add(filename)
        local_path = dest_dir / filename
        run([adb, "-s", serial, "pull", remote, local_path], emit, dest_dir)
        if not local_path.is_file():
            raise WorkbenchError(f"adb pull did not produce {local_path}.")
        pulled.append(local_path)

    return pulled


def _strip_gradle_comments(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith("//"):
            return ""
        if token.startswith("/*"):
            return "\n" if "\n" in token else " "
        return token

    return _COMMENT_OR_STRING.sub(replace, text)


def _match_str(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text)
    return match.group(1).strip() if match else None


def _match_int(text: str, pattern: str) -> int | None:
    match = re.search(pattern, text)
    return int(match.group(1)) if match else None


def _find_gradle_file(source: Path) -> Path | None:
    for rel in ("app/build.gradle", "app/build.gradle.kts"):
        candidate = source / rel
        if candidate.is_file():
            return candidate
    for rel in ("build.gradle", "build.gradle.kts"):
        candidate = source / rel
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8", errors="replace")
            if "applicationId" in text or "namespace" in text:
                return candidate
    return None


def _extract_readme_summary(source: Path) -> str:
    readme: Path | None = None
    try:
        entries = sorted(source.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return ""
    for entry in entries:
        if entry.is_file() and entry.name.lower() in _README_NAMES:
            readme = entry
            break
    if readme is None:
        return ""

    raw = readme.read_text(encoding="utf-8", errors="replace")[:65536]
    cleaned_lines: list[str] = []
    in_code_block = False
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block or not stripped:
            continue
        # Remove markdown images and inline badge links.
        stripped = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", stripped)
        stripped = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", stripped)
        stripped = re.sub(r"^#+\s*", "", stripped)
        stripped = memory.clean(stripped)
        if stripped:
            cleaned_lines.append(stripped)
        if sum(len(item) for item in cleaned_lines) >= 420:
            break

    summary = memory.clean(" ".join(cleaned_lines))
    if len(summary) > 400:
        cutoff = summary[:400].rsplit(" ", 1)[0]
        summary = (cutoff or summary[:400]).rstrip(".,;:") + "..."
    return summary


def _collect_gradle_activities(source: Path) -> list[str]:
    main_dir = source / "app" / "src" / "main"
    names: set[str] = set()

    manifest_path = main_dir / "AndroidManifest.xml"
    if manifest_path.is_file():
        try:
            root = ET.parse(manifest_path).getroot()
            app = root.find("application")
            if app is not None:
                for node in app:
                    if node.tag in ("activity", "activity-alias"):
                        raw_name = node.get(f"{ANDROID_NS}name", "").strip()
                        if raw_name:
                            short = raw_name.rsplit(".", 1)[-1]
                            if short:
                                names.add(short)
        except (OSError, ET.ParseError):
            pass

    if main_dir.is_dir():
        for ext in ("*.java", "*.kt"):
            for path in main_dir.rglob(ext):
                stem = path.stem
                if stem.endswith(("Activity", "Screen")):
                    names.add(stem)
                    continue
                try:
                    content = path.read_text(encoding="utf-8", errors="replace")[:65536]
                except OSError:
                    continue
                for cls_name, header_tail in _CLASS_DECL.findall(content):
                    if cls_name.endswith(("Activity", "Screen")) or _EXTENDS_SCREEN.search(header_tail):
                        names.add(cls_name)

    return sorted(names)


def inspect_gradle_source(source: Path) -> dict[str, Any]:
    """Inspect an Android Gradle project for config metadata, activities/screens, and README."""
    root = Path(source).resolve()
    if not root.is_dir():
        raise WorkbenchError(f"Gradle source folder not found: {source}")

    gradle_file = _find_gradle_file(root)
    application_id: str | None = None
    namespace: str | None = None
    version_code: int | None = None
    version_name: str | None = None
    min_sdk: int | None = None
    target_sdk: int | None = None

    if gradle_file is not None:
        cleaned = _strip_gradle_comments(gradle_file.read_text(encoding="utf-8", errors="replace"))
        application_id = _match_str(cleaned, r"""\bapplicationId\s*(?:=|\s|\()\s*["']([^"']+)["']""")
        namespace = _match_str(cleaned, r"""\bnamespace\s*(?:=|\s|\()\s*["']([^"']+)["']""")
        version_code = _match_int(cleaned, r"""\bversionCode\s*(?:=|\s|\()\s*(\d+)""")
        version_name = _match_str(cleaned, r"""\bversionName\s*(?:=|\s|\()\s*["']([^"']+)["']""")
        min_sdk = _match_int(cleaned, r"""\bminSdk(?:Version)?\s*(?:=|\s|\()\s*(\d+)""")
        target_sdk = _match_int(cleaned, r"""\btargetSdk(?:Version)?\s*(?:=|\s|\()\s*(\d+)""")

    activities = _collect_gradle_activities(root)
    readme_summary = _extract_readme_summary(root)

    return {
        "source": str(root),
        "gradle_file": gradle_file.relative_to(root).as_posix() if gradle_file else None,
        "applicationId": application_id,
        "namespace": namespace,
        "versionCode": version_code,
        "versionName": version_name,
        "minSdk": min_sdk,
        "targetSdk": target_sdk,
        "activities": activities,
        "screens": list(activities),
        "readme_summary": readme_summary,
    }


_GENERIC_PACKAGE_PARTS = frozenset({
    "com", "org", "net", "io", "dev", "co", "app", "android", "mobile", "client", "main", "ui", "core",
})


def _package_search_terms(package: str | None) -> list[str]:
    if not package:
        return []
    terms = [package]
    for part in package.split("."):
        cleaned = part.strip()
        if len(cleaned) >= 3 and cleaned.casefold() not in _GENERIC_PACKAGE_PARTS:
            terms.append(cleaned)
    return list(dict.fromkeys(terms))


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        cleaned = memory.clean(item)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _inspect_local_source_dir(
    source_path: Path,
    evidence: list[dict[str, str]],
    gaps: list[str],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    gradle_info = None
    web_info = None
    is_gradle = any(
        (source_path / rel).is_file()
        for rel in ("settings.gradle", "settings.gradle.kts", "app/build.gradle", "app/build.gradle.kts")
    )
    if is_gradle:
        gradle_info = inspect_gradle_source(source_path)
        if gradle_info.get("gradle_file"):
            evidence.append({
                "label": f"Gradle config ({gradle_info['gradle_file']})",
                "detail": gradle_info.get("applicationId") or gradle_info.get("namespace") or "",
                "link": (source_path / gradle_info["gradle_file"]).as_uri(),
            })
        else:
            gaps.append("No app/build.gradle or app/build.gradle.kts found in Gradle source.")
        if not gradle_info.get("activities"):
            gaps.append("No Activity or Screen classes found under app/src/main.")
    elif (source_path / "package.json").is_file() or (source_path / "index.html").is_file():
        try:
            web_info = web.detect_web_project(source_path)
            evidence.append({
                "label": f"Web project ({web_info['mode']} · {web_info['framework']})",
                "detail": str(source_path),
                "link": source_path.as_uri(),
            })
        except WorkbenchError as exc:
            gaps.append(str(exc))
    return gradle_info, web_info


def _auto_findings(workspace: Path) -> dict[str, Any]:
    status = memory.project_status(workspace)
    refs = memory.list_references(workspace)
    source_str = status.get("source") or ""
    gradle_info = None
    web_info = None
    gaps: list[str] = []
    evidence: list[dict[str, str]] = []

    if source_str and Path(source_str).is_dir():
        gradle_info, web_info = _inspect_local_source_dir(Path(source_str), evidence, gaps)
    else:
        gaps.append("No local project source folder is linked yet.")

    if not any(ref.get("role") == "target" for ref in refs):
        gaps.append("No target reference screenshots stored yet.")
    for screen_name in status.get("screens_without_target_reference", []):
        gaps.append(f"Screen '{screen_name}' has no target reference screenshot.")
    for item in status.get("open_questions", []):
        gaps.append(f"Open question on {item['screen']}: {item['question']}")

    return {
        "name": status["name"],
        "source": source_str,
        "gradle": gradle_info,
        "web": web_info,
        "references": refs,
        "evidence": evidence,
        "gaps": gaps,
    }


def _md_link(label: str, target: str) -> str:
    if not target:
        return label
    safe_target = target.replace(" ", "%20") if "://" in target or target.startswith("references/") else target
    return f"[{label}]({safe_target})"


def write_discovery(workspace: Path, findings: dict[str, Any] | None = None) -> Path:
    """Write project/discovery.json and project/discovery.md with evidence links and Gap List."""
    ws = Path(workspace).resolve()
    folder = memory.project_dir(ws)
    status = memory.project_status(ws)
    refs = memory.list_references(ws)

    base = _auto_findings(ws) if findings is None else dict(findings)
    name = str(base.get("name") or status["name"])
    classification = base.get("classification")
    role = str(base.get("role") or "reference")
    source_str = str(base.get("source") if base.get("source") is not None else status.get("source", ""))
    gradle_info = base.get("gradle")
    web_info = base.get("web")
    local_apks = [str(p) for p in (base.get("local_apks") or [])]
    public_info = base.get("public_app")
    search_results = list(base.get("search_results") or [])
    crawl_info = base.get("crawl")
    stored_refs = list(base.get("references") if base.get("references") is not None else refs)
    evidence = list(base.get("evidence") or [])
    gaps = _dedupe([str(g) for g in (base.get("gaps") or [])])

    for ref in stored_refs:
        if isinstance(ref, dict) and ref.get("file"):
            evidence.append({
                "label": f"Reference ({ref.get('screen', 'Screen')} · {ref.get('role', 'target')})",
                "detail": ref.get("note") or "",
                "link": str(ref["file"]),
            })

    # Deduplicate evidence rows by (label, link).
    deduped_evidence: list[dict[str, str]] = []
    seen_ev: set[tuple[str, str]] = set()
    for item in evidence:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("link") or "Evidence")
        link = str(item.get("link") or "")
        detail = str(item.get("detail") or "")
        key = (label, link)
        if key not in seen_ev:
            seen_ev.add(key)
            deduped_evidence.append({"label": label, "detail": detail, "link": link})

    payload = {
        "name": name,
        "workspace": str(ws),
        "generated_at": memory.now(),
        "role": role,
        "classification": classification,
        "source": source_str,
        "gradle": gradle_info,
        "web": web_info,
        "local_apks": local_apks,
        "public_app": public_info,
        "search_results": search_results,
        "crawl": crawl_info,
        "references": stored_refs,
        "evidence": deduped_evidence,
        "gaps": gaps,
    }
    _write_text_atomic(
        folder / "discovery.json",
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )

    lines = [
        f"# Discovery: {name}",
        "",
        f"- **Workspace:** `{ws}`",
        f"- **Role:** `{role}`",
    ]
    if classification:
        lines.append(
            f"- **Input classification:** `{classification.get('type', '')}` -> `{classification.get('value', '')}`"
        )
    if source_str:
        lines.append(f"- **Linked source:** `{source_str}`")
    lines.append(f"- **Generated:** {payload['generated_at']}")

    if isinstance(gradle_info, dict):
        lines.extend(["", "## Gradle Source", ""])
        for field in ("gradle_file", "applicationId", "namespace", "versionCode", "versionName", "minSdk", "targetSdk"):
            if gradle_info.get(field) is not None:
                lines.append(f"- **{field}:** `{gradle_info[field]}`")
        activities = gradle_info.get("activities") or []
        if activities:
            lines.append("- **Activities / Screens:** " + ", ".join(f"`{act}`" for act in activities))
        if gradle_info.get("readme_summary"):
            lines.append(f"- **README summary:** {gradle_info['readme_summary']}")

    if isinstance(web_info, dict):
        lines.extend(["", "## Web Project", ""])
        lines.append(f"- **Mode:** `{web_info.get('mode', '')}`")
        lines.append(f"- **Framework:** `{web_info.get('framework', '')}`")
        if web_info.get("scripts"):
            lines.append("- **Scripts:** " + ", ".join(f"`{k}`" for k in web_info["scripts"]))

    if local_apks:
        lines.extend(["", "## Local APKs", ""])
        for apk_path in local_apks:
            p = Path(apk_path)
            lines.append(f"- {_md_link(p.name, p.as_uri())} (`{apk_path}`)")

    if isinstance(public_info, dict):
        lines.extend(["", "## Public App Store Listing", ""])
        if public_info.get("state") == "matched":
            lines.append(
                f"- **Title:** {public_info.get('title', '')} "
                f"({_md_link('Google Play', str(public_info.get('source', '')))})"
            )
            if public_info.get("publisher"):
                lines.append(f"- **Publisher:** {public_info['publisher']}")
            if public_info.get("advertised_indicators"):
                lines.append("- **Topics:** " + ", ".join(public_info["advertised_indicators"]))
        else:
            lines.append(f"- **Status:** {public_info.get('state', 'unavailable')} — {public_info.get('reason', '')}")

    if search_results:
        lines.extend(["", "## Store Search Candidates", ""])
        for item in search_results:
            if isinstance(item, dict):
                pkg = item.get("package", "")
                title = item.get("title") or pkg or "App"
                parts = [f"`{pkg}`"] if pkg else []
                if item.get("publisher"):
                    parts.append(str(item["publisher"]))
                if item.get("url"):
                    parts.append(_md_link("Play Store", str(item["url"])))
                suffix = f" ({' · '.join(parts)})" if parts else ""
                lines.append(f"- **{title}**{suffix}")

    lines.extend(["", "## Evidence", ""])
    if deduped_evidence:
        for item in deduped_evidence:
            entry = _md_link(item["label"], item["link"])
            if item["detail"]:
                entry += f" — {item['detail']}"
            lines.append(f"- {entry}")
    else:
        lines.append("- No evidence artifacts collected yet.")

    lines.extend(["", "## Gap List", ""])
    if gaps:
        for gap in gaps:
            lines.append(f"- {gap}")
    else:
        lines.append("- None.")

    md_path = folder / "discovery.md"
    _write_text_atomic(md_path, "\n".join(lines) + "\n")
    memory.log_decision(folder, "discovery", {"file": "discovery.md", "gaps": len(gaps)})
    return md_path


def _classify_input(input_text: str) -> dict[str, Any]:
    mod = resolver
    if mod is None:
        try:
            import resolver as mod  # type: ignore[import-not-found]
        except ImportError as exc:
            raise WorkbenchError("Input resolver module (resolver.py) is not available.") from exc
    return mod.classify(input_text)


def _update_workspace_source(workspace: Path, source: Path) -> None:
    info_path = workspace / "workspace.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.is_file() else {"kind": "project"}
    info["source"] = str(source.resolve())
    _write_text_atomic(info_path, json.dumps(info, indent=2) + "\n")


def _download_listing_screenshot(url: str, temp_dir: Path, index: int) -> Path | None:
    safe_url = public_app.https_url(url)
    if not safe_url:
        return None
    request = Request(
        safe_url,
        headers={"User-Agent": "SecondBuild/1.0 (listing media)", "Accept": "image/*"},
    )
    with urlopen(request, timeout=7) as response:
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
        content_type = str(response.headers.get("Content-Type", "")).lower()
    if len(data) > MAX_DOWNLOAD_BYTES or not data:
        return None

    suffix = Path(urlsplit(safe_url).path).suffix.lower()
    if suffix not in _IMAGE_SUFFIXES:
        if "png" in content_type:
            suffix = ".png"
        elif "webp" in content_type:
            suffix = ".webp"
        else:
            suffix = ".jpg"

    target = temp_dir / f"listing-{index}{suffix}"
    target.write_bytes(data)
    return target


def _safe_fetch_listing_media(
    workspace: Path,
    package: str,
    evidence: list[dict[str, str]],
    gaps: list[str],
    emit: Log,
) -> None:
    media_fn = getattr(public_app, "listing_media", None)
    if not callable(media_fn):
        gaps.append("Listing media downloader (public_app.listing_media) is not available.")
        return

    try:
        media = media_fn(package)
    except Exception as exc:
        gaps.append(f"Could not fetch Play Store listing media for {package}: {exc}")
        return

    if not isinstance(media, dict):
        return
    if media.get("state") == "unavailable":
        if media.get("reason"):
            gaps.append(str(media["reason"]))
        return

    screenshots = media.get("screenshots") or []
    with tempfile.TemporaryDirectory(prefix="sb-media-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        saved_count = 0
        for index, item in enumerate(screenshots, 1):
            local_file: Path | None = None
            if isinstance(item, Path) and item.is_file():
                local_file = item
            elif isinstance(item, str):
                maybe_path = Path(item)
                if not item.startswith(("http://", "https://")) and maybe_path.is_file():
                    local_file = maybe_path
                else:
                    try:
                        local_file = _download_listing_screenshot(item, tmp_root, index)
                    except (HTTPError, URLError, OSError, ValueError) as exc:
                        gaps.append(f"Could not download listing screenshot {index}: {exc}")
                        continue
            if local_file is None:
                continue
            try:
                memory.add_reference(
                    workspace,
                    local_file,
                    screen="Listing",
                    role="target",
                    note="Google Play listing",
                )
                saved_count += 1
            except (OSError, ValueError) as exc:
                gaps.append(f"Could not store listing screenshot {index}: {exc}")
        if saved_count:
            emit(f"Saved {saved_count} listing screenshot(s) into project/references/.\n")

    video_url = media.get("video")
    if isinstance(video_url, str) and video_url:
        evidence.append({
            "label": "Google Play listing video",
            "detail": "Video preview URL from public listing",
            "link": video_url,
        })


def start_project(
    input_text: str,
    output: Path,
    *,
    role: str = "reference",
    project: Path | None = None,
    offline: bool = False,
    log: Log = lambda _: None,
) -> dict[str, Any]:
    """Resolve an input, create/reuse a project workspace, gather discovery evidence, and write discovery.md."""
    if role not in ("reference", "mine"):
        raise WorkbenchError("Role must be 'reference' or 'mine'.")

    classification = _classify_input(input_text)
    kind = str(classification.get("type") or "")
    value = str(classification.get("value") or input_text)
    package = classification.get("package")

    if kind in ("gradle_dir", "web_dir"):
        project_name = Path(value).name or "project"
    elif kind == "apk":
        project_name = Path(value).stem or "app"
    elif kind == "web_url":
        project_name = urlsplit(value).hostname or value
    else:
        project_name = str(package or value)

    source_to_link = Path(value).resolve() if kind in ("gradle_dir", "web_dir") and role == "mine" else None

    if project is not None:
        workspace = Path(project).resolve()
        memory.project_dir(workspace)
        if source_to_link is not None:
            _update_workspace_source(workspace, source_to_link)
    else:
        out_root = Path(output).resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        workspace = memory.new_project(out_root, project_name, source=source_to_link)

    log(f"Workspace ready: {workspace}\n")
    linked_source = memory.project_status(workspace).get("source") or ""

    gaps: list[str] = []
    evidence: list[dict[str, str]] = []
    gradle_info: dict[str, Any] | None = None
    web_info: dict[str, Any] | None = None
    local_apks: list[Path] = []
    public_info: dict[str, Any] | None = None
    search_results: list[dict[str, Any]] = []
    crawl_info: dict[str, Any] | None = None

    if kind == "gradle_dir":
        src = Path(value).resolve()
        gradle_info = inspect_gradle_source(src)
        package = package or gradle_info.get("applicationId") or gradle_info.get("namespace")
        if gradle_info.get("gradle_file"):
            evidence.append({
                "label": f"Gradle build file ({gradle_info['gradle_file']})",
                "detail": package or "",
                "link": (src / gradle_info["gradle_file"]).as_uri(),
            })
        else:
            gaps.append("No app/build.gradle or app/build.gradle.kts found in Gradle source.")
        if not gradle_info.get("activities"):
            gaps.append("No Activity or Screen classes found under app/src/main.")
        if role == "reference":
            gaps.append("Gradle source was inspected as a reference; link your own source with --role mine before building.")
        search_roots = [src, *_default_apk_roots()]
        local_apks = find_local_apks(project_name, roots=search_roots)
        for term in _package_search_terms(package):
            if local_apks:
                break
            local_apks = find_local_apks(term, roots=search_roots)
        if not local_apks:
            local_apks = find_local_apks(".apk", roots=[src])
            local_apks = [p for p in local_apks if "intermediates" not in p.parts]

    elif kind == "web_dir":
        src = Path(value).resolve()
        try:
            web_info = web.detect_web_project(src)
            evidence.append({
                "label": f"Web project ({web_info['mode']} · {web_info['framework']})",
                "detail": str(src),
                "link": src.as_uri(),
            })
        except WorkbenchError as exc:
            gaps.append(str(exc))
        if role == "reference":
            gaps.append("Web folder was inspected as a reference; link your own source with --role mine before building.")

    elif kind == "apk":
        apk_path = Path(value).resolve()
        if apk_path.is_file():
            local_apks = [apk_path]
            evidence.append({
                "label": f"APK ({apk_path.name})",
                "detail": str(apk_path),
                "link": apk_path.as_uri(),
            })
        else:
            gaps.append(f"APK file not found: {apk_path}")
        if not package:
            gaps.append("Run inspect on the APK to decode AndroidManifest.xml and extract its package ID.")
        gaps.append("APK input is a binary artifact; no editable project source is linked.")

    elif kind in ("play_url", "package_id"):
        if kind == "play_url":
            evidence.append({"label": "Google Play URL", "detail": str(package or ""), "link": value})
        for term in _package_search_terms(package):
            local_apks = find_local_apks(term)
            if local_apks:
                break
        if not local_apks:
            gaps.append(f"No local APK found for {package or value}; pull from a device or supply an APK.")
        if not linked_source:
            gaps.append("No local source folder linked yet.")

    elif kind == "name":
        local_apks = find_local_apks(value)
        if not local_apks:
            gaps.append(f"No local APK matching '{value}' found under D:\\Skills or Downloads.")
        if not linked_source:
            gaps.append("No local source folder linked yet.")

    elif kind == "web_url":
        evidence.append({"label": "Target website", "detail": value, "link": value})
        if offline:
            gaps.append("Offline mode enabled; skipped website crawl.")
        else:
            try:
                crawl_info = web.crawl(value, workspace / memory.PROJECT / "crawl")
                evidence.append({
                    "label": "Website crawl report",
                    "detail": f"{len(crawl_info.get('pages', []))} page(s) captured",
                    "link": "crawl/crawl.json",
                })
                for page_item in crawl_info.get("pages", []):
                    for device, shot in (page_item.get("screenshots") or {}).items():
                        shot_path = Path(shot)
                        if shot_path.is_file():
                            memory.add_reference(
                                workspace,
                                shot_path,
                                screen=page_item.get("title") or "Home",
                                role="target",
                                device=device if device in memory.DEVICES else None,
                                note=f"Crawled {page_item.get('url', value)}",
                            )
                if crawl_info.get("gate"):
                    gaps.append(f"Crawl stopped at gate: {crawl_info['gate'].get('reason', 'blocked')}")
            except (WorkbenchError, OSError) as exc:
                gaps.append(f"Website crawl skipped: {exc}")
    else:
        gaps.append(f"Unrecognized input classification type: {kind or 'unknown'}.")

    if linked_source and Path(linked_source).is_dir() and gradle_info is None and web_info is None:
        gradle_info, web_info = _inspect_local_source_dir(Path(linked_source), evidence, gaps)
        if gradle_info is not None:
            package = package or gradle_info.get("applicationId") or gradle_info.get("namespace")

    if not offline and kind != "web_url":
        if kind == "name" and not package:
            search_fn = getattr(public_app, "search", None)
            if callable(search_fn):
                try:
                    raw_search = search_fn(value)
                except Exception as exc:
                    raw_search = None
                    gaps.append(f"Google Play search failed for '{value}': {exc}")

                if isinstance(raw_search, dict):
                    search_results = list(raw_search.get("results") or [])
                    if raw_search.get("state") == "unavailable" and raw_search.get("reason"):
                        gaps.append(str(raw_search["reason"]))
                elif isinstance(raw_search, list):
                    search_results = list(raw_search)
                else:
                    search_results = []

                if len(search_results) == 1 and isinstance(search_results[0], dict) and search_results[0].get("package"):
                    package = search_results[0]["package"]
                elif search_results:
                    gaps.append(
                        f"Google Play search returned {len(search_results)} candidate(s) for '{value}'; confirm the package ID."
                    )
                elif not (isinstance(raw_search, dict) and raw_search.get("state") == "unavailable"):
                    gaps.append(f"No Google Play search results found for '{value}'.")
            else:
                gaps.append("Google Play name search (public_app.search) is not available.")

        if package:
            try:
                public_info = public_app.lookup(package)
            except Exception as exc:
                public_info = {"state": "unavailable", "reason": str(exc)}
            if isinstance(public_info, dict) and public_info.get("state") == "matched":
                evidence.append({
                    "label": f"Google Play listing ({public_info.get('title', package)})",
                    "detail": public_info.get("publisher") or "",
                    "link": str(public_info.get("source") or ""),
                })
                _safe_fetch_listing_media(workspace, package, evidence, gaps, log)
            else:
                reason = (public_info or {}).get("reason") or f"Google Play listing unavailable for {package}."
                gaps.append(reason)
    elif offline and kind != "web_url":
        gaps.append("Offline mode enabled; skipped online Play Store lookup.")

    if not memory.list_references(workspace):
        gaps.append("No target reference screenshots stored yet.")
    if not memory.list_requirements(workspace):
        gaps.append("No behavior requirements recorded yet.")

    findings = {
        "name": project_name,
        "role": role,
        "classification": classification,
        "source": str(source_to_link) if source_to_link else None,
        "gradle": gradle_info,
        "web": web_info,
        "local_apks": [str(p) for p in local_apks],
        "public_app": public_info,
        "search_results": search_results,
        "crawl": crawl_info,
        "evidence": evidence,
        "gaps": gaps,
    }
    discovery_md = write_discovery(workspace, findings)
    saved = json.loads((workspace / memory.PROJECT / "discovery.json").read_text(encoding="utf-8"))
    return {
        "workspace": str(workspace),
        "classification": classification,
        "discovery": str(discovery_md),
        "gaps": saved["gaps"],
    }
