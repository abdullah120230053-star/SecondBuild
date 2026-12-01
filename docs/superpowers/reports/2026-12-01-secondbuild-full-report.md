# SecondBuild Upgrade Report: Reference to Working App

**Date:** 2026-12-01  
**Repository:** `D:\Skills\SecondBuild` (branch `main`)  
**Remote:** `https://github.com/abdullah120230053-star/SecondBuild.git`  
**Test Suite:** **190 unit & CLI tests passing (`OK`)** (`python -m unittest discover -s tests -t .`)  

---

## 1. Executive Summary

SecondBuild has been upgraded from an APK/.NET/PE inspector and rebuilder into an end-to-end **"Reference to Working App"** workbench built directly into SecondBuild and its agent skill.

Guided by the StarrNote retrospective notes, the upgrade closes the three gaps that caused rework:
1. **Reference evidence ("what it should look like"):** One-input resolution (`start "<app name | Play URL | APK | local project | website URL>"`), Google Play search & listing screenshot capture, local/device APK discovery, Gradle & web project inspection, website crawling, `ffmpeg` keyframe extraction from user recordings, and automatic `screens.json` seeding.
2. **User corrections & decisions ("how it should feel"):** Persistent workspace memory (`project/`) storing scoped preferences (`global`, `screen:<name>`, `device:phone|tablet`, `target:android|web`), reference media, a screen map, testable requirements, an append-only decision log (`decisions.jsonl`), and a gap-driven interview that produces an explicit **Full View** specification (`project/full-view.md`) with a hard approval gate before building.
3. **Behavioral, visual & performance testing ("what the build actually does"):** Sequential builds (`builds/build-NNNN`) for decoded APKs, Gradle source projects (with transactional `versionCode` bumping), and static/framework websites; scenario replay on emulators, physical devices, and browsers (`screenrecord`, screenshots, UI dumps, accessibility checks, logcat crash/ANR capture, offline toggle, phone/tablet matrix); Pillow side-by-side image diffing, parity boards, and regression baselines; startup/frame/memory performance measurement; heavy sample generators; and reproducible `release.md` summaries.

---

## 2. End-to-End Workflow

```mermaid
flowchart TD
    IN["Single Input: app name, Play link, APK, local folder, or website URL"] --> RES["resolver.classify + discovery.start_project"]
    RES --> DISC["project/discovery.md + discovery.json + screens.json + keyframes"]
    DISC --> INT["interview next / answer (one question at a time from gaps + 10 topics)"]
    INT --> FV["project/full-view.md (Screen Map, Feature Scope, Rules, Reqs, Risk, DoD)"]
    FV --> GATE{"fullview approve?"}
    GATE -- "No (unless --force)" --> INT
    GATE -- "Yes" --> BLD["build: Apktool | Gradle (:app:assembleDebug :app:lintDebug) | Web"]
    BLD --> RUN["run: emulator / physical / browser scenarios, screenrecord, ui-dump, accessibility, logcat"]
    RUN --> CMP["compare + parity + baseline approve"]
    CMP --> PERF["perf: startup median, gfxinfo p50/p90/p99, meminfo PSS / web Navigation Timing + LCP"]
    PERF --> REL["release.md: artifact SHA-256, devices, requirements, Known Gaps, Pen latency: not measured"]
```

---

## 3. Architecture & File Inventory

### Production Modules (`D:\Skills\SecondBuild`)

