"""Interactive interview, gap-question generator, and Full View summary."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import project_memory as memory

INTERVIEW = "interview.json"
FULL_VIEW = "full-view.md"
FULL_VIEW_APPROVED = "full-view.approved.json"

TOPICS = ("purpose", "screens", "look", "feel", "rules", "device", "behavior", "branding", "risk", "done")

FIXED_TOPICS: tuple[dict, ...] = (
    {
        "id": "purpose",
        "topic": "purpose",
        "question": "What is the main purpose, must-haves, nice-to-haves, and non-goals for this build?",
        "options": [
            "Match the reference core workflow first (must-haves only)",
            "Prototype the riskiest interaction end-to-end before expanding",
            "Keep existing features and upgrade layout and reliability",
        ],
        "saves_as": "decision",
    },
    {
        "id": "screens",
        "topic": "screens",
        "question": "Which screens and primary navigation flow must be included in the Screen Map?",
        "options": [
            "Keep all discovered screens and their primary flows",
            "Focus on the home/library and main editor/detail screens first",
            "Add or trim screens from the reference map",
        ],
        "saves_as": "screen",
    },
    {
        "id": "look",
        "topic": "look",
        "question": "What visual style, layout density, palette, and typography should the UI follow?",
        "options": [
            "Match the target reference layout, spacing, and palette closely",
            "Clean modern light/dark system theme with generous spacing",
            "Compact productivity layout with high-contrast toolbars",
        ],
        "saves_as": "pref",
    },
    {
        "id": "feel",
        "topic": "feel",
        "question": "How should scrolling, transitions, touch/stylus input, and feedback feel?",
        "options": [
            "Immediate, crisp response with subtle transitions and zero input lag",
            "Smooth spring-like animations and tactile state feedback",
            "Minimal motion for maximum speed and battery life",
        ],
        "saves_as": "pref",
    },
    {
        "id": "rules",
        "topic": "rules",
        "question": "Are there any global rules or constraints that apply across all screens (or 'none')?",
        "options": [
            "Work offline by default with no unexpected state resets",
            "Preserve existing user data, licensing, and settings",
            "none",
        ],
        "saves_as": "pref",
    },
    {
        "id": "device",
        "topic": "device",
        "question": "Which target devices and orientations must be supported and tested?",
        "options": [
            "Tablet landscape (emulator + physical) and phone portrait",
            "Android emulator and physical device",
            "Desktop and mobile web browsers (1440 / 834 / 390)",
        ],
        "saves_as": "decision",
    },
    {
        "id": "behavior",
        "topic": "behavior",
        "question": "What critical user behaviors, edge cases, and offline states must work reliably?",
        "options": [
            "Persist user work on every action and survive app restarts",
            "Handle empty, slow, and offline states gracefully without crashes",
            "Match all reference gestures, shortcuts, and menu actions",
        ],
        "saves_as": "decision",
    },
    {
        "id": "branding",
        "topic": "branding",
        "question": "What app name, icon direction, tone, and branding details should appear?",
        "options": [
            "Use the project name with a clean custom icon and neutral copy",
            "Keep the existing source project branding and naming",
            "Minimal utility branding focused on content",
        ],
        "saves_as": "pref",
    },
    {
        "id": "risk",
        "topic": "risk",
        "question": "What is the riskiest or hardest interaction to build and verify first?",
        "options": [
            "Canvas / gesture / real-time input responsiveness",
            "Navigation state and data persistence across screen switches",
            "Layout parity across screen sizes and orientations",
        ],
        "saves_as": "decision",
    },
    {
        "id": "done",
        "topic": "done",
        "question": "What concrete criteria prove this build is complete and ready?",
        "options": [
            "All testable requirements pass on target devices with zero crashes",
            "Screen parity matches target references and core flows pass smoke tests",
            "Build installs cleanly, meets performance targets, and passes review",
        ],
        "saves_as": "decision",
    },
)

FIXED_BY_ID: dict[str, dict] = {item["id"]: item for item in FIXED_TOPICS}

_DECISION_LABELS: tuple[tuple[str, str], ...] = (
    ("purpose", "Purpose / Scope"),
    ("screens", "Screens & Flow"),
    ("look", "Visual Look"),
    ("feel", "Interaction Feel"),
    ("rules", "Global Rules"),
    ("device", "Target Devices"),
    ("behavior", "Core Behavior"),
    ("branding", "Branding"),
    ("risk", "Riskiest Interaction"),
    ("done", "Done Criteria"),
)


def _read_dict(path: Path) -> dict:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object.")
    return data


def _write_text(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _write_dict(path: Path, data: dict) -> None:
    _write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _copy_question(item: dict) -> dict:
    return {**item, "options": list(item["options"])}


def _taken_screen_indices(answers: dict) -> dict[str, set[int]]:
    taken: dict[str, set[int]] = {}
    prefix = "screen_question:"
    for qid in answers:
        if qid.startswith(prefix):
            screen_part, sep, idx_part = qid[len(prefix):].rpartition(":")
            if sep and idx_part.isdigit():
                taken.setdefault(screen_part.casefold(), set()).add(int(idx_part))
    return taken


def _read_optional_dict(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _discovery_questions(folder: Path, answers: dict, status: dict) -> list[dict]:
    disc = _read_optional_dict(folder / "discovery.json")
    if not disc:
        return []
    extra: list[dict] = []

    search_results = disc.get("search_results")
    public_app = disc.get("public_app")
    matched_online = isinstance(public_app, dict) and public_app.get("state") == "matched"
    if isinstance(search_results, list) and not matched_online and "confirm_package" not in answers:
        candidates = [item for item in search_results if isinstance(item, dict) and item.get("package")]
        if len(candidates) > 1:
            options = [
                f"{item['package']} ({item['title']})" if item.get("title") else str(item["package"])
                for item in candidates[:5]
            ]
            options.append("None of these / I will supply a package ID or APK")
            extra.append({
                "id": "confirm_package",
                "topic": "purpose",
                "question": "Which Google Play package ID matches the target app you want to reference?",
                "options": options,
                "saves_as": "decision",
            })

    crawl = disc.get("crawl")
    gate = crawl.get("gate") if isinstance(crawl, dict) else None
    if gate and "crawl_gate" not in answers:
        if isinstance(gate, dict):
            reason = str(gate.get("reason") or "access restriction")
            gate_url = str(gate.get("url") or crawl.get("url") or "the target website")
        else:
            reason = str(gate)
            gate_url = str(crawl.get("url") or "the target website")
        extra.append({
            "id": "crawl_gate",
            "topic": "screens",
            "question": (
                f"Website crawl stopped at a gate ({reason}) on {gate_url}. "
                "How should gated screens be covered?"
            ),
            "options": [
                "Attach target screenshots with ref add for gated screens",
                "Focus on crawled public pages and mark gated screens out of scope",
                "Supply local HTML or design exports for gated screens",
            ],
            "saves_as": "decision",
        })

    local_projects = disc.get("local_projects")
    if isinstance(local_projects, list) and len(local_projects) > 1 and not status.get("source") and "confirm_local_project" not in answers:
        options = [str(p) for p in local_projects[:5]] + ["Create a new project folder instead"]
        extra.append({
            "id": "confirm_local_project",
            "topic": "purpose",
            "question": "Multiple local project folders matched; which source folder should be linked?",
            "options": options,
            "saves_as": "decision",
        })
    elif not status.get("source") and "link_source" not in answers:
        disc_gaps = disc.get("gaps") or []
        if any("source" in str(g).lower() for g in disc_gaps):
            extra.append({
                "id": "link_source",
                "topic": "purpose",
                "question": "No editable local source folder is linked yet. How should source code be set up?",
                "options": [
                    "Create a new project source folder under the workspace",
                    "I will link an existing source folder later",
                    "Inspection / reference analysis only",
                ],
                "saves_as": "decision",
            })

    return extra


def questions(workspace: Path) -> list[dict]:
    workspace = Path(workspace)
    folder = memory.project_dir(workspace)
    answers = _read_dict(folder / INTERVIEW)
    status = memory.project_status(workspace)
    requirements = {item["id"]: item for item in memory.list_requirements(workspace)}

    result: list[dict] = [
        _copy_question(item)
        for item in FIXED_TOPICS
        if item["id"] not in answers
    ]
    result.extend(_discovery_questions(folder, answers, status))

    taken_indices = _taken_screen_indices(answers)
    next_idx: dict[str, int] = {}
    for item in status["open_questions"]:
        screen_name = item["screen"]
        key = screen_name.casefold()
        used = taken_indices.get(key, set())
        idx = next_idx.get(key, 0)
        while idx in used:
            idx += 1
        next_idx[key] = idx + 1
        result.append({
            "id": f"screen_question:{screen_name}:{idx}",
            "topic": "screens",
            "screen": screen_name,
            "question": item["question"],
            "options": [
                "Match the target reference behavior",
                "Keep the simpler default behavior",
                "Make it configurable in settings",
            ],
            "saves_as": "screen",
        })

    for screen_name in status["screens_without_target_reference"]:
        qid = f"missing_ref:{screen_name}"
        if qid not in answers:
            result.append({
                "id": qid,
                "topic": "look",
                "screen": screen_name,
                "question": f"What target visual reference should guide the '{screen_name}' screen?",
                "options": [
                    "I will attach a target screenshot with ref add",
                    "Reuse the primary screen's visual style",
                    "No screenshot needed; build from description",
                ],
                "saves_as": "decision",
            })

    for req_id in status["requirements_without_scenario"]:
        qid = f"missing_scenario:{req_id}"
        if qid not in answers:
            req = requirements.get(req_id)
            detail = f" ({req['screen']}: {req['then']})" if req else ""
            result.append({
                "id": qid,
                "topic": "behavior",
                "requirement": req_id,
                "question": f"How should requirement '{req_id}'{detail} be verified in a scenario?",
                "options": [
                    "Create an automated scenario script",
                    "Verify manually on the target emulator or browser",
                    "Defer scenario until the prototype runs",
                ],
                "saves_as": "decision",
            })

    return result


def next_question(workspace: Path) -> dict | None:
    pending = questions(workspace)
    return pending[0] if pending else None


def _resolve_screen_question(workspace: Path, question_id: str,
                             pending_by_id: dict[str, dict]) -> tuple[str, str]:
    if question_id in pending_by_id:
        item = pending_by_id[question_id]
        return item["screen"], item["question"]

    rest = question_id[len("screen_question:"):]
    screens = sorted(memory.list_screens(workspace),
                     key=lambda s: len(s["name"]), reverse=True)
    matched_screen = next(
        (s for s in screens if rest.casefold().startswith(s["name"].casefold() + ":")),
        None,
    )
    if matched_screen is not None:
        screen_name = matched_screen["name"]
        tail = rest[len(screen_name) + 1:]
        open_qs = matched_screen.get("questions", [])
        if tail not in open_qs and tail.isdigit():
            idx = int(tail)
            if 0 <= idx < len(open_qs):
                return screen_name, open_qs[idx]
        return screen_name, tail

    screen_name, sep, tail = rest.partition(":")
    if not sep or not screen_name or not tail:
        raise ValueError(f"Invalid screen question id: {question_id}")
    return screen_name, tail


def _extract_screen_names(answer_text: str) -> list[str]:
    cleaned = memory.clean(answer_text)
    if not cleaned or cleaned.casefold() in {"none", "skip"}:
        return []
    screens_options = FIXED_BY_ID.get("screens", {}).get("options", ())
    if cleaned in screens_options or cleaned.casefold().startswith("answer for "):
        return []
    parts = re.split(r"\s*(?:,|;|\n|->|→|\|)\s*", cleaned)
    names: list[str] = []
    for raw in parts:
        part = memory.clean(raw).rstrip(".")
        if part.casefold().startswith("and "):
            part = memory.clean(part[4:])
        if not part or part.casefold() in {"none", "skip"}:
            continue
        if part.endswith(("?", "!")) or len(part) > 48 or len(part.split()) > 4:
            continue
        if part not in names:
            names.append(part)
    return names


def record_answer(workspace: Path, question_id: str, answer: str) -> dict:
    workspace = Path(workspace)
    folder = memory.project_dir(workspace)
    fields = memory.require_text(question_id=question_id, answer=answer)
    qid = fields["question_id"]
    answer_text = fields["answer"]

    pending_by_id = {item["id"]: item for item in questions(workspace)}

    if qid.startswith("screen_question:"):
        screen_name, raw_question = _resolve_screen_question(workspace, qid, pending_by_id)
        memory.answer_question(workspace, screen_name, raw_question, answer_text)
        topic = "screens"
        question_text = raw_question
    else:
        item = FIXED_BY_ID.get(qid) or pending_by_id.get(qid)
        if item is not None:
            topic = item["topic"]
            question_text = item["question"]
            saves_as = item.get("saves_as", "decision")
            scope = item.get("scope", "global")
        elif qid == "confirm_package":
            topic = "purpose"
            question_text = "Which Google Play package ID matches the target app you want to reference?"
            saves_as = "decision"
            scope = "global"
        elif qid == "crawl_gate":
            topic = "screens"
            question_text = "How should gated screens from the website crawl be covered?"
            saves_as = "decision"
            scope = "global"
        elif qid == "confirm_local_project":
            topic = "purpose"
            question_text = "Which local project source folder should be linked?"
            saves_as = "decision"
            scope = "global"
        elif qid == "link_source":
            topic = "purpose"
            question_text = "No editable local source folder is linked yet. How should source code be set up?"
            saves_as = "decision"
            scope = "global"
        elif qid.startswith("missing_ref:"):
            screen_name = qid[len("missing_ref:"):]
            topic = "look"
            question_text = f"What target visual reference should guide the '{screen_name}' screen?"
            saves_as = "decision"
            scope = "global"
        elif qid.startswith("missing_scenario:"):
            req_id = qid[len("missing_scenario:"):]
            topic = "behavior"
            question_text = f"How should requirement '{req_id}' be verified in a scenario?"
            saves_as = "decision"
            scope = "global"
        else:
            topic = qid
            question_text = qid
            saves_as = "decision"
            scope = "global"

        if saves_as == "pref" and answer_text.casefold() not in {"none", "skip"}:
            memory.add_preference(workspace, answer_text, scope=scope)
        elif saves_as == "screen":
            for sname in _extract_screen_names(answer_text):
                memory.upsert_screen(workspace, sname)

    answers = _read_dict(folder / INTERVIEW)
    record = {
        "id": qid,
        "topic": topic,
        "question": question_text,
        "answer": answer_text,
        "time": memory.now(),
    }
    answers[qid] = record
    _write_dict(folder / INTERVIEW, answers)
    memory.log_decision(folder, "interview", record)
    return record


def is_approved(workspace: Path) -> bool:
    path = memory.project_dir(workspace) / FULL_VIEW_APPROVED
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("approved") is True


_WONT_DO_STATUSES = frozenset({"won't do", "wont do", "wont-do", "wont_do", "excluded"})
_RISK_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into",
    "across", "before", "after", "first", "most", "screen", "screens", "app",
})


def _format_ref_entry(ref: dict) -> str:
    file_rel = str(ref.get("file") or "")
    if not file_rel:
        return "(unknown)"
    meta = [str(ref[k]) for k in ("device", "orientation") if ref.get(k)]
    suffix = f" ({', '.join(meta)})" if meta else ""
    safe_target = file_rel.replace(" ", "%20")
    return f"[{file_rel}]({safe_target}){suffix}"


def _matching_risk_scenarios(folder: Path, risk_answer: str) -> list[tuple[Path, str]]:
    scenarios_dir = folder / "scenarios"
    if not scenarios_dir.is_dir():
        return []
    files = sorted(scenarios_dir.glob("*.json"), key=lambda p: p.name.casefold())
    if not files:
        return []
    risk_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", (risk_answer or "").casefold())
        if tok not in _RISK_STOPWORDS
    }
    all_entries: list[tuple[Path, str]] = []
    matched: list[tuple[Path, str]] = []
    for path in files:
        data = _read_optional_dict(path)
        label = str(data.get("name") or path.stem)
        all_entries.append((path, label))
        tags = " ".join(str(t) for t in (data.get("tags") or [])) if isinstance(data.get("tags"), list) else ""
        haystack = f"{path.stem} {label} {data.get('screen', '')} {data.get('description', '')} {tags}".casefold()
        if data.get("risk") is True or "risk" in path.stem.casefold() or any(tok in haystack for tok in risk_tokens):
            matched.append((path, label))
    return matched if matched else all_entries


def write_full_view(workspace: Path) -> Path:
    workspace = Path(workspace)
    folder = memory.project_dir(workspace)
    status = memory.project_status(workspace)
    screens = memory.list_screens(workspace)
    references = memory.list_references(workspace)
    preferences = memory.list_preferences(workspace)
    requirements = memory.list_requirements(workspace)
    answers = _read_dict(folder / INTERVIEW)
    disc = _read_optional_dict(folder / "discovery.json")
    approved = is_approved(workspace)
    approval_data = _read_dict(folder / FULL_VIEW_APPROVED) if approved else {}
    approval_label = "APPROVED" if approved else "PENDING APPROVAL"

    target_refs_by_screen: dict[str, list[str]] = {}
    current_refs_by_screen: dict[str, list[str]] = {}
    for ref in references:
        screen_key = str(ref.get("screen") or "").casefold()
        entry = _format_ref_entry(ref)
        if ref.get("role") == "target":
            target_refs_by_screen.setdefault(screen_key, []).append(entry)
        elif ref.get("role") == "current":
            current_refs_by_screen.setdefault(screen_key, []).append(entry)

    known_screen_keys = {screen["name"].casefold() for screen in screens}
    unmapped_refs = [
        ref for ref in references
        if str(ref.get("screen") or "").casefold() not in known_screen_keys
    ]

    lines: list[str] = [
        f"# Full View — {status['name']}",
        "",
        f"- **Project:** {status['name']}",
        f"- **Source:** {status['source'] or '(none)'}",
        f"- **Approval Status:** {approval_label}",
        "",
        "## Screen Map",
        "",
    ]

    if not screens:
        lines.append("_No screens recorded yet._")
        if unmapped_refs:
            lines.append("- **Unmapped references:** " + ", ".join(
                f"{ref.get('screen', 'Screen')} ({ref.get('role', 'target')}): {_format_ref_entry(ref)}"
                for ref in unmapped_refs
            ))
        lines.append("")
    else:
        for screen in screens:
            key = screen["name"].casefold()
            lines.append(f"### {screen['name']}")
            target_refs = target_refs_by_screen.get(key, [])
            current_refs = current_refs_by_screen.get(key, [])
            lines.append(f"- **Target reference:** {', '.join(target_refs) if target_refs else 'Missing'}")
            lines.append(f"- **Current reference:** {', '.join(current_refs) if current_refs else 'None'}")

            controls = screen.get("controls", [])
            if controls:
                lines.append("- **Controls:**")
                for control in controls:
                    lines.append(f"  - {control}")
            else:
                lines.append("- **Controls:** (none)")

            answered = screen.get("answered", [])
            if answered:
                lines.append("- **Answered questions:**")
                for item in answered:
                    lines.append(f"  - {item['question']} — {item['answer']}")
            else:
                lines.append("- **Answered questions:** (none)")

            open_qs = screen.get("questions", [])
            if open_qs:
                lines.append("- **Open questions:**")
                for question in open_qs:
                    lines.append(f"  - {question}")
            else:
                lines.append("- **Open questions:** (none)")
            lines.append("")
        if unmapped_refs:
            lines.append("- **Additional reference screenshots:** " + ", ".join(
                f"{ref.get('screen', 'Screen')} ({ref.get('role', 'target')}): {_format_ref_entry(ref)}"
                for ref in unmapped_refs
            ))
            lines.append("")

    purpose_answer = answers["purpose"]["answer"] if "purpose" in answers else "_Not answered_"
    must_items: list[str] = []
    nice_items: list[str] = []
    wont_items: list[str] = []
    for feat in (disc.get("features") or []):
        if isinstance(feat, dict):
            fname = str(feat.get("name") or feat.get("title") or "").strip()
            fstatus = str(feat.get("status") or "").strip().casefold()
            fprio = str(feat.get("priority") or feat.get("tier") or "").strip().casefold()
        else:
            fname = str(feat).strip()
            fstatus = ""
            fprio = ""
        if not fname:
            continue
        if fstatus in _WONT_DO_STATUSES or fprio in _WONT_DO_STATUSES:
            wont_items.append(fname)
        elif fstatus == "nice" or fprio in {"nice", "nice-to-have", "nice_to_have"}:
            nice_items.append(fname)
        else:
            must_items.append(fname)
    for screen in screens:
        sname = str(screen.get("name") or "").strip()
        sstatus = str(screen.get("status") or "").strip().casefold()
        if sname and sstatus in _WONT_DO_STATUSES and sname not in wont_items:
            wont_items.append(f"Screen: {sname}")
    for req in requirements:
        rlabel = f"`{req['id']}` ({req['screen']}: {req['then']})"
        rstatus = str(req.get("status") or "").strip().casefold()
        rprio = str(req.get("priority") or "").strip().casefold()
        if req.get("wont_do") or rstatus in _WONT_DO_STATUSES:
            wont_items.append(rlabel)
        elif rprio in {"nice", "nice-to-have", "nice_to_have"}:
            nice_items.append(rlabel)
        else:
            must_items.append(rlabel)

    lines.extend([
        "## Feature Scope (Must / Nice / Won't Do)",
        "",
        f"- **Purpose / Scope:** {purpose_answer}",
        f"- **Must-Have:** {', '.join(must_items) if must_items else '_Captured in Purpose / Screen Map_'}",
        f"- **Nice-to-Have:** {', '.join(nice_items) if nice_items else '_None specified yet_'}",
        f"- **Won't Do:** {', '.join(wont_items) if wont_items else '_None specified_'}",
        "",
    ])

    lines.extend(["## Scoped Preferences", ""])
    if not preferences:
        lines.append("_No preferences recorded yet._")
    else:
        for pref in preferences:
            lines.append(f"- `[{pref['scope']}]` {pref['rule']}")
    lines.append("")

    lines.extend(["## Testable Requirements", ""])
    if not requirements:
        lines.append("_No requirements recorded yet._")
    else:
        for req in requirements:
            devices = ", ".join(req.get("devices", []))
            scenario = req.get("scenario") or "none"
            lines.append(
                f"- **`{req['id']}`** ({req['screen']} | devices: {devices} | "
                f"status: {req.get('status', 'not-run')} | scenario: {scenario}): "
                f"Given {req['given']}, when {req['when']}, then {req['then']}."
            )
    lines.append("")

    risk_answer = answers["risk"]["answer"] if "risk" in answers else "_Not answered_"
    matched_scenarios = _matching_risk_scenarios(folder, answers["risk"]["answer"] if "risk" in answers else "")
    lines.extend([
        "## Riskiest Interaction & Replay Scenario",
        "",
        f"- **Riskiest interaction:** {risk_answer}",
    ])
    if matched_scenarios:
        for sc_path, sc_label in matched_scenarios:
            rel_sc = f"scenarios/{sc_path.name}"
            lines.append(f"- **Replay scenario:** [{rel_sc}]({rel_sc}) (`{sc_label}`)")
    else:
        lines.append("- **Replay scenario:** _No `.json` scenario files in `project/scenarios/` yet._")
    lines.append("")

    device_answer = answers["device"]["answer"] if "device" in answers else "_Not answered_"
    runner_devices = list(dict.fromkeys(
        str(d) for req in requirements for d in (req.get("devices") or []) if str(d).strip()
    ))
    ref_profiles = list(dict.fromkeys(
        f"{ref['device']} ({ref['orientation']})" if ref.get("orientation") else str(ref["device"])
        for ref in references
        if ref.get("device")
    ))
    perf_prefs = [
        pref["rule"]
        for pref in preferences
        if any(tok in pref["rule"].casefold() for tok in ("latency", "fps", "startup", "jank", "memory", "fast", "lag", "smooth", "ms", "responsive"))
    ]
    lines.extend([
        "## Target Devices & Performance Targets",
        "",
        f"- **Target devices:** {device_answer}",
        f"- **Requirement runner devices:** {', '.join(runner_devices) if runner_devices else 'emulator (default)'}",
    ])
    if ref_profiles:
        lines.append(f"- **Reference device profiles:** {', '.join(ref_profiles)}")
    if "feel" in answers:
        lines.append(f"- **Interaction feel target:** {answers['feel']['answer']}")
    if perf_prefs:
        lines.append(f"- **Performance notes:** {'; '.join(perf_prefs)}")
    lines.append("- **Tracked metrics:** startup (`startup_ms`), frame times (`p50_ms`, `p90_ms`, `p99_ms`, `jank_pct`), memory (`total_pss_kb`); emulator/physical/browser labeled separately and pen latency reported as `not measured` unless measured externally.")
    lines.append("")

    done_answer = answers["done"]["answer"] if "done" in answers else "_Not answered_"
    req_counts = status.get("requirements_by_status") or {}
    passed_count = req_counts.get("passed", 0)
    lines.extend([
        "## Definition of Done",
        "",
        f"- **Done criteria:** {done_answer}",
        f"- **Requirements progress:** {passed_count}/{len(requirements)} passed",
        f"- **Open readiness gaps:** {len(status['open_questions'])} open screen question(s), "
        f"{len(status['screens_without_target_reference'])} screen(s) missing target reference, "
        f"{len(status['requirements_without_scenario'])} requirement(s) missing scenario",
        f"- **Full View approval:** {approval_label}",
        "",
    ])

    lines.extend(["## Interview Decisions", ""])
    for key, label in _DECISION_LABELS:
        value = answers[key]["answer"] if key in answers else "_Not answered_"
        lines.append(f"- **{label}:** {value}")

    extra_answers = [item for qid, item in answers.items() if qid not in FIXED_BY_ID]
    if extra_answers:
        lines.extend(["", "### Additional Interview Answers", ""])
        for item in extra_answers:
            lines.append(f"- **`{item['id']}`** ({item['question']}): {item['answer']}")
    lines.append("")

    lines.extend(["## Approval Status", "", f"- **Status:** {approval_label}"])
    if approved:
        if approval_data.get("time"):
            lines.append(f"- **Approved at:** {approval_data['time']}")
        if approval_data.get("note"):
            lines.append(f"- **Note:** {approval_data['note']}")
    lines.append("")

    out_path = folder / FULL_VIEW
    _write_text(out_path, "\n".join(lines))
    return out_path


def approve_full_view(workspace: Path, note: str = "") -> dict:
    workspace = Path(workspace)
    folder = memory.project_dir(workspace)
    record = {
        "approved": True,
        "time": memory.now(),
        "note": memory.clean(note),
    }
    _write_dict(folder / FULL_VIEW_APPROVED, record)
    memory.log_decision(folder, "fullview_approved", record)
    write_full_view(workspace)
    return record
