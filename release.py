"""Release summary generation for SecondBuild builds."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

import project_memory as memory
from workbench import WorkbenchError

_RUN_DEVICE_LABELS = ("emulator", "physical", "browser")
_BUILD_SIDECARS = frozenset({"build.json", "results.json", "perf.json", "release.md"})


def latest_build_dir(workspace: Path, build_num: int | None = None) -> Path:
    """Resolve builds/build-NNNN or the newest build-* folder under workspace."""
    ws = Path(workspace).resolve()
    builds_root = ws / "builds"
    if build_num is not None:
        number = int(build_num)
        if number < 1:
            raise WorkbenchError("Build number must be a positive integer.")
        padded = builds_root / f"build-{number:04d}"
        if padded.is_dir():
            return padded
        plain = builds_root / f"build-{number}"
        if plain.is_dir():
            return plain
        raise WorkbenchError(f"Build directory not found: {padded}")

    if not builds_root.is_dir():
        raise WorkbenchError(f"No builds directory found in {ws}.")
    candidates = [path for path in builds_root.glob("build-*") if path.is_dir()]
    if not candidates:
        raise WorkbenchError(f"No builds found in {builds_root}.")

    def sort_key(path: Path) -> tuple[int, int, float, str]:
        match = re.fullmatch(r"build-(\d+)", path.name)
        if match:
            return (1, int(match.group(1)), path.stat().st_mtime, path.name)
        return (0, 0, path.stat().st_mtime, path.name)

    return max(candidates, key=sort_key)


def _read_optional_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkbenchError(f"Invalid JSON in {path}: {exc}") from exc


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_artifact(workspace: Path, build_dir: Path, build_info: dict[str, Any] | None) -> Path:
    if isinstance(build_info, dict) and build_info.get("artifact"):
        raw = Path(str(build_info["artifact"]))
        candidates = [raw] if raw.is_absolute() else [build_dir / raw, workspace / raw]
        candidates.append(build_dir / raw.name)
        for candidate in candidates:
            if candidate.exists():
                return candidate.resolve()
        if raw.suffix.lower() == ".apk":
            raise WorkbenchError(f"Build artifact not found: {raw}")

    apks = sorted((path for path in build_dir.glob("*.apk") if path.is_file()), key=lambda p: p.name)
    if apks:
        return apks[0].resolve()
    dist_dir = build_dir / "dist"
    if dist_dir.is_dir():
        return dist_dir.resolve()
    return build_dir.resolve()


def _artifact_sha256(artifact: Path, build_dir: Path) -> tuple[str, str, int]:
    if artifact.is_file():
        return _hash_file(artifact), "file", 1
    if not artifact.is_dir():
        raise WorkbenchError(f"Build artifact not found: {artifact}")

    build_root = build_dir.resolve()
    files = sorted(
        (
            path
            for path in artifact.rglob("*")
            if path.is_file()
            and path.name != ".build.lock"
            and not (path.parent.resolve() == build_root and path.name in _BUILD_SIDECARS)
        ),
        key=lambda path: path.relative_to(artifact).as_posix(),
    )
    digest = hashlib.sha256()
    for path in files:
        rel = path.relative_to(artifact).as_posix()
        file_sha = _hash_file(path)
        digest.update(f"{rel}:{file_sha}\n".encode("utf-8"))
    return digest.hexdigest(), "directory", len(files)


def _normalize_req_status(value: Any) -> str:
    if isinstance(value, bool):
        return "passed" if value else "failed"
    text = str(value or "").strip().lower()
    if text in {"pass", "passed", "ok", "success"}:
        return "passed"
    if text in {"fail", "failed", "error"}:
        return "failed"
    if text == "partial":
        return "partial"
    return "not-run"


def _merge_requirement_statuses(
    requirements: list[dict[str, Any]],
    results_data: Any,
) -> tuple[dict[str, str], dict[str, int]]:
    status_by_id: dict[str, str] = {}
    for req in requirements:
        req_id = req.get("id")
        if req_id:
            status_by_id[str(req_id)] = "not-run"

    def apply_req_node(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                raw_status = value.get("status") if isinstance(value, dict) else value
                if raw_status is None and isinstance(value, dict) and "passed" in value:
                    raw_status = value["passed"]
                status_by_id[str(key)] = _normalize_req_status(raw_status)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, dict) and item.get("id"):
                    raw_status = item.get("status")
                    if raw_status is None and "passed" in item:
                        raw_status = item["passed"]
                    status_by_id[str(item["id"])] = _normalize_req_status(raw_status)

    def inspect_results(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                inspect_results(item)
            return
        if not isinstance(node, dict):
            return
        for key in ("runs", "results"):
            if isinstance(node.get(key), list):
                inspect_results(node[key])
        if "requirements" in node:
            apply_req_node(node["requirements"])
        if "updated_requirements" in node:
            apply_req_node(node["updated_requirements"])
        req_id = node.get("requirement_id") or node.get("req_id")
        if req_id:
            raw_status = node.get("status")
            if raw_status is None and "passed" in node:
                raw_status = node["passed"]
            status_by_id[str(req_id)] = _normalize_req_status(raw_status)

    inspect_results(results_data)

    counts = {"passed": 0, "failed": 0, "partial": 0, "not-run": 0}
    if status_by_id:
        for status in status_by_id.values():
            counts[status] += 1
    elif isinstance(results_data, dict) and isinstance(results_data.get("requirements_by_status"), dict):
        for raw_key, raw_count in results_data["requirements_by_status"].items():
            counts[_normalize_req_status(raw_key)] += int(raw_count)

    return status_by_id, counts


def _collect_devices(results_data: Any, perf_data: Any) -> dict[str, list[str]]:
    by_label: dict[str, list[str]] = {label: [] for label in _RUN_DEVICE_LABELS}

    def add_device(label: str, detail: str) -> None:
        cleaned = detail.strip() or label
        if cleaned not in by_label[label]:
            by_label[label].append(cleaned)

    def inspect_node(node: Any, default_label: str | None = None) -> None:
        if isinstance(node, list):
            for item in node:
                inspect_node(item, default_label=default_label)
            return
        if isinstance(node, str):
            norm = node.strip().lower()
            if norm in by_label:
                add_device(norm, norm)
            return
        if not isinstance(node, dict):
            return

        for key in ("runs", "results"):
            if isinstance(node.get(key), list):
                inspect_node(node[key], default_label=default_label)

        devices_val = node.get("devices")
        if isinstance(devices_val, list):
            inspect_node(devices_val, default_label=default_label)
        elif isinstance(devices_val, dict):
            for key, val in devices_val.items():
                key_lower = str(key).strip().lower()
                inspect_node(val, default_label=key_lower if key_lower in by_label else default_label)

        for label in _RUN_DEVICE_LABELS:
            if label in node:
                val = node[label]
                if isinstance(val, (dict, list)):
                    inspect_node(val, default_label=label)
                elif isinstance(val, str) and val.strip():
                    add_device(label, val.strip())
                elif val is True:
                    add_device(label, label)

        dev_field = node.get("device")
        label: str | None = None
        for candidate in (
            node.get("label"),
            node.get("device_label"),
            node.get("kind"),
            node.get("type"),
            default_label,
        ):
            if isinstance(candidate, str) and candidate.strip().lower() in by_label:
                label = candidate.strip().lower()
                break
        if label is None and isinstance(dev_field, dict):
            for candidate in (dev_field.get("label"), dev_field.get("type"), dev_field.get("kind")):
                if isinstance(candidate, str) and candidate.strip().lower() in by_label:
                    label = candidate.strip().lower()
                    break
        if label is None and isinstance(dev_field, str) and dev_field.strip().lower() in by_label:
            label = dev_field.strip().lower()
        if label is None:
            serial_val = str(
                node.get("serial")
                or (dev_field.get("serial") if isinstance(dev_field, dict) else "")
                or ""
            )
            if serial_val.startswith("emulator-"):
                label = "emulator"
            elif "viewport" in node or "url" in node:
                label = "browser"

        if label is not None:
            src = dev_field if isinstance(dev_field, dict) else node
            parts: list[str] = []
            for key in ("model", "name", "serial", "android", "viewport"):
                val = src.get(key) if isinstance(src, dict) else None
                if val is None:
                    val = node.get(key)
                if val is not None and str(val).strip():
                    if key == "viewport" and isinstance(val, dict) and "width" in val and "height" in val:
                        parts.append(f"{val['width']}x{val['height']}")
                    elif key == "android":
                        parts.append(f"Android {val}")
                    else:
                        parts.append(str(val).strip())
            if not parts and isinstance(dev_field, str) and dev_field.strip().lower() not in by_label:
                parts.append(dev_field.strip())
            if isinstance(node.get("passed"), bool):
                parts.append("passed" if node["passed"] else "failed")
            elif isinstance(node.get("status"), str) and node["status"].strip():
                parts.append(node["status"].strip())
            detail = ", ".join(dict.fromkeys(parts)) if parts else label
            add_device(label, detail)

    inspect_node(results_data)
    inspect_node(perf_data)
    return by_label


def _format_version(build_dir: Path, build_info: dict[str, Any] | None) -> str:
    parts: list[str] = []
    if isinstance(build_info, dict):
        version_name = build_info.get("version_name") or build_info.get("versionName")
        version_code = build_info.get("version_code")
        if version_code is None:
            version_code = build_info.get("versionCode")
        if version_name:
            parts.append(f"versionName {version_name}")
        if version_code is not None:
            parts.append(f"versionCode {version_code}")
        if build_info.get("build") is not None:
            parts.append(f"build #{build_info['build']}")
    if not parts:
        parts.append(build_dir.name)
    return ", ".join(parts)


def _format_perf_lines(perf_data: Any) -> list[str]:
    if perf_data is None:
        return ["- No `perf.json` metrics recorded."]
    if not isinstance(perf_data, dict):
        return [f"- Metrics: `{json.dumps(perf_data, ensure_ascii=False)}`"]
    lines: list[str] = []
    for key, value in perf_data.items():
        if key in {"pen_latency", "penLatency"}:
            continue
        formatted = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        lines.append(f"- **{key}:** {formatted}")
    return lines or ["- No `perf.json` metrics recorded."]


def _write_text_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_release(
    workspace: Path,
    build_dir: Path | None = None,
    *,
    pen_latency: str | None = None,
) -> Path:
    """Write release.md summarizing artifact SHA-256, devices, requirements, and pen latency."""
    ws = Path(workspace).resolve()
    resolved_build_dir = (
        Path(build_dir).resolve() if build_dir is not None else latest_build_dir(ws)
    )
    if not resolved_build_dir.is_dir():
        raise WorkbenchError(f"Build directory not found: {resolved_build_dir}")

    build_info = _read_optional_json(resolved_build_dir / "build.json")
    results_data = _read_optional_json(resolved_build_dir / "results.json")
    perf_data = _read_optional_json(resolved_build_dir / "perf.json")

    try:
        requirements = memory.list_requirements(ws)
        status = memory.project_status(ws)
        project_name = status["name"]
    except ValueError:
        requirements = []
        ws_meta = _read_optional_json(ws / "workspace.json")
        project_name = (ws_meta.get("name") if isinstance(ws_meta, dict) else None) or ws.name

    artifact = _resolve_artifact(ws, resolved_build_dir, build_info if isinstance(build_info, dict) else None)
    sha256, artifact_kind, file_count = _artifact_sha256(artifact, resolved_build_dir)
    devices_by_label = _collect_devices(results_data, perf_data)
    status_by_id, counts = _merge_requirement_statuses(requirements, results_data)
    total_reqs = sum(counts.values())

    version_summary = _format_version(resolved_build_dir, build_info if isinstance(build_info, dict) else None)
    kind_label = build_info.get("kind", "unknown") if isinstance(build_info, dict) else "unknown"
    has_pen_latency = isinstance(pen_latency, str) and bool(pen_latency.strip())
    latency_text = (
        f"Pen latency: {pen_latency.strip()}"
        if has_pen_latency
        else "Pen latency: not measured"
    )

    artifact_detail = (
        f"`{artifact}` (directory, {file_count} file(s))"
        if artifact_kind == "directory"
        else f"`{artifact}`"
    )

    lines: list[str] = [
        f"# Release — {project_name} ({resolved_build_dir.name})",
        "",
        "## Build & Artifact",
        "",
        f"- **Project:** {project_name}",
        f"- **Build folder:** `{resolved_build_dir.name}`",
        f"- **Kind:** `{kind_label}`",
        f"- **Version:** {version_summary}",
        f"- **Artifact:** {artifact_detail}",
        f"- **Artifact SHA-256:** `{sha256}`",
    ]
    if isinstance(build_info, dict):
        if build_info.get("time"):
            lines.append(f"- **Built at:** {build_info['time']}")
        if "forced" in build_info:
            lines.append(f"- **Forced build:** {'yes' if build_info['forced'] else 'no'}")

    lines.extend(["", "## Devices Used", ""])
    for label in _RUN_DEVICE_LABELS:
        entries = devices_by_label[label]
        lines.append(f"- **{label}:** {', '.join(entries) if entries else 'none'}")

    lines.extend([
        "",
        "## Requirements",
        "",
        f"- **total:** {total_reqs}",
        f"- **passed:** {counts['passed']}",
        f"- **failed:** {counts['failed']}",
        f"- **partial:** {counts['partial']}",
        f"- **not-run:** {counts['not-run']}",
    ])
    if requirements:
        lines.append("")
        for req in requirements:
            req_id = str(req.get("id", ""))
            req_status = status_by_id.get(req_id, "not-run")
            lines.append(
                f"- `{req_id}` ({req.get('screen', '')}): **{req_status}** — {req.get('then', '')}"
            )

    lines.extend([
        "",
        "## Performance & Input Latency",
        "",
        f"- {latency_text}",
        *_format_perf_lines(perf_data),
    ])

    gaps: list[str] = []
    for req in requirements:
        req_id = str(req.get("id", ""))
        req_status = status_by_id.get(req_id, "not-run")
        if req_status in {"not-run", "failed", "partial"}:
            gaps.append(
                f"- Requirement `{req_id}` ({req.get('screen', '')}): **{req_status}** — {req.get('then', '')}"
            )
    if not (resolved_build_dir / "compare" / "compare.json").is_file():
        gaps.append("- Visual comparison missing (`compare/compare.json` not found).")
    if perf_data is None:
        gaps.append("- Performance metrics missing (`perf.json` not found).")
    if not has_pen_latency:
        gaps.append("- Pen latency: not measured")

    lines.extend([
        "",
        "## Known Gaps",
        "",
        *(gaps if gaps else ["- None."]),
        "",
    ])

    out_path = resolved_build_dir / "release.md"
    _write_text_atomic(out_path, "\n".join(lines))
    return out_path
