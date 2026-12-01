"""Command-line entry point for SecondBuild."""

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import apk_analysis
import compare
import devices
import discovery
import emulators
import interview
import perf
import progress
import project_memory as memory
import release
import samples
import scenarios
import web
from setup_check import WORKFLOWS, check_setup
from workbench import Workspace, WorkbenchError, build, detect_project_source, inspect

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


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


_OPERATION_LABELS = {
    "inspect": "Inspection",
    "build": "Build",
    "run": "Scenario run",
    "compare": "Comparison",
}


def run_operation(options):
    journal = progress.journal_path(options.progress) if options.progress else None
    command = options.command
    attempted = _OPERATION_LABELS[command]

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
        elif command == "build":
            artifact = build(Workspace.load(options.workspace), log,
                             force=options.force, bump=not options.no_bump)
            result = {"artifact": str(artifact)}
            emit("operation", "Build succeeded", operation=command,
                 state="succeeded", artifact=result["artifact"])
        elif command == "run":
            build_dir = (release.latest_build_dir(options.workspace, options.build)
                         if options.build is not None else None)
            result = scenarios.run_workspace(
                options.workspace,
                build_dir=build_dir,
                serial=options.device,
                scenario_name=options.scenario,
                offline=options.offline,
                matrix=options.matrix,
                log=log,
            )
            runs = result.get("runs", [])
            passed_count = sum(1 for item in runs if item.get("passed"))
            emit("operation", "Scenario run complete", operation=command,
                 state="succeeded" if result.get("passed") else "failed",
                 summary=f"{passed_count}/{len(runs)} passed",
                 workspace=result.get("workspace"))
        else:
            build_dir = (release.latest_build_dir(options.workspace, options.build)
                         if options.build is not None else None)
            result = compare.compare_build(options.workspace, build_dir)
            pairs = result.get("pairs", [])
            regressions = result.get("regressions", [])
            emit("operation", "Comparison complete", operation=command,
                 state="succeeded",
                 summary=f"{len(pairs)} compared, {len(regressions)} regressions",
                 comparison=result["compare_md"])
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
    boot_parser = actions.add_parser("boot", help="Boot an Android emulator and wait until ready.")
    boot_parser.add_argument("--name", default=emulators.TABLET_NAME)
    boot_parser.add_argument("--timeout", type=int, default=180)


def handle_emulator(options):
    if options.action == "list":
        return {"avds": emulators.list_avds()}
    if options.action == "boot":
        return {"serial": emulators.boot(options.name, stderr_log, options.timeout),
                "name": options.name}
    folder = emulators.create_tablet(stderr_log, options.name, options.api, options.path)
    return {"avd": str(folder), "name": options.name}


def _read_optional_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _manifest_launch_info(manifest_path: Path) -> tuple[str | None, str | None]:
    if not manifest_path.is_file():
        return None, None
    try:
        root = ET.parse(manifest_path).getroot()
    except (OSError, ET.ParseError):
        return None, None
    pkg = (root.get("package") or "").strip() or None
    app = root.find("application")
    if app is None:
        return pkg, None
    first_activity: str | None = None
    for node in app:
        if node.tag not in ("activity", "activity-alias"):
            continue
        name = (node.get(f"{ANDROID_NS}name") or "").strip()
        if not name:
            continue
        if first_activity is None:
            first_activity = name
        for intent in node.findall("intent-filter"):
            actions = {act.get(f"{ANDROID_NS}name", "") for act in intent.findall("action")}
            if "android.intent.action.MAIN" in actions:
                return pkg, name
    return pkg, first_activity


def _pick_activity(activities: list[str]) -> str | None:
    for item in activities:
        if item.endswith("MainActivity"):
            return item
    return activities[0] if activities else None


