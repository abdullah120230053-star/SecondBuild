"""Web project detection, build, local static serving, crawling, and replay."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from workbench import Log, WorkbenchError, run

VIEWPORTS: dict[str, tuple[int, int]] = {
    "desktop": (1440, 900),
    "tablet": (834, 1112),
    "phone": (390, 844),
}
DEFAULT_OUTPUT_DIRS = ("dist", "build", "out", ".next", "public")
IGNORED_COPY_PATTERNS = (".git", "node_modules")
PLAYWRIGHT_MISSING_MSG = (
    "Playwright is not installed. Run pip install playwright and playwright install chromium."
)
MAX_ROBOTS_BYTES = 256 * 1024
USER_AGENT = "SecondBuild/1.0"

_GATE_JS = """() => {
    const text = ((document.body && document.body.innerText) || '').toLowerCase();
    const title = (document.title || '').toLowerCase();
    const hasCaptchaEl = Boolean(document.querySelector(
        'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], ' +
        '.g-recaptcha, .h-captcha, .cf-turnstile, [data-sitekey]'
    ));
    const hasChallengeText = (
        title.includes('just a moment') ||
        title.includes('attention required') ||
        text.includes('verify you are human') ||
        text.includes('checking your browser')
    );
    const pwd = document.querySelector('input[type="password"]');
    const loginWords = /\\b(sign in|log in|login|password)\\b/;
    const hasLoginGate = Boolean(pwd && (loginWords.test(title) || loginWords.test(text.slice(0, 600))));
    return {
        captcha: hasCaptchaEl || hasChallengeText,
        login: hasLoginGate,
        title: document.title || ''
    };
}"""

_EXTRACT_JS = """() => {
    const headings = Array.from(document.querySelectorAll('h1, h2, h3, h4'))
        .slice(0, 40)
        .map(el => ({
            level: el.tagName.toLowerCase(),
            text: (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 160)
        }))
        .filter(item => item.text);
    const landmarks = Array.from(document.querySelectorAll('header, nav, main, aside, footer'))
        .slice(0, 20)
        .map(el => ({
            tag: el.tagName.toLowerCase(),
            role: el.getAttribute('role') || '',
            label: el.getAttribute('aria-label') || ''
        }));
    const controls = Array.from(document.querySelectorAll('button, a[href], input, select, textarea'))
        .slice(0, 60)
        .map(el => ({
            tag: el.tagName.toLowerCase(),
            type: el.getAttribute('type') || '',
            text: ((el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '')
                .trim().replace(/\\s+/g, ' ').slice(0, 100)),
            href: el.getAttribute('href') || ''
        }));
    const links = Array.from(document.querySelectorAll('a[href]'))
        .map(a => a.href)
        .filter(Boolean);

    const sampleStyle = (selector) => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const cs = getComputedStyle(el);
        return {
            fontFamily: cs.fontFamily,
            fontSize: cs.fontSize,
            fontWeight: cs.fontWeight,
            lineHeight: cs.lineHeight,
            color: cs.color,
            backgroundColor: cs.backgroundColor,
            borderRadius: cs.borderRadius,
            padding: cs.padding,
            margin: cs.margin,
            gap: cs.gap,
            boxShadow: cs.boxShadow
        };
    };

    const customProps = {};
    const rootStyle = getComputedStyle(document.documentElement);
    for (let i = 0; i < rootStyle.length && Object.keys(customProps).length < 60; i++) {
        const prop = rootStyle[i];
        if (prop.startsWith('--')) {
            customProps[prop] = rootStyle.getPropertyValue(prop).trim();
        }
    }

    const nav = performance.getEntriesByType('navigation')[0];
    const paints = {};
    for (const entry of performance.getEntriesByType('paint')) {
        paints[entry.name] = Math.round(entry.startTime * 100) / 100;
    }
    const timing = nav ? {
        domContentLoadedMs: Math.round(nav.domContentLoadedEventEnd * 100) / 100,
        loadMs: Math.round(nav.loadEventEnd * 100) / 100,
        ttfbMs: Math.round(nav.responseStart * 100) / 100,
        durationMs: Math.round(nav.duration * 100) / 100,
        transferSize: nav.transferSize || 0,
        paints
    } : {paints};

    return {
        title: document.title || '',
        outline: {headings, landmarks, controls},
        tokens: {
            body: sampleStyle('body'),
            h1: sampleStyle('h1'),
            h2: sampleStyle('h2'),
            button: sampleStyle('button'),
            link: sampleStyle('a'),
            customProperties: customProps
        },
        timing,
        links
    };
}"""


def _require_playwright():
    """Lazily import playwright.sync_api or raise a clear WorkbenchError."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise WorkbenchError(PLAYWRIGHT_MISSING_MSG) from exc
    return sync_playwright