| File | Size (bytes) | Status | Responsibility |
|---|---:|---|---|
| `secondbuild.py` | 30,495 | Modified | CLI entry point; JSON stdout / UTF-8 stderr; all existing & new subcommands + `--progress` summary emission |
| `workbench.py` | 29,723 | Modified | Existing APK/.NET/PE inspect & build + `project` workspace kind, `detect_project_source`, transactional `bump_version_code`, sequential `next_build_dir`, `build_gradle`, approval gate |
| `project_memory.py` | 12,369 | Created | `project/` workspace creation, scoped preferences, references (SHA-256), requirements, screen map, `decisions.jsonl`, numeric `project_status` |
| `emulators.py` | 12,942 | Created | SDK/AVD discovery, `SecondBuild_Tablet_API_36` creation (`AvdManagerCli` via `java.exe` + `ARB_AVD_DIR`/`--path` + `.ini` repair), `boot()` |
| `resolver.py` | 2,481 | Created | Input classifier (`play_url`, `web_url`, `apk`, `gradle_dir`, `web_dir`, `package_id`, `name`) |
| `public_app.py` | 19,747 | Modified | Existing Google Play lookup + `search()`, `parse_search_results()`, `extract_media()`, `listing_media()` |
| `discovery.py` | 53,997 | Created | `find_local_apks`, `find_local_projects`, `pull_from_device`, `inspect_gradle_source`, `extract_keyframes` (`ffmpeg`), `write_discovery`, `start_project`, `screens.json` seeding |
| `web.py` | 30,229 | Created | `detect_web_project`, `build_web`, `serve_static`, `preview` (framework `npm run preview`/`dev` + static), optional-Playwright `crawl` & `replay_web` |
| `interview.py` | 31,437 | Created | 10 fixed topics + dynamic status/discovery gap questions, `record_answer` (`pref`/`screen`/interview persistence), `write_full_view`, `approve_full_view`, `is_approved` |
| `release.py` | 17,462 | Created | `latest_build_dir`, `write_release` (artifact SHA-256, isolated per-build requirements, device labels, `## Known Gaps`, `"Pen latency: not measured"`) |
| `devices.py` | 4,084 | Created | `adb_executable`, `parse_devices_output`, `list_devices` (`emulator` vs `physical`, model, Android, SDK, size, density) |
| `scenarios.py` | 65,375 | Created | Scenario validation, `stroke_commands`, `detect_crashes`, `audit_accessibility`, `replay_android` (`screenrecord`, `ui-dump.xml`, rotation/wifi/logcat cleanup), `run_workspace` (Android + web + `--matrix`), `generate_pressure_test` |
| `compare.py` | 20,917 | Created | Pillow `compare_images` (resize, 4% status bar crop, red `diff.png`, `side-by-side.png`), `approve_baseline`, `compare_build`, `write_parity` |
| `perf.py` | 9,906 | Created | `parse_am_start`, `parse_gfxinfo`, `parse_meminfo`, `measure_android`, `measure_web` (Navigation Timing + LCP, optional Playwright) |
| `samples.py` | 7,562 | Created | Deterministic `generate_dense_notebook` and valid EPUB 3 `generate_large_epub` |
| `progress.py` | 7,803 | Modified | Live Tk progress viewer + `"Open comparison"` button and `summary` status rendering |
| `setup_check.py` | 3,077 | Modified | `doctor` checks across 9 workflows (`apk-inspect`, `apk-build`, `dotnet`, `rea`, `drag-drop`, `gradle`, `emulator`, `compare`, `web`) |
| `verify.py` | 18,343 | Modified | Existing `android`, `dotnet`, `native` checks + new `web` and `android-project` end-to-end checks |
| `apk_analysis.py` | 16,132 | Unchanged | APK manifest/resource/JADX feature inventory |
| `app.py` | 25,387 | Unchanged | Tkinter desktop workbench GUI |
| `ui_style.py` | 3,431 | Unchanged | Shared Tkinter dark theme |

### Templates, Config, Docs & Tests

- **Template:** `templates/StrokeReplayTest.java` (5,087 bytes) — AndroidJUnit4 instrumentation template injecting `MotionEvent` pressure curves for Gradle projects.
- **Dependencies & Ignore:** `requirements.txt` (`tkinterdnd2==0.7.0`, `Pillow>=11`), `.gitignore` (ignores `__pycache__/`, `tools.local.json`, `.avd/`).
- **Skill & Docs:** `skills/secondbuild/SKILL.md` (6,343 bytes), `README.md` (12,736 bytes), `docs/superpowers/plans/2026-12-01-reference-to-working-app.md` (77,867 bytes).
- **Unit & CLI Tests (15 test modules in `tests/`):**
  `test_cli.py`, `test_emulators.py`, `test_project_memory.py`, `test_cli_memory.py`, `test_resolver.py`, `test_public_app.py`, `test_discovery.py`, `test_web.py`, `test_interview.py`, `test_build_paths.py`, `test_scenarios.py`, `test_compare.py`, `test_perf.py`, `test_cli_full.py`, `test_setup_check.py`.

---

## 4. Phase-by-Phase Implementation, Audit & Fix Log

Every phase underwent an independent **Build → Read-Only Audit → Fix → Re-Check (`PASS`)** cycle.

