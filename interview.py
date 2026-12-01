"""Interactive interview, gap-question generator, and Full View summary."""

from __future__ import annotations

import json
import os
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
    elif qid in FIXED_BY_ID:
        fixed = FIXED_BY_ID[qid]
        topic = fixed["topic"]
        question_text = fixed["question"]
        if topic == "rules" and answer_text.casefold() not in {"none", "skip"}:
            memory.add_preference(workspace, answer_text, scope="global")
    elif qid in pending_by_id:
        item = pending_by_id[qid]
        topic = item["topic"]
        question_text = item["question"]
    elif qid.startswith("missing_ref:"):
        screen_name = qid[len("missing_ref:"):]
        topic = "look"
        question_text = f"What target visual reference should guide the '{screen_name}' screen?"
    elif qid.startswith("missing_scenario:"):
        req_id = qid[len("missing_scenario:"):]
        topic = "behavior"
        question_text = f"How should requirement '{req_id}' be verified in a scenario?"
    else:
        topic = qid
        question_text = qid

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


def write_full_view(workspace: Path) -> Path:
    workspace = Path(workspace)
    folder = memory.project_dir(workspace)
    status = memory.project_status(workspace)
    screens = memory.list_screens(workspace)
    references = memory.list_references(workspace)
    preferences = memory.list_preferences(workspace)
    requirements = memory.list_requirements(workspace)
    answers = _read_dict(folder / INTERVIEW)
    approved = is_approved(workspace)
    approval_data = _read_dict(folder / FULL_VIEW_APPROVED) if approved else {}
    approval_label = "APPROVED" if approved else "PENDING APPROVAL"

    target_refs_by_screen: dict[str, list[str]] = {}
    for ref in references:
        if ref.get("role") == "target":
            target_refs_by_screen.setdefault(ref["screen"].casefold(), []).append(ref["file"])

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
        lines.append("")
    else:
        for screen in screens:
            lines.append(f"### {screen['name']}")
            refs = target_refs_by_screen.get(screen["name"].casefold(), [])
            lines.append(f"- **Target reference:** {', '.join(refs) if refs else 'Missing'}")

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