def _resolve_android_target(
    workspace: Path,
    build_dir: Path,
    package_arg: str | None,
    activity_arg: str | None,
) -> tuple[str, str]:
    ws_root = Path(workspace).resolve()
    ws_info = _read_optional_json(ws_root / "workspace.json")
    build_info = _read_optional_json(build_dir / "build.json")
    disc = _read_optional_json(ws_root / memory.PROJECT / "discovery.json")
    apk_features = _read_optional_json(ws_root / "apk-features.json")

    package: str | None = None
    activity: str | None = None

    source_raw = str(build_info.get("source") or ws_info.get("source") or "").strip()
    if source_raw:
        source_path = Path(source_raw)
        if source_path.is_dir():
            try:
                gradle_info = discovery.inspect_gradle_source(source_path)
                package = gradle_info.get("applicationId") or gradle_info.get("namespace") or package
                manifest_pkg, manifest_act = _manifest_launch_info(
                    source_path / "app" / "src" / "main" / "AndroidManifest.xml"
                )
                package = package or manifest_pkg
                activity = manifest_act or _pick_activity(gradle_info.get("activities") or []) or activity
            except WorkbenchError:
                pass

    gradle_disc = disc.get("gradle") if isinstance(disc.get("gradle"), dict) else {}
    public_disc = disc.get("public_app") if isinstance(disc.get("public_app"), dict) else {}
    manifest_pkg, manifest_act = _manifest_launch_info(ws_root / "editable" / "AndroidManifest.xml")

    if not package:
        for candidate in (
            ws_info.get("package"),
            build_info.get("package"),
            build_info.get("applicationId"),
            gradle_disc.get("applicationId"),
            gradle_disc.get("namespace"),
            public_disc.get("package"),
            apk_features.get("package"),
            manifest_pkg,
        ):
            if isinstance(candidate, str) and candidate.strip():
                package = candidate.strip()
                break

    if not activity:
        for candidate in (
            ws_info.get("activity"),
            build_info.get("activity"),
            _pick_activity(gradle_disc.get("activities") or []),
            manifest_act,
        ):
            if isinstance(candidate, str) and candidate.strip():
                activity = candidate.strip()
                break

    if not activity and isinstance(apk_features.get("components"), list):
        screens = [
            item for item in apk_features["components"]
            if isinstance(item, dict)
            and item.get("type") in ("activity", "activity-alias")
            and item.get("name")
        ]
        launcher = next((item["name"] for item in screens if item.get("launcher")), None)
        if launcher:
            activity = str(launcher)
        elif screens:
            activity = str(screens[0]["name"])

    final_package = (package_arg or "").strip() or (package or "").strip()
    final_activity = (activity_arg or "").strip() or (activity or "").strip()

    if not final_package:
        raise WorkbenchError(
            f"Could not determine Android package ID for {ws_root}. Pass --package PKG."
        )
    if not final_activity:
        raise WorkbenchError(
            f"Could not determine Android launch activity for {ws_root}. Pass --activity ACT."
        )
    return final_package, final_activity


def handle_start(options):
    output = options.output or (Path.home() / "SecondBuild Workspaces")
    return discovery.start_project(
        options.input,
        output,
        role=options.role,
        project=options.project,
        offline=options.offline,
        log=stderr_log,
    )


def handle_interview(options):
    if options.action == "next":
        return {"question": interview.next_question(options.workspace)}
    return interview.record_answer(options.workspace, options.id, options.answer)


def handle_fullview(options):
    if options.action == "write":
        return {"full_view": str(interview.write_full_view(options.workspace))}
    return interview.approve_full_view(options.workspace, options.note)


def handle_release(options):
    build_dir = release.latest_build_dir(options.workspace, options.build)
    path = release.write_release(options.workspace, build_dir, pen_latency=options.pen_latency)
    return {"release": str(path)}


def handle_device(options):
    return {"devices": devices.list_devices()}


def handle_parity(options):
    return {"parity": str(compare.write_parity(options.workspace))}


def handle_baseline(options):
    build_dir = (release.latest_build_dir(options.workspace, options.build)
                 if options.build is not None else None)
    return compare.approve_baseline(options.workspace, options.screen, build_dir)


def _is_web_perf_target(workspace: Path, build_dir: Path) -> bool:
    ws_root = Path(workspace).resolve()
    ws_info = _read_optional_json(ws_root / "workspace.json")
    build_info = _read_optional_json(build_dir / "build.json")
    build_kind = str(build_info.get("kind") or "").strip().lower()
    if build_kind == "web":
        return True
    if build_kind in {"gradle", "android", "apk"}:
        return False
    for raw_source in (build_info.get("source"), ws_info.get("source")):
        source_text = str(raw_source or "").strip()
        if source_text and Path(source_text).is_dir():
            try:
                return detect_project_source(Path(source_text)) == "web"
            except WorkbenchError:
                pass
    if any(build_dir.glob("*.apk")):
        return False
    return (build_dir / "index.html").is_file() or (build_dir / "dist" / "index.html").is_file()