| Phase | Scope Delivered | Audit Gaps Found & Resolved | Re-Check |
|---|---|---|---|
| **0 · Foundations & Tablet Emulator** | Connected repo to `origin`; added `unittest` harness (`tests/test_cli.py`); built `emulators.py` (`AvdManagerCli` via `java.exe`, `ARB_AVD_DIR` / `--path`, `pixel_tablet` landscape profile on API 36). | Added `_sdk_env()` passing `ANDROID_AVD_HOME` into `list_avds`/`create_tablet`/`boot`, missing `<name>.ini` auto-repair, waiting on still-booting matching AVDs without spawning duplicates, and mocked unit tests. | **PASS** |
| **1 · Project Memory** | Built `project_memory.py` (`preferences.json`, `requirements.json`, `screens.json`, `references/`, `decisions.jsonl`, `project_status()`); wired `project`, `pref`, `ref`, `req`, `screen` CLI commands; seeded StarrNote pilot workspace. | Guarded `decisions.jsonl` blank lines in `project_status()`, switched `last_build` sorting to numeric `build-NNNN` order, and normalized whitespace-only `scenario` to `None`. | **PASS** |
| **2 · Resolve & Discover** | Built `resolver.py`, Play `search()`/`listing_media()` in `public_app.py`, `discovery.py`, `web.py` (`detect_web_project`, `build_web`, `serve_static`, optional-Playwright `crawl` & `replay_web`), and `start` CLI. | Added `app/build.gradle(.kts)` detection, `ffmpeg` keyframe extraction (`extract_keyframes`, `extract_reference_keyframes`), `find_local_projects`, `features` export, `screens.json` seeding, Play listing dedupe, APK `aapt2` badging, `pull_from_device` fallback, `search_results` return, `## Website Crawl`/`## Reference Keyframes` in `discovery.md`, CSS `boxShadow`/`margin`/`gap`/full `links`, `USER_AGENT` `robots.txt` check, and Playwright launch-error wrapping. | **PASS** |
| **3 · Interview & Full View** | Built `interview.py` (10 fixed topics + dynamic status gap questions, `project/full-view.md`, `full-view.approved.json` gate) and `interview`/`fullview` CLI commands. | Added discovery-driven questions (`confirm_package`, `crawl_gate`, `confirm_local_project`, `link_source`), persisted `pref`/`screen` topic answers, added `current` + `target` screenshots to `## Screen Map`, and added `## Feature Scope`, `## Riskiest Interaction & Replay Scenario`, `## Target Devices & Performance Targets`, and `## Definition of Done`. | **PASS** |
| **4 · Build Paths & Release** | Extended `workbench.py` (`gradle` + `web` builds, Groovy/KTS `versionCode` bump, sequential `builds/build-NNNN`, approval gate + `--force`/`--no-bump`) and created `release.py`. | Added Kotlin DSL `versionCode.set(...)` & `version_name`, made Gradle `versionCode` bump transactional (restores file on failure), prevented stale requirement statuses leaking from `requirements.json` onto untested builds, added `updated_requirements` merging & `## Known Gaps` in `release.md`, and added `web.preview()` (`npm run preview`/`dev` + static). | **PASS** |
| **5 · Devices, Scenarios & Run** | Created `devices.py`, `emulators.boot()`, `scenarios.py`, `templates/StrokeReplayTest.java`, and `device`/`emulator boot`/`run` CLI commands. | Added numeric `_latest_build_dir`, `audit_accessibility()`, `ui-dump.xml` + `accessibility.json` persistence, background `screenrecord.mp4` capture/pull, `try...finally` wifi/data/rotation/logcat cleanup, web scenario runs (`label: "browser"`), per-scenario error isolation, multi-device `"partial"` status, and `generate_pressure_test()`. | **PASS** |
| **6 · Compare, Parity & Baselines** | Created `compare.py` (`compare_images`, `compare_build`, `approve_baseline`, `write_parity`), added `Pillow>=11` to `requirements.txt`, added `"Open comparison"` + `summary` to `progress.py`, wired `compare`/`parity`/`baseline`. | Fixed `_resolve_build_dir` to sort numerically by `build-NNNN` first, expanded `compare_build` to all `IMAGE_SUFFIXES`, and wired `summary=` emission on `run` and `compare` progress events. | **PASS** |
| **7 · Performance & Samples** | Created `perf.py` (`parse_am_start`, `parse_gfxinfo`, `parse_meminfo`, `measure_android`) and `samples.py` (`generate_dense_notebook`, `generate_large_epub`), wired `perf` & `sample`. | Added `perf.measure_web()` (Navigation Timing + buffered LCP, `device_label: "browser"`, `"pen_latency": "not measured"`), added `--scenario` replay support to `perf` CLI, and routed web builds in `handle_perf`. | **PASS** |
| **8 · Doctor, Verify & Skill/Docs** | Added `gradle`, `emulator`, `compare`, `web` workflows to `setup_check.py`; added `web` & `android-project` targets to `verify.py`; updated `SKILL.md` & `README.md`; synced `Install-Skill.ps1 -Update`. | Fixed broken closing quote on line 20 of `SKILL.md`, refined wording, expanded `README.md` (`Supported inputs`, `Tool setup`, `verify.py` examples), and re-synced `.agents` & `.claude` installed skill copies. | **PASS** |

