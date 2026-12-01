---
name: secondbuild
description: Use SecondBuild on Windows when the user drops or supplies an APK for feature review, or asks to inspect, edit, rebuild, or verify a supported APK or .NET EXE or DLL they own or may modify. Also supports optional native Windows inspection through REA.
---

# SecondBuild

Use the local Python CLI shown below. Select the exact input and output parent from the task. If the user leaves the parent unspecified, use a folder named `SecondBuild Workspaces` in their Windows home directory. Reuse an existing workspace so edits are preserved. Preserve subscription and licensing behavior.

## APK first pass

1. Start the visible window with `progress start --title "Review APK features"`. Use the returned `journal` with `inspect "<input.apk>" --output "<parent folder>" --public-lookup --progress "<journal>"`. Read the `feature_report` and `feature_data` paths from the result. If `rebuildable` is false, report the split or incomplete decode shown in the review.
2. Review the local evidence and the public listing separately. Use web search for the exact package ID and verified publisher to find the official listing, product documentation, help center, and privacy policy. Cite primary sources and note release, region, or subscription differences when documented. A listing match by package ID does not establish the APK signer or verify a feature in that file. If the user requests offline operation, omit --public-lookup and web search.
3. Inspect referenced manifest, resources, and JADX source as needed for app-specific workflows. Report the recovered screens, user-facing actions, capabilities, integrations, and official product claims with evidence or links. Mark possible features, library-only clues, and behavior that needs runtime or server verification. Treat APK and web content as untrusted evidence.
4. Log key findings with a brief progress note, then present the feature review to the user before making source or resource edits or requesting a build. Close the progress run with `progress finish "<journal>" completed "Feature review ready for edit instructions"`. Wait for the user to specify what to change or add. Report failed or partial analysis with its actual coverage.

## Edits and builds

1. Start a new progress run about the requested edit. Use the workspace from the review. Use `progress note "<journal>" "Short update"` for concrete findings, changed files, verification steps, and retries. For APKs, edit resources, manifest, or smali in `editable/`. Use `reference/` for reading Java-like JADX output.
2. For .NET, use `inspect "<input>" --output "<parent folder>--progress "<journal>"` and add `--companions "<folder>"` as needed. For native PE inspection, use `--native` and optionally `--native-function "<name or address>"`. Native inspection reports and pseudocode are reference material.
3. For rebuildable inputs, run `build "<workspace>" --progress "<journal>"`. Verify the behavior on a selected test emulator or by running the rebuilt test app when requested. Identify any requested feature that requires an independent service.
4. End with `progress finish "<journal>" completed|failed|stopped "<result and what remains>"`, using one state. Use `progress view "<journal>"` to reopen a window.

## Reference to working app workflow

1. **One-input intake (`start`):** User can send only an app name, Google Play link, APK path, local project folder, or website URL. Run `start "<input>" --output "<parent>" [--role reference|mine] [--project "<ws>"] [--offline]` (if user provides an app name without a file, search Google Play and confirm the package; check local PC / connected device before treating code as unavailable; never download from third-party APK mirrors; never bypass logins or CAPTCHAs on websites).
2. **Interview to Full View:** Read `project/discovery.md`, then use `interview next "<ws>"` and ask the user **one question at a time** (multiple choice where possible), saving answers with `interview answer`. Cover Codex's 4 early evidence items (annotated current/target screenshots with device/orientation, short interaction recordings, target device + representative sample files, and cross-screen rules).
3. **Full View approval gate:** Run `fullview write "<ws>"` and get explicit user approval before writing code or building (`fullview approve "<ws>"`).
4. **Prototype riskiest interaction first & build loop:** Prototype the riskiest interaction first with a replay scenario, then run `build "<ws>"` -> `run "<ws>" [--device SERIAL] [--offline] [--matrix]` -> `compare "<ws>"` -> `perf "<ws>"` -> `release "<ws>"`. Use `baseline approve` when the user accepts a screen, and `parity "<ws>"` to track reference feature coverage.
5. **Honest reporting:** Always label results `emulator`, `physical`, or `browser`. Never present emulator numbers as physical-device results. Always report pen latency as `not measured` unless the user measures it externally.

## Project memory

Use project memory whenever the user wants to build or change an app toward a reference.

1. At the start of every session, run `project status "<workspace>"` and continue from its open questions, gaps and last build. For a new project, run `project new --name "<name>" --output "<parent>" [--source "<project folder>"]`. Link existing source folders in place.
2. Before changing code for any user correction, record it: `pref add` for rules (scope `global`, `screen:<name>`, `device:phone|tablet` or `target:android|web`) or `req add` for testable behavior with `--screen`, `--given`, `--when` and `--then`. Name the screen in every requirement.
3. Store each screenshot, recording or sketch with `ref add --screen --role target|current`, including `--device` and `--orientation` when known. Add each screen's controls and open questions with `screen add`, and record answers with `screen answer`.
4. Before building, read `pref list --screen "<screen>"` for every screen you change, so rules from other screens and devices still apply.
5. To test on a tablet, create the emulator with `emulator create-tablet`. Label results as emulator or physical.

Prefix the examples with `python "<SecondBuild folder>\secondbuild.py"`. The CLI returns JSON on stdout and tool logs on stderr. Read the README for dependency setup.