def _resolve_perf_scenario(workspace: Path, scenario_arg: str) -> dict:
    raw = str(scenario_arg).strip()
    direct = Path(raw)
    if direct.is_file():
        return scenarios.load_scenario(direct)
    ws_root = Path(workspace).resolve()
    scenarios_dir = ws_root / memory.PROJECT / "scenarios"
    if scenarios_dir.is_dir():
        for candidate in (scenarios_dir / raw, scenarios_dir / f"{raw}.json"):
            if candidate.is_file():
                return scenarios.load_scenario(candidate)
        needle = raw.casefold()
        for path in sorted(scenarios_dir.glob("*.json")):
            data = scenarios.load_scenario(path)
            if (
                str(data.get("name") or "").casefold() == needle
                or path.stem.casefold() == needle
                or path.name.casefold() == needle
            ):
                return data
    raise WorkbenchError(f"Scenario not found: {scenario_arg}")


def handle_perf(options):
    build_dir = release.latest_build_dir(options.workspace, options.build)
    if _is_web_perf_target(options.workspace, build_dir):
        serve_dir = (
            build_dir / "dist"
            if (build_dir / "dist").is_dir() and not (build_dir / "index.html").is_file()
            else build_dir
        )
        with web.serve_static(serve_dir) as (url, _server):
            return perf.measure_web(url, build_dir, stderr_log)

    package, activity = _resolve_android_target(
        options.workspace, build_dir, options.package, options.activity
    )
    if options.device:
        serial = options.device
        device_label = "emulator" if serial.startswith("emulator-") else "physical"
    else:
        running = devices.list_devices()
        if not running:
            raise WorkbenchError("No running Android device found. Connect a device or boot an emulator.")
        serial = running[0]["serial"]
        device_label = running[0].get("label") or (
            "emulator" if serial.startswith("emulator-") else "physical"
        )
    scenario_fn = None
    if options.scenario:
        scenario_data = _resolve_perf_scenario(options.workspace, options.scenario)
        scenario_out = build_dir / "evidence" / f"perf-{memory.slug(scenario_data['name'])}"
        scenario_fn = lambda: scenarios.replay_android(
            serial,
            package,
            scenario_data,
            scenario_out,
            stderr_log,
        )
    return perf.measure_android(
        serial,
        package,
        activity,
        build_dir,
        stderr_log,
        runs=options.runs,
        device_label=device_label,
        scenario_fn=scenario_fn,
    )