def _launch_browser(pw: Any):
    """Launch headless Chromium and wrap launch errors (e.g. missing browser) as WorkbenchError."""
    try:
        return pw.chromium.launch(headless=True)
    except WorkbenchError:
        raise
    except Exception as exc:
        raise WorkbenchError(
            f"Could not launch Chromium via Playwright: {exc}. {PLAYWRIGHT_MISSING_MSG}"
        ) from exc


def _infer_framework(package_data: dict[str, Any], scripts: dict[str, str]) -> tuple[str, list[str]]:
    deps: dict[str, Any] = {}
    for key in ("dependencies", "devDependencies"):
        section = package_data.get(key)
        if isinstance(section, dict):
            deps.update(section)
    joined_scripts = " ".join(scripts.values()).lower()

    if "next" in deps or "next " in joined_scripts or joined_scripts.startswith("next"):
        return "next", ["out", ".next", "dist", "build", "public"]
    if "vite" in deps or "vite" in joined_scripts:
        return "vite", ["dist", "build", "out", ".next", "public"]
    if "astro" in deps or "astro" in joined_scripts:
        return "astro", ["dist", "build", "out", ".next", "public"]
    if "nuxt" in deps or "nuxt" in joined_scripts:
        return "nuxt", ["dist", "build", "out", ".next", "public"]
    if "@sveltejs/kit" in deps or "svelte" in deps:
        return "svelte", ["build", "dist", "out", ".next", "public"]
    if "react-scripts" in deps:
        return "create-react-app", ["build", "dist", "out", ".next", "public"]
    if "@angular/core" in deps:
        return "angular", ["dist", "build", "out", ".next", "public"]
    if "gatsby" in deps:
        return "gatsby", ["public", "dist", "build", "out", ".next"]
    if "parcel" in deps:
        return "parcel", ["dist", "build", "out", ".next", "public"]
    if "react" in deps:
        return "react", list(DEFAULT_OUTPUT_DIRS)
    if "vue" in deps:
        return "vue", list(DEFAULT_OUTPUT_DIRS)
    return "node", list(DEFAULT_OUTPUT_DIRS)


