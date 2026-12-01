"""Command-line entry point for SecondBuild."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import apk_analysis
import emulators
import progress
import project_memory as memory
from setup_check import WORKFLOWS, check_setup
from workbench import Workspace, WorkbenchError, build, inspect


def progress_commands(parser):
    commands = parser.add_subparsers(dest="action", required=True)
    start = commands.add_parser("start", help="Open a window and create a run journal.")
    start.add_argument("--title", required=True)
    note = commands.add_parser("note", help="Add an agent update to the timeline.")
    note.add_argument("journal", type=Path)
    note.add_argument("message")
    finish = commands.add_parser("finish", help="Record the run's final state.")
    finish.add_argument("journal", type=Path)
    finish.add_argument("state", choices=[name.lower() for name in progress.FINAL_STATES])
    finish.add_argument("message")
    view = commands.add_parser("view", help="Reopen a progress window.")
    view.add_argument("journal", type=Path)


def handle_progress(options):
    if options.action == "start":
        return {"journal": str(progress.start(options.title))}
    path = progress.journal_path(options.journal)
    if options.action == "view":
        progress.open_viewer(path)
    elif options.action == "finish":
        state = options.state.capitalize()
        progress.append_event(path, "finish", f"{state} · {options.message}", state=state)
    else:
        progress.append_event(path, "note", f"Agent · {options.message}")
    return {"journal": str(path)}


def run_operation(options):
    journal = progress.journal_path(options.progress) if options.progress else None
    command = options.command
    attempted = "Inspection" if command == "inspect" else "Build"

    def emit(kind, text, **fields):
        nonlocal journal
        if journal is not None:
            try:
                progress.append_event(journal, kind, text, **fields)
            except OSError as error:
                print(f"Could not update progress journal: {error}", file=sys.stderr)
                journal = None

    def log(text):
        print(text, file=sys.stderr, end="", flush=True)
        emit("output", text)

    emit("operation", f"{attempted} started", operation=command, state="running")
    try:
        if command == "inspect":
            workspace = inspect(options.input, options.output, options.companions,
                                options.native_function, log, native_only=options.native,
                                public_lookup=options.public_lookup)
            result = {
                "workspace": str(workspace.root),
                "kind": workspace.kind,
                "rebuildable": workspace.rebuildable,
                "editable": str(workspace.editable) if workspace.editable.is_dir() else None,
                "reference": str(workspace.reference) if workspace.reference.is_dir() else None,
            }
            if workspace.kind == "apk":
                result["feature_report"] = str(workspace.root / apk_analysis.MARKDOWN)
                result["feature_data"] = str(workspace.root / apk_analysis.DATA)
            emit("operation", "APK feature review ready" if workspace.kind == "apk"
                 else "Inspection complete", operation=command, state="succeeded",
                 workspace=result["workspace"], report=result.get("feature_report"))
        else:
            artifact = build(Workspace.load(options.workspace), log)
            result = {"artifact": str(artifact)}
            emit("operation", "Build succeeded", operation=command,
                 state="succeeded", artifact=result["artifact"])
    except KeyboardInterrupt:
        emit("operation", f"{attempted} interrupted", operation=command, state="failed")
        raise
    except Exception as error:
        emit("output", f"{error}\n")
        emit("operation", f"{attempted} failed", operation=command, state="failed")
        raise
    return result


def stderr_log(text):
    print(text, file=sys.stderr, end="", flush=True)


def emulator_commands(parser):
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="List Android virtual devices.")
    tablet = actions.add_parser("create-tablet", help="Create or refresh the SecondBuild tablet AVD.")
    tablet.add_argument("--name", default=emulators.TABLET_NAME)
    tablet.add_argument("--api", type=int, default=36)
    tablet.add_argument("--path", type=Path,
                        help="Folder for the AVD data files (default: ARB_AVD_DIR or ANDROID_AVD_HOME).")


def handle_emulator(options):
    if options.action == "list":
        return {"avds": emulators.list_avds()}
    folder = emulators.create_tablet(stderr_log, options.name, options.api, options.path)
    return {"avd": str(folder), "name": options.name}


MEMORY_COMMANDS = ("project", "pref", "ref", "req", "screen")


def memory_commands(commands):
    def group(name, help_text):
        return commands.add_parser(name, help=help_text).add_subparsers(dest="action",
                                                                         required=True)

    project = group("project", "Create, initialize or summarize project memory.")
    new = project.add_parser("new", help="Create a project workspace.")
    new.add_argument("--name", required=True)
    new.add_argument("--output", required=True, type=Path)
    new.add_argument("--source", type=Path, help="Link an existing project folder in place.")
    project.add_parser("init", help="Add project memory to a workspace.").add_argument(
        "workspace", type=Path)
    project.add_parser("status", help="Summarize decisions, gaps and builds.").add_argument(
        "workspace", type=Path)

    pref = group("pref", "Record preferences and where they apply.")
    add = pref.add_parser("add")
    add.add_argument("workspace", type=Path)
    add.add_argument("rule")
    add.add_argument("--scope", default="global",
                     help="global, screen:<name>, device:phone|tablet or target:android|web")
    listing = pref.add_parser("list")
    listing.add_argument("workspace", type=Path)
    listing.add_argument("--screen")
    listing.add_argument("--device", choices=["phone", "tablet"])
    listing.add_argument("--target", choices=["android", "web"])

    ref = group("ref", "Store reference screenshots, recordings and sketches.")
    add = ref.add_parser("add")
    add.add_argument("workspace", type=Path)
    add.add_argument("file", type=Path)
    add.add_argument("--screen", required=True)
    add.add_argument("--role", required=True, choices=memory.ROLES)
    add.add_argument("--device", choices=memory.DEVICES)
    add.add_argument("--orientation", choices=memory.ORIENTATIONS)
    add.add_argument("--note", default="")
    listing = ref.add_parser("list")
    listing.add_argument("workspace", type=Path)
    listing.add_argument("--screen")

    req = group("req", "Record testable behavior requirements.")
    add = req.add_parser("add")
    add.add_argument("workspace", type=Path)
    for field in ("screen", "given", "when", "then"):
        add.add_argument(f"--{field}", required=True)
    add.add_argument("--device", action="append", choices=memory.RUN_DEVICES, dest="devices")
    add.add_argument("--scenario")
    listing = req.add_parser("list")
    listing.add_argument("workspace", type=Path)
    listing.add_argument("--screen")

    screen = group("screen", "Maintain the screen map.")
    add = screen.add_parser("add")
    add.add_argument("workspace", type=Path)
    add.add_argument("name")
    add.add_argument("--control", action="append", default=[])
    add.add_argument("--question", action="append", default=[])
    answer = screen.add_parser("answer")
    answer.add_argument("workspace", type=Path)
    answer.add_argument("name")
    answer.add_argument("question")
    answer.add_argument("answer")
    screen.add_parser("list").add_argument("workspace", type=Path)


def handle_memory(options):
    command, action = options.command, options.action
    if command == "project":
        if action == "new":
            return {"workspace": str(memory.new_project(options.output, options.name,
                                                        options.source))}
        if action == "init":
            return {"project": str(memory.init_project(options.workspace))}
        return memory.project_status(options.workspace)
    if command == "pref":
        if action == "add":
            return memory.add_preference(options.workspace, options.rule, options.scope)
        return {"preferences": memory.list_preferences(
            options.workspace, screen=options.screen, device=options.device,
            target=options.target)}
    if command == "ref":
        if action == "add":
            return memory.add_reference(options.workspace, options.file, options.screen,
                                        options.role, options.device, options.orientation,
                                        options.note)
        return {"references": memory.list_references(options.workspace, screen=options.screen)}
    if command == "req":
        if action == "add":
            return memory.add_requirement(options.workspace, options.screen, options.given,
                                          options.when, options.then,
                                          options.devices or ("emulator",), options.scenario)
        return {"requirements": memory.list_requirements(options.workspace,
                                                         screen=options.screen)}
    if action == "add":
        return memory.upsert_screen(options.workspace, options.name, options.control,
                                    options.question)
    if action == "answer":
        return memory.answer_question(options.workspace, options.name, options.question,
                                      options.answer)
    return {"screens": memory.list_screens(options.workspace)}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect_parser = commands.add_parser("inspect", help="Create a separate workspace.")
    inspect_parser.add_argument("input", type=Path)
    inspect_parser.add_argument("--output", required=True, type=Path)
    inspect_parser.add_argument("--companions", type=Path)
    inspect_parser.add_argument("--native", action="store_true", help="Use REA for a PE file.")
    inspect_parser.add_argument("--native-function", default="", help="Ghidra name or address.")
    inspect_parser.add_argument("--public-lookup", action="store_true",
                                help="Look up APK package metadata on Google Play.")
    build_parser = commands.add_parser("build", help="Build an existing workspace.")
    build_parser.add_argument("workspace", type=Path)
    for operation in (inspect_parser, build_parser):
        operation.add_argument("--progress", type=Path, help="Send updates to a progress journal.")
    progress_commands(commands.add_parser("progress", help="Show and update a live run window."))
    emulator_commands(commands.add_parser("emulator", help="List or create Android emulators."))
    memory_commands(commands)
    doctor = commands.add_parser("doctor", help="Find local tools and show missing setup.")
    doctor.add_argument("--workflow", choices=WORKFLOWS,
                        help="Exit nonzero if this workflow is missing a requirement.")
    options = parser.parse_args()

    if options.command == "doctor":
        result = check_setup()
        print(json.dumps(result, indent=2))
        if options.workflow:
            return int(not result["workflows"][options.workflow]["paths_found"])
        return 0

    try:
        handlers = {"progress": handle_progress, "emulator": handle_emulator,
                    **{name: handle_memory for name in MEMORY_COMMANDS}}
        result = handlers.get(options.command, run_operation)(options)
    except (OSError, ValueError, TypeError, KeyError, WorkbenchError,
            subprocess.CalledProcessError) as error:
        print(f"SecondBuild: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("SecondBuild: interrupted.", file=sys.stderr)
        return 130
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