def handle_sample(options):
    out_dir = memory.project_dir(options.workspace) / "samples"
    if options.kind == "notebook":
        path = samples.generate_dense_notebook(out_dir, strokes=options.strokes)
    else:
        path = samples.generate_large_epub(out_dir, target_kb=options.size_kb)
    return {"sample": str(path), "kind": options.kind}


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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stderr, "reconfigure"):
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

    start_parser = commands.add_parser("start", help="Discover an app or project and create a workspace.")
    start_parser.add_argument("input")
    start_parser.add_argument("--output", type=Path)
    start_parser.add_argument("--role", choices=["reference", "mine"], default="reference")
    start_parser.add_argument("--project", type=Path)
    start_parser.add_argument("--offline", action="store_true")

    interview_parser = commands.add_parser("interview", help="Run the interactive project interview.")
    interview_actions = interview_parser.add_subparsers(dest="action", required=True)
    interview_next = interview_actions.add_parser("next", help="Get the next unanswered question.")
    interview_next.add_argument("workspace", type=Path)
    interview_answer = interview_actions.add_parser("answer", help="Record an interview answer.")
    interview_answer.add_argument("workspace", type=Path)
    interview_answer.add_argument("id")
    interview_answer.add_argument("answer")

    fullview_parser = commands.add_parser("fullview", help="Generate or approve the Full View summary.")
    fullview_actions = fullview_parser.add_subparsers(dest="action", required=True)
    fullview_write = fullview_actions.add_parser("write", help="Write project/full-view.md.")
    fullview_write.add_argument("workspace", type=Path)
    fullview_approve = fullview_actions.add_parser("approve", help="Approve the Full View for building.")
    fullview_approve.add_argument("workspace", type=Path)
    fullview_approve.add_argument("--note", default="")

    build_parser = commands.add_parser("build", help="Build an existing workspace.")
    build_parser.add_argument("workspace", type=Path)
    build_parser.add_argument("--force", action="store_true",
                              help="Bypass the Full View approval gate for project builds.")
    build_parser.add_argument("--no-bump", action="store_true",
                              help="Skip auto-bumping Android versionCode before building.")

    release_parser = commands.add_parser("release", help="Write a release.md summary for a build.")
    release_parser.add_argument("workspace", type=Path)
    release_parser.add_argument("--build", type=int)
    release_parser.add_argument("--pen-latency")

    device_parser = commands.add_parser("device", help="Inspect connected Android devices.")
    device_actions = device_parser.add_subparsers(dest="action", required=True)
    device_actions.add_parser("list", help="List connected ADB devices.")

    run_parser = commands.add_parser("run", help="Run Android scenarios against a build.")
    run_parser.add_argument("workspace", type=Path)
    run_parser.add_argument("--build", type=int)
    run_parser.add_argument("--device")
    run_parser.add_argument("--scenario")
    run_parser.add_argument("--offline", action="store_true")
    run_parser.add_argument("--matrix", action="store_true")

    compare_parser = commands.add_parser("compare", help="Compare build screenshots against references and baselines.")
    compare_parser.add_argument("workspace", type=Path)
    compare_parser.add_argument("--build", type=int)

    parity_parser = commands.add_parser("parity", help="Write project/parity.md from project memory.")
    parity_parser.add_argument("workspace", type=Path)

    baseline_parser = commands.add_parser("baseline", help="Manage visual regression baselines.")
    baseline_actions = baseline_parser.add_subparsers(dest="action", required=True)
    baseline_approve = baseline_actions.add_parser("approve", help="Approve a build screenshot as baseline.")
    baseline_approve.add_argument("workspace", type=Path)
    baseline_approve.add_argument("--screen", required=True)
    baseline_approve.add_argument("--build", type=int)

    perf_parser = commands.add_parser("perf", help="Measure Android startup, frame, and memory metrics, or web timing metrics.")
    perf_parser.add_argument("workspace", type=Path)
    perf_parser.add_argument("--build", type=int)
    perf_parser.add_argument("--device")
    perf_parser.add_argument("--package")
    perf_parser.add_argument("--activity")
    perf_parser.add_argument("--runs", type=int, default=5)
    perf_parser.add_argument(
        "--scenario",
        default=None,
        help="Optional scenario name or JSON path to replay during gfxinfo capture.",
    )

    sample_parser = commands.add_parser("sample", help="Generate deterministic heavy test samples.")
    sample_actions = sample_parser.add_subparsers(dest="action", required=True)
    sample_generate = sample_actions.add_parser("generate", help="Generate a sample into project/samples.")
    sample_generate.add_argument("workspace", type=Path)
    sample_generate.add_argument("--kind", required=True, choices=["notebook", "epub"])
    sample_generate.add_argument("--size-kb", type=int, default=1024)
    sample_generate.add_argument("--strokes", type=int, default=2000)

    for operation in (inspect_parser, build_parser, run_parser, compare_parser):
        operation.add_argument("--progress", type=Path, help="Send updates to a progress journal.")
    progress_commands(commands.add_parser("progress", help="Show and update a live run window."))
    emulator_commands(commands.add_parser("emulator", help="List, create, or boot Android emulators."))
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
        handlers = {
            "progress": handle_progress,
            "emulator": handle_emulator,
            "start": handle_start,
            "interview": handle_interview,
            "fullview": handle_fullview,
            "release": handle_release,
            "device": handle_device,
            "parity": handle_parity,
            "baseline": handle_baseline,
            "perf": handle_perf,
            "sample": handle_sample,
            **{name: handle_memory for name in MEMORY_COMMANDS},
        }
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
