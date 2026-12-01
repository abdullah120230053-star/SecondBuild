"""Project memory: references, scoped preferences, requirements, screen map and decisions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from uuid import uuid4

PROJECT = "project"
PREFERENCES = "preferences.json"
REQUIREMENTS = "requirements.json"
SCREENS = "screens.json"
REFERENCES = "references"
REFERENCE_INDEX = "references.json"
DECISIONS = "decisions.jsonl"
SCOPE = re.compile(r"global|screen:\S.*|device:(?:phone|tablet)|target:(?:android|web)")
ROLES = ("target", "current")
DEVICES = ("phone", "tablet", "desktop")
ORIENTATIONS = ("portrait", "landscape")
RUN_DEVICES = ("emulator", "physical", "browser")
REFERENCE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov", ".pdf"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def clean(text: str) -> str:
    return " ".join(str(text).split())


def slug(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return value[:48].strip("-") or "item"


def project_dir(workspace: Path) -> Path:
    folder = Path(workspace) / PROJECT
    if not (folder / PREFERENCES).is_file():
        raise ValueError(f"No project memory in {workspace}. Run project init first.")
    return folder


def read_list(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a JSON list.")
    return data


def write_list(path: Path, items: list[dict]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def unique_id(items: list[dict], base: str) -> str:
    taken = {item["id"] for item in items}
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    return candidate


def log_decision(folder: Path, action: str, record: dict) -> None:
    line = json.dumps({"time": now(), "action": action, "record": record}, ensure_ascii=False)
    with (folder / DECISIONS).open("a", encoding="utf-8") as journal:
        journal.write(line + "\n")


def init_project(workspace: Path) -> Path:
    workspace = Path(workspace)
    if not workspace.is_dir():
        raise ValueError(f"Workspace folder not found: {workspace}")
    folder = workspace / PROJECT
    (folder / REFERENCES).mkdir(parents=True, exist_ok=True)
    for path in (folder / PREFERENCES, folder / REQUIREMENTS, folder / SCREENS,
                 folder / REFERENCES / REFERENCE_INDEX):
        if not path.exists():
            write_list(path, [])
    (folder / DECISIONS).touch(exist_ok=True)
    return folder


def new_project(parent: Path, name: str, source: Path | None = None) -> Path:
    name = clean(name)
    if not name:
        raise ValueError("A project needs a name.")
    if source is not None:
        source = Path(source).resolve(strict=True)
        if not source.is_dir():
            raise ValueError("The project source must be a folder.")
    root = Path(parent).resolve() / f"{slug(name)}-project-{uuid4().hex[:10]}"
    root.mkdir(parents=True)
    info = {"kind": "project", "project": "", "name": name,
            "source": str(source) if source else "", "rebuildable": False}
    (root / "workspace.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    init_project(root)
    return root


def add_preference(workspace: Path, rule: str, scope: str = "global") -> dict:
    rule = clean(rule)
    scope = clean(scope)
    if not rule:
        raise ValueError("A preference needs rule text.")
    if not SCOPE.fullmatch(scope):
        raise ValueError("Scope must be global, screen:<name>, device:phone|tablet "
                         "or target:android|web.")
    folder = project_dir(workspace)
    items = read_list(folder / PREFERENCES)
    record = {"id": unique_id(items, slug(rule)), "rule": rule, "scope": scope, "added": now()}
    items.append(record)
    write_list(folder / PREFERENCES, items)
    log_decision(folder, "preference", record)
    return record


def applies(scope: str, *, screen=None, device=None, target=None) -> bool:
    kind, _, value = scope.partition(":")
    wanted = {"screen": screen, "device": device, "target": target}.get(kind)
    return wanted is None or value.casefold() == wanted.casefold()


def list_preferences(workspace: Path, *, screen=None, device=None, target=None) -> list[dict]:
    items = read_list(project_dir(workspace) / PREFERENCES)
    return [item for item in items
            if applies(item["scope"], screen=screen, device=device, target=target)]


def require_text(**fields: str) -> dict[str, str]:
    cleaned = {key: clean(value or "") for key, value in fields.items()}
    missing = [key for key, value in cleaned.items() if not value]
    if missing:
        raise ValueError("Missing required text: " + ", ".join(missing) + ".")
    return cleaned


def add_reference(workspace: Path, file: Path, screen: str, role: str,
                  device: str | None = None, orientation: str | None = None,
                  note: str = "") -> dict:
    source = Path(file).resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in REFERENCE_TYPES:
        raise ValueError("References must be image, video or PDF files: "
                         + ", ".join(sorted(REFERENCE_TYPES)))
    if role not in ROLES:
        raise ValueError("Role must be target or current.")
    if device is not None and device not in DEVICES:
        raise ValueError("Device must be phone, tablet or desktop.")
    if orientation is not None and orientation not in ORIENTATIONS:
        raise ValueError("Orientation must be portrait or landscape.")
    screen = require_text(screen=screen)["screen"]
    folder = project_dir(workspace)
    index_path = folder / REFERENCES / REFERENCE_INDEX
    index = read_list(index_path)
    reference_id = unique_id(index, f"{slug(screen)}-{role}")
    destination = folder / REFERENCES / f"{reference_id}{source.suffix.lower()}"
    shutil.copy2(source, destination)
    record = {"id": reference_id, "file": f"{REFERENCES}/{destination.name}", "screen": screen,
              "role": role, "device": device, "orientation": orientation, "note": clean(note),
              "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
              "original": str(source), "added": now()}
    index.append(record)
    write_list(index_path, index)
    log_decision(folder, "reference", record)
    return record


def list_references(workspace: Path, *, screen: str | None = None) -> list[dict]:
    items = read_list(project_dir(workspace) / REFERENCES / REFERENCE_INDEX)
    return [item for item in items
            if screen is None or item["screen"].casefold() == screen.casefold()]


def add_requirement(workspace: Path, screen: str, given: str, when: str, then: str,
                    devices=("emulator",), scenario: str | None = None) -> dict:
    fields = require_text(screen=screen, given=given, when=when, then=then)
    devices = list(dict.fromkeys(devices))
    invalid = [device for device in devices if device not in RUN_DEVICES]
    if invalid or not devices:
        raise ValueError("Devices must be emulator, physical or browser.")
    normalized_scenario = (clean(scenario) or None) if scenario is not None else None
    folder = project_dir(workspace)
    items = read_list(folder / REQUIREMENTS)
    record = {"id": unique_id(items, slug(f"{fields['screen']} {fields['then']}")), **fields,
              "devices": devices, "scenario": normalized_scenario, "status": "not-run", "added": now()}
    items.append(record)
    write_list(folder / REQUIREMENTS, items)
    log_decision(folder, "requirement", record)
    return record


def list_requirements(workspace: Path, *, screen: str | None = None) -> list[dict]:
    items = read_list(project_dir(workspace) / REQUIREMENTS)
    return [item for item in items
            if screen is None or item["screen"].casefold() == screen.casefold()]


def _find_screen(items: list[dict], name: str) -> dict | None:
    return next((item for item in items if item["name"].casefold() == name.casefold()), None)


def upsert_screen(workspace: Path, name: str, controls=(), questions=()) -> dict:
    name = require_text(name=name)["name"]
    folder = project_dir(workspace)
    items = read_list(folder / SCREENS)
    screen = _find_screen(items, name)
    if screen is None:
        screen = {"id": unique_id(items, slug(name)), "name": name,
                  "controls": [], "questions": [], "answered": []}
        items.append(screen)
    for key, values in (("controls", controls), ("questions", questions)):
        for value in map(clean, values):
            if value and value not in screen[key]:
                screen[key].append(value)
    write_list(folder / SCREENS, items)
    log_decision(folder, "screen", screen)
    return screen


def answer_question(workspace: Path, screen: str, question: str, answer: str) -> dict:
    fields = require_text(screen=screen, question=question, answer=answer)
    folder = project_dir(workspace)
    items = read_list(folder / SCREENS)
    record = _find_screen(items, fields["screen"])
    if record is None:
        raise ValueError(f"No screen named {fields['screen']} in the screen map.")
    if fields["question"] not in record["questions"]:
        raise ValueError(f"No open question on {record['name']}: {fields['question']}")
    record["questions"].remove(fields["question"])
    record.setdefault("answered", []).append(
        {"question": fields["question"], "answer": fields["answer"], "time": now()})
    write_list(folder / SCREENS, items)
    log_decision(folder, "answer", {"screen": record["name"], **fields})
    return record


def list_screens(workspace: Path) -> list[dict]:
    return read_list(project_dir(workspace) / SCREENS)


def project_status(workspace: Path) -> dict:
    workspace = Path(workspace).resolve()
    folder = project_dir(workspace)
    info_path = workspace / "workspace.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.is_file() else {}
    preferences = read_list(folder / PREFERENCES)
    requirements = read_list(folder / REQUIREMENTS)
    screens = read_list(folder / SCREENS)
    references = read_list(folder / REFERENCES / REFERENCE_INDEX)
    targets = {item["screen"].casefold() for item in references if item["role"] == "target"}
    builds_dir = workspace / "builds"
    def _build_key(path: Path):
        match = re.fullmatch(r"build-(\d+)", path.name)
        return (1, int(match[1]), path.stat().st_mtime, path.name) if match else (0, 0, path.stat().st_mtime, path.name)

    builds = sorted((path for path in builds_dir.glob("build-*") if path.is_dir()),
                    key=_build_key) if builds_dir.is_dir() else []
    decisions = [line for line in (folder / DECISIONS).read_text(encoding="utf-8").splitlines()
                 if line.strip()]
    return {
        "workspace": str(workspace),
        "kind": info.get("kind"),
        "name": info.get("name") or Path(info.get("input", "")).stem or workspace.name,
        "source": info.get("source") or info.get("input") or "",
        "counts": {"preferences": len(preferences), "requirements": len(requirements),
                   "references": len(references), "screens": len(screens)},
        "screens_without_target_reference": [item["name"] for item in screens
                                             if item["name"].casefold() not in targets],
        "requirements_without_scenario": [item["id"] for item in requirements
                                          if not item.get("scenario")],
        "requirements_by_status": dict(Counter(item.get("status", "not-run")
                                               for item in requirements)),
        "open_questions": [{"screen": item["name"], "question": question}
                           for item in screens for question in item["questions"]],
        "last_decision": json.loads(decisions[-1]) if decisions else None,
        "last_build": str(builds[-1]) if builds else None,
    }
