<div align="center">

<img src="assets/intro.gif" alt="SecondBuild. Drop an APK, review its features, then edit and rebuild." width="900">

# SecondBuild

**Find out what an app does before deciding what to change.**

A Windows workbench for APK feature review, editable workspaces, and separate test builds.

[Quick start](#quick-start) · [Supported inputs](#supported-inputs) · [Codex and Claude Code](#codex-and-claude-code) · [Tool setup](#tool-setup)

</div>

## From APK to test build

![Animated demo of the SecondBuild desktop app opening an APK, showing its feature review, jumping to layout evidence, and building a signed test APK.](assets/apk-workflow.gif)

1. **Drop an APK.** SecondBuild opens a local feature review with declared screens, permissions, deep links, UI resources, and possible features found in code. Each finding points to its evidence.
2. **Review before editing.** Use **Jump to a section** to find layouts, menus, or navigation resources. **Open report** opens the Markdown copy. The same workspace also contains a JSON report.
3. **Edit and rebuild.** Open **Editable files** in your editor. **Build** creates a fresh output folder, and **Tool output** shows the commands and diagnostics. APK test builds are aligned, signed with a per-workspace development key, and signature-verified.

Use SecondBuild with applications you own or have permission to modify. Subscription and licensing behavior is preserved. The desktop app and CLI work without an AI account.

## Quick start

On Windows, install Python 3.10 or newer with Tkinter. Clone the repo and install drag-and-drop support.

```powershell
git clone https://github.com/abdullah120230053-star/SecondBuild.git
cd SecondBuild
python -m pip install -r requirements.txt
```

Configure the [toolchain for your input](#tool-setup). Run `python secondbuild.py doctor` to check which tools SecondBuild can find, then double-click [SecondBuild.cmd](SecondBuild.cmd) or run `python app.py`. The file picker also works with Tkinter alone.

Drop an APK on the application card to start. For an EXE or DLL, choose the file and click **Inspect app**. Use **Desktop options** for companion DLLs or REA. Workspaces default to `SecondBuild Workspaces` in your Windows profile. Use **Open workspace** to return to a previous review or build.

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

Start a new local session and use `$secondbuild` in Codex or `/secondbuild` in Claude Code. For an APK, the skill presents the feature review and waits for your editing instructions. It can also research the official listing and publisher documentation when web access is available.

The **SecondBuild Progress** window shows the agent’s reported steps and live tool output. Open the report, workspace, or latest build directly. Use **Watch agent run…** to reopen a local journal after closing the window.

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
| **Web (optional)** | Playwright is optional for live website crawling, Playwright scenario replay, and browser performance metrics (`pip install playwright && playwright install chromium`). Static web staging, local serving, and `verify.py web` work without Playwright. |
| **.NET** | [.NET SDK 10.0.404](https://dotnet.microsoft.com/en-us/download/dotnet/10.0) and [ILSpyCmd 11.2.0.10050](https://www.nuget.org/packages/ilspycmd/11.2.0.10050) were tested. Install with `dotnet tool install --global ilspycmd --version 11.2.0.10050`. Set `ARB_DOTNET` or `ARB_ILSPYCMD` for non-default paths. ILSpyCmd accepts its executable or .NET tool shim. |
| **Native, optional** | REA 6.7.0 and Node 24.14.1 were tested for PE reports. Install with `npm install --prefix C:\tools\secondbuild-rea rea-agents@6.7.0` and set `ARB_REA_CLI` to `node_modules\rea-agents\scripts\rea.mjs` within that prefix. See the [REA Windows Ghidra setup](https://github.com/skywalklab/reverse-engineer-anything/blob/main/docs/providers/windows-ghidra-p0.md) for optional pseudocode. |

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

SecondBuild supports structured reference-to-working-app development following a 5-step loop:

1. **One-input intake (`start`):** Start with an app name, Google Play link, APK path, local project folder, or website URL via `python secondbuild.py start "<input>" --output "<parent>" [--role reference|mine] [--project "<ws>"] [--offline]`.
2. **Interview to Full View:** Read `project/discovery.md`, run `python secondbuild.py interview next "<ws>"` and record answers with `python secondbuild.py interview answer`.
3. **Full View approval gate:** Run `python secondbuild.py fullview write "<ws>"` and obtain explicit approval via `python secondbuild.py fullview approve "<ws>"`.
4. **Prototype riskiest interaction first & build loop:** Run `build "<ws>"`, `run "<ws>"`, `compare "<ws>"`, `perf "<ws>"`, and `release "<ws>"`. Use `baseline approve` to accept screens and `parity "<ws>"` to track feature coverage.
5. **Honest reporting:** Always label results `emulator`, `physical`, or `browser`.

### New CLI Commands

- `start`: Initialize workspace from app name, link, APK, folder, or URL.
- `interview next` / `interview answer`: Interactive requirements gathering.
- `fullview write` / `fullview approve`: Generate and approve Full View specification.
- `device list`: List connected ADB devices.
- `emulator list` / `emulator boot` / `emulator create-tablet`: Manage Android AVDs.
- `run`: Run Android scenarios against a build.
- `compare`: Compare build screenshots against references and baselines.
- `parity`: Track reference feature coverage in `project/parity.md`.
- `baseline approve`: Approve a build screenshot as a visual baseline.
- `perf`: Measure startup, frame, and memory metrics.
- `sample generate`: Generate heavy test samples (EPUB / notebook).
- `release`: Write release summaries.
- `verify.py web` and `verify.py android-project`: Additional verification scripts.

## Command line

```powershell
python secondbuild.py inspect "C:\apps\sample.apk" --output "C:\Workspaces" --public-lookup
python secondbuild.py inspect "C:\apps\Sample.exe" --output "C:\Workspaces" --companions "C:\apps\lib"
python secondbuild.py build "C:\Workspaces\the-created-workspace"
```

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

The CLI writes JSON results to stdout and UTF-8 logs to stderr. Use `doctor --workflow apk-inspect` to check one workflow and get a nonzero exit code when a prerequisite is missing. Doctor checks paths and Python module availability. The sample checks verify tool execution. APK inspection returns `feature_report` and `feature_data`. For live progress, run `python secondbuild.py progress start --title "Review app"` and pass `--progress "<journal>"` to `inspect` or `build`. Run `python secondbuild.py progress --help` for notes, completion, and reopening.

<details>
<summary>Repeat the sample checks</summary>

```powershell
python verify.py android --android-jar "C:\Android\Sdk\platforms\android-36\android.jar" --adb "C:\Android\Sdk\platform-tools\adb.exe" --serial emulator-5554
python verify.py dotnet
python verify.py native
python verify.py web
python verify.py android-project
```

Start the Android emulator before running the Android check. The sample checks have verified the APK review before editing, APK signing and the changed label on API 36, a C# edit that changes the sample’s output from 22 to 42, an REA PE resources report, the static web workflow with local server and release summary (`verify.py web`), and Android Gradle classification/inspection/`versionCode` bumping (`verify.py android-project`). The rebuild checks also confirm a failed attempt shows diagnostics and leaves earlier outputs intact.

</details>