def detect_web_project(folder: Path) -> dict[str, Any]:
    """Inspect a folder and classify it as a framework or static web project."""
    root = Path(folder).resolve()
    if not root.is_dir():
        raise WorkbenchError(f"Web project folder not found: {folder}")

    package_file = root / "package.json"
    if package_file.is_file():
        try:
            data = json.loads(package_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise WorkbenchError(f"Invalid package.json in {root}: {exc}") from exc
        if not isinstance(data, dict):
            raise WorkbenchError(f"package.json in {root} must contain a JSON object.")
        raw_scripts = data.get("scripts")
        scripts = (
            {str(k): str(v) for k, v in raw_scripts.items() if isinstance(v, str)}
            if isinstance(raw_scripts, dict)
            else {}
        )
        if any(key in scripts for key in ("build", "dev", "preview")):
            framework, candidates = _infer_framework(data, scripts)
            return {
                "mode": "framework",
                "root": str(root),
                "name": str(data.get("name") or root.name),
                "scripts": scripts,
                "framework": framework,
                "output_candidates": candidates,
            }

    if (root / "index.html").is_file():
        return {
            "mode": "static",
            "root": str(root),
            "name": root.name,
            "scripts": {},
            "framework": "static",
            "output_candidates": [],
        }

    raise WorkbenchError(
        f"No web project found in {root}: expected package.json (with build/dev/preview) or index.html."
    )


def _find_built_output(source: Path, candidates: list[str]) -> Path:
    ordered = list(dict.fromkeys([*candidates, *DEFAULT_OUTPUT_DIRS]))
    existing: list[Path] = []
    for name in ordered:
        candidate = source / name
        if candidate.is_dir():
            if any(candidate.iterdir()):
                return candidate
            existing.append(candidate)
    if existing:
        return existing[0]
    raise WorkbenchError(
        "npm run build finished, but no output directory (dist, build, out, .next, public) was found."
    )


def build_web(source: Path, scratch: Path, log: Log | None = None) -> Path:
    """Build a framework web project or stage static web files into scratch."""
    source_root = Path(source).resolve()
    scratch_dir = Path(scratch).resolve()
    info = detect_web_project(source_root)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    emit: Log = log if log is not None else (lambda _text: None)

    ignored = list(IGNORED_COPY_PATTERNS)
    if scratch_dir.is_relative_to(source_root) and scratch_dir != source_root:
        ignored.append(scratch_dir.relative_to(source_root).parts[0])

    if info["mode"] == "framework":
        if "build" not in info["scripts"]:
            raise WorkbenchError(
                f"Web project in {source_root} has no 'build' script in package.json."
            )
        npm = shutil.which("npm.cmd") or shutil.which("npm")
        if not npm:
            raise WorkbenchError("npm was not found on PATH. Install Node.js to build web projects.")
        run([npm, "run", "build"], emit, source_root)
        output_dir = _find_built_output(source_root, info["output_candidates"])
        emit(f"Copying built web output from {output_dir.name} to {scratch_dir}\n")
        shutil.copytree(
            output_dir,
            scratch_dir,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(*ignored),
        )
        return scratch_dir

    emit(f"Staging static web files from {source_root} to {scratch_dir}\n")
    shutil.copytree(
        source_root,
        scratch_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(*ignored),
    )
    return scratch_dir


class _QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass


@contextmanager
def serve_static(folder: Path, port: int = 0):
    """Serve a folder over 127.0.0.1 in a background thread and stop cleanly on exit."""
    root = Path(folder).resolve()
    if not root.is_dir():
        raise WorkbenchError(f"Static folder not found: {folder}")
    handler = partial(_QuietStaticHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield (f"http://127.0.0.1:{server.server_address[1]}/", server)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _latest_web_build(ws_root: Path) -> Path | None:
    builds_dir = ws_root / "builds"
    if not builds_dir.is_dir():
        return None
    candidates = [path for path in builds_dir.glob("build-*") if path.is_dir()]
    if not candidates:
        return None

    def sort_key(path: Path) -> tuple[int, int, float, str]:
        match = re.fullmatch(r"build-(\d+)", path.name)
        if match:
            return (1, int(match.group(1)), path.stat().st_mtime, path.name)
        return (0, 0, path.stat().st_mtime, path.name)

    return max(candidates, key=sort_key).resolve()


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _resolve_preview_source(workspace: Path) -> tuple[Path | None, Path]:
    root = Path(workspace).resolve()
    ws_file = root / "workspace.json"
    if ws_file.is_file():
        try:
            ws_info = json.loads(ws_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise WorkbenchError(f"Invalid workspace.json in {root}: {exc}") from exc
        if not isinstance(ws_info, dict):
            raise WorkbenchError(f"workspace.json in {root} must contain a JSON object.")
        source_raw = str(ws_info.get("source") or "").strip()
        if not source_raw:
            raise WorkbenchError(f"Workspace {root} has no linked source folder.")
        return root, Path(source_raw).resolve()
    return None, root


@contextmanager
def preview(workspace: Path, *, port: int = 0, timeout: float = 15.0):
    """Serve a web workspace or source folder (static or npm preview/dev) and yield its URL."""
    ws_root, source = _resolve_preview_source(workspace)
    info = detect_web_project(source)
    scripts = info.get("scripts") or {}

    script_name = "preview" if "preview" in scripts else ("dev" if "dev" in scripts else None)
    if info["mode"] == "static" or script_name is None:
        target = (_latest_web_build(ws_root) if ws_root is not None else None) or source
        with serve_static(target, port=port) as (url, _server):
            yield url
        return

    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise WorkbenchError("npm was not found on PATH. Install Node.js to preview web projects.")

    chosen_port = int(port) if port and int(port) > 0 else _pick_free_port()
    env = dict(os.environ, PORT=str(chosen_port))
    command = [npm, "run", script_name, "--", "--port", str(chosen_port)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen(
        command,
        cwd=source,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=flags,
    )

    tail: deque[str] = deque(maxlen=50)
    reader: threading.Thread | None = None
    if isinstance(getattr(process, "stdout", None), io.IOBase):
        def _drain() -> None:
            assert process.stdout is not None
            try:
                for line in process.stdout:
                    tail.append(line)
            except OSError:
                pass

        reader = threading.Thread(target=_drain, daemon=True)
        reader.start()

    try:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            code = process.poll()
            if code is not None:
                if reader is not None:
                    reader.join(timeout=1.0)
                detail = "".join(tail).strip()
                suffix = f": {detail}" if detail else ""
                raise WorkbenchError(
                    f"Web preview server ('npm run {script_name}') exited early with code {code}{suffix}"
                )
            try:
                with socket.create_connection(("127.0.0.1", chosen_port), timeout=0.5):
                    break
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise WorkbenchError(
                    f"Timed out after {timeout}s waiting for web preview on 127.0.0.1:{chosen_port}."
                )
            time.sleep(0.1)

        yield f"http://127.0.0.1:{chosen_port}/"
    finally:
        if process.poll() is None:
            process.terminate()
            wait_fn = getattr(process, "wait", None)
            if callable(wait_fn):
                try:
                    wait_fn(timeout=5)
                except subprocess.TimeoutExpired:
                    kill_fn = getattr(process, "kill", None)
                    if callable(kill_fn):
                        kill_fn()
                        try:
                            wait_fn(timeout=5)
                        except subprocess.TimeoutExpired:
                            pass
                except OSError:
                    pass


def _normalize_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def _same_origin(base_url: str, target_url: str) -> bool:
    base = urlsplit(base_url)
    target = urlsplit(target_url)
    return (
        base.scheme.lower() == target.scheme.lower()
        and base.netloc.lower() == target.netloc.lower()
    )


def _load_robots(entry_url: str) -> RobotFileParser:
    parts = urlsplit(entry_url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        request = Request(robots_url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=5) as response:
            body = response.read(MAX_ROBOTS_BYTES).decode("utf-8", errors="replace")
        rp.parse(body.splitlines())
    except HTTPError as exc:
        if exc.code in (401, 403):
            rp.disallow_all = True
        else:
            rp.allow_all = True
    except (URLError, OSError, ValueError):
        rp.allow_all = True
    return rp


def _page_slug(url: str, index: int) -> str:
    path = urlsplit(url).path.strip("/")
    if not path:
        return f"page-{index:02d}-home"
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in path.lower()).strip("-")
    return f"page-{index:02d}-{cleaned[:40] or 'index'}"


def _detect_gate(page: Any, status: int | None, entry_url: str) -> dict[str, str] | None:
    if status in (401, 403):
        return {"url": page.url, "reason": f"HTTP {status} access restriction"}
    if not _same_origin(entry_url, page.url):
        return {"url": page.url, "reason": "Redirected to external origin (possible SSO or login gate)"}
    path_lower = urlsplit(page.url).path.lower()
    if any(token in path_lower for token in ("/login", "/signin", "/sign-in", "/captcha", "/challenge")):
        return {"url": page.url, "reason": f"Login or challenge route detected ({path_lower})"}
    try:
        flags = page.evaluate(_GATE_JS)
    except Exception:
        return None
    if isinstance(flags, dict):
        if flags.get("captcha"):
            return {"url": page.url, "reason": "CAPTCHA or anti-bot challenge detected"}
        if flags.get("login"):
            return {"url": page.url, "reason": "Login wall detected"}
    return None


def crawl(url: str, out: Path, max_pages: int = 25) -> dict[str, Any]:
    """Crawl same-origin pages using Playwright across 3 viewports, respecting robots.txt."""
    sync_playwright = _require_playwright()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise WorkbenchError(f"Crawl URL must be an http or https URL: {url}")

    out_dir = Path(out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    entry = _normalize_url(url)
    robots = _load_robots(entry)

    queue: list[str] = [entry]
    queued = {entry}
    visited: set[str] = set()
    pages: list[dict[str, Any]] = []
    skipped_robots: list[str] = []
    gate_hit: dict[str, str] | None = None

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        try:
            context = browser.new_context(viewport={"width": VIEWPORTS["desktop"][0],
                                                    "height": VIEWPORTS["desktop"][1]})
            page = context.new_page()
            while queue and len(pages) < max_pages:
                current = queue.pop(0)
                if current in visited:
                    continue
                visited.add(current)

                if not robots.can_fetch(USER_AGENT, current):
                    skipped_robots.append(current)
                    continue

                page.set_viewport_size({"width": VIEWPORTS["desktop"][0],
                                        "height": VIEWPORTS["desktop"][1]})
                response = page.goto(current, wait_until="load", timeout=30000)
                status = response.status if response is not None else None
                gate = _detect_gate(page, status, entry)
                if gate is not None:
                    gate_hit = gate
                    break

                slug = _page_slug(page.url, len(pages) + 1)
                extracted = page.evaluate(_EXTRACT_JS) or {}
                screenshots: dict[str, str] = {}
                for device, (width, height) in VIEWPORTS.items():
                    page.set_viewport_size({"width": width, "height": height})
                    shot_path = out_dir / f"{slug}-{device}.png"
                    page.screenshot(path=str(shot_path), full_page=True)
                    screenshots[device] = str(shot_path)

                raw_links = extracted.get("links")
                page_links = [str(link) for link in raw_links] if isinstance(raw_links, list) else []
                pages.append({
                    "url": page.url,
                    "status": status,
                    "title": extracted.get("title", ""),
                    "screenshots": screenshots,
                    "dom_outline": extracted.get("outline", {}),
                    "design_tokens": extracted.get("tokens", {}),
                    "performance": extracted.get("timing", {}),
                    "links": page_links,
                })

                for raw_link in page_links:
                    resolved = urljoin(page.url, raw_link)
                    link_parts = urlsplit(resolved)
                    if link_parts.scheme.lower() not in ("http", "https"):
                        continue
                    if not _same_origin(entry, resolved):
                        continue
                    normalized = _normalize_url(resolved)
                    if normalized not in visited and normalized not in queued:
                        queued.add(normalized)
                        queue.append(normalized)
        finally:
            browser.close()

    report = {
        "url": entry,
        "origin": f"{parts.scheme.lower()}://{parts.netloc.lower()}",
        "pages": pages,
        "gate": gate_hit,
        "skipped_robots": skipped_robots,
    }
    report_path = out_dir / "crawl.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report"] = str(report_path)
    return report


def _resolve_viewport(scenario: dict[str, Any]) -> tuple[int, int]:
    vp = scenario.get("viewport")
    if isinstance(vp, dict) and "width" in vp and "height" in vp:
        return int(vp["width"]), int(vp["height"])
    if isinstance(vp, (list, tuple)) and len(vp) == 2:
        return int(vp[0]), int(vp[1])
    device = str(scenario.get("device") or "desktop").lower()
    return VIEWPORTS.get(device, VIEWPORTS["desktop"])


def _extract_points(step: dict[str, Any]) -> list[tuple[float, float]]:
    raw = step.get("points")
    if raw is None and "start" in step and "end" in step:
        raw = [step["start"], step["end"]]
    if not isinstance(raw, list) or len(raw) < 2:
        raise WorkbenchError("Web stroke step requires at least 2 points.")
    points: list[tuple[float, float]] = []
    for pt in raw:
        if isinstance(pt, dict) and "x" in pt and "y" in pt:
            points.append((float(pt["x"]), float(pt["y"])))
        elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
            points.append((float(pt[0]), float(pt[1])))
        else:
            raise WorkbenchError(f"Invalid stroke point: {pt!r}")
    return points


def _safe_screenshot_path(out_dir: Path, name: str) -> Path:
    stem = Path(name).name or "screenshot"
    if not stem.lower().endswith(".png"):
        stem += ".png"
    target = (out_dir / stem).resolve()
    if not target.is_relative_to(out_dir):
        raise WorkbenchError(f"Invalid screenshot filename: {name}")
    return target


def replay_web(url: str, scenario: dict[str, Any], out: Path, log: Log | None = None) -> dict[str, Any]:
    """Replay a web scenario (wait_ms, tap/click, stroke, screenshot, assert_text) using Playwright."""
    sync_playwright = _require_playwright()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise WorkbenchError(f"Replay URL must be an http or https URL: {url}")

    emit: Log = log if log is not None else (lambda _text: None)
    out_dir = Path(out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    width, height = _resolve_viewport(scenario)
    steps = scenario.get("steps") or []
    screenshots: list[str] = []
    failures: list[dict[str, Any]] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    step_results: list[dict[str, Any]] = []

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        try:
            context = browser.new_context(viewport={"width": width, "height": height})
            page = context.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            emit(f"Opening {url} at {width}x{height}\n")
            page.goto(url, wait_until="load", timeout=30000)

            for index, step in enumerate(steps, 1):
                action = str(step.get("action") or step.get("type") or step.get("op") or "").lower()
                emit(f"Step {index}: {action}\n")
                if action == "wait_ms":
                    ms = int(step.get("ms") if "ms" in step else step.get("duration", 0))
                    page.wait_for_timeout(ms)
                    step_results.append({"step": index, "action": action, "ms": ms, "ok": True})
                elif action in ("tap", "click"):
                    selector = step.get("selector") or step.get("target")
                    text_target = step.get("text")
                    if selector:
                        page.locator(str(selector)).first.click()
                    elif text_target:
                        page.get_by_text(str(text_target)).first.click()
                    elif "x" in step and "y" in step:
                        page.mouse.click(float(step["x"]), float(step["y"]))
                    else:
                        raise WorkbenchError(f"Step {index} ({action}) needs selector, text, or x/y coordinates.")
                    step_results.append({"step": index, "action": action, "ok": True})
                elif action == "stroke":
                    points = _extract_points(step)
                    page.mouse.move(points[0][0], points[0][1])
                    page.mouse.down()
                    for px, py in points[1:]:
                        page.mouse.move(px, py, steps=max(1, int(step.get("steps", 4))))
                    page.mouse.up()
                    step_results.append({"step": index, "action": action, "points": len(points), "ok": True})
                elif action == "screenshot":
                    raw_name = str(step.get("name") or step.get("path") or f"step-{index:02d}")
                    shot_path = _safe_screenshot_path(out_dir, raw_name)
                    page.screenshot(path=str(shot_path), full_page=bool(step.get("full_page", False)))
                    screenshots.append(str(shot_path))
                    step_results.append({"step": index, "action": action, "file": str(shot_path), "ok": True})
                elif action == "assert_text":
                    expected = str(step.get("text") if "text" in step else step.get("expected", ""))
                    if not expected:
                        raise WorkbenchError(f"Step {index} (assert_text) requires non-empty text.")
                    selector = step.get("selector")
                    actual = page.locator(str(selector) if selector else "body").first.inner_text()
                    ok = expected in actual
                    if not ok:
                        failure = {
                            "step": index,
                            "action": action,
                            "expected": expected,
                            "error": f"Expected text {expected!r} not found.",
                        }
                        failures.append(failure)
                        emit(f"Assertion failed at step {index}: {failure['error']}\n")
                    step_results.append({"step": index, "action": action, "expected": expected, "ok": ok})
                else:
                    raise WorkbenchError(f"Unsupported web scenario action: {action!r}")
        finally:
            browser.close()

    return {
        "url": url,
        "viewport": {"width": width, "height": height},
        "passed": not failures and not page_errors,
        "steps": step_results,
        "screenshots": screenshots,
        "failures": failures,
        "console_errors": console_errors,
        "page_errors": page_errors,
    }
