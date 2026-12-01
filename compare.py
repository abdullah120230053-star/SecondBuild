"""Visual comparison, baseline approval, and feature parity reporting."""

from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image, ImageChops, ImageDraw, ImageFont

import project_memory as memory

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
STATUS_BAR_RATIO = 0.04
BASELINE_REGRESSION_THRESHOLD = 2.0
WONT_DO_STATUSES = {"won't do", "wont do", "wont-do", "wont_do", "excluded"}


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _build_sort_key(path: Path) -> tuple[int, int, float, str]:
    match = re.fullmatch(r"build-(\d+)", path.name)
    if match:
        return (1, int(match.group(1)), path.stat().st_mtime, path.name)
    return (0, 0, path.stat().st_mtime, path.name)


def _resolve_build_dir(workspace: Path, build_dir: Path | None = None) -> Path:
    if build_dir is not None:
        resolved = Path(build_dir).resolve()
        if not resolved.is_dir():
            raise FileNotFoundError(f"Build directory not found: {resolved}")
        return resolved
    builds_dir = Path(workspace).resolve() / "builds"
    builds = sorted(
        (path for path in builds_dir.glob("build-*") if path.is_dir()),
        key=_build_sort_key,
    ) if builds_dir.is_dir() else []
    if not builds:
        raise FileNotFoundError(f"No build-* directory found in {builds_dir}")
    return builds[-1]


def _match_rank(path: Path, screen_slug: str, evidence_dir: Path) -> int | None:
    stem_slug = memory.slug(path.stem)
    if stem_slug == screen_slug:
        return 0
    if (
        stem_slug.startswith(f"{screen_slug}-")
        or stem_slug.endswith(f"-{screen_slug}")
        or f"-{screen_slug}-" in stem_slug
    ):
        return 1
    try:
        rel_parts = path.relative_to(evidence_dir).parts[:-1]
    except ValueError:
        rel_parts = ()
    if any(memory.slug(part) == screen_slug for part in rel_parts):
        return 2
    return None


def _find_matching_evidence(
    evidence_files: list[Path],
    screen_slug: str,
    evidence_dir: Path,
    *,
    device: str | None = None,
    orientation: str | None = None,
) -> list[tuple[int, Path]]:
    matches: list[tuple[int, Path]] = []
    for path in evidence_files:
        rank = _match_rank(path, screen_slug, evidence_dir)
        if rank is not None:
            matches.append((rank, path))
    if not matches:
        return []

    best_rank = min(rank for rank, _ in matches)
    filtered = [(rank, path) for rank, path in matches if rank == best_rank]

    if (device or orientation) and len(filtered) > 1:
        tokens = [t.casefold() for t in (device, orientation) if t]
        scoped = [
            item for item in filtered
            if all(tok in str(item[1].relative_to(evidence_dir)).casefold() for tok in tokens)
        ]
        if scoped:
            filtered = scoped
    return filtered


