<div align="center">

<img src="assets/secondbuild-logo.png" alt="" width="80">

# SecondBuild

**A Windows skill and desktop workbench for app review, rebuilding, and verification.**

Inspect an APK before editing it, or turn reference evidence into an approved Android or web project with replayable tests.

[Quick start](#quick-start) · [Install the skill](#codex-and-claude-code) · [Supported inputs](#supported-inputs) · [Reference workflow](#reference-to-working-app-workflow) · [Verification](#verification)

</div>

## Desktop workbench

![SecondBuild start screen showing the workspace setup panel, Google Play lookup switch, and Choose application button.](assets/secondbuild-workbench.png)

*Preview of the redesigned workbench. The published app currently uses the earlier layout.*

1. **Choose or drop an APK.** Select a file and start inspection, or drop the APK to start the review directly. The review lists declared screens, permissions, deep links, UI resources, and possible features found in code.
2. **Review before editing.** Use **Jump to a section** to find layouts, menus, or navigation resources. **Open report** opens the Markdown copy. The same workspace also contains a JSON report.
3. **Edit and rebuild.** Open **Editable files** in your editor and start a build. **Tool output** shows commands and diagnostics, and **Build output** opens the result. APK test builds are aligned, signed with a per-workspace development key, and signature-verified.

Use SecondBuild with applications you own or have permission to modify. Subscription and licensing behavior is preserved. The desktop app and CLI work without an AI account.

## Quick start

On Windows, install Python 3.10 or newer with Tkinter. Clone the repository and install the Python dependencies.

```powershell
git clone https://github.com/abdullah120230053-star/SecondBuild.git
cd SecondBuild
python -m pip install -r requirements.txt
```

Configure the [toolchain for your input](#tool-setup). Run `python secondbuild.py doctor` to check which tools SecondBuild can find, then double-click [SecondBuild.cmd](SecondBuild.cmd) or run `python app.py`. The file picker works when drag and drop is unavailable.

Workspaces default to `SecondBuild Workspaces` in your Windows profile. Use the folder picker to change that location. In the preview, this picker is in **Workspace setup**, and **Advanced options** contains manual path entry, .NET companion DLLs, and REA inspection options. The preview also adds **Ctrl+O** to choose an application and **Ctrl+Shift+O** to open a workspace.

### Public app lookup

With **Google Play lookup** on, SecondBuild sends the exact package ID to Google Play and displays published metadata, feature topics, and publisher links. The APK and recovered files stay on your machine. Turn lookup off for an offline APK review. **Web search** opens a browser query for the package ID.

A store listing describes the published product. The APK report shows evidence from the supplied file. Features can differ by release, region, and account tier. Cloud services and runtime-only behavior require separate verification.

## Supported inputs

| Input | Inspect | Build |
| --- | --- | --- |
| **Standalone Android APK** | Review APK features. Read JADX output in `reference/` and edit resources, the manifest, or smali in `editable/`. | Repack with Apktool and sign a test APK. |
| **Individual Android split APK** | Review the supplied split when it can be decoded. | A standalone APK is required. |
| **APK with an incomplete decode** | Recover a partial review when Apktool can still read its manifest. The report labels the missing coverage. | A full decode of a standalone APK is required. |
| **Android Gradle project** | Discover activities, `applicationId`, version metadata, and screens from local Gradle source (`start`). | Build a debug APK with `gradlew.bat :app:assembleDebug :app:lintDebug` (auto-bumping `versionCode`), replay scenarios, and measure performance. |
| **Website (static or framework)** | Crawl same-origin pages across desktop, tablet, and phone viewports (`start` / `web.crawl`) or inspect local static/Node source (`package.json` / `index.html`). | Stage static files or run `npm run build`, preview locally, replay Playwright scenarios, and measure browser performance. |
| **Windows .NET EXE or DLL** | Recover a C# project with ILSpyCmd. SecondBuild can locate the managed DLL next to a native .NET launcher and import companion assemblies. | Build with the .NET SDK. Install the targeting pack or resolve references if MSBuild reports them missing. |
| **Native Windows PE** | Use REA for a PE report. With Ghidra configured, supply a function name or address for pseudocode. | Reference material only. |

Some recovered projects need manual repairs. Bundled .NET single-file executables and NativeAOT apps are outside the rebuild workflow. A test APK can update an installation signed with the same key. Use a clean test device if the original package uses a different signer.

## Codex and Claude Code

Install the shared skill from PowerShell.

```powershell
.\Install-Skill.ps1
```

Start a new local session and use `$secondbuild` in Codex or `/secondbuild` in Claude Code. Give the skill an APK, an owned Android or web source folder, or a reference such as an app name, Google Play listing, or website. For an APK rebuild, the skill presents the feature review before editing. For a source project, it collects requirements and presents the Full View specification for approval.

The **SecondBuild Progress** window shows the agent’s reported steps and live tool output. Open the report, workspace, or latest build directly. Use **Watch agent run** to reopen a local journal after closing the window.

See the [skill instructions](skills/secondbuild/SKILL.md) for how the agent chooses an intake path, records user decisions, and reports verification evidence.

<details>
<summary>Skill installation options</summary>

- `-Client Codex` or `-Client Claude` installs for one client.
- `-Project C:\path\to\project` installs for a specific project.
- `-Update` refreshes an existing SecondBuild skill from the same checkout.

</details>

## Tool setup

Set paths in the environment or in a `tools.local.json` object beside `app.py`. Environment variables take precedence. The settings file holds machine-specific paths.

| Workflow | Tools and path settings |
| --- | --- |
| **Android** | JDK 17 via `JAVA_HOME`. Use Android SDK Build Tools 36.0.0 via `ANDROID_HOME` for the SDK root or `ARB_ANDROID_BUILD_TOOLS` for the version folder. Set `ARB_APKTOOL_JAR` to [Apktool 3.0.3](https://github.com/iBotPeaches/Apktool/releases/tag/v3.0.3) and `ARB_JADX_JAR` to `lib/jadx-1.5.7-all.jar` from [JADX 1.5.7](https://github.com/skylot/jadx/releases/tag/v1.5.7). For Gradle builds, scenario replay, and emulator checks, ensure Android SDK `platform-tools` (`adb`), `emulator`, and `cmdline-tools` (`avdmanager`) are available under `ANDROID_HOME` (or on `PATH`). |
| **Visual comparison** | Pillow (`>=11`) is installed via `requirements.txt` for screenshot diffing, side-by-side images, and baseline promotion (`compare` / `baseline approve`). |
| **Web (optional)** | Install [Playwright for Python](https://playwright.dev/python/docs/library) in the interpreter that runs SecondBuild. Run `python -m pip install playwright`, then `python -m playwright install chromium`. SecondBuild uses it for live crawling, browser replay, and performance metrics. Static web staging, local serving, and `verify.py web` work without Playwright. |
| **.NET** | [.NET SDK 10.0.404](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) and [ILSpyCmd 11.2.0.10050](https://www.nuget.org/packages/ilspycmd/11.2.0.10050) were tested. Install with `dotnet tool install --global ilspycmd --version 11.2.0.10050`. Set `ARB_DOTNET` or `ARB_ILSPYCMD` for non-default paths. ILSpyCmd accepts its executable or .NET tool shim. |
| **Native (optional)** | [REA](https://github.com/morluto/rea) supplies PE resource inspection. SecondBuild tested `rea-agents@6.7.0` with Node 24.14.1. Install with `npm install --prefix C:\tools\secondbuild-rea rea-agents@6.7.0` and set `ARB_REA_CLI` to `C:\tools\secondbuild-rea\node_modules\rea-agents\scripts\rea.mjs`. Configure optional read-only pseudocode using the [Windows Ghidra guide](https://github.com/morluto/rea/blob/main/docs/providers/windows-ghidra-p0.md) and the provider requirements for your REA release. |

The skill selects tools by task. It uses REA for native PE evidence, Playwright for browser evidence, the Android emulator and ADB for Android replay, and Pillow for screenshot comparison. It can use an installed specialist skill when extra evidence is needed. Use `python secondbuild.py doctor --workflow rea` or `--workflow web` to check local discovery. A browser run confirms Chromium can launch.

SecondBuild calls the REA CLI for native inspection. To expose REA directly to the agent as well, use the setup instructions in the [official REA repository](https://github.com/morluto/rea#quick-start).

<details>
<summary>Example local Android configuration</summary>

Use absolute paths on your machine. The settings file is ignored by Git.

```json
{
  "JAVA_HOME": "C:/tools/jdk-17",
  "ANDROID_HOME": "C:/Android/Sdk",
  "ARB_APKTOOL_JAR": "C:/tools/apktool_3.0.3.jar",
  "ARB_JADX_JAR": "C:/tools/jadx/lib/jadx-1.5.7-all.jar"
}
```

</details>

## Reference to working app workflow

Use the workspace path returned in the CLI's JSON result for `<ws>` in subsequent commands.

| What you have | Intake command |
| --- | --- |
| An authorized APK to edit and rebuild | `python secondbuild.py inspect "<apk>" --output "<parent>"` |
| An owned Gradle or web source folder | `python secondbuild.py start "<source folder>" --role mine --output "<parent>"` |
| An app name, Play listing, APK, folder, or website to use as a reference | `python secondbuild.py start "<reference>" --role reference --output "<parent>"` |

Add `--project "<ws>"` to a `start` command to attach evidence or link source to an existing project. A reference workspace needs a linked source folder before it can build.

1. **Collect requirements.** Read `project/discovery.md`. Run `python secondbuild.py interview next "<ws>"` and save answers with `python secondbuild.py interview answer "<ws>" "<question-id>" "<answer>"`.
2. **Review Full View.** Run `python secondbuild.py fullview write "<ws>"`, review the specification, then record approval with `python secondbuild.py fullview approve "<ws>"`.
3. **Build and replay.** Save a JSON scenario in `project/scenarios/`. Run `python secondbuild.py build "<ws>"`, then `python secondbuild.py run "<ws>" --scenario "<name>"`. Add `--matrix` to replay across available Android device profiles or desktop, tablet, and phone browser viewports. Resolve failed runs before marking a release verified.
4. **Record evidence.** Use `compare`, `perf`, `parity`, and `release` to record screenshots, timing, feature coverage, and the release summary. Keep emulator, physical-device, and browser results labeled.

### Workflow commands

- `start`: Initialize workspace from app name, link, APK, folder, or URL.
- `interview next` / `interview answer`: Interactive requirements gathering.
- `fullview write` / `fullview approve`: Generate and approve Full View specification.
- `device list`: List connected ADB devices.
- `emulator list` / `emulator boot` / `emulator create-tablet`: Manage Android AVDs.
- `run`: Replay Android or browser scenarios against a build and inspect the JSON result.
- `compare`: Compare build screenshots against references and baselines.
- `parity`: Track reference feature coverage in `project/parity.md`.
- `baseline approve`: Approve a build screenshot as a visual baseline.
- `perf`: Measure startup, frame, and memory metrics.
- `sample generate`: Generate heavy test samples (EPUB / notebook).
- `release`: Write release summaries.
- `verify.py web` and `verify.py android-project`: Additional verification scripts.

### Workflow changes in the preview

- Full View approval expires when the approved specification, scope, or linked source changes.
- A failed replay returns a nonzero status and keeps its JSON diagnostics.
- Visual baselines are scoped to a device or viewport. Use `baseline approve --profile` when several profiles match.
- Web builds keep deployable files in `builds/build-NNNN/site/`. QA output sits alongside that directory, so the artifact hash stays stable as evidence is added.

## Command line

```powershell
python secondbuild.py inspect "C:\apps\sample.apk" --output "C:\Workspaces" --public-lookup
python secondbuild.py inspect "C:\apps\Sample.exe" --output "C:\Workspaces" --companions "C:\apps\lib"
python secondbuild.py build "C:\Workspaces\the-created-workspace"
```

### Project memory and emulators

```powershell
python secondbuild.py emulator create-tablet
python secondbuild.py project new --name "Notebook" --output "C:\Workspaces" --source "C:\apps\Notebook"
python secondbuild.py pref add "<workspace>" "Weekly planners start Saturday" --scope "screen:Planner"
python secondbuild.py pref list "<workspace>" --screen Notes --device tablet --target android
python secondbuild.py ref add "<workspace>" "C:\shots\notes-target.png" --screen Notes --role target --device tablet --orientation landscape
python secondbuild.py req add "<workspace>" --screen Notes --given "Continuous vertical" --when "drag half a page and release" --then "both pages stay visible" --device emulator --scenario "vertical-scroll"
python secondbuild.py project status "<workspace>"
```

Project memory lives in the workspace's `project` folder: scoped preferences, references, requirements, the screen map and an append-only decision log.

The CLI writes JSON results to stdout and UTF-8 logs to stderr. Use `doctor --workflow apk-inspect` to check one workflow and get a nonzero exit code when a prerequisite is missing. Doctor checks paths and Python module availability. The sample checks verify tool execution. APK inspection returns `feature_report` and `feature_data`. For live progress, run `python secondbuild.py progress start --title "Review app"` and pass `--progress "<journal>"` to `inspect` or `build`. Run `python secondbuild.py progress --help` for notes, completion, and reopening.

## Verification

Run the automated test suite and the local toolchain checks relevant to your workflow.

```powershell
python -m unittest discover -s tests -t .
python verify.py android --android-jar "C:\Android\Sdk\platforms\android-36\android.jar" --adb "C:\Android\Sdk\platform-tools\adb.exe" --serial emulator-5554
python verify.py dotnet
python verify.py native
python verify.py web
python verify.py android-project
```

Start the emulator before running the Android check and substitute its serial. `verify.py android` exercises APK review, rebuilding, signing, and launch on an emulator. `verify.py web` checks static staging, serving, and release output. `verify.py android-project` checks Gradle classification, inspection, and `versionCode` bumping. The .NET and native checks use generated Windows fixtures.

The workbench preview passed 192 automated tests, a live Android emulator rebuild, and Chromium replay at desktop, tablet, and phone sizes. The desktop checks covered keyboard file selection, settings focus, and the 900 × 590 window layout.
