"""Android scenario validation, ADB replay, crash detection, and workspace test runner."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from uuid import uuid4

import devices
import discovery
import emulators
import project_memory as memory
from workbench import Log, WorkbenchError

ALLOWED_ACTIONS = frozenset({
    "launch",
    "wait_ms",
    "tap",
    "swipe",
    "stroke",
    "rotate",
    "screenshot",
    "assert_text",
})

ROTATIONS: dict[str, str] = {
    "portrait": "0",
    "0": "0",
    "landscape": "1",
    "90": "1",
    "1": "1",
    "reverse_portrait": "2",
    "180": "2",
    "2": "2",
    "reverse_landscape": "3",
    "270": "3",
    "3": "3",
}

SAMPLES_DEVICE_DIR = "/sdcard/Download/SecondBuildSamples"

_LOGCAT_HEADER = re.compile(
    r"^(?:\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+\d+\s+[VDIWEFA]\s+([^\s:]+)\s*:|[VDIWEFA]/([^\s(]+)\(\s*\d+\):)"
)
_PROCESS_RE = re.compile(r"\bProcess:\s*([A-Za-z0-9_.]+)")
_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _to_int(value: Any, label: str) -> int:
    if not _is_number(value):
        raise WorkbenchError(f"Expected numeric {label}, got {value!r}.")
    return int(round(float(value)))


def _normalize_points(raw: Any, *, min_points: int = 2, label: str = "points") -> list[list[int]]:
    if not isinstance(raw, list) or len(raw) < min_points:
        raise WorkbenchError(f"{label} must be a list of at least {min_points} coordinates.")
    result: list[list[int]] = []
    for item in raw:
        if isinstance(item, dict) and "x" in item and "y" in item:
            result.append([_to_int(item["x"], "x"), _to_int(item["y"], "y")])
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            result.append([_to_int(item[0], "x"), _to_int(item[1], "y")])
        else:
            raise WorkbenchError(f"Invalid coordinate in {label}: {item!r}.")
    return result


def _step_action(step: dict[str, Any]) -> str:
    return str(step.get("action") or step.get("type") or step.get("op") or "").strip().lower()


def _swipe_coords(step: dict[str, Any]) -> tuple[int, int, int, int]:
    if all(key in step for key in ("x1", "y1", "x2", "y2")):
        return (
            _to_int(step["x1"], "x1"),
            _to_int(step["y1"], "y1"),
            _to_int(step["x2"], "x2"),
            _to_int(step["y2"], "y2"),
        )
    if "start" in step and "end" in step:
        pts = _normalize_points([step["start"], step["end"]], min_points=2, label="swipe")
        return pts[0][0], pts[0][1], pts[1][0], pts[1][1]
    if "points" in step:
        pts = _normalize_points(step["points"], min_points=2, label="swipe points")
        return pts[0][0], pts[0][1], pts[-1][0], pts[-1][1]
    raise WorkbenchError("swipe step requires x1/y1/x2/y2, start/end, or points.")


def _stroke_points(step: dict[str, Any]) -> list[list[int]]:
    if "points" in step:
        return _normalize_points(step["points"], min_points=2, label="stroke points")
    if "start" in step and "end" in step:
        return _normalize_points([step["start"], step["end"]], min_points=2, label="stroke")
    raise WorkbenchError("stroke step requires points (at least 2 coordinates).")


def _validate_rotation(step: dict[str, Any]) -> str:
    raw = step.get("orientation")
    if raw is None:
        raw = step.get("mode")
    if raw is None:
        raw = step.get("value")
    if raw is None or isinstance(raw, bool):
        raise WorkbenchError("rotate step requires orientation ('portrait', 'landscape', or 'auto').")
    key = str(raw).strip().lower()
    if key != "auto" and key not in ROTATIONS:
        raise WorkbenchError(f"Unsupported rotate orientation: {raw!r}.")
    return key


def validate_scenario(data: Any, *, source: str = "scenario") -> dict[str, Any]:
    """Validate an Android scenario dictionary and return it."""
    if not isinstance(data, dict):
        raise WorkbenchError(f"{source} must be a JSON object.")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise WorkbenchError(f"{source} requires a non-empty 'name' string.")
    screen = data.get("screen")
    if not isinstance(screen, str) or not screen.strip():
        raise WorkbenchError(f"{source} requires a non-empty 'screen' string.")
    steps = data.get("steps")
    if not isinstance(steps, list):
        raise WorkbenchError(f"{source} requires a 'steps' list.")

    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise WorkbenchError(f"{source} step {index} must be an object.")
        action = _step_action(step)
        if action not in ALLOWED_ACTIONS:
            raise WorkbenchError(
                f"{source} step {index}: unsupported action {action!r}; "
                f"expected one of {', '.join(sorted(ALLOWED_ACTIONS))}."
            )
        if action == "launch":
            for field in ("activity", "package"):
                if field in step and step[field] is not None:
                    if not isinstance(step[field], str) or not step[field].strip():
                        raise WorkbenchError(f"{source} step {index}: '{field}' must be a non-empty string.")
        elif action == "wait_ms":
            ms = step.get("ms") if step.get("ms") is not None else step.get("duration")
            if not _is_number(ms) or float(ms) < 0:
                raise WorkbenchError(f"{source} step {index}: wait_ms requires non-negative 'ms'.")
        elif action == "tap":
            if "x" in step or "y" in step:
                _to_int(step.get("x"), "x")
                _to_int(step.get("y"), "y")
            elif not (isinstance(step.get("text"), str) and step["text"].strip()):
                raise WorkbenchError(f"{source} step {index}: tap requires numeric x/y or non-empty text.")
        elif action == "swipe":
            _swipe_coords(step)
            for field in ("duration_ms", "ms", "duration"):
                if field in step and step[field] is not None:
                    if not _is_number(step[field]) or float(step[field]) < 0:
                        raise WorkbenchError(f"{source} step {index}: '{field}' must be non-negative.")
        elif action == "stroke":
            _stroke_points(step)
            for field in ("duration_ms", "ms", "duration"):
                if field in step and step[field] is not None:
                    if not _is_number(step[field]) or float(step[field]) < 0:
                        raise WorkbenchError(f"{source} step {index}: '{field}' must be non-negative.")
        elif action == "rotate":
            _validate_rotation(step)
        elif action == "screenshot":
            raw_name = step.get("name") if step.get("name") is not None else step.get("path")
            if raw_name is not None and (not isinstance(raw_name, str) or not raw_name.strip()):
                raise WorkbenchError(f"{source} step {index}: screenshot name must be a non-empty string.")
        elif action == "assert_text":
            expected = step.get("text") if step.get("text") is not None else step.get("expected")
            if not isinstance(expected, str) or not expected.strip():
                raise WorkbenchError(f"{source} step {index}: assert_text requires non-empty 'text'.")

    return data


def load_scenario(path: Path) -> dict[str, Any]:
    """Load and validate a scenario JSON file from disk."""
    scenario_path = Path(path)
    if not scenario_path.is_file():
        raise WorkbenchError(f"Scenario file not found: {scenario_path}")
    try:
        data = json.loads(scenario_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkbenchError(f"Invalid scenario JSON in {scenario_path}: {exc}") from exc
    return validate_scenario(data, source=scenario_path.name)


def stroke_commands(points: list[list[int]], duration_ms: int = 500) -> list[list[str]]:
    """Build `adb shell input motionevent DOWN/MOVE/UP` argument lists for a multi-point stroke."""
    if not _is_number(duration_ms) or float(duration_ms) < 0:
        raise WorkbenchError(f"Stroke duration_ms must be non-negative, got {duration_ms!r}.")
    normalized = _normalize_points(points, min_points=2, label="points")
    x0, y0 = normalized[0]
    commands: list[list[str]] = [
        ["shell", "input", "motionevent", "DOWN", str(x0), str(y0)],
    ]
    for x, y in normalized[1:]:
        commands.append(["shell", "input", "motionevent", "MOVE", str(x), str(y)])
    x_end, y_end = normalized[-1]
    commands.append(["shell", "input", "motionevent", "UP", str(x_end), str(y_end)])
    return commands


def detect_crashes(logcat_text: str, package: str) -> list[str]:
    """Extract `FATAL EXCEPTION` blocks and `ANR in <package>` lines from logcat text."""
    if not logcat_text:
        return []
    pkg = (package or "").strip()
    anr_pattern = (
        re.compile(rf"\bANR in {re.escape(pkg)}(?:$|\s|\(|/|[:,;])")
        if pkg
        else re.compile(r"\bANR in \S+")
    )
    lines = logcat_text.splitlines()
    crashes: list[str] = []
    index = 0

    while index < len(lines):
        line = lines[index]
        if "FATAL EXCEPTION" in line:
            header = _LOGCAT_HEADER.match(line)
            tag = (header.group(1) or header.group(2) or "").strip() if header else ""
            block = [line]
            cursor = index + 1
            while cursor < len(lines):
                nxt = lines[cursor]
                if not nxt.strip() or "FATAL EXCEPTION" in nxt:
                    break
                nxt_header = _LOGCAT_HEADER.match(nxt)
                if tag:
                    if nxt_header:
                        nxt_tag = (nxt_header.group(1) or nxt_header.group(2) or "").strip()
                        if nxt_tag != tag:
                            break
                elif nxt_header or "ANR in " in nxt:
                    break
                block.append(nxt)
                cursor += 1

            block_text = "\n".join(block)
            include = True
            if pkg and pkg not in block_text:
                proc_match = _PROCESS_RE.search(block_text)
                if proc_match and proc_match.group(1) != pkg:
                    include = False
            if include:
                crashes.append(block_text)
            index = cursor
            continue

        if anr_pattern.search(line):
            crashes.append(line.strip())
        index += 1

    return crashes


def _run_adb(
    adb: Path,
    serial: str,
    args: list[str],
    log: Log,
    *,
    binary: bool = False,
    check: bool = True,
    timeout: int = 120,
) -> subprocess.CompletedProcess:
    cmd = [str(adb), "-s", serial, *args]
    log(f"> {subprocess.list2cmdline(cmd)}\n")
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=not binary,
            encoding=None if binary else "utf-8",
            errors=None if binary else "replace",
            timeout=timeout,
            creationflags=emulators.NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkbenchError(f"adb {' '.join(args[:3])} failed on {serial}: {exc}") from exc

    if not binary:
        suppress_stdout = args[:2] == ["logcat", "-d"] or args[:3] == ["exec-out", "uiautomator", "dump"]
        if result.stdout and not suppress_stdout:
            log(result.stdout)
        if result.stderr:
            log(result.stderr)
    elif result.stderr:
        err_text = (
            result.stderr.decode("utf-8", errors="replace")
            if isinstance(result.stderr, bytes)
            else str(result.stderr)
        )
        log(err_text)

    if check and result.returncode:
        detail = ""
        if result.stderr:
            detail = (
                result.stderr.decode("utf-8", errors="replace")
                if isinstance(result.stderr, bytes)
                else str(result.stderr)
            )
        elif not binary and result.stdout:
            detail = str(result.stdout)
        raise WorkbenchError(
            f"adb {' '.join(args[:3])} failed on {serial}: {detail.strip() or f'exit {result.returncode}'}"
        )
    return result


def _safe_screenshot_path(out_dir: Path, name: str) -> Path:
    stem = Path(name).name or "screenshot"
    if not stem.lower().endswith(".png"):
        stem += ".png"
    target = (out_dir / stem).resolve()
    if not target.is_relative_to(out_dir.resolve()):
        raise WorkbenchError(f"Invalid screenshot filename: {name}")
    return target


def _parse_hierarchy(xml_output: str) -> ET.Element:
    start = xml_output.find("<?xml")
    if start == -1:
        start = xml_output.find("<hierarchy")
    end = xml_output.rfind("</hierarchy>")
    if start == -1 or end == -1:
        raise WorkbenchError(f"Unexpected uiautomator dump output: {xml_output.strip()[:200]}")
    fragment = xml_output[start:end + len("</hierarchy>")]
    try:
        return ET.fromstring(fragment)
    except ET.ParseError as exc:
        raise WorkbenchError(f"Could not parse uiautomator XML: {exc}") from exc


def _hierarchy_texts(root: ET.Element) -> list[str]:
    texts: list[str] = []
    for node in root.iter("node"):
        for attr in ("text", "content-desc"):
            value = node.get(attr)
            if value:
                texts.append(value)
    return texts


def _find_text_center(root: ET.Element, target: str) -> tuple[int, int] | None:
    for node in root.iter("node"):
        text = node.get("text", "")
        desc = node.get("content-desc", "")
        if target in text or target in desc:
            match = _BOUNDS_RE.search(node.get("bounds", ""))
            if match:
                x1, y1, x2, y2 = map(int, match.groups())
                return ((x1 + x2) // 2, (y1 + y2) // 2)
    return None


def _apply_rotation(adb: Path, serial: str, orientation: str, log: Log) -> None:
    key = orientation.strip().lower()
    if key == "auto":
        _run_adb(adb, serial, ["shell", "settings", "put", "system", "accelerometer_rotation", "1"], log)
        return
    rotation_value = ROTATIONS.get(key)
    if rotation_value is None:
        raise WorkbenchError(f"Unsupported rotation value: {orientation!r}")
    _run_adb(adb, serial, ["shell", "settings", "put", "system", "accelerometer_rotation", "0"], log)
    _run_adb(adb, serial, ["shell", "settings", "put", "system", "user_rotation", rotation_value], log)


def replay_android(
    serial: str,
    package: str,
    scenario: dict[str, Any],
    out: Path,
    log: Log = lambda _: None,
    *,
    offline: bool = False,
) -> dict[str, Any]:
    """Replay a validated Android scenario on a device and collect screenshots, assertions, and crashes."""
    serial = (serial or "").strip()
    if not serial:
        raise WorkbenchError("Device serial is required for Android replay.")
    validate_scenario(scenario)
    emit: Log = log if log is not None else (lambda _text: None)
    pkg = str(package or scenario.get("package") or "").strip()

    out_dir = Path(out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    adb = devices.adb_executable()

    _run_adb(adb, serial, ["logcat", "-c"], emit, check=False)

    assertions: list[dict[str, Any]] = []
    screenshots: list[str] = []
    crashes: list[str] = []
    logcat_text = ""

    if offline:
        emit(f"Switching {serial} offline (wifi + data disabled)\n")
        _run_adb(adb, serial, ["shell", "svc", "wifi", "disable"], emit)
        _run_adb(adb, serial, ["shell", "svc", "data", "disable"], emit)

    try:
        for index, step in enumerate(scenario["steps"], 1):
            action = _step_action(step)
            emit(f"Step {index}: {action}\n")
            if action == "launch":
                step_pkg = str(step.get("package") or pkg).strip()
                if not step_pkg:
                    raise WorkbenchError(f"Step {index} (launch) requires an Android package ID.")
                if step.get("clear_data"):
                    _run_adb(adb, serial, ["shell", "pm", "clear", step_pkg], emit)
                elif step.get("cold"):
                    _run_adb(adb, serial, ["shell", "am", "force-stop", step_pkg], emit, check=False)
                activity = step.get("activity")
                if activity:
                    act = str(activity).strip()
                    if "/" in act:
                        component = act
                    elif act.startswith(".") or "." in act:
                        component = f"{step_pkg}/{act}"
                    else:
                        component = f"{step_pkg}/.{act}"
                    _run_adb(adb, serial, ["shell", "am", "start", "-W", "-n", component], emit)
                else:
                    _run_adb(
                        adb,
                        serial,
                        ["shell", "monkey", "-p", step_pkg, "-c", "android.intent.category.LAUNCHER", "1"],
                        emit,
                    )
            elif action == "wait_ms":
                raw_ms = step.get("ms") if step.get("ms") is not None else step.get("duration")
                ms = float(0 if raw_ms is None else raw_ms)
                if ms > 0:
                    time.sleep(ms / 1000.0)
            elif action == "tap":
                if "x" in step and "y" in step:
                    x = _to_int(step["x"], "x")
                    y = _to_int(step["y"], "y")
                else:
                    target_text = str(step["text"])
                    dump_res = _run_adb(adb, serial, ["exec-out", "uiautomator", "dump", "/dev/tty"], emit)
                    root = _parse_hierarchy(dump_res.stdout or "")
                    center = _find_text_center(root, target_text)
                    if center is None:
                        raise WorkbenchError(f"Step {index} (tap): could not find UI element with text {target_text!r}.")
                    x, y = center
                _run_adb(adb, serial, ["shell", "input", "tap", str(x), str(y)], emit)
            elif action == "swipe":
                x1, y1, x2, y2 = _swipe_coords(step)
                raw_dur = step.get("duration_ms")
                if raw_dur is None:
                    raw_dur = step.get("ms")
                if raw_dur is None:
                    raw_dur = step.get("duration")
                duration_ms = 300 if raw_dur is None else _to_int(raw_dur, "duration_ms")
                _run_adb(
                    adb,
                    serial,
                    ["shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms)],
                    emit,
                )
            elif action == "stroke":
                pts = _stroke_points(step)
                raw_dur = step.get("duration_ms")
                if raw_dur is None:
                    raw_dur = step.get("ms")
                if raw_dur is None:
                    raw_dur = step.get("duration")
                duration_ms = 500 if raw_dur is None else _to_int(raw_dur, "duration_ms")
                cmds = stroke_commands(pts, duration_ms=duration_ms)
                interval = (duration_ms / 1000.0) / max(1, len(cmds) - 1) if duration_ms > 0 else 0.0
                for idx_cmd, cmd in enumerate(cmds):
                    _run_adb(adb, serial, cmd, emit)
                    if idx_cmd < len(cmds) - 1 and interval > 0:
                        time.sleep(interval)
            elif action == "rotate":
                _apply_rotation(adb, serial, _validate_rotation(step), emit)
            elif action == "screenshot":
                raw_name = str(step.get("name") or step.get("path") or f"step-{index:02d}")
                shot_path = _safe_screenshot_path(out_dir, raw_name)
                shot_res = _run_adb(adb, serial, ["exec-out", "screencap", "-p"], emit, binary=True)
                raw_bytes = (
                    shot_res.stdout
                    if isinstance(shot_res.stdout, bytes)
                    else str(shot_res.stdout or "").encode("latin-1", errors="replace")
                )
                if not raw_bytes:
                    raise WorkbenchError(f"adb screencap returned empty output for {shot_path.name}.")
                shot_path.write_bytes(raw_bytes)
                screenshots.append(str(shot_path))
            elif action == "assert_text":
                expected = str(step.get("text") if step.get("text") is not None else step.get("expected", ""))
                dump_res = _run_adb(adb, serial, ["exec-out", "uiautomator", "dump", "/dev/tty"], emit)
                root = _parse_hierarchy(dump_res.stdout or "")
                texts = _hierarchy_texts(root)
                matched = [text for text in texts if expected in text]
                ok = bool(matched)
                entry: dict[str, Any] = {
                    "step": index,
                    "expected": expected,
                    "passed": ok,
                }
                if not ok:
                    entry["error"] = f"Expected text {expected!r} not found in UI hierarchy."
                    emit(f"Assertion failed at step {index}: {entry['error']}\n")
                assertions.append(entry)

        logcat_res = _run_adb(adb, serial, ["logcat", "-d"], emit, check=False)
        logcat_text = logcat_res.stdout or ""
        (out_dir / "logcat.txt").write_text(logcat_text, encoding="utf-8", errors="replace")
        crashes = detect_crashes(logcat_text, pkg)
    finally:
        if offline:
            emit(f"Restoring {serial} network connectivity (wifi + data enabled)\n")
            _run_adb(adb, serial, ["shell", "svc", "wifi", "enable"], emit, check=False)
            _run_adb(adb, serial, ["shell", "svc", "data", "enable"], emit, check=False)

    all_assertions_ok = all(item["passed"] for item in assertions)
    return {
        "scenario": scenario["name"],
        "screen": scenario["screen"],
        "serial": serial,
        "package": pkg,
        "offline": offline,
        "passed": all_assertions_ok and not crashes,
        "assertions": assertions,
        "screenshots": screenshots,
        "crashes": crashes,
    }


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _latest_build_dir(ws_root: Path) -> Path:
    builds_dir = ws_root / "builds"
    if not builds_dir.is_dir():
        raise WorkbenchError(f"No builds folder in {ws_root}. Build the workspace first.")
    builds = sorted(
        (path for path in builds_dir.glob("build-*") if path.is_dir()),
        key=lambda path: (path.stat().st_mtime, path.name),
    )
    if not builds:
        raise WorkbenchError(f"No build-* directory found under {builds_dir}.")
    return builds[-1].resolve()


def _manifest_package(manifest_path: Path) -> str:
    if not manifest_path.is_file():
        return ""
    try:
        root = ET.parse(manifest_path).getroot()
        return str(root.get("package") or "").strip()
    except (OSError, ET.ParseError):
        return ""


def _resolve_package(
    ws_root: Path,
    info: dict[str, Any],
    target_build: Path,
    loaded_scenarios: list[tuple[Path, dict[str, Any]]],
) -> str:
    candidates = [
        info.get("package"),
        _read_json_dict(target_build / "build.json").get("package"),
        _read_json_dict(target_build / "build.json").get("applicationId"),
        _read_json_dict(ws_root / "apk-features.json").get("package"),
        _manifest_package(ws_root / "editable" / "AndroidManifest.xml"),
    ]
    disc = _read_json_dict(ws_root / memory.PROJECT / "discovery.json")
    gradle_disc = disc.get("gradle") if isinstance(disc.get("gradle"), dict) else {}
    public_disc = disc.get("public_app") if isinstance(disc.get("public_app"), dict) else {}
    candidates.extend([
        gradle_disc.get("applicationId"),
        gradle_disc.get("namespace"),
        public_disc.get("package"),
    ])

    source_raw = str(info.get("source") or "").strip()
    if source_raw:
        source_path = Path(source_raw)
        if source_path.is_dir():
            if any((source_path / rel).is_file() for rel in ("settings.gradle", "settings.gradle.kts", "app/build.gradle", "app/build.gradle.kts")):
                try:
                    gradle_info = discovery.inspect_gradle_source(source_path)
                    candidates.extend([gradle_info.get("applicationId"), gradle_info.get("namespace")])
                except WorkbenchError:
                    pass
            candidates.append(_manifest_package(source_path / "app" / "src" / "main" / "AndroidManifest.xml"))

    for _, sc in loaded_scenarios:
        candidates.append(sc.get("package"))

    for item in candidates:
        if isinstance(item, str) and item.strip():
            return item.strip()
    raise WorkbenchError(f"Could not determine Android package ID for workspace {ws_root}.")


def _wants_offline(ws_root: Path, explicit_offline: bool) -> bool:
    if explicit_offline:
        return True
    pref_path = ws_root / memory.PROJECT / memory.PREFERENCES
    if not pref_path.is_file():
        return False
    for pref in memory.read_list(pref_path):
        if str(pref.get("scope", "")).casefold() == "global":
            rule = str(pref.get("rule", "")).casefold()
            if "launch offline" in rule or "launch fully offline" in rule or ("launch" in rule and "offline" in rule):
                return True
    return False


def _find_apk(target_build: Path) -> Path | None:
    apks = sorted(path for path in target_build.glob("*.apk") if path.is_file())
    if not apks:
        apks = sorted(path for path in target_build.rglob("*.apk") if path.is_file())
    return apks[0] if apks else None


def _device_form_factor(device: dict[str, str]) -> str:
    model = str(device.get("model") or "").casefold()
    if any(token in model for token in ("tablet", "pad", "pixel_tablet", "gts")):
        return "tablet"
    size = str(device.get("size") or "")
    match = re.fullmatch(r"(\d+)x(\d+)", size)
    if match:
        w, h = int(match[1]), int(match[2])
        min_px = min(w, h)
        density_raw = str(device.get("density") or "").strip()
        if density_raw.isdigit() and int(density_raw) > 0:
            smallest_dp = min_px * 160.0 / int(density_raw)
            if smallest_dp >= 600.0:
                return "tablet"
        elif min_px >= 1200:
            return "tablet"
    return "phone"


def _select_targets(serial: str | None, matrix: bool, log: Log) -> list[dict[str, str | None]]:
    if not matrix:
        if serial:
            label = "emulator" if serial.startswith("emulator-") else "physical"
            return [{"serial": serial, "label": label, "role": None, "orientation": None}]
        connected = devices.list_devices()
        if connected:
            chosen = connected[0]
            return [{"serial": chosen["serial"], "label": chosen["label"], "role": None, "orientation": None}]
        booted_serial = emulators.boot(log=log)
        return [{"serial": booted_serial, "label": "emulator", "role": None, "orientation": None}]

    if serial:
        label = "emulator" if serial.startswith("emulator-") else "physical"
        dev_list = [{"serial": serial, "label": label, "model": "", "size": "", "density": ""}]
    else:
        dev_list = devices.list_devices()
        if not dev_list:
            booted_serial = emulators.boot(log=log)
            dev_list = [{"serial": booted_serial, "label": "emulator", "model": "tablet", "size": "", "density": ""}]

    by_role: dict[str, dict[str, str]] = {}
    for dev in dev_list:
        role = _device_form_factor(dev)
        by_role.setdefault(role, dev)
    selected_devices = [(role, dev) for role, dev in by_role.items()]

    targets: list[dict[str, str | None]] = []
    for role, dev in selected_devices:
        for orientation in ("portrait", "landscape"):
            targets.append({
                "serial": dev["serial"],
                "label": dev["label"],
                "role": role,
                "orientation": orientation,
            })
    return targets


def _push_samples(adb: Path, serial: str, samples_dir: Path, log: Log) -> list[str]:
    if not samples_dir.is_dir():
        return []
    files = sorted(path for path in samples_dir.rglob("*") if path.is_file())
    if not files:
        return []
    _run_adb(adb, serial, ["shell", "mkdir", "-p", SAMPLES_DEVICE_DIR], log)
    pushed: list[str] = []
    for sample_file in files:
        rel = sample_file.relative_to(samples_dir).as_posix()
        remote = f"{SAMPLES_DEVICE_DIR}/{rel}"
        remote_parent = remote.rsplit("/", 1)[0]
        if remote_parent != SAMPLES_DEVICE_DIR:
            _run_adb(adb, serial, ["shell", "mkdir", "-p", remote_parent], log)
        _run_adb(adb, serial, ["push", str(sample_file), remote], log)
        pushed.append(remote)
    return pushed


def _requirement_matches_run(
    req: dict[str, Any],
    run_entry: dict[str, Any],
    scenario_path: Path,
    scenario_data: dict[str, Any],
) -> bool:
    req_id = str(req.get("id") or "")
    linked_ids: set[str] = set()
    for key in ("requirement", "requirement_id"):
        if isinstance(scenario_data.get(key), str) and scenario_data[key].strip():
            linked_ids.add(scenario_data[key].strip())
    if isinstance(scenario_data.get("requirements"), list):
        linked_ids.update(str(item).strip() for item in scenario_data["requirements"] if str(item).strip())
    if req_id and req_id in linked_ids:
        return True

    req_scenario = str(req.get("scenario") or "").strip()
    if not req_scenario:
        return False
    candidates = {
        str(scenario_data.get("name") or "").casefold(),
        scenario_path.name.casefold(),
        scenario_path.stem.casefold(),
        memory.slug(str(scenario_data.get("name") or "")).casefold(),
        memory.slug(scenario_path.stem).casefold(),
    }
    return req_scenario.casefold() in candidates or memory.slug(req_scenario).casefold() in candidates


def _update_requirements(
    ws_root: Path,
    runs: list[dict[str, Any]],
    scenario_lookup: dict[str, tuple[Path, dict[str, Any]]],
) -> list[dict[str, str]]:
    req_path = ws_root / memory.PROJECT / memory.REQUIREMENTS
    if not req_path.is_file():
        return []
    requirements = memory.read_list(req_path)
    updated: list[dict[str, str]] = []
    changed = False

    for req in requirements:
        req_devices = {str(d).casefold() for d in (req.get("devices") or []) if str(d).strip()}
        matching_runs: list[dict[str, Any]] = []
        for run_entry in runs:
            sc_path, sc_data = scenario_lookup[run_entry["scenario_file"]]
            if not _requirement_matches_run(req, run_entry, sc_path, sc_data):
                continue
            if req_devices and str(run_entry["label"]).casefold() not in req_devices:
                continue
            matching_runs.append(run_entry)
        if not matching_runs:
            continue
        new_status = "passed" if all(bool(item["passed"]) for item in matching_runs) else "failed"
        if req.get("status") != new_status:
            req["status"] = new_status
            changed = True
        updated.append({"id": str(req.get("id", "")), "status": new_status})

    if changed:
        memory.write_list(req_path, requirements)
    return updated


def run_workspace(
    workspace: Path,
    *,
    build_dir: Path | None = None,
    serial: str | None = None,
    scenario_name: str | None = None,
    offline: bool = False,
    matrix: bool = False,
    log: Log = lambda _: None,
) -> dict[str, Any]:
    """Run workspace Android scenarios against a build, store evidence/results, and update requirements."""
    ws_root = Path(workspace).resolve()
    info_path = ws_root / "workspace.json"
    if not info_path.is_file():
        raise WorkbenchError(f"Missing workspace.json in {ws_root}.")
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkbenchError(f"Invalid workspace.json in {ws_root}: {exc}") from exc
    if not isinstance(info, dict):
        raise WorkbenchError(f"workspace.json in {ws_root} must contain a JSON object.")

    emit: Log = log if log is not None else (lambda _text: None)
    if build_dir is not None:
        target_build = Path(build_dir).resolve()
        if not target_build.is_dir():
            raise WorkbenchError(f"Build directory not found: {target_build}")
    else:
        target_build = _latest_build_dir(ws_root)

    scenarios_dir = ws_root / memory.PROJECT / "scenarios"
    scenario_files = sorted(scenarios_dir.glob("*.json")) if scenarios_dir.is_dir() else []
    if not scenario_files:
        raise WorkbenchError(f"No scenario files found under {scenarios_dir}.")

    loaded_scenarios: list[tuple[Path, dict[str, Any]]] = [
        (path.resolve(), load_scenario(path)) for path in scenario_files
    ]
    if scenario_name is not None:
        needle = scenario_name.strip().casefold()
        loaded_scenarios = [
            (path, sc)
            for path, sc in loaded_scenarios
            if sc["name"].casefold() == needle or path.stem.casefold() == needle or path.name.casefold() == needle
        ]
        if not loaded_scenarios:
            raise WorkbenchError(f"No matching scenario found for {scenario_name!r}.")

    package = _resolve_package(ws_root, info, target_build, loaded_scenarios)
    effective_offline = _wants_offline(ws_root, offline)
    apk_path = _find_apk(target_build)
    samples_dir = ws_root / memory.PROJECT / "samples"

    targets = _select_targets(serial, matrix, emit)
    adb = devices.adb_executable()

    prepared_serials: set[str] = set()
    samples_pushed: dict[str, list[str]] = {}
    runs: list[dict[str, Any]] = []
    scenario_lookup = {str(path): (path, sc) for path, sc in loaded_scenarios}

    for target in targets:
        dev_serial = str(target["serial"])
        dev_label = str(target["label"])
        role = target["role"]
        orientation = target["orientation"]

        if dev_serial not in prepared_serials:
            if apk_path is not None:
                emit(f"Installing {apk_path.name} on {dev_serial}\n")
                _run_adb(adb, dev_serial, ["install", "-r", str(apk_path)], emit)
            pushed = _push_samples(adb, dev_serial, samples_dir, emit)
            if pushed:
                samples_pushed[dev_serial] = pushed
            prepared_serials.add(dev_serial)

        if orientation:
            _apply_rotation(adb, dev_serial, orientation, emit)
            folder_label = f"{dev_label}-{role}-{orientation}" if role else f"{dev_label}-{orientation}"
        else:
            folder_label = dev_label

        evidence_base = target_build / "evidence" / f"{folder_label}-{dev_serial}"
        evidence_base.mkdir(parents=True, exist_ok=True)

        for sc_path, sc_data in loaded_scenarios:
            sc_out = evidence_base / memory.slug(sc_data["name"])
            result = replay_android(
                dev_serial,
                package,
                sc_data,
                sc_out,
                emit,
                offline=effective_offline,
            )
            runs.append({
                "scenario_file": str(sc_path),
                "label": dev_label,
                "role": role,
                "orientation": orientation,
                "evidence_dir": str(sc_out),
                **result,
            })

    updated_reqs = _update_requirements(ws_root, runs, scenario_lookup)
    report: dict[str, Any] = {
        "workspace": str(ws_root),
        "build": str(target_build),
        "package": package,
        "apk": str(apk_path) if apk_path else None,
        "offline": effective_offline,
        "matrix": matrix,
        "samples_pushed": samples_pushed,
        "passed": bool(runs) and all(bool(item["passed"]) for item in runs),
        "runs": runs,
        "updated_requirements": updated_reqs,
        "time": memory.now(),
    }
    results_path = target_build / "results.json"
    _write_json_atomic(results_path, report)
    report["results_file"] = str(results_path)

    project_folder = ws_root / memory.PROJECT
    if (project_folder / memory.DECISIONS).is_file():
        memory.log_decision(project_folder, "run", {
            "build": target_build.name,
            "passed": report["passed"],
            "scenarios": [item["scenario"] for item in runs],
            "updated_requirements": updated_reqs,
        })

    return report
