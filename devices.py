"""ADB device discovery and property inspection helpers."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import emulators
from workbench import WorkbenchError


def adb_executable() -> Path:
    """Return the path to the Android SDK platform-tools adb.exe executable."""
    return emulators.sdk_tool(emulators.sdk_root(), "platform-tools/adb.exe")


def parse_devices_output(text: str) -> list[dict[str, str]]:
    """Parse `adb devices -l` output into device metadata dictionaries (only `device` state)."""
    items: list[dict[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*") or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state != "device":
            continue
        attrs: dict[str, str] = {}
        for token in parts[2:]:
            key, sep, value = token.partition(":")
            if sep and key:
                attrs[key] = value
        items.append({
            "serial": serial,
            "label": "emulator" if serial.startswith("emulator-") else "physical",
            "product": attrs.get("product", ""),
            "model": attrs.get("model", ""),
            "device": attrs.get("device", ""),
            "transport_id": attrs.get("transport_id", ""),
        })
    return items


def _shell_output(adb: Path, serial: str, *args: str) -> str:
    try:
        result = subprocess.run(
            [str(adb), "-s", serial, "shell", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=emulators.NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode:
        return ""
    return (result.stdout or "").strip()


def _parse_wm_value(text: str, value_pattern: str) -> str:
    if not text:
        return ""
    override = re.search(rf"Override\s+\w+:\s*({value_pattern})", text, re.IGNORECASE)
    if override:
        return override.group(1)
    physical = re.search(rf"Physical\s+\w+:\s*({value_pattern})", text, re.IGNORECASE)
    if physical:
        return physical.group(1)
    match = re.search(rf"({value_pattern})", text)
    return match.group(1) if match else text.strip()


def list_devices() -> list[dict[str, str]]:
    """List connected ADB devices enriched with model, Android version, SDK, screen size, and density."""
    adb = adb_executable()
    try:
        result = subprocess.run(
            [str(adb), "devices", "-l"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=emulators.NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkbenchError(f"Failed to run adb devices -l: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise WorkbenchError(f"adb devices -l failed: {detail or f'exit code {result.returncode}'}")

    enriched: list[dict[str, str]] = []
    for entry in parse_devices_output(result.stdout):
        serial = entry["serial"]
        model = _shell_output(adb, serial, "getprop", "ro.product.model") or entry["model"]
        android = _shell_output(adb, serial, "getprop", "ro.build.version.release")
        sdk = _shell_output(adb, serial, "getprop", "ro.build.version.sdk")
        size_raw = _shell_output(adb, serial, "wm", "size")
        density_raw = _shell_output(adb, serial, "wm", "density")
        enriched.append({
            "serial": serial,
            "label": entry["label"],
            "model": model,
            "android": android,
            "sdk": sdk,
            "size": _parse_wm_value(size_raw, r"\d+x\d+"),
            "density": _parse_wm_value(density_raw, r"\d+"),
        })
    return enriched
