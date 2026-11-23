"""Command-line entry point for SecondBuild."""

import argparse
import json
import sys
from pathlib import Path

import apk_analysis
import progress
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


def main():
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
        result = (handle_progress(options) if options.command == "progress"
                  else run_operation(options))
    except (OSError, ValueError, TypeError, KeyError, WorkbenchError) as error:
        print(f"SecondBuild: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("SecondBuild: interrupted.", file=sys.stderr)
        return 130
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