---

## 5. Workspace Layout & CLI Reference

### Workspace Structure

```text
<workspace>/
  workspace.json                kind: apk | managed | native | project (+ source link)
  editable/  reference/         APK/managed decompile & reference folders (unchanged)
  project/
    discovery.md / .json        Resolved sources, Play info, crawl summary, keyframes, gaps
    interview.json              Recorded interview answers
    full-view.md                Approved specification (Screen Map, Scope, Rules, Reqs, Risk, DoD)
    full-view.approved.json     Approval gate stamp
    preferences.json            Scoped rules (global | screen:<name> | device:phone|tablet | target:android|web)
    screens.json                Screen map (controls, open/answered questions)
    requirements.json           Testable requirements + per-device status
    parity.md                   Feature/screen parity status board
    decisions.jsonl             Append-only decision log
    references/                 Target/current screenshots, videos, keyframes/
    baselines/                  Approved screen baselines for regression checks
    scenarios/                  Replayable JSON interaction scripts
    samples/                    Generated/representative heavy files (dense notebook, large EPUB)
  builds/build-0001/
    <artifact>                  APK or staged web directory
    build.json                  Build number, kind, source, version_code/name, forced flag
    evidence/<label>-<serial>/  Screenshots, screenrecord.mp4, ui-dump.xml, accessibility.json, logcat.txt
    compare/                    compare.md, compare.json, diff.png, side-by-side.png
    perf.json                   Startup median, frame stats (p50/p90/p99, jank %), PSS KB / web timings
    results.json                Per-scenario run pass/fail/assertions/crashes
    release.md                  Artifact SHA-256, devices, requirements, Known Gaps, Pen latency: not measured
```

### CLI Commands (`python secondbuild.py <command>`)

All commands emit **one JSON object on stdout** and **UTF-8 logs on stderr**:

- **Existing (preserved):** `inspect`, `build [--force] [--no-bump] [--progress P]`, `progress start|note|finish|view`, `doctor [--workflow W]`
- **Emulators & Devices:** `emulator list`, `emulator create-tablet [--name N] [--api 36] [--path DIR]`, `emulator boot [--name N] [--timeout SEC]`, `device list`
- **Project Memory:** `project new --name N --output DIR [--source DIR]`, `project init WS`, `project status WS`, `pref add|list`, `ref add|list`, `req add|list`, `screen add|answer|list`
- **Discovery, Interview & Full View:** `start <input> [--output DIR] [--role reference|mine] [--project WS] [--offline]`, `interview next WS`, `interview answer WS ID ANSWER`, `fullview write WS`, `fullview approve WS [--note TEXT]`
- **Run, Compare, Perf, Samples & Release:** `run WS [--build N] [--device S] [--scenario X] [--offline] [--matrix] [--progress P]`, `compare WS [--build N] [--progress P]`, `parity WS`, `baseline approve WS --screen S [--build N]`, `perf WS [--build N] [--device S] [--scenario X] [--package P] [--activity A] [--runs N]`, `sample generate WS --kind notebook|epub [--size-kb N] [--strokes N]`, `release WS [--build N] [--pen-latency TEXT]`

---

## 6. Verification & Live Checks Observed

1. **Full Unit & CLI Test Suite (`python -m unittest discover -s tests -t .`):**
   - **190 tests ran, `OK`** (0 failures, 0 errors, 0 skipped).
   - Note: Web crawl/replay/timing browser tests use mocked Playwright (`sys.modules`) against real local `http.server` fixtures; Android `run`/`perf`/`emulator.boot` unit tests mock `adb`/`gradlew` while real SDK/emulator checks ran separately below.
2. **Sample Verification Targets:**
   - `python verify.py web` — exited `0` (`Static web workflow, local server, and release summary verified.`).
   - `python verify.py android-project` — exited `0` (`Android Gradle project classification, inspection, and versionCode bump verified.`).
3. **Toolchain Readiness (`python secondbuild.py doctor`):**
   - `paths_found: true` for **all 9 workflows**: `apk-inspect`, `apk-build`, `dotnet`, `rea`, `drag-drop`, `gradle`, `emulator`, `compare` (`Pillow 12.2.0`), and `web` (`playwright 1.65.2` + Chromium installed).
4. **Live Headless Chromium Smoke Check (`web.serve_static` + `perf.measure_web`):**
   - Served a static HTML fixture over `127.0.0.1` and measured live browser timings in headless Chromium: `device_label: "browser"`, `domContentLoadedMs: 141.8`, `loadMs: 142.1`, `ttfbMs: 125.3`, `lcpMs: 164`, `pen_latency: "not measured"`.
