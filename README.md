<div align="center">

<img src="assets/intro.gif" alt="SecondBuild — One Input to Full View to Verified Build" width="900">

# SecondBuild

**Find out what an app does, lock in a Full View, and build verified test copies.**

A Windows workbench & AI agent skill for **APK feature review**, **Reference-to-Working-App development** (Android Gradle & websites), **automated visual/device testing**, and **.NET / Native PE inspection**.

![Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-0A0E1A?style=flat-square&logo=windows&logoColor=38BDF8)
![Python](https://img.shields.io/badge/Python-3.10%2B-0A0E1A?style=flat-square&logo=python&logoColor=38BDF8)
![Android](https://img.shields.io/badge/Android-API%2036%20%7C%20Gradle-0A0E1A?style=flat-square&logo=android&logoColor=34D399)
![Playwright](https://img.shields.io/badge/Web-Static%20%7C%20Framework%20%7C%20Playwright-0A0E1A?style=flat-square&logo=playwright&logoColor=818CF8)
![Tests](https://img.shields.io/badge/Tests-193%20Passing-0A0E1A?style=flat-square&logoColor=34D399)

[Desktop Studio](#desktop-studio) · [Reference to Working App](#reference-to-working-app) · [Supported Inputs](#supported-inputs) · [Quick Start](#quick-start) · [Codex & Claude Code](#codex-and-claude-code) · [CLI Reference](#command-line) · [Tool Setup](#tool-setup)

</div>

---

## Desktop Studio

![Animated preview of the redesigned SecondBuild desktop workbench featuring the Midnight Forge dark theme, animated blueprint pipeline canvas, breathing status indicator, and neon shimmer progress bar.](assets/ui-preview.gif)

- **Midnight Forge UI with live motion:** Animated blueprint pipeline canvas that reacts to drag-and-drop hover and active builds, breathing status halo, traveling cyan-to-violet header accent, and glowing shimmer progress bar.
- **Zero-account local workbench:** The desktop app (`python app.py` / [SecondBuild.cmd](SecondBuild.cmd)) and CLI (`secondbuild.py`) run completely locally without an AI subscription.
- **Non-destructive workspaces:** Original APKs, executables, and linked source folders stay untouched; every test build lands in its own sequential folder (`builds/build-0001`, `build-0002`, …).

---

## Reference to Working App

![Animated 5-step walkthrough of SecondBuild's Reference to Working App loop: one-input start, gap-driven interview, Full View approval gate, Gradle build & tablet emulator run, and visual diff + release summary.](assets/reference-workflow.gif)

Send **one input** — an app name, Google Play link, APK path, local Gradle/web folder, or website URL — and SecondBuild drives a structured 5-step loop:

1. **Resolve & Discover (`start`):** Classifies the input, searches Google Play or local folders, downloads listing screenshots, extracts `ffmpeg` keyframes from user recordings, seeds `project/screens.json`, and writes `project/discovery.md` with an explicit gap list.
2. **Interview & Project Memory (`interview`, `pref`, `ref`, `req`, `screen`):** Walks through gaps and product rules one question at a time, storing scoped preferences (`global`, `screen:<name>`, `device:phone|tablet`, `target:android|web`), references, and testable requirements in `project/` plus an append-only `decisions.jsonl`.
3. **Full View Approval Gate (`fullview write` / `fullview approve`):** Generates `project/full-view.md` (Screen Map with target & current screenshots, Feature Scope, Rules, Requirements, Riskiest Interaction, Target Devices, Definition of Done). Building is blocked until you approve it (unless `--force` is passed).
4. **Build, Replay & Audit (`build`, `run`, `emulator`, `device`):** Builds Apktool APKs, Gradle debug APKs (with transactional `versionCode` bumping), or static/framework websites; replays JSON interaction scenarios across phone/tablet emulators, physical devices, or Playwright browsers with `screenrecord.mp4`, UI dumps, Android accessibility audits, offline checks, and logcat crash/ANR capture.
5. **Compare, Measure & Ship (`compare`, `parity`, `baseline`, `perf`, `release`):** Produces Pillow side-by-side diffs and regression flags against approved baselines, tracks feature parity in `project/parity.md`, measures cold-start/frame/memory or web Navigation Timing + LCP metrics, and writes `release.md` with artifact SHA-256 and honest `emulator`/`physical`/`browser` + `Pen latency: not measured` labels.

---

## From APK to Signed Test Build

![Animated demo of the SecondBuild desktop app opening an APK, showing its feature review, jumping to layout evidence, and building a signed test APK.](assets/apk-workflow.gif)

1. **Drop an APK.** SecondBuild opens an evidence-backed local feature review with declared screens, permissions, deep links, UI resources, and code clues.
2. **Review before editing.** Jump to layouts, menus, or navigation resources. Open the Markdown report (`apk-features.md`) or inspect `apk-features.json`.
3. **Edit and rebuild.** Edit resources, manifest, or smali in `editable/` while reading JADX Java-like output in `reference/`. **Build** repacks with Apktool, zipaligns, signs with a per-workspace development key, and verifies the signature.

> Use SecondBuild only with applications you own or have permission to modify. Subscription and licensing behavior is preserved. Reference assets are used strictly for visual comparison and are never shipped.

---

## Quick Start

On Windows 10/11, install **Python 3.10+** (with Tkinter), clone the repository, and install dependencies:

```powershell
git clone https://github.com/abdullah120230053-star/SecondBuild.git
cd SecondBuild
python -m pip install -r requirements.txt
```

For live website crawling, browser scenario replay, and browser performance metrics (optional):

```powershell
python -m pip install playwright
python -m playwright install chromium
```

Configure your local paths in [Tool Setup](#tool-setup), verify everything with `doctor`, and launch the desktop studio:

```powershell
python secondbuild.py doctor
python app.py
```

---

## Supported Inputs

| Input | Inspect & Discover | Build & Verify |
| --- | --- | --- |
| **Standalone Android APK** | Full feature review (`apk-features.md/.json`), JADX `reference/`, editable Apktool `editable/`. | Repack with Apktool, zipalign, sign, and verify test APK. |
| **Android Split / Partial APK** | Partial manifest/code review labeling missing coverage. | Standalone APK required for rebuild. |
| **Android Gradle Project** | Inspect `applicationId`, `versionCode`/`versionName`, activities, README, and seed `screens.json` (`start`). | `gradlew.bat :app:assembleDebug :app:lintDebug` (transactional `versionCode` bump), emulator/device scenario replay, compare, perf, release. |
| **Website (Static or Framework)** | Same-origin Playwright crawl across desktop (1440), tablet (834), and phone (390) with CSS design tokens, DOM outline, and `robots.txt` compliance. | Stage static files or run `npm run build`, local `preview()`, Playwright scenario replay, visual diff, Navigation Timing + LCP. |
| **Windows .NET EXE or DLL** | Decompile C# project with ILSpyCmd and import companion assemblies. | Build with `.NET` SDK (`Release`). |
| **Native Windows PE** | REA PE resources report + optional Ghidra pseudocode. | Reference material only. |

---

## Codex and Claude Code

Install or refresh the shared agent skill from PowerShell:

```powershell
.\Install-Skill.ps1
```

Start a new session and invoke **`$secondbuild`** in Codex or **`/secondbuild`** in Claude Code. The skill automatically uses the local CLI, opens the animated **SecondBuild Progress** window for live tool output and comparison links, interviews you to build an approved Full View, and waits for your sign-off before editing or building.

<details>
<summary>Skill installation options</summary>

- `-Client Codex` or `-Client Claude` installs for one client only.
- `-Project C:\path\to\project` installs inside a specific project folder.
- `-Update` refreshes existing installations from this checkout.

</details>

---

## Command Line

Every command outputs **one JSON object on stdout** and **UTF-8 logs on stderr**.

### Reference-to-Working-App Loop

```powershell
# 1. Start from an app name, Play URL, APK, local folder, or website URL
python secondbuild.py start "StarNote" --output "$env:USERPROFILE\SecondBuild Workspaces" --role reference
python secondbuild.py start "D:\Skills\StarNote" --project "<workspace>" --role mine --offline

# 2. Project memory, scoped preferences, references, requirements & interview
python secondbuild.py pref add "<workspace>" "Weekly planners start Saturday" --scope "screen:Planner"
python secondbuild.py ref add "<workspace>" "C:\shots\notes-target.png" --screen Notes --role target --device tablet --orientation landscape
python secondbuild.py req add "<workspace>" --screen Notes --given "Continuous vertical" --when "drag half a page and release" --then "both pages stay visible"
python secondbuild.py interview next "<workspace>"
python secondbuild.py interview answer "<workspace>" purpose "Personal tablet notebook"

# 3. Generate & approve Full View (unlocks build gate)
python secondbuild.py fullview write "<workspace>"
python secondbuild.py fullview approve "<workspace>"

# 4. Tablet emulator, build, run, compare, perf & release
python secondbuild.py emulator create-tablet
python secondbuild.py emulator boot
python secondbuild.py device list
python secondbuild.py build "<workspace>"
python secondbuild.py run "<workspace>" --matrix --offline
python secondbuild.py compare "<workspace>"
python secondbuild.py baseline approve "<workspace>" --screen Notes
python secondbuild.py parity "<workspace>"
python secondbuild.py perf "<workspace>" --scenario stroke
python secondbuild.py sample generate "<workspace>" --kind epub --size-kb 2048
python secondbuild.py release "<workspace>"
```

### APK, .NET & Progress CLI

```powershell
python secondbuild.py inspect "C:\apps\sample.apk" --output "C:\Workspaces" --public-lookup
python secondbuild.py inspect "C:\apps\Sample.exe" --output "C:\Workspaces" --companions "C:\apps\lib"
python secondbuild.py build "C:\Workspaces\the-created-workspace"
python secondbuild.py progress start --title "Review app"
python secondbuild.py project status "<workspace>"
python secondbuild.py doctor
```

---

## Tool Setup

Set paths in environment variables or in a gitignored `tools.local.json` file beside `app.py` (environment variables take precedence):

| Workflow | Tools & Settings |
| --- | --- |
| **Android (APK, Gradle, Emulator)** | JDK 17 (`JAVA_HOME`), Android SDK (`ANDROID_HOME` with `build-tools`, `platform-tools/adb.exe`, `emulator`, `cmdline-tools`), `ARB_APKTOOL_JAR` ([Apktool 3.0.3](https://github.com/iBotPeaches/Apktool/releases/tag/v3.0.3)), `ARB_JADX_JAR` ([JADX 1.5.7](https://github.com/skylot/jadx/releases/tag/v1.5.7)). Optional `ARB_AVD_DIR` to store large AVD data on another drive (e.g., `D:`). |
| **Visual Comparison** | `Pillow>=11` (installed via `requirements.txt`) for `compare` and `baseline approve`. |
| **Web (Optional Browser)** | `playwright` + Chromium (`pip install playwright && playwright install chromium`) for `web.crawl`, Playwright scenario replay, and browser `perf`. Static staging and `verify.py web` work without Playwright. |
| **.NET** | [.NET SDK 10](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) (`ARB_DOTNET`) and `ilspycmd` (`ARB_ILSPYCMD`). |
| **Native PE (Optional)** | `rea-agents` (`ARB_REA_CLI`) and optional Ghidra provider. |

<details>
<summary>Example <code>tools.local.json</code></summary>

```json
{
  "JAVA_HOME": "C:/tools/jdk-17",
  "ANDROID_HOME": "C:/Android/Sdk",
  "ARB_APKTOOL_JAR": "C:/tools/apktool-3.0.3.jar",
  "ARB_JADX_JAR": "C:/tools/jadx-1.5.7-all.jar",
  "ARB_AVD_DIR": "D:/SecondBuild/.avd"
}
```

</details>

---

## Verification & Documentation

Run the unit & CLI test suite or targeted end-to-end sample checks:

```powershell
python -m unittest discover -s tests -t .
python verify.py web
python verify.py android-project
python verify.py dotnet
python verify.py native
python verify.py android --android-jar "C:\Android\Sdk\platforms\android-36\android.jar" --adb "C:\Android\Sdk\platform-tools\adb.exe" --serial emulator-5554
```

See the full architecture and verification report in [docs/superpowers/reports/2026-12-01-secondbuild-full-report.md](docs/superpowers/reports/2026-12-01-secondbuild-full-report.md).
