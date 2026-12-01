# Reference to Working App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade SecondBuild so one input (an app name, a Play link, an APK, a local project, or a website URL) leads to automatic discovery, an interview, an approved Full View, and a build → run → compare → measure loop for Android (decoded APK and Gradle) and websites.

**Architecture:** The current workbench stays as it is. New behavior lives in small, focused modules (`emulators.py`, `project_memory.py`, then `resolver.py`, `discovery.py`, `interview.py`, `devices.py`, `scenarios.py`, `compare.py`, `perf.py`, `web.py`), and each one is wired into `secondbuild.py` as a subcommand. All state lives in files inside the workspace, so any agent session can resume from disk.

**Tech Stack:**
- Python 3.10+ (Windows), with `argparse` and `unittest` from the stdlib
- Android SDK: `adb`, `emulator`, `avdmanager`, Apktool, JADX, and Gradle wrapper builds
- Pillow from Phase 6
- Playwright (optional, for web) from Phase 6

**Design spec:** `secondbuild_upgrade_plan.md` (v2), the agreed design.

## Global Constraints

- Windows only. The code already depends on `msvcrt`, `.exe` tool names, and `%LOCALAPPDATA%`.
- Python 3.10 or newer. Phases 0–5 use the **stdlib only**. Pillow arrives in Phase 6. Playwright is optional and only for the web target.
- The CLI prints exactly one JSON object on stdout. Logs go to stderr in UTF-8. On error it exits with `1` and prints `SecondBuild: <message>` on stderr.
- Existing commands (`inspect`, `build`, `progress`, `doctor`) and `verify.py` must keep working unchanged.
- Use SecondBuild only for apps you own or may modify, and preserve subscription and licensing behavior. Reference screenshots and assets are used for comparison only and are never shipped.
- No third-party APK mirrors. Never bypass logins, CAPTCHAs, or paywalls when crawling websites.
- Emulator, physical, and browser results are always labeled separately. Pen latency is reported as "not measured" unless the user measures it.
- Commit locally after each task. **Never push to GitHub (`origin` = https://github.com/abdullah120230053-star/SecondBuild) unless the user asks.**
- Commit messages: sentence-case imperative, matching the existing history (for example "Add project memory commands").
- Run tests from the repo root with `python -m unittest discover -s tests -t . -v`.

## Phase map

| Phase | Name | Detail in this file |
|---|---|---|
| 0 | Foundations + **tablet emulator** | Full, step by step |
| 1 | Project memory | Full, step by step |
| 2 | Resolve and discover | Task outlines; expand into their own plan file before starting |
| 3 | Interview and Full View | Task outlines; expand into their own plan file before starting |
| 4 | Build paths (Gradle, web) | Task outlines; expand into their own plan file before starting |
| 5 | Run on devices | Task outlines; expand into their own plan file before starting |
| 6 | Compare, parity, baselines | Task outlines; expand into their own plan file before starting |
| 7 | Performance | Task outlines; expand into their own plan file before starting |
| 8 | Skill, docs, verification | Task outlines; expand into their own plan file before starting |

Phases 2–8 depend on what Phases 0–1 teach us (real StarrNote data, real emulator behavior). Each one gets its own detailed plan, `docs/superpowers/plans/<date>-phase-N-<name>.md`, before execution. The outlines below fix the files, interfaces, and acceptance checks so the later plans stay consistent.

## File structure (Phases 0–1)

| File | Responsibility |
|---|---|
| `tests/__init__.py` | Makes `tests` a package so `unittest discover -t .` imports repo modules |
| `tests/test_cli.py` | Smoke tests for the existing CLI and workspace metadata validation |
| `emulators.py` | Locate SDK tools, choose a system image, create and patch the SecondBuild tablet AVD, list AVDs |
| `tests/test_emulators.py` | Unit tests for image selection and `config.ini` patching |
| `project_memory.py` | Project workspace creation, references, scoped preferences, requirements, screen map, decision log, status |
| `tests/test_project_memory.py` | Unit tests for `project_memory.py` |
| `tests/test_cli_memory.py` | End-to-end CLI test of the memory commands |
| `secondbuild.py` (modify) | Register the `emulator`, `project`, `pref`, `ref`, `req`, and `screen` subcommands |
| `workbench.py` (modify) | Accept workspace kind `project`, and refuse to build it with a clear message |
| `skills/secondbuild/SKILL.md` (modify) | Project memory rules for agents |
| `README.md` (modify) | Document the new commands |

---

# Phase 0: Foundations and tablet emulator

### Task 0.1: Test harness and CLI smoke tests

**Files:**
- Create: `tests/__init__.py`
- Create: `tests/test_cli.py`

**Interfaces:**
- Consumes: `secondbuild.py` (existing CLI), `workbench.Workspace.load`, `workbench.WorkbenchError`
- Produces: `tests.test_cli.run_cli(*args) -> subprocess.CompletedProcess`, reused by later CLI tests

- [ ] **Step 1: Create the package marker**

`tests/__init__.py` (empty file):

```python
```

- [ ] **Step 2: Write the smoke tests**

`tests/test_cli.py`:

```python
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from workbench import WorkbenchError, Workspace

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "secondbuild.py"), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=ROOT)


class CliSmoke(unittest.TestCase):
    def test_help_lists_existing_commands(self):
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("inspect", "build", "progress", "doctor"):
            self.assertIn(command, result.stdout)

    def test_doctor_prints_workflow_json(self):
        result = run_cli("doctor")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertIn("apk-inspect", report["workflows"])
        self.assertIn("checks", report)


class WorkspaceMetadata(unittest.TestCase):
    def test_rejects_unknown_kind(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "workspace.json").write_text('{"kind": "bogus"}', encoding="utf-8")
            with self.assertRaises(WorkbenchError):
                Workspace.load(root)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run the tests**

Run: `python -m unittest discover -s tests -t . -v`
Expected: 3 tests, `OK`. These tests describe current behavior, so they pass immediately. If one fails, the baseline is broken; stop and report before changing anything.

- [ ] **Step 4: Commit**

```powershell
git add tests/__init__.py tests/test_cli.py
git commit -m "Add unittest harness and CLI smoke tests"
```

---

### Task 0.2: Create the tablet emulator (Pixel Tablet, Android 16 / API 36)

The PC currently has only phone-sized emulators (`Tahany_API_36`, `Tahany_QA`). StarrNote is mainly a tablet app, so SecondBuild gets a command that creates (or repairs) a landscape Pixel Tablet AVD. Phase 5's device matrix uses it.

**Known environment facts:**
- SDK root (from `tools.local.json`): `D:\Skills\Remote\remotehub\.tooling\sdk`
- System image present: `system-images;android-36;default;x86_64`
- `cmdline-tools\latest\lib\avdmanager-classpath.jar` is present and `pixel_tablet` is a valid device profile. Invoking `com.android.sdklib.tool.AvdManagerCli` directly with `java.exe` avoids `cmd.exe` splitting semicolons in `--package system-images;android-36;default;x86_64` (matching how `workbench.py` runs `jadx` and `ilspycmd` without `cmd.exe`). It may still print a harmless `Could not load devices ... devices.xml` warning and exit 0.
- AVD home: `%USERPROFILE%\.android\avd`

**Files:**
- Create: `emulators.py`
- Create: `tests/test_emulators.py`
- Modify: `secondbuild.py` (add the `emulator` subcommand)

**Interfaces:**
- Consumes: `workbench.setting(name) -> str | None`, `workbench.java(tool) -> str`, `workbench.WorkbenchError`, `workbench.Log`
- Produces:
  - `emulators.TABLET_NAME = "SecondBuild_Tablet_API_36"`
  - `emulators.sdk_root() -> Path`
  - `emulators.sdk_tool(root: Path, relative: str) -> Path`
  - `emulators.cmdline_tools_dir(root: Path) -> Path`
  - `emulators.newest_system_image(root: Path, api: int | None = None) -> tuple[str, Path]`
  - `emulators.patch_config(text: str, values: dict[str, str]) -> str`
  - `emulators.avd_home() -> Path`
  - `emulators.list_avds() -> list[str]`
  - `emulators.create_tablet(log: Log, name: str = TABLET_NAME, api: int | None = 36) -> Path` (returns the `.avd` folder)
  - CLI: `secondbuild.py emulator list` → `{"avds": [...]}`; `secondbuild.py emulator create-tablet [--name N] [--api 36]` → `{"avd": "<path>", "name": "<name>"}`

- [ ] **Step 1: Write the failing tests**

`tests/test_emulators.py`:

```python
import tempfile
import unittest
from pathlib import Path

from workbench import WorkbenchError
import emulators


def make_image(root, api, tag):
    folder = root / "system-images" / f"android-{api}" / tag / "x86_64"
    folder.mkdir(parents=True)
    (folder / "system.img").write_bytes(b"img")
    return folder


class SystemImage(unittest.TestCase):
    def test_prefers_highest_api_then_play_store_tag(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 35, "google_apis_playstore")
            make_image(root, 36, "default")
            make_image(root, 36, "google_apis")
            package, folder = emulators.newest_system_image(root)
            self.assertEqual(package, "system-images;android-36;google_apis;x86_64")
            self.assertTrue(folder.is_dir())

    def test_api_filter(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_image(root, 35, "default")
            make_image(root, 36, "default")
            package, _ = emulators.newest_system_image(root, api=35)
            self.assertEqual(package, "system-images;android-35;default;x86_64")

    def test_missing_image_raises(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(WorkbenchError):
                emulators.newest_system_image(Path(temporary), api=36)

    def test_ignores_folder_without_system_img(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "system-images" / "android-36" / "default" / "x86_64").mkdir(parents=True)
            with self.assertRaises(WorkbenchError):
                emulators.newest_system_image(root)


class CmdlineTools(unittest.TestCase):
    def test_prefers_latest_then_highest_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for version in ("11.0", "12.0"):
                jar = root / "cmdline-tools" / version / "lib" / "avdmanager-classpath.jar"
                jar.parent.mkdir(parents=True)
                jar.write_bytes(b"jar")
            self.assertEqual(emulators.cmdline_tools_dir(root).name, "12.0")
            latest = root / "cmdline-tools" / "latest" / "lib" / "avdmanager-classpath.jar"
            latest.parent.mkdir(parents=True)
            latest.write_bytes(b"jar")
            self.assertEqual(emulators.cmdline_tools_dir(root).name, "latest")


class ConfigPatch(unittest.TestCase):
    def test_replaces_existing_and_appends_missing(self):
        text = "hw.ramSize=2048\nhw.lcd.width=2560\nhw.keyboard = no\n"
        patched = emulators.patch_config(text, {"hw.ramSize": "4096", "hw.keyboard": "yes",
                                                "hw.initialOrientation": "landscape"})
        lines = patched.splitlines()
        self.assertIn("hw.ramSize=4096", lines)
        self.assertIn("hw.lcd.width=2560", lines)
        self.assertIn("hw.keyboard=yes", lines)
        self.assertIn("hw.initialOrientation=landscape", lines)
        self.assertEqual(len(lines), 4)
        self.assertTrue(patched.endswith("\n"))

    def test_tablet_profile_is_landscape_with_keyboard(self):
        self.assertEqual(emulators.TABLET_PROFILE["hw.initialOrientation"], "landscape")
        self.assertEqual(emulators.TABLET_PROFILE["hw.keyboard"], "yes")
        self.assertEqual(emulators.TABLET_DEVICE, "pixel_tablet")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_emulators -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'emulators'`

- [ ] **Step 3: Implement `emulators.py`**

```python
"""Android emulator helpers: SDK tools and the SecondBuild tablet AVD."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from workbench import Log, WorkbenchError, java, setting

TABLET_NAME = "SecondBuild_Tablet_API_36"
TABLET_DEVICE = "pixel_tablet"
TABLET_PROFILE = {
    "hw.initialOrientation": "landscape",
    "hw.keyboard": "yes",
    "hw.ramSize": "4096",
    "disk.dataPartition.size": "8G",
    "hw.gpu.enabled": "yes",
    "hw.gpu.mode": "auto",
    "showDeviceFrame": "no",
}
# Preferred first: Play Store images can install apps from Google Play for references.
IMAGE_TAGS = ("google_apis_playstore", "google_apis", "default")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def sdk_root() -> Path:
    value = setting("ANDROID_HOME") or setting("ANDROID_SDK_ROOT")
    root = Path(value) if value else Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk"
    if not root.is_dir():
        raise WorkbenchError("Set ANDROID_HOME to the Android SDK root folder.")
    return root.resolve()


def sdk_tool(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.is_file():
        raise WorkbenchError(f"Missing Android SDK tool: {path}. Install it with the SDK Manager.")
    return path


def cmdline_tools_dir(root: Path) -> Path:
    parent = root / "cmdline-tools"
    candidates = [parent / "latest"] if (parent / "latest").is_dir() else []
    others = sorted((path for path in parent.glob("*") if path.is_dir() and path.name != "latest"),
                    key=lambda path: tuple(map(int, re.findall(r"\d+", path.name))),
                    reverse=True)
    for directory in [*candidates, *others]:
        if (directory / "lib" / "avdmanager-classpath.jar").is_file():
            return directory.resolve()
    raise WorkbenchError(f"Install Android SDK Command-line Tools under {parent}.")


def newest_system_image(root: Path, api: int | None = None) -> tuple[str, Path]:
    candidates = []
    for folder in (root / "system-images").glob("android-*/*/x86_64"):
        match = re.fullmatch(r"android-(\d+)", folder.parent.parent.name)
        tag = folder.parent.name
        if not match or tag not in IMAGE_TAGS or not (folder / "system.img").is_file():
            continue
        level = int(match[1])
        if api is not None and level != api:
            continue
        candidates.append((level, -IMAGE_TAGS.index(tag), folder))
    if not candidates:
        wanted = f"API {api}" if api is not None else "any API level"
        raise WorkbenchError(f"No x86_64 system image for {wanted} under {root / 'system-images'}.")
    level, _, folder = max(candidates)
    return f"system-images;android-{level};{folder.parent.name};x86_64", folder


def avd_home() -> Path:
    configured = os.environ.get("ANDROID_AVD_HOME")
    return Path(configured) if configured else Path(os.environ["USERPROFILE"]) / ".android" / "avd"


def patch_config(text: str, values: dict[str, str]) -> str:
    lines, seen = [], set()
    for line in text.splitlines():
        key = line.partition("=")[0].strip()
        if key in values:
            lines.append(f"{key}={values[key]}")
            seen.add(key)
        else:
            lines.append(line)
    lines.extend(f"{key}={value}" for key, value in values.items() if key not in seen)
    return "\n".join(lines) + "\n"


def list_avds() -> list[str]:
    emulator = sdk_tool(sdk_root(), "emulator/emulator.exe")
    result = subprocess.run([str(emulator), "-list-avds"], capture_output=True, text=True,
                            check=True, creationflags=NO_WINDOW)
    return [line.strip() for line in result.stdout.splitlines()
            if line.strip() and not line.startswith(("INFO", "WARNING"))]


def create_tablet(log: Log, name: str = TABLET_NAME, api: int | None = 36) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise WorkbenchError("Use letters, digits, dot, dash or underscore in the emulator name.")
    root = sdk_root()
    tools = cmdline_tools_dir(root)
    package, _ = newest_system_image(root, api)
    folder = avd_home() / f"{name}.avd"
    config = folder / "config.ini"
    if config.is_file():
        log(f"Tablet emulator already exists: {name}. Refreshing its settings.\n")
    else:
        env = dict(os.environ, ANDROID_HOME=str(root), ANDROID_SDK_ROOT=str(root))
        # Invoke AvdManagerCli via java.exe so cmd.exe does not split semicolons in --package.
        command = [
            java("java"),
            f"-Dcom.android.sdkmanager.toolsdir={tools}",
            "-cp", str(tools / "lib" / "avdmanager-classpath.jar"),
            "com.android.sdklib.tool.AvdManagerCli",
            "create", "avd", "--name", name, "--package", package, "--device", TABLET_DEVICE,
        ]
        log(f"> {subprocess.list2cmdline(command)}\n")
        # avdmanager may ask about a custom hardware profile. Answer no.
        result = subprocess.run(command, input="no\n", capture_output=True, text=True,
                                env=env, cwd=root, creationflags=NO_WINDOW)
        log(result.stdout + result.stderr)
        if result.returncode or not config.is_file():
            raise WorkbenchError(f"avdmanager could not create {name}. See output above.")
    config.write_text(patch_config(config.read_text(encoding="utf-8"), TABLET_PROFILE),
                      encoding="utf-8")
    log(f"Tablet emulator ready: {name} ({package})\n")
    return folder
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_emulators -v`
Expected: 7 tests, `OK`

- [ ] **Step 5: Wire the `emulator` subcommand into `secondbuild.py`**

Add the import below the existing imports:

```python
import emulators
```

Add these functions above `def main():`:

```python
def stderr_log(text):
    print(text, file=sys.stderr, end="", flush=True)


def emulator_commands(parser):
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="List Android virtual devices.")
    tablet = actions.add_parser("create-tablet", help="Create or refresh the SecondBuild tablet AVD.")
    tablet.add_argument("--name", default=emulators.TABLET_NAME)
    tablet.add_argument("--api", type=int, default=36)


def handle_emulator(options):
    if options.action == "list":
        return {"avds": emulators.list_avds()}
    folder = emulators.create_tablet(stderr_log, options.name, options.api)
    return {"avd": str(folder), "name": options.name}
```

In `main()`, register the parser after the `progress_commands(...)` line:

```python
    emulator_commands(commands.add_parser("emulator", help="List or create Android emulators."))
```

Replace the dispatch block:

```python
        result = (handle_progress(options) if options.command == "progress"
                  else run_operation(options))
```

with:

```python
        handlers = {"progress": handle_progress, "emulator": handle_emulator}
        result = handlers.get(options.command, run_operation)(options)
```

Add `subprocess.CalledProcessError` to the caught exceptions so a failing `emulator -list-avds` is reported cleanly. Change the `except (OSError, ...)` line to:

```python
    except (OSError, ValueError, TypeError, KeyError, WorkbenchError,
            subprocess.CalledProcessError) as error:
```

and add `import subprocess` at the top of `secondbuild.py`.

- [ ] **Step 6: Add a CLI test**

Append to `tests/test_cli.py` inside `class CliSmoke`:

```python
    def test_help_lists_emulator_command(self):
        result = run_cli("emulator", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("create-tablet", result.stdout)
```

Run: `python -m unittest discover -s tests -t . -v`
Expected: all tests `OK`

- [ ] **Step 7: Create the tablet on this PC (real run)**

```powershell
python secondbuild.py emulator create-tablet
python secondbuild.py emulator list
```

Expected:
- The first command prints `{"avd": "C:\\Users\\Hany-Tech\\.android\\avd\\SecondBuild_Tablet_API_36.avd", "name": "SecondBuild_Tablet_API_36"}`. The `devices.xml` error may appear in stderr; that's harmless.
- The list includes `SecondBuild_Tablet_API_36`, `Tahany_API_36`, and `Tahany_QA`.

- [ ] **Step 8: Boot and verify the tablet**

```powershell
$sdk = 'D:\Skills\Remote\remotehub\.tooling\sdk'
Start-Process "$sdk\emulator\emulator.exe" -ArgumentList '-avd','SecondBuild_Tablet_API_36','-no-snapshot-save'
& "$sdk\platform-tools\adb.exe" wait-for-device
& "$sdk\platform-tools\adb.exe" devices -l
```

Find the new serial (for example `emulator-5558`; `emulator-5556` is the running phone), then:

```powershell
& "$sdk\platform-tools\adb.exe" -s emulator-5558 shell getprop sys.boot_completed   # 1
& "$sdk\platform-tools\adb.exe" -s emulator-5558 shell getprop ro.build.version.sdk # 36
& "$sdk\platform-tools\adb.exe" -s emulator-5558 shell wm size                      # Physical size: 2560x1600
```

Expected: `1`, `36`, `Physical size: 2560x1600`. A swapped order (1600x2560) is fine before rotation. If boot hangs on hardware acceleration, check that Windows Hypervisor Platform is enabled and report it; don't change system settings without asking.

Then install StarrNote on the tablet as a first sanity check:

```powershell
& "$sdk\platform-tools\adb.exe" -s emulator-5558 install -r 'D:\Skills\StarNote\Setup\StarrNote-1.0.0.apk'
& "$sdk\platform-tools\adb.exe" -s emulator-5558 shell monkey -p app.starrnote.android -c android.intent.category.LAUNCHER 1
```

Expected: `Success`, and StarrNote opens in landscape.

- [ ] **Step 9: Commit**

```powershell
git add emulators.py tests/test_emulators.py tests/test_cli.py secondbuild.py
git commit -m "Add tablet emulator creation command"
```

---

# Phase 1: Project memory

Project memory gives every decision, reference, and requirement a permanent home inside the workspace:

```
<workspace>/project/
  preferences.json          [{"id","rule","scope","added"}]
  requirements.json         [{"id","screen","given","when","then","devices","scenario","status","added"}]
  screens.json              [{"id","name","controls":[...],"questions":[...],"answered":[...]}]
  references/references.json  [{"id","file","screen","role","device","orientation","note","sha256","original","added"}]
  references/<id>.<ext>
  decisions.jsonl           {"time","action","record"} one per line, append-only
```

Scopes: `global`, `screen:<name>`, `device:phone|tablet`, `target:android|web`.

### Task 1.1: Project workspaces and scoped preferences

**Files:**
- Create: `project_memory.py`
- Create: `tests/test_project_memory.py`
- Modify: `workbench.py:202` (accept kind `project`) and `workbench.py:447-451` (refuse to build it)

**Interfaces:**
- Consumes: nothing from earlier tasks (stdlib only)
- Produces:
  - Constants `PROJECT`, `PREFERENCES`, `REQUIREMENTS`, `SCREENS`, `REFERENCES`, `REFERENCE_INDEX`, `DECISIONS`, `SCOPE`, `ROLES`, `DEVICES`, `ORIENTATIONS`, `RUN_DEVICES`, `REFERENCE_TYPES`
  - `slug(text: str) -> str`
  - `project_dir(workspace: Path) -> Path` (raises `ValueError` if memory is missing)
  - `read_list(path: Path) -> list[dict]`, `write_list(path: Path, items: list[dict]) -> None`
  - `init_project(workspace: Path) -> Path` (returns `<workspace>/project`)
  - `new_project(parent: Path, name: str, source: Path | None = None) -> Path` (returns the workspace root)
  - `add_preference(workspace: Path, rule: str, scope: str = "global") -> dict`
  - `applies(scope: str, *, screen=None, device=None, target=None) -> bool`
  - `list_preferences(workspace: Path, *, screen=None, device=None, target=None) -> list[dict]`

- [ ] **Step 1: Write the failing tests**

`tests/test_project_memory.py`:

```python
import json
import tempfile
import unittest
from pathlib import Path

import project_memory as memory
from workbench import WorkbenchError, Workspace, build


class Base(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.workspace = memory.new_project(self.root, "StarrNote")

    def tearDown(self):
        self._temporary.cleanup()

    def decisions(self):
        path = self.workspace / memory.PROJECT / memory.DECISIONS
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class ProjectWorkspace(Base):
    def test_new_project_layout(self):
        folder = self.workspace / memory.PROJECT
        for name in (memory.PREFERENCES, memory.REQUIREMENTS, memory.SCREENS):
            self.assertEqual(memory.read_list(folder / name), [])
        self.assertEqual(memory.read_list(folder / memory.REFERENCES / memory.REFERENCE_INDEX), [])
        self.assertTrue((folder / memory.DECISIONS).is_file())
        info = json.loads((self.workspace / "workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(info["kind"], "project")
        self.assertEqual(info["name"], "StarrNote")
        self.assertFalse(info["rebuildable"])
        self.assertTrue(self.workspace.name.startswith("starrnote-project-"))

    def test_new_project_links_source_in_place(self):
        source = self.root / "StarNote"
        source.mkdir()
        workspace = memory.new_project(self.root, "StarrNote", source)
        info = json.loads((workspace / "workspace.json").read_text(encoding="utf-8"))
        self.assertEqual(info["source"], str(source.resolve()))

    def test_new_project_rejects_missing_source(self):
        with self.assertRaises(FileNotFoundError):
            memory.new_project(self.root, "X", self.root / "missing")

    def test_init_is_idempotent_and_keeps_data(self):
        memory.add_preference(self.workspace, "Launch offline")
        memory.init_project(self.workspace)
        self.assertEqual(len(memory.list_preferences(self.workspace)), 1)

    def test_init_requires_existing_folder(self):
        with self.assertRaises(ValueError):
            memory.init_project(self.root / "nope")

    def test_project_dir_requires_memory(self):
        with self.assertRaises(ValueError):
            memory.project_dir(self.root)

    def test_workspace_load_accepts_project_and_build_refuses(self):
        workspace = Workspace.load(self.workspace)
        self.assertEqual(workspace.kind, "project")
        with self.assertRaises(WorkbenchError) as raised:
            build(workspace, lambda text: None)
        self.assertIn("project workspace", str(raised.exception))


class Preferences(Base):
    def test_add_preference_normalizes_and_logs(self):
        record = memory.add_preference(self.workspace, "  Pen settings   follow me into every note ")
        self.assertEqual(record["rule"], "Pen settings follow me into every note")
        self.assertEqual(record["scope"], "global")
        self.assertEqual(record["id"], "pen-settings-follow-me-into-every-note")
        self.assertEqual(self.decisions()[-1]["action"], "preference")

    def test_duplicate_rule_text_gets_unique_id(self):
        first = memory.add_preference(self.workspace, "Launch offline")
        second = memory.add_preference(self.workspace, "Launch offline", "device:tablet")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["id"], "launch-offline-2")

    def test_rejects_bad_scope_and_empty_rule(self):
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "Rule", "everywhere")
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "Rule", "device:watch")
        with self.assertRaises(ValueError):
            memory.add_preference(self.workspace, "   ")

    def test_list_filters_by_scope(self):
        memory.add_preference(self.workspace, "Launch offline")
        memory.add_preference(self.workspace, "Weekly planners start Saturday", "screen:Planner")
        memory.add_preference(self.workspace, "Snap pages vertically", "screen:Notes")
        memory.add_preference(self.workspace, "Right-side tool rail", "device:tablet")
        notes = [item["rule"] for item in memory.list_preferences(self.workspace, screen="notes")]
        self.assertEqual(notes, ["Launch offline", "Snap pages vertically", "Right-side tool rail"])
        phone = [item["rule"] for item in memory.list_preferences(self.workspace, device="phone")]
        self.assertNotIn("Right-side tool rail", phone)
        self.assertEqual(len(memory.list_preferences(self.workspace)), 4)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_project_memory -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'project_memory'`

- [ ] **Step 3: Implement the first part of `project_memory.py`**

```python
"""Project memory: references, scoped preferences, requirements, screen map and decisions."""

from __future__ import annotations

import json
import os
import re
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
```

- [ ] **Step 4: Teach `workbench.py` about project workspaces**

In `Workspace.load` (line 202), change:

```python
        if kind not in {"apk", "managed", "native"} or Path(project).name != project:
```

to:

```python
        if kind not in {"apk", "managed", "native", "project"} or Path(project).name != project:
```

and change the `rebuildable` default on line 204 from `kind != "native"` to `kind not in {"native", "project"}`.

In `build()`, directly after the native check (after line 448), add:

```python
    if workspace.kind == "project":
        raise WorkbenchError("This is a project workspace. Building it needs a linked "
                             "Gradle or web source, which arrives with the build paths phase.")
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_project_memory -v`
Expected: 11 tests, `OK`

Run: `python -m unittest discover -s tests -t . -v`
Expected: all `OK`

- [ ] **Step 6: Commit**

```powershell
git add project_memory.py tests/test_project_memory.py workbench.py
git commit -m "Add project workspaces and scoped preferences"
```

---

### Task 1.2: References, requirements, and screen map

**Files:**
- Modify: `project_memory.py` (append functions)
- Modify: `tests/test_project_memory.py` (append test classes)

**Interfaces:**
- Consumes: everything produced by Task 1.1
- Produces:
  - `add_reference(workspace: Path, file: Path, screen: str, role: str, device: str | None = None, orientation: str | None = None, note: str = "") -> dict`
  - `list_references(workspace: Path, *, screen: str | None = None) -> list[dict]`
  - `add_requirement(workspace: Path, screen: str, given: str, when: str, then: str, devices=("emulator",), scenario: str | None = None) -> dict`
  - `list_requirements(workspace: Path, *, screen: str | None = None) -> list[dict]`
  - `upsert_screen(workspace: Path, name: str, controls=(), questions=()) -> dict`
  - `answer_question(workspace: Path, screen: str, question: str, answer: str) -> dict`
  - `list_screens(workspace: Path) -> list[dict]`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_project_memory.py` (above `if __name__ == "__main__":`):

```python
class References(Base):
    def make_file(self, name="shot.png", data=b"\x89PNG fake"):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_add_reference_copies_and_indexes(self):
        source = self.make_file()
        record = memory.add_reference(self.workspace, source, "Notes", "target",
                                      device="tablet", orientation="landscape",
                                      note="Tool rail on the right")
        self.assertEqual(record["id"], "notes-target")
        self.assertEqual(record["file"], "references/notes-target.png")
        copied = self.workspace / memory.PROJECT / record["file"]
        self.assertEqual(copied.read_bytes(), source.read_bytes())
        self.assertEqual(len(record["sha256"]), 64)
        self.assertEqual(memory.list_references(self.workspace, screen="notes")[0]["id"],
                         "notes-target")
        self.assertEqual(self.decisions()[-1]["action"], "reference")

    def test_second_reference_same_screen_role_gets_new_id(self):
        memory.add_reference(self.workspace, self.make_file(), "Notes", "target")
        second = memory.add_reference(self.workspace, self.make_file("b.jpg"), "Notes", "target")
        self.assertEqual(second["id"], "notes-target-2")
        self.assertEqual(second["file"], "references/notes-target-2.jpg")

    def test_rejects_bad_inputs(self):
        source = self.make_file()
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, self.make_file("a.exe"), "Notes", "target")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "goal")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "target", device="watch")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "Notes", "target", orientation="flat")
        with self.assertRaises(ValueError):
            memory.add_reference(self.workspace, source, "  ", "target")
        with self.assertRaises(FileNotFoundError):
            memory.add_reference(self.workspace, self.root / "missing.png", "Notes", "target")


class Requirements(Base):
    def test_add_requirement(self):
        record = memory.add_requirement(
            self.workspace, "Notes", "Notes > Continuous vertical, 2+ pages",
            "drag up half a page and release", "both pages remain visible",
            devices=("emulator", "physical", "emulator"), scenario="scenarios/notes-halfway.json")
        self.assertEqual(record["id"], "notes-both-pages-remain-visible")
        self.assertEqual(record["devices"], ["emulator", "physical"])
        self.assertEqual(record["status"], "not-run")
        self.assertEqual(memory.list_requirements(self.workspace, screen="NOTES")[0]["id"],
                         record["id"])
        self.assertEqual(memory.list_requirements(self.workspace, screen="Books"), [])

    def test_requirement_needs_all_parts_and_valid_devices(self):
        with self.assertRaises(ValueError) as raised:
            memory.add_requirement(self.workspace, "Notes", "", "drag", "")
        self.assertIn("given", str(raised.exception))
        self.assertIn("then", str(raised.exception))
        with self.assertRaises(ValueError):
            memory.add_requirement(self.workspace, "Notes", "a", "b", "c", devices=("tablet",))


class Screens(Base):
    def test_upsert_merges_without_duplicates(self):
        memory.upsert_screen(self.workspace, "Notes", controls=["Pen: opens pen settings"],
                             questions=["Should the rail hide while writing?"])
        screen = memory.upsert_screen(self.workspace, "notes",
                                      controls=["Pen: opens pen settings", "Eraser: erases"])
        self.assertEqual(screen["name"], "Notes")
        self.assertEqual(screen["controls"], ["Pen: opens pen settings", "Eraser: erases"])
        self.assertEqual(len(memory.list_screens(self.workspace)), 1)

    def test_answer_question_moves_it(self):
        memory.upsert_screen(self.workspace, "Notes", questions=["Hide rail while writing?"])
        screen = memory.answer_question(self.workspace, "notes", "Hide rail while writing?",
                                        "Yes, keep only undo and pen")
        self.assertEqual(screen["questions"], [])
        self.assertEqual(screen["answered"][0]["answer"], "Yes, keep only undo and pen")
        self.assertEqual(self.decisions()[-1]["action"], "answer")

    def test_answer_unknown_question_raises(self):
        memory.upsert_screen(self.workspace, "Notes")
        with self.assertRaises(ValueError):
            memory.answer_question(self.workspace, "Notes", "Nope?", "x")
        with self.assertRaises(ValueError):
            memory.answer_question(self.workspace, "Books", "Nope?", "x")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_project_memory -v`
Expected: FAIL with `AttributeError: module 'project_memory' has no attribute 'add_reference'`

- [ ] **Step 3: Implement the functions**

Add `import hashlib` and `import shutil` to the imports in `project_memory.py`, then append:

```python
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
    folder = project_dir(workspace)
    items = read_list(folder / REQUIREMENTS)
    record = {"id": unique_id(items, slug(f"{fields['screen']} {fields['then']}")), **fields,
              "devices": devices, "scenario": scenario, "status": "not-run", "added": now()}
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_project_memory -v`
Expected: 19 tests, `OK`

- [ ] **Step 5: Commit**

```powershell
git add project_memory.py tests/test_project_memory.py
git commit -m "Add references, requirements and screen map to project memory"
```

---

### Task 1.3: Project status

**Files:**
- Modify: `project_memory.py` (append `project_status`)
- Modify: `tests/test_project_memory.py` (append `Status` class)

**Interfaces:**
- Consumes: Tasks 1.1–1.2
- Produces: `project_status(workspace: Path) -> dict` with keys:
  - `workspace`, `kind`, `name`, `source`
  - `counts` (`preferences`, `requirements`, `references`, `screens`)
  - `screens_without_target_reference`, `requirements_without_scenario`, `requirements_by_status`
  - `open_questions`, `last_decision`, `last_build`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_project_memory.py`:

```python
class Status(Base):
    def test_status_summarizes_gaps(self):
        shot = self.root / "t.png"
        shot.write_bytes(b"x")
        memory.upsert_screen(self.workspace, "Notes", questions=["Hide rail?"])
        memory.upsert_screen(self.workspace, "Library")
        memory.add_reference(self.workspace, shot, "Notes", "target")
        memory.add_preference(self.workspace, "Launch offline")
        memory.add_requirement(self.workspace, "Notes", "a", "b", "c")
        (self.workspace / "builds" / "build-0001").mkdir(parents=True)
        status = memory.project_status(self.workspace)
        self.assertEqual(status["kind"], "project")
        self.assertEqual(status["name"], "StarrNote")
        self.assertEqual(status["counts"], {"preferences": 1, "requirements": 1,
                                            "references": 1, "screens": 2})
        self.assertEqual(status["screens_without_target_reference"], ["Library"])
        self.assertEqual(status["requirements_without_scenario"], ["notes-c"])
        self.assertEqual(status["requirements_by_status"], {"not-run": 1})
        self.assertEqual(status["open_questions"], [{"screen": "Notes", "question": "Hide rail?"}])
        self.assertEqual(status["last_decision"]["action"], "requirement")
        self.assertTrue(status["last_build"].endswith("build-0001"))

    def test_status_on_empty_project(self):
        status = memory.project_status(self.workspace)
        self.assertIsNone(status["last_decision"])
        self.assertIsNone(status["last_build"])
```

- [ ] **Step 2: Run to verify it fails**

Run: `python -m unittest tests.test_project_memory.Status -v`
Expected: FAIL with `AttributeError: ... 'project_status'`

- [ ] **Step 3: Implement**

Add `from collections import Counter` to the imports, then append:

```python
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
    builds = sorted((path for path in builds_dir.glob("build-*") if path.is_dir()),
                    key=lambda path: path.stat().st_mtime) if builds_dir.is_dir() else []
    decisions = (folder / DECISIONS).read_text(encoding="utf-8").splitlines()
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
```

- [ ] **Step 4: Run to verify it passes**

Run: `python -m unittest tests.test_project_memory -v`
Expected: 21 tests, `OK`

- [ ] **Step 5: Commit**

```powershell
git add project_memory.py tests/test_project_memory.py
git commit -m "Add project status summary"
```

---

### Task 1.4: CLI commands for project memory

**Files:**
- Modify: `secondbuild.py`
- Create: `tests/test_cli_memory.py`

**Interfaces:**
- Consumes: all `project_memory` functions from Tasks 1.1–1.3, plus `handlers` and `stderr_log` from Task 0.2
- Produces the CLI (all print one JSON object):

| Command | Output |
|---|---|
| `project new --name N --output DIR [--source DIR]` | `{"workspace": path}` |
| `project init WS` | `{"project": path}` |
| `project status WS` | status dict |
| `pref add WS "rule" [--scope S]` | record |
| `pref list WS [--screen S] [--device phone\|tablet] [--target android\|web]` | `{"preferences": [...]}` |
| `ref add WS FILE --screen S --role target\|current [--device D] [--orientation O] [--note T]` | record |
| `ref list WS [--screen S]` | `{"references": [...]}` |
| `req add WS --screen S --given G --when W --then T [--device emulator\|physical\|browser]... [--scenario P]` | record |
| `req list WS [--screen S]` | `{"requirements": [...]}` |
| `screen add WS NAME [--control C]... [--question Q]...` | screen |
| `screen answer WS NAME "question" "answer"` | screen |
| `screen list WS` | `{"screens": [...]}` |

- [ ] **Step 1: Write the failing end-to-end test**

`tests/test_cli_memory.py`:

```python
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_cli import run_cli


def ok(*args):
    result = run_cli(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class MemoryCli(unittest.TestCase):
    def test_full_memory_round_trip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "StarNote"
            source.mkdir()
            workspace = ok("project", "new", "--name", "StarrNote", "--output", root,
                           "--source", source)["workspace"]
            ok("pref", "add", workspace, "Launch offline")
            ok("pref", "add", workspace, "Weekly planners start Saturday",
               "--scope", "screen:Planner")
            planner = ok("pref", "list", workspace, "--screen", "Planner")["preferences"]
            self.assertEqual(len(planner), 2)
            shot = root / "notes.png"
            shot.write_bytes(b"png")
            reference = ok("ref", "add", workspace, shot, "--screen", "Notes", "--role", "target",
                           "--device", "tablet", "--orientation", "landscape")
            self.assertEqual(reference["file"], "references/notes-target.png")
            ok("req", "add", workspace, "--screen", "Notes", "--given", "Continuous vertical",
               "--when", "drag half a page and release", "--then", "both pages stay visible",
               "--device", "emulator", "--device", "physical")
            ok("screen", "add", workspace, "Notes", "--control", "Pen: opens pen settings",
               "--question", "Hide rail while writing?")
            ok("screen", "answer", workspace, "Notes", "Hide rail while writing?", "Yes")
            status = ok("project", "status", workspace)
            self.assertEqual(status["counts"], {"preferences": 2, "requirements": 1,
                                                "references": 1, "screens": 1})
            self.assertEqual(status["open_questions"], [])
            self.assertEqual(status["source"], str(source.resolve()))

    def test_errors_exit_1_with_message(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = ok("project", "new", "--name", "X", "--output", temporary)["workspace"]
            result = run_cli("pref", "add", workspace, "Rule", "--scope", "everywhere")
            self.assertEqual(result.returncode, 1)
            self.assertIn("SecondBuild: Scope must be", result.stderr)
            missing = run_cli("pref", "list", temporary)
            self.assertEqual(missing.returncode, 1)
            self.assertIn("Run project init first", missing.stderr)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run to verify it fails**

Run: `python -m unittest tests.test_cli_memory -v`
Expected: FAIL with `AssertionError` (argparse prints `invalid choice: 'project'` in stderr)

- [ ] **Step 3: Implement the subcommands in `secondbuild.py`**

Add the import:

```python
import project_memory as memory
```

Add above `def main():`:

```python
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
```

In `main()`, after the `emulator_commands(...)` line:

```python
    memory_commands(commands)
```

Extend the dispatch dictionary:

```python
        handlers = {"progress": handle_progress, "emulator": handle_emulator,
                    **{name: handle_memory for name in MEMORY_COMMANDS}}
```

Change the final print so non-ASCII text (for example Arabic notes) stays readable while stdout stays valid JSON:

```python
    print(json.dumps(result, ensure_ascii=False))
```

and add `sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")` next to the existing `sys.stderr.reconfigure(...)` line.

- [ ] **Step 4: Run to verify it passes**

Run: `python -m unittest discover -s tests -t . -v`
Expected: all tests `OK` (about 30)

- [ ] **Step 5: Commit**

```powershell
git add secondbuild.py tests/test_cli_memory.py
git commit -m "Add project memory CLI commands"
```

---

### Task 1.5: Skill and README updates, plus StarrNote pilot memory

**Files:**
- Modify: `skills/secondbuild/SKILL.md`
- Modify: `README.md`

- [ ] **Step 1: Add the project memory section to `SKILL.md`**

Insert before the final paragraph ("Prefix the examples with ..."):

```markdown
## Project memory

Use project memory whenever the user wants to build or change an app toward a reference.

1. At the start of every session, run `project status "<workspace>"` and continue from its open questions, gaps and last build. For a new project, run `project new --name "<name>" --output "<parent>" [--source "<project folder>"]`. Link existing source folders in place.
2. Before changing code for any user correction, record it: `pref add` for rules (scope `global`, `screen:<name>`, `device:phone|tablet` or `target:android|web`) or `req add` for testable behavior with `--screen`, `--given`, `--when` and `--then`. Name the screen in every requirement.
3. Store each screenshot, recording or sketch with `ref add --screen --role target|current`, including `--device` and `--orientation` when known. Add each screen's controls and open questions with `screen add`, and record answers with `screen answer`.
4. Before building, read `pref list --screen "<screen>"` for every screen you change, so rules from other screens and devices still apply.
5. To test on a tablet, create the emulator with `emulator create-tablet`. Label results as emulator or physical.
```

- [ ] **Step 2: Add a README section**

Insert after the "Command line" section's code block:

````markdown
### Project memory and emulators

```powershell
python secondbuild.py emulator create-tablet
python secondbuild.py project new --name "StarrNote" --output "C:\Workspaces" --source "D:\Skills\StarNote"
python secondbuild.py pref add "<workspace>" "Weekly planners start Saturday" --scope "screen:Planner"
python secondbuild.py ref add "<workspace>" "C:\shots\notes-target.png" --screen Notes --role target --device tablet --orientation landscape
python secondbuild.py req add "<workspace>" --screen Notes --given "Continuous vertical" --when "drag half a page and release" --then "both pages stay visible"
python secondbuild.py project status "<workspace>"
```

Project memory lives in the workspace's `project` folder: scoped preferences, references, requirements, the screen map and an append-only decision log.
````

- [ ] **Step 3: Refresh the installed skill**

Run: `.\Install-Skill.ps1 -Update`
Expected: prints the installed `SKILL.md` paths with no error.

- [ ] **Step 4: Create the StarrNote pilot memory (real run)**

```powershell
$parent = Join-Path $env:USERPROFILE 'SecondBuild Workspaces'
$ws = (python secondbuild.py project new --name StarrNote --output $parent --source 'D:\Skills\StarNote' | ConvertFrom-Json).workspace
python secondbuild.py pref add $ws "Pen settings follow me into every note"
python secondbuild.py pref add $ws "Launch fully offline"
python secondbuild.py pref add $ws "Weekly planners start Saturday" --scope "screen:Planner"
python secondbuild.py req add $ws --screen Notes --given "Notes > Continuous vertical, 2+ pages" --when "drag up half a page and release" --then "both pages remain visible" --device emulator --device physical
python secondbuild.py req add $ws --screen Notes --given "Notes > Page by page" --when "drag a page more than halfway and release" --then "the view snaps to the next page vertically or horizontally" --device emulator
python secondbuild.py req add $ws --screen Notes --given "Fountain pen, any zoom" --when "draw one fast and one slow stroke" --then "each stroke has a tapered entrance and exit, a fuller middle and smooth edges" --device physical
python secondbuild.py project status $ws
```

Expected: the status shows 3 preferences and 3 requirements, and all 3 requirements are listed under `requirements_without_scenario`. Phase 5 adds the scenarios. Report the workspace path to the user.

- [ ] **Step 5: Commit**

```powershell
git add skills/secondbuild/SKILL.md README.md
git commit -m "Document project memory and tablet emulator"
```

**Phase 1 is done when:** all unit tests pass, `verify.py` behavior is unchanged, the StarrNote pilot workspace exists with its first rules and requirements, and the tablet emulator boots at 2560x1600 on API 36.

---

# Phase 2: Resolve and discover (outline)

**Goal:** `secondbuild.py start "<anything>"` turns one input into a project workspace with a discovery report.

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 2.1 Input classifier | `resolver.py`, `tests/test_resolver.py` | `classify(text) -> {"type": "play_url"\|"package_id"\|"apk"\|"gradle_dir"\|"web_dir"\|"web_url"\|"name", "value": str}` | Unit tests cover each type, including a Play URL with `id=` and `D:\Skills\StarNote` → `gradle_dir` |
| 2.2 Play search by name | `public_app.py` (+ `search(name) -> list[{"title","package","publisher"}]`) | Parses `https://play.google.com/store/search?q=<name>&c=apps`, at most 5 results; network failure returns `[]` with a reason | Fixture-HTML unit test; real check: "StarNote" returns candidates and the user confirms one |
| 2.3 Listing media | `public_app.py` (+ `listing_media(package) -> {"screenshots": [url], "video": url\|None}`), `discovery.py` | Downloads images into `project/references/` via `project_memory.add_reference(..., role="target", note="Google Play listing")` | Images saved with sha256; the listing page size limit is reused |
| 2.4 Local and device APK finder | `discovery.py` (`find_local_apks(name) -> [Path]`, `pull_from_device(serial, package, dest) -> [Path]`) | Searches `D:\Skills`, `%USERPROFILE%\Downloads`; `adb shell pm path` + `adb pull` (splits kept together) | Unit test with a temp tree; real check on the tablet emulator after installing a test APK |
| 2.5 Website crawl | `web.py` (`crawl(url, out, max_pages=25) -> dict`) | Same-origin only, respects robots.txt, three viewports (1440/834/390), DOM outline, computed design tokens, Performance timing; stops at any login or CAPTCHA | Works on a local static fixture site served by `http.server` |
| 2.6 `start` command + `discovery.md` | `secondbuild.py`, `discovery.py` (`write_discovery(workspace) -> Path`) | `start "<input>" [--output DIR] [--role reference\|mine]`; adds the reference to an existing project with `--project WS` | The pilot `start "StarNote" --project <ws>` writes `discovery.md` with evidence links and a **gap list** |

---

# Phase 3: Interview and Full View (outline)

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 3.1 Gap → question generator | `interview.py` | `questions(workspace) -> [{"id","topic","question","options":[...],"saves_as":"pref\|req\|screen\|decision"}]`, built from the status gaps plus the fixed topics (purpose, screens, look, feel, rules, device, behavior, branding, risk, done) | Unit test: an empty project yields every topic; answered topics disappear |
| 3.2 Answer recording | `interview.py`, CLI `interview next WS` / `interview answer WS ID "answer"` | Every answer is persisted through `project_memory` and logged in `decisions.jsonl` | Round-trip CLI test |
| 3.3 Full View document | `interview.py` (`write_full_view(workspace) -> Path`) | `project/full-view.md`: screen map, must/nice/won't, scoped rules, requirements, riskiest interaction, devices, done criteria | Snapshot test against a fixture project |
| 3.4 Approval gate | `workbench.py` (`build()` checks `project/full-view.approved.json`), CLI `fullview approve WS` | Build of a project workspace without approval raises `WorkbenchError`, overridable with `--force` | Unit test for both paths |
| 3.5 Skill flow | `SKILL.md` | One question per message, multiple choice preferred, no code before approval | Manual review |

---

# Phase 4: Build paths (outline)

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 4.1 Source detection | `workbench.py` | Project workspace `source` → kind `gradle` (has `settings.gradle(.kts)`) or `web` (has `package.json` or `index.html`) | Unit tests with temp trees |
| 4.2 Gradle build | `workbench.py` (`build_gradle(workspace, scratch, log) -> Path`) | `gradlew.bat :app:assembleDebug :app:lintDebug` with `JAVA_HOME`/`ANDROID_HOME` from settings; copies `app/build/outputs/apk/debug/*.apk` into `builds/build-NNNN/` | Real check: StarrNote builds as build 0001 from `D:\Skills\StarNote` |
| 4.3 Version bump | `workbench.py` (`bump_version_code(gradle_file) -> int`) | Increments `versionCode` in `app/build.gradle(.kts)` and records it in `builds/build-NNNN/build.json`; opt-out with `--no-bump` | Unit test on Groovy and KTS fixtures (StarrNote 22 → 23) |
| 4.4 Web build and preview | `web.py` (`build_web`, `preview(workspace) -> url`) | Uses `npm run build` / `npm run preview` / `npm run dev` when present, otherwise serves static files with `http.server`; waits for the port | Static fixture plus a Vite fixture |
| 4.5 Sequential build numbers + `release.md` | `workbench.py`, `release.py` | `builds/build-0001…`, artifact SHA-256, devices, requirement results | Unit test |

---

# Phase 5: Run on devices (outline)

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 5.1 Device list | `devices.py` (`list_devices() -> [{"serial","label":"emulator"\|"physical","model","android","size","density"}]`) | From `adb devices -l` and `getprop`/`wm size` | Shows the phone emulator, the **SecondBuild tablet**, and any USB or Wi-Fi device |
| 5.2 Emulator boot helper | `emulators.py` (`boot(name, log) -> serial`) | Starts the AVD (for example `SecondBuild_Tablet_API_36`) and waits for `sys.boot_completed=1` | Real boot of the tablet |
| 5.3 Scenario format and replay | `scenarios.py` (`load(path)`, `replay_android(serial, scenario, out, log) -> dict`) | Steps: `launch`, `wait_ms`, `tap`, `swipe`, `stroke` (`input motionevent DOWN/MOVE/UP`), `rotate`, `screenshot`, `assert_text` (uiautomator dump) | The three StarrNote scenarios run on the tablet emulator |
| 5.4 Run command | CLI `run WS [--build N] [--device S] [--scenario X]` | Install, push `project/samples/`, replay, `screencap`, `screenrecord`, logcat filtered to the package; FATAL EXCEPTION or ANR fails the run; writes `results.json` | Requirement statuses update in `requirements.json` |
| 5.5 Offline and matrix | `scenarios.py` | Global "launch offline" rule → `svc wifi disable` + `svc data disable` run; `--matrix` covers phone and tablet × portrait and landscape | Matrix run produces 4 labeled evidence folders |
| 5.6 Pressure replay (Gradle) | `templates/StrokeReplayTest.java`, `scenarios.py` | Optional instrumentation test that injects `MotionEvent`s with pressure from the scenario | Fountain-pen taper visible in the screenshot; documented as instrumentation, not real pen input |

---

# Phase 6: Compare, parity, baselines (outline)

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 6.1 Pillow dependency | `requirements.txt` (`Pillow>=11`), `setup_check.py` (`compare` workflow) | `doctor --workflow compare` | Doctor passes on this PC (Pillow 12.2.0 installed) |
| 6.2 Image compare | `compare.py` (`compare_images(a, b, out, crop_status_bar=True, tolerance=8) -> {"score","diff_png","side_by_side_png"}`) | Resizes to a common viewport, masks the status bar, highlights differences | Unit tests with generated images |
| 6.3 Compare command | CLI `compare WS [--build N]` → `builds/build-N/compare/compare.md` | Pairs references and screenshots by screen and device | StarrNote pilot report |
| 6.4 Parity board | `compare.py` (`write_parity(workspace) -> Path`) | Reference features × status done/partial/missing/won't do, with evidence | Generated from discovery plus requirement results |
| 6.5 Baselines and regressions | CLI `baseline approve WS --screen S`; compare flags unrequested changes | Unit test |
| 6.6 Progress window | `progress.py` | "Open comparison" button and pass/fail summary | Manual check |

---

# Phase 7: Performance (outline)

| Task | Files | Interfaces | Acceptance |
|---|---|---|---|
| 7.1 Startup | `perf.py` (`startup_ms(serial, package, activity) -> int`, median of 5 `am start -W` cold starts) | Recorded in `perf.json` with device facts | Real numbers for StarrNote on phone and tablet emulators |
| 7.2 Frame stats | `perf.py` (`frame_stats(serial, package, scenario) -> {"p50","p90","p99","jank_pct"}`) | `dumpsys gfxinfo <pkg> reset` → replay → `framestats` parsing | Unit test on captured `gfxinfo` output |
| 7.3 Memory | `perf.py` (`memory_pss_kb(serial, package) -> int`) | `dumpsys meminfo` | Parsed from fixture text |
| 7.4 Heavy sample generator | `samples.py` (`dense_notebook`, `large_epub`) | Pushed via `project/samples/` | Dense-note pan scenario measured |
| 7.5 Web timing | `web.py` | Navigation Timing (`domContentLoaded`, `load`, LCP when available) | Fixture site |
| 7.6 Honest labels | `release.py` | Pen latency is always "not measured" unless the user supplies a value | Unit test |

---

# Phase 8: Skill, docs, verification (outline)

| Task | Files | Acceptance |
|---|---|---|
| 8.1 Full skill flow | `skills/secondbuild/SKILL.md`: one input → discovery → interview → Full View approval → riskiest-first prototype → run/compare/perf after every build → release | Manual walkthrough with a fresh agent session |
| 8.2 README | New sections for `start`, interview, run, compare, perf, release, and web | Links valid |
| 8.3 End-to-end checks | `verify.py android-project` (Gradle fixture → build → run on the tablet emulator → compare) and `verify.py web` (static fixture) | Both pass on this PC |
| 8.4 Doctor | `setup_check.py` workflows `gradle`, `emulator`, `compare`, `web` | `doctor` reports each one |

---

## Self-review

- **Spec coverage:**
  - one-input start (2.1, 2.6); Play name search (2.2); listing screenshots (2.3); local and device APK (2.4); website crawl (2.5)
  - interview and Full View approval (Phase 3)
  - Gradle and web builds with version bump (Phase 4)
  - tablet emulator (0.2, used in 5.2 and 5.5); emulator/physical labeling (5.1, 5.4)
  - scenarios, crash capture, offline, matrix (Phase 5); pressure workaround (5.6)
  - compare, parity, baselines (Phase 6); performance and the honest latency label (Phase 7)
  - project status, scoped rules, decision log (Phase 1); skill updates (1.5, 3.5, 8.1)
- **Placeholder scan:** Phases 0–1 contain complete code and commands. Phases 2–8 are scoped outlines by design and each gets its own detailed plan before execution.
- **Type consistency:** `project_memory` names used by the CLI (`new_project`, `init_project`, `project_status`, `add_preference`, `list_preferences`, `add_reference`, `list_references`, `add_requirement`, `list_requirements`, `upsert_screen`, `answer_question`, `list_screens`) match their definitions. `ROLES`, `DEVICES`, `ORIENTATIONS`, and `RUN_DEVICES` back the CLI choices. `emulators.TABLET_NAME` and `create_tablet(log, name, api)` match the CLI handler.