5. **Live Tablet Emulator & StarrNote Verification:**
   - Created `SecondBuild_Tablet_API_36` (`pixel_tablet`) with data on `D:\Skills\SecondBuild\.avd\SecondBuild_Tablet_API_36.avd` (`.ini` pointer at `C:\Users\Hany-Tech\.android\avd\SecondBuild_Tablet_API_36.ini`), bypassing `C:` free-space limits (`8.49 GB` free vs `154.79 GB` on `D:`).
   - Booted cleanly (`sys.boot_completed: 1`, `ro.build.version.sdk: 36`, `wm size: Physical size: 2560x1600`), installed `D:\Skills\StarNote\Setup\StarrNote-1.0.0.apk` (`Success`), and launched `app.starrnote.android`.
   - `python secondbuild.py device list` verified attached `emulator-5556` (`emulator`, Android 16 / SDK 36, `1100x720`, density `160`).
6. **Installed Skill Sync (`.\Install-Skill.ps1 -Update`):**
   - Verified identical SHA-256 sync for `C:\Users\Hany-Tech\.agents\skills\secondbuild\SKILL.md` and `C:\Users\Hany-Tech\.claude\skills\secondbuild\SKILL.md`.
7. **StarrNote Pilot Workspace (`C:\Users\Hany-Tech\SecondBuild Workspaces\starrnote-project-000ac82dbd`):**
   - Linked in place to `D:\Skills\StarNote` (unmodified), seeded with 3 initial rules (`"Pen settings follow me into every note"`, `"Launch fully offline"`, `"Weekly planners start Saturday"` scoped to `screen:Planner`) and 3 requirements (`Notes` continuous vertical halfway drag, `Notes` page-by-page snap, `Notes` fountain pen fast/slow stroke).
   - Generated `project/discovery.md`, `project/full-view.md`, and `project/parity.md`.

---

## 7. Git Commit History (`main`, before report commit)

```text
93a4e53 Fix Phase 6-8 compare sorting, perf scenario/web timing and skill docs
2ade9a8 Fix Phase 4-5 builds, release gaps, screenrecord, accessibility and web runs
8e2a258 Fix Phase 2-3 discovery keyframes, screens, web crawl and Full View
c728cc5 Polish Phase 0-1 emulator boot and project memory tests
dbb8d56 Fix Phase 0-1 emulator env/boot and project memory edge cases
d2e5241 Add doctor workflows, verify targets and full skill workflow
1cc57be Wire full Reference to Working App CLI commands
27384d8 Add performance measurement and heavy sample generators
06f7237 Add image comparison, parity board and baselines
18aed99 Add device listing, scenario replay and crash capture
037678c Add Gradle and web build paths, version bump and release records
b35b4b0 Add gap-driven interview and Full View approval
8c76763 Add one-input resolver, discovery and website helpers
0d63a90 Document project memory and tablet emulator
6e38f3f Support custom AVD data directory for tablet emulator
0471a5e Add tablet emulator and project memory CLI commands
cf0b5bb Add project memory, references, requirements, screen map and status
c3bde1c Add unittest harness and CLI smoke tests
6e499fe Harden first-run setup and partial APK review
2760be1 Publish SecondBuild and animated documentation
1c826bd Initial commit
```

---

## 8. Honest Limits & Next Steps

### Honest Limits
- **App name → Reference APK:** Google Play does not serve APK binaries directly. SecondBuild searches local folders (`D:\Skills`, `Downloads`) and pulls from connected `adb` devices; otherwise it relies on public Play metadata/screenshots and never uses third-party APK mirrors.
- **Pen pressure & latency:** `adb shell input` cannot inject stylus pressure or measure hardware pen-to-ink latency. Pressure replay is supported via the `templates/StrokeReplayTest.java` instrumentation test template for Gradle projects, and `perf.json` / `release.md` always label pen latency as `not measured` unless measured externally.

### Recommended Next Steps
1. **Complete the StarrNote pilot interview:** Run `start "StarNote" --project "C:\Users\Hany-Tech\SecondBuild Workspaces\starrnote-project-000ac82dbd" --role reference` (online) to pull StarNote reference screenshots, complete `interview next` / `interview answer` → `fullview approve`, boot `SecondBuild_Tablet_API_36` (`python secondbuild.py emulator boot`), and run `build` → `run` → `compare` → `perf` → `release`.
2. **Test the updated skill in Codex:** Open a new Codex session and invoke `$secondbuild` with an app name, APK, or URL to validate the end-to-end agent experience.