def _make_side_by_side(
    ref_img: Image.Image,
    cand_img: Image.Image,
    score: float,
    dest: Path,
) -> None:
    width, height = ref_img.size
    header_h = 28
    gap = 4
    canvas = Image.new("RGB", (width * 2 + gap, height + header_h), (16, 21, 37))
    canvas.paste(ref_img, (0, header_h))
    canvas.paste(cand_img, (width + gap, header_h))

    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    draw.rectangle([(0, 0), (width * 2 + gap, header_h - 1)], fill=(26, 34, 55))
    draw.line([(width + gap // 2, 0), (width + gap // 2, height + header_h)], fill=(52, 64, 87), width=2)
    draw.text((8, 7), "Reference", fill=(241, 244, 250), font=font)
    draw.text((width + gap + 8, 7), f"Candidate ({score:.2f}% diff)", fill=(241, 244, 250), font=font)
    canvas.save(dest, "PNG")


def compare_images(
    reference: Path,
    candidate: Path,
    out_dir: Path,
    *,
    crop_status_bar: bool = True,
    tolerance: int = 8,
) -> dict[str, Any]:
    """Compare two images pixel-by-pixel and write diff.png and side-by-side.png."""
    ref_path = Path(reference)
    cand_path = Path(candidate)
    output_dir = Path(out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(ref_path) as raw_ref, Image.open(cand_path) as raw_cand:
        ref_img = raw_ref.convert("RGB")
        cand_img = raw_cand.convert("RGB")
        if cand_img.size != ref_img.size:
            cand_img = cand_img.resize(ref_img.size, Image.Resampling.LANCZOS)

        width, height = ref_img.size
        total_pixels = width * height

        diff = ImageChops.difference(ref_img, cand_img)
        r, g, b = diff.split()
        max_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)

        if crop_status_bar and height > 0:
            strip_height = max(1, int(height * STATUS_BAR_RATIO))
            max_diff.paste(0, (0, 0, width, strip_height))

        threshold = max(0, int(tolerance))
        mask = max_diff.point(lambda p: 255 if p > threshold else 0)
        changed_pixels = mask.histogram()[255] if total_pixels else 0
        score = round((changed_pixels / total_pixels) * 100.0, 2) if total_pixels else 0.0

        diff_vis = cand_img.copy()
        red_overlay = Image.new("RGB", (width, height), (255, 0, 0))
        diff_vis.paste(red_overlay, (0, 0), mask)
        diff_path = output_dir / "diff.png"
        diff_vis.save(diff_path, "PNG")

        side_by_side_path = output_dir / "side-by-side.png"
        _make_side_by_side(ref_img, cand_img, score, side_by_side_path)

    return {
        "score": float(score),
        "changed_pixels": int(changed_pixels),
        "total_pixels": int(total_pixels),
        "diff_png": str(diff_path),
        "side_by_side_png": str(side_by_side_path),
    }


def approve_baseline(
    workspace: Path,
    screen: str,
    build_dir: Path | None = None,
) -> dict[str, str]:
    """Promote the latest matching build screenshot for a screen to project/baselines/."""
    ws = Path(workspace).resolve()
    folder = memory.project_dir(ws)
    screen_clean = memory.require_text(screen=screen)["screen"]
    screen_slug = memory.slug(screen_clean)
    resolved_build = _resolve_build_dir(ws, build_dir)
    evidence_dir = resolved_build / "evidence"
    if not evidence_dir.is_dir():
        raise FileNotFoundError(f"Evidence directory not found: {evidence_dir}")

    evidence_files = [
        path for path in evidence_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    matches = _find_matching_evidence(evidence_files, screen_slug, evidence_dir)
    if not matches:
        raise FileNotFoundError(f"No screenshot matching '{screen_clean}' found in {evidence_dir}")

    _, latest = max(matches, key=lambda item: (-item[0], item[1].stat().st_mtime, str(item[1])))
    baselines_dir = folder / "baselines"
    baselines_dir.mkdir(parents=True, exist_ok=True)
    dest = baselines_dir / f"{screen_slug}.png"
    if latest.suffix.lower() == ".png":
        shutil.copy2(latest, dest)
    else:
        with Image.open(latest) as img:
            img.convert("RGB").save(dest, "PNG")

    memory.log_decision(
        folder,
        "baseline",
        {
            "screen": screen_clean,
            "slug": screen_slug,
            "baseline": f"baselines/{dest.name}",
            "source": str(latest),
        },
    )
    return {"screen": screen_clean, "baseline": str(dest)}


def _screen_name_lookup(folder: Path, references: list[dict]) -> dict[str, str]:
    names: dict[str, str] = {}
    for ref in references:
        name = ref.get("screen")
        if name:
            names.setdefault(memory.slug(name), name)
    screens_path = folder / memory.SCREENS
    if screens_path.is_file():
        for screen in memory.read_list(screens_path):
            name = screen.get("name")
            if name:
                names[memory.slug(name)] = name
    return names


def _build_compare_markdown(
    ws: Path,
    resolved_build: Path,
    pairs: list[dict[str, Any]],
    regressions: list[dict[str, Any]],
    threshold: float,
) -> str:
    lines = [
        f"# Visual Comparison: {resolved_build.name}",
        "",
        f"- **Workspace:** `{ws}`",
        f"- **Build:** `{resolved_build}`",
        f"- **Pairs compared:** {len(pairs)}",
        f"- **Baseline regression threshold:** `{threshold:.2f}%`",
        f"- **Regressions detected:** {len(regressions)}",
        "",
        "## Regressions",
        "",
    ]
    if regressions:
        for item in regressions:
            lines.append(
                f"- **REGRESSION** `{item['screen']}` (`{item['slug']}`): "
                f"**{item['score']:.2f}%** diff against approved baseline "
                f"([diff]({Path(item['diff_png']).as_posix()}), "
                f"[side-by-side]({Path(item['side_by_side_png']).as_posix()}))"
            )
    else:
        lines.append("- None.")

    lines.extend(["", "## Comparisons", ""])
    if pairs:
        lines.extend([
            "| Screen | Kind | Score (%) | Changed Pixels | Regression | Diff | Side-by-Side |",
            "| --- | --- | ---: | ---: | --- | --- | --- |",
        ])
        for item in pairs:
            reg_label = "YES" if item["regression"] else "no"
            lines.append(
                f"| {item['screen']} | {item['kind']} | {item['score']:.2f} | "
                f"{item['changed_pixels']}/{item['total_pixels']} | {reg_label} | "
                f"[diff.png]({Path(item['diff_png']).as_posix()}) | "
                f"[side-by-side.png]({Path(item['side_by_side_png']).as_posix()}) |"
            )
    else:
        lines.append("No matching reference/baseline and evidence screenshot pairs found.")

    return "\n".join(lines) + "\n"


def compare_build(
    workspace: Path,
    build_dir: Path | None = None,
    *,
    crop_status_bar: bool = True,
    tolerance: int = 8,
    regression_threshold: float = BASELINE_REGRESSION_THRESHOLD,
) -> dict[str, Any]:
    """Compare target references and approved baselines against a build's evidence screenshots."""
    ws = Path(workspace).resolve()
    folder = memory.project_dir(ws)
    resolved_build = _resolve_build_dir(ws, build_dir)
    evidence_dir = resolved_build / "evidence"
    evidence_images = (
        sorted(
            path for path in evidence_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        if evidence_dir.is_dir()
        else []
    )

    references = memory.list_references(ws)
    names_by_slug = _screen_name_lookup(folder, references)
    compare_dir = resolved_build / "compare"
    compare_dir.mkdir(parents=True, exist_ok=True)

    pairs: list[dict[str, Any]] = []

    def run_pair(
        *,
        screen_name: str,
        screen_slug: str,
        kind: str,
        ref_path: Path,
        ev_path: Path,
        out_label: str,
    ) -> None:
        result = compare_images(
            ref_path,
            ev_path,
            compare_dir / out_label,
            crop_status_bar=crop_status_bar,
            tolerance=tolerance,
        )
        is_regression = kind == "baseline" and result["score"] > regression_threshold
        pairs.append({
            "screen": screen_name,
            "slug": screen_slug,
            "kind": kind,
            "reference": str(ref_path),
            "candidate": str(ev_path),
            "regression": is_regression,
            **result,
        })

    for ref in references:
        if ref.get("role") != "target":
            continue
        rel_file = ref.get("file")
        if not rel_file:
            continue
        ref_path = folder / rel_file
        if not ref_path.is_file() or ref_path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        screen_name = str(ref.get("screen") or ref_path.stem)
        screen_slug = memory.slug(screen_name)
        matched = _find_matching_evidence(
            evidence_images,
            screen_slug,
            evidence_dir,
            device=ref.get("device"),
            orientation=ref.get("orientation"),
        )
        for idx, (_, ev_path) in enumerate(matched, 1):
            label = f"target-{ref.get('id', screen_slug)}" if len(matched) == 1 else f"target-{ref.get('id', screen_slug)}-{idx}"
            run_pair(
                screen_name=screen_name,
                screen_slug=screen_slug,
                kind="target",
                ref_path=ref_path,
                ev_path=ev_path,
                out_label=label,
            )

    baselines_dir = folder / "baselines"
    if baselines_dir.is_dir():
        for baseline_path in sorted(baselines_dir.glob("*.png")):
            screen_slug = memory.slug(baseline_path.stem)
            screen_name = names_by_slug.get(screen_slug, baseline_path.stem)
            matched = _find_matching_evidence(evidence_images, screen_slug, evidence_dir)
            for idx, (_, ev_path) in enumerate(matched, 1):
                label = f"baseline-{screen_slug}" if len(matched) == 1 else f"baseline-{screen_slug}-{idx}"
                run_pair(
                    screen_name=screen_name,
                    screen_slug=screen_slug,
                    kind="baseline",
                    ref_path=baseline_path,
                    ev_path=ev_path,
                    out_label=label,
                )

    regressions = [pair for pair in pairs if pair["regression"]]
    compare_json = compare_dir / "compare.json"
    compare_md = compare_dir / "compare.md"

    payload = {
        "workspace": str(ws),
        "build_dir": str(resolved_build),
        "generated_at": memory.now(),
        "regression_threshold": regression_threshold,
        "pairs": pairs,
        "regressions": regressions,
    }
    _write_text_atomic(compare_json, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    _write_text_atomic(
        compare_md,
        _build_compare_markdown(ws, resolved_build, pairs, regressions, regression_threshold),
    )

    return {
        "compare_md": str(compare_md),
        "compare_json": str(compare_json),
        "pairs": pairs,
        "regressions": regressions,
    }


def _requirement_parity_status(req: dict[str, Any]) -> str:
    if req.get("wont_do"):
        return "won't do"
    raw = str(req.get("status") or "not-run").strip().casefold()
    if raw in {"passed", "done"}:
        return "done"
    if raw in WONT_DO_STATUSES:
        return "won't do"
    if raw == "partial":
        return "partial"
    return "missing"


def _screen_parity_status(screen: dict[str, Any], req_statuses: list[str]) -> str:
    explicit = str(screen.get("status") or "").strip().casefold()
    if explicit in WONT_DO_STATUSES:
        return "won't do"
    if not req_statuses:
        return "done" if explicit in {"passed", "done"} else ("partial" if explicit == "partial" else "missing")
    active = [status for status in req_statuses if status != "won't do"]
    if not active:
        return "won't do"
    if all(status == "done" for status in active):
        return "done"
    if any(status in {"done", "partial"} for status in active):
        return "partial"
    return "missing"


def write_parity(workspace: Path) -> Path:
    """Compute screen/feature and requirement parity from project memory and write project/parity.md."""
    ws = Path(workspace).resolve()
    folder = memory.project_dir(ws)

    screens = memory.read_list(folder / memory.SCREENS)
    requirements = memory.read_list(folder / memory.REQUIREMENTS)
    discovery_path = folder / "discovery.json"
    discovery_data: dict[str, Any] = (
        json.loads(discovery_path.read_text(encoding="utf-8"))
        if discovery_path.is_file()
        else {}
    )

    reqs_by_screen: dict[str, list[dict[str, Any]]] = {}
    req_rows: list[dict[str, str]] = []
    for req in requirements:
        status = _requirement_parity_status(req)
        screen_name = str(req.get("screen") or "General")
        reqs_by_screen.setdefault(screen_name.casefold(), []).append({**req, "_parity": status})
        evidence = str(req.get("scenario") or req.get("evidence") or "-")
        summary = f"Given {req.get('given', '')}; when {req.get('when', '')}; then {req.get('then', '')}"
        req_rows.append({
            "id": str(req.get("id") or ""),
            "screen": screen_name,
            "summary": summary.strip(),
            "status": status,
            "raw_status": str(req.get("status") or "not-run"),
            "evidence": evidence,
        })

    screen_rows: list[dict[str, str]] = []
    seen_screens: set[str] = set()
    for screen in screens:
        name = str(screen.get("name") or "")
        if not name:
            continue
        key = name.casefold()
        seen_screens.add(key)
        matched_reqs = reqs_by_screen.get(key, [])
        status = _screen_parity_status(screen, [item["_parity"] for item in matched_reqs])
        passed_count = sum(1 for item in matched_reqs if item["_parity"] == "done")
        evidence = f"{passed_count}/{len(matched_reqs)} requirements passed" if matched_reqs else "No requirements yet"
        screen_rows.append({"item": name, "source": "screen", "status": status, "evidence": evidence})

    for screen_key, matched_reqs in reqs_by_screen.items():
        if screen_key in seen_screens:
            continue
        seen_screens.add(screen_key)
        name = str(matched_reqs[0].get("screen") or screen_key)
        status = _screen_parity_status({}, [item["_parity"] for item in matched_reqs])
        passed_count = sum(1 for item in matched_reqs if item["_parity"] == "done")
        screen_rows.append({
            "item": name,
            "source": "requirement",
            "status": status,
            "evidence": f"{passed_count}/{len(matched_reqs)} requirements passed",
        })

    for feature in discovery_data.get("features") or []:
        if isinstance(feature, dict):
            name = str(feature.get("name") or feature.get("title") or "").strip()
            explicit = str(feature.get("status") or "").strip().casefold()
        else:
            name = str(feature).strip()
            explicit = ""
        if not name or name.casefold() in seen_screens:
            continue
        seen_screens.add(name.casefold())
        matched_reqs = reqs_by_screen.get(name.casefold(), [])
        status = _screen_parity_status({"status": explicit}, [item["_parity"] for item in matched_reqs])
        screen_rows.append({"item": name, "source": "discovery", "status": status, "evidence": "discovery.json"})

    counts = Counter(row["status"] for row in screen_rows)
    req_counts = Counter(row["status"] for row in req_rows)
    wont_do_key = "won't do"

    lines = [
        f"# Feature Parity: {discovery_data.get('name') or ws.name}",
        "",
        f"- **Screens / Features:** {len(screen_rows)} "
        f"(done: {counts['done']}, partial: {counts['partial']}, "
        f"missing: {counts['missing']}, won't do: {counts[wont_do_key]})",
        f"- **Requirements:** {len(req_rows)} "
        f"(done: {req_counts['done']}, partial: {req_counts['partial']}, "
        f"missing: {req_counts['missing']}, won't do: {req_counts[wont_do_key]})",
        "",
        "## Screens & Features",
        "",
    ]

    if screen_rows:
        lines.extend([
            "| Item | Source | Status | Evidence |",
            "| --- | --- | --- | --- |",
        ])
        for row in screen_rows:
            lines.append(f"| {row['item']} | {row['source']} | {row['status']} | {row['evidence']} |")
    else:
        lines.append("No screens or features recorded yet.")

    lines.extend(["", "## Requirements", ""])
    if req_rows:
        lines.extend([
            "| ID | Screen | Requirement | Status | Evidence |",
            "| --- | --- | --- | --- | --- |",
        ])
        for row in req_rows:
            lines.append(
                f"| `{row['id']}` | {row['screen']} | {row['summary']} | {row['status']} | {row['evidence']} |"
            )
    else:
        lines.append("No requirements recorded yet.")

    gradle_activities = (discovery_data.get("gradle") or {}).get("activities") if isinstance(discovery_data.get("gradle"), dict) else None
    gaps = discovery_data.get("gaps") or []
    if gradle_activities or gaps:
        lines.extend(["", "## Discovery Notes", ""])
        if gradle_activities:
            lines.append("- **Discovered activities:** " + ", ".join(f"`{act}`" for act in gradle_activities))
        for gap in gaps:
            lines.append(f"- **Gap:** {gap}")

    parity_path = folder / "parity.md"
    _write_text_atomic(parity_path, "\n".join(lines) + "\n")
    return parity_path
