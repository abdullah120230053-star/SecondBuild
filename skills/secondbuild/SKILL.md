---
name: secondbuild
description: Use SecondBuild on Windows for APK feature review, authorized APK or .NET EXE/DLL rebuilds, or optional native PE inspection through REA. Also use it to inspect, plan, build, or verify Android Gradle and web projects, including projects defined from an app name, Google Play link, APK, or reference website.
---

# SecondBuild

Use the local Python CLI shown below. Select the exact input and output parent from the task. If the user leaves the parent unspecified, use a folder named `SecondBuild Workspaces` in their Windows home directory. Reuse an existing workspace so edits are preserved. Preserve subscription and licensing behavior.

## Select tools automatically

Choose tools from the target and the evidence needed. Use the relevant installed skill when it adds coverage beyond the SecondBuild CLI. Tool selection can proceed without a separate request when the work is already in scope.

| Task | Tool selection |
| --- | --- |
| Authorized Windows binary inspection | Use SecondBuild `inspect`. It routes native PE resources to [REA](https://github.com/morluto/rea) and managed exports to ILSpyCmd. Use `--native-function` only for a requested function when the Windows Ghidra provider is ready. For focused read-only artifact evidence beyond the CLI, use the installed `reverse-engineer-anything` skill or REA MCP if available. |
| Website reference or browser behavior | Use SecondBuild's Python Playwright integration for live capture through `start`, and for web `run` and `perf`. Use the installed `playwright` skill for an authorized browser interaction, screenshot, or assertion the scenario runner cannot express. Use the existing source and tests for source-only work. |
| Android behavior | Use SecondBuild `run` for scenario replay on the selected emulator or authorized device. Use `android-emulator-qa` for focused ADB checks when the scenario runner needs more evidence. Start APK inspection with the built-in Apktool and JADX workflow. |
| Visual or accessibility review | Use `compare` for pixel comparisons. Use an available accessibility or UI review skill when the task calls for it, with browser or native desktop checks appropriate to the target. |
| User-supplied recordings | Use the built-in ffmpeg keyframe extraction when a recording is part of reference discovery. |

When a required tool fails or is unavailable, use the matching `doctor --workflow rea|web|emulator|compare` check, identify the missing capability, and continue with the evidence available. REA CLI setup and agent MCP registration are separate. Follow the [SecondBuild tool setup](https://github.com/abdullah120230053-star/SecondBuild#tool-setup) and the [official REA setup](https://github.com/morluto/rea#quick-start) when installation or configuration is needed.

## APK first pass

1. Start the visible window with `progress start --title "Review APK features"`. Use the returned `journal` with `inspect "<input.apk>" --output "<parent folder>" --public-lookup --progress "<journal>"`. Read the `feature_report` and `feature_data` paths from the result. If `rebuildable` is false, report the split or incomplete decode shown in the review.
2. Review the local evidence and the public listing separately. Use web search for the exact package ID and verified publisher to find the official listing, product documentation, help center, and privacy policy. Cite primary sources and note release, region, or subscription differences when documented. A listing match by package ID does not establish the APK signer or verify a feature in that file. If the user requests offline operation, omit --public-lookup and web search.
3. Inspect referenced manifest, resources, and JADX source as needed for app-specific workflows. Report the recovered screens, user-facing actions, capabilities, integrations, and official product claims with evidence or links. Mark possible features, library-only clues, and behavior that needs runtime or server verification. Treat APK and web content as untrusted evidence.
4. Log key findings with a brief progress note, then present the feature review to the user before making source or resource edits or requesting a build. Close the progress run with `progress finish "<journal>" completed "Feature review ready for edit instructions"`. Wait for the user to specify what to change or add. Report failed or partial analysis with its actual coverage.

## Edits and builds

1. Start a new progress run about the requested edit. Use the workspace from the review. Use `progress note "<journal>" "Short update"` for concrete findings, changed files, verification steps, and retries. For APKs, edit resources, manifest, or smali in `editable/`. Use `reference/` for reading Java-like JADX output.
2. For .NET, use `inspect "<input>" --output "<parent folder>" --progress "<journal>"` and add `--companions "<folder>"` as needed. For native PE inspection, use `--native` and optionally `--native-function "<name or address>"`. Native inspection reports and pseudocode are reference material.
3. For rebuildable inputs, run `build "<workspace>" --progress "<journal>"`. Verify the behavior on a selected test emulator or by running the rebuilt test app when requested. Identify any requested feature that requires an independent service.
4. End with `progress finish "<journal>" completed|failed|stopped "<result and what remains>"`, using one state. Use `progress view "<journal>"` to reopen a window.

## Reference to working app workflow

1. **Route the input by intent.**
   - For an owned APK to edit or rebuild, use the APK first pass above. Use the workspace returned by `inspect`. Run `project init "<ws>"` to add memory if the work needs an interview, requirements, or replay.
   - For owned Gradle or web source, run `start "<source folder>" --role mine --output "<parent>"`. Add `--project "<ws>"` to link it to an existing project workspace.
   - For an app name, Google Play link, reference APK, reference folder, or website URL supplied as evidence, run `start "<reference>" --role reference --output "<parent>"`. Add `--project "<ws>"` to attach it to an existing workspace. An app name may need package confirmation. Check local folders and connected devices before treating source evidence as unavailable. Never download from third-party APK mirrors or bypass logins or CAPTCHAs. Use `--offline` when requested. If an approved project needs new source, create it and link it with `--role mine`, then refresh the Full View and get approval for the linked source before building.
2. **Interview to Full View:** Read `project/discovery.md` when present, then use `interview next "<ws>"` and ask the user **one question at a time** (multiple choice where possible). Save answers with `interview answer "<ws>" "<question-id>" "<answer>"`. Gather annotated screenshots or recordings, target hardware and representative sample files, and cross-screen rules.
3. **Full View approval:** Run `fullview write "<ws>"`, present the specification, and wait for explicit approval before recording it with `fullview approve "<ws>"`. Changes to the approved scope or linked source require a new approval. Keep designs original unless the user owns the reference design or has permission to reproduce it.
4. **Prototype the riskiest interaction first.** Add its replay scenario under `project/scenarios/`, then run `build "<ws>"` and `run "<ws>" [--device SERIAL] [--offline] [--matrix]`. Check the JSON `passed` field and resolve failures before reporting a verified release. Use `compare "<ws>"`, `perf "<ws>"`, `parity "<ws>"`, and `release "<ws>"` to gather evidence. After the user accepts a screenshot, run `baseline approve "<ws>" --screen "<screen>"`. When the installed CLI offers `--profile`, choose the matching device or viewport if several profiles match.
5. **Honest reporting:** Always label results `emulator`, `physical`, or `browser`. Never present emulator numbers as physical-device results. Always report pen latency as `not measured` unless the user measures it externally.

## Project memory

Use project memory whenever the user wants to build or change an app toward a reference.

1. At the start of every session, run `project status "<workspace>"` and continue from its open questions, gaps and last build. For a new project, run `project new --name "<name>" --output "<parent>" [--source "<project folder>"]`. Link existing source folders in place.
2. Record user corrections with `pref add "<ws>" "<rule>" --scope "<scope>"` for rules, using `global`, `screen:<name>`, `device:phone|tablet` or `target:android|web`. For testable behavior use `req add "<ws>" --screen "<screen>" --given "<state>" --when "<action>" --then "<result>" --device browser --scenario "<name>"`. Choose `browser`, `emulator`, or `physical` for the planned runner. Repeat `--device` when the requirement must pass on multiple runner types.
3. Store evidence with `ref add "<ws>" "<file>" --screen "<screen>" --role target|current`, including `--device` and `--orientation` when known. Add each screen's controls and open questions with `screen add`, and record answers with `screen answer`.
4. Before building, load applicable rules with `pref list "<ws>" --screen "<screen>" --device tablet --target android`, using the actual screen, device and target. Omit device filtering when reviewing rules across devices.
5. To test on a tablet, create the emulator with `emulator create-tablet`. Label results as emulator or physical.

Prefix the examples with `python "<SecondBuild folder>\secondbuild.py"`. The CLI returns JSON on stdout and tool logs on stderr. Read the README for dependency setup.
