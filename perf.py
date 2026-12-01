"""Android performance measurement and adb output parsers."""

from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
from pathlib import Path
from typing import Callable
from uuid import uuid4

import emulators
import project_memory as memory
from workbench import Log, WorkbenchError

_TOTAL_TIME_RE = re.compile(r"\bTotalTime:\s*(\d+)")
_WAIT_TIME_RE = re.compile(r"\bWaitTime:\s*(\d+)")

_PERCENTILE_RE = {
    "p50_ms": re.compile(r"\b50th\s+percentile:\s*(\d+(?:\.\d+)?)\s*ms\b", re.IGNORECASE),
    "p90_ms": re.compile(r"\b90th\s+percentile:\s*(\d+(?:\.\d+)?)\s*ms\b", re.IGNORECASE),
    "p99_ms": re.compile(r"\b99th\s+percentile:\s*(\d+(?:\.\d+)?)\s*ms\b", re.IGNORECASE),
}
_TOTAL_FRAMES_RE = re.compile(r"\bTotal\s+frames\s+rendered:\s*(\d+)", re.IGNORECASE)
_JANKY_FRAMES_RE = re.compile(r"\bJanky\s+frames:\s*\d+\s*\(\s*([\d.]+)\s*%\s*\)", re.IGNORECASE)

_TOTAL_PSS_RE = re.compile(r"\bTOTAL\s+PSS:\s*(\d+)", re.IGNORECASE)
_TOTAL_MEM_RE = re.compile(r"\bTOTAL:\s*(\d+)", re.IGNORECASE)


def _to_number(raw: str) -> int | float:
    return float(raw) if "." in raw else int(raw)


def parse_am_start(text: str) -> int | None:
    """Extract TotalTime (or fallback WaitTime) in ms from `am start -W` output."""
    match = _TOTAL_TIME_RE.search(text) or _WAIT_TIME_RE.search(text)
    return int(match.group(1)) if match else None


def parse_gfxinfo(text: str) -> dict:
    """Parse frame percentile latencies, jank percentage, and total frames from `dumpsys gfxinfo`."""
    result: dict[str, int | float | None] = {}
    for key, pattern in _PERCENTILE_RE.items():
        match = pattern.search(text)
        result[key] = _to_number(match.group(1)) if match else None

    jank_match = _JANKY_FRAMES_RE.search(text)
    result["jank_pct"] = float(jank_match.group(1)) if jank_match else None

    total_match = _TOTAL_FRAMES_RE.search(text)
    result["total_frames"] = int(total_match.group(1)) if total_match else None
    return result


def parse_meminfo(text: str) -> int | None:
    """Extract TOTAL PSS (or fallback TOTAL) in KB from `dumpsys meminfo` output."""
    match = _TOTAL_PSS_RE.search(text) or _TOTAL_MEM_RE.search(text)
    return int(match.group(1)) if match else None


def _component_name(package: str, activity: str) -> str:
    if "/" in activity:
        return activity
    if activity.startswith(".") or "." in activity:
        return f"{package}/{activity}"
    return f"{package}/.{activity}"


def _run_adb(adb: Path, serial: str, *args: str, log: Log) -> str:
    command = [str(adb), "-s", serial, *args]
    log(f"> {subprocess.list2cmdline(command)}\n")
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=emulators.NO_WINDOW,
    )
    if result.stdout:
        log(result.stdout)
    if result.stderr:
        log(result.stderr)
    if result.returncode:
        action = " ".join(args[:2]) if args else "command"
        raise WorkbenchError(f"adb {action} failed on {serial} (exit {result.returncode}).")
    return result.stdout


def _write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def measure_android(
    serial: str,
    package: str,
    activity: str,
    out: Path,
    log: Log | None,
    *,
    runs: int = 5,
    device_label: str = "emulator",
    scenario_fn: Callable[[], object] | None = None,
) -> dict:
    """Measure Android cold-start latency, frame stats, and memory PSS, writing perf.json."""
    serial = memory.clean(serial)
    package = memory.clean(package)
    activity = memory.clean(activity)
    if not serial:
        raise WorkbenchError("Device serial is required for Android performance measurement.")
    if not package:
        raise WorkbenchError("Package ID is required for Android performance measurement.")
    if not activity:
        raise WorkbenchError("Activity name is required for Android performance measurement.")
    if runs < 1:
        raise WorkbenchError("Startup measurement requires at least 1 run.")

    emit: Log = log if log is not None else (lambda _text: None)
    adb = emulators.sdk_tool(emulators.sdk_root(), "platform-tools/adb.exe")
    component = _component_name(package, activity)

    startup_runs_ms: list[int] = []
    for _ in range(runs):
        _run_adb(adb, serial, "shell", "am", "force-stop", package, log=emit)
        start_out = _run_adb(adb, serial, "shell", "am", "start", "-W", "-n", component, log=emit)
        elapsed = parse_am_start(start_out)
        if elapsed is not None:
            startup_runs_ms.append(elapsed)

    startup_ms: int | float | None = (
        statistics.median(startup_runs_ms) if startup_runs_ms else None
    )

    _run_adb(adb, serial, "shell", "dumpsys", "gfxinfo", package, "reset", log=emit)
    if scenario_fn is not None:
        scenario_fn()

    gfx_out = _run_adb(adb, serial, "shell", "dumpsys", "gfxinfo", package, log=emit)
    frames = parse_gfxinfo(gfx_out)

    mem_out = _run_adb(adb, serial, "shell", "dumpsys", "meminfo", package, log=emit)
    memory_pss_kb = parse_meminfo(mem_out)

    model = _run_adb(adb, serial, "shell", "getprop", "ro.product.model", log=emit).strip()
    sdk_raw = _run_adb(adb, serial, "shell", "getprop", "ro.build.version.sdk", log=emit).strip()
    sdk: int | str | None = int(sdk_raw) if sdk_raw.isdigit() else (sdk_raw or None)

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "device_label": device_label,
        "serial": serial,
        "model": model,
        "sdk": sdk,
        "startup_ms": startup_ms,
        "startup_runs_ms": startup_runs_ms,
        "frames": frames,
        "memory_pss_kb": memory_pss_kb,
        "pen_latency": "not measured",
    }
    _write_json(out_dir / "perf.json", report)
    return report
