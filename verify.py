"""End-to-end checks with applications built from the source below."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import ZipFile

import discovery
import interview
import project_memory
import release
import resolver
import web
import workbench
from app import App, desktop_root
from workbench import configured_file, java, pe_kind, run, tool_directory

PACKAGE = "local.workbench.check"


def output(command, cwd=None, env=None):
    return subprocess.check_output([str(arg) for arg in command], cwd=cwd, env=env,
                                   text=True, encoding="utf-8", errors="replace")


def execute(command, cwd):
    run(command, lambda line: print(line, end="", flush=True), cwd)


def wait_for_gui(app):
    root = app.winfo_toplevel()
    deadline = time.monotonic() + 240
    while app.busy:
        root.update()
        if time.monotonic() > deadline:
            raise TimeoutError(app.status.get())
        time.sleep(0.04)
    print(app.console.get("1.0", "end").strip(), flush=True)
    app.console.configure(state="normal")
    app.console.delete("1.0", "end")
    app.console.configure(state="disabled")


def inspect(app, source, root, companions=None, native=False):
    digest = hashlib.sha256(source.read_bytes()).digest()
    app.source.set(str(source))
    app.output.set(str(root / "Recovered projects"))
    app.companions.set(str(companions) if companions else "")
    (app.native_button if native else app.inspect_button).invoke()
    wait_for_gui(app)
    assert app.workspace is not None, app.status.get()
    assert hashlib.sha256(source.read_bytes()).digest() == digest
    return app.workspace


def build(app):
    app.build_button.invoke()
    assert app.busy, app.status.get()
    assert app.result_button.instate(("disabled",))
    wait_for_gui(app)
    assert app.artifact is not None, app.status.get()
    return app.artifact


def assert_failed_build(app):
    builds = set((app.workspace.root / "builds").iterdir())
    app.build_button.invoke()
    wait_for_gui(app)
    assert app.status.get().startswith("Build failed"), app.status.get()
    assert app.artifact is None and app.result_button.instate(("disabled",))
    assert set((app.workspace.root / "builds").iterdir()) == builds


def android_input(root, platform, *, split=False):
    tools = tool_directory()
    source = root / "Android fixture"
    values = source / "res" / "values"
    values.mkdir(parents=True)
    (values / "strings.xml").write_text(
        '<resources><string name="app_name">Original Workbench Label</string>'
        '<string name="export_label">Export report</string></resources>',
        encoding="utf-8")
    layout = source / "res" / "layout"
    layout.mkdir()
    (layout / "activity_main.xml").write_text("""<LinearLayout
      xmlns:android="http://schemas.android.com/apk/res/android"
      android:layout_width="match_parent" android:layout_height="match_parent"
      android:orientation="vertical">
      <TextView android:layout_width="wrap_content" android:layout_height="wrap_content"
                android:text="@string/app_name" />
      <Button android:layout_width="wrap_content" android:layout_height="wrap_content"
              android:text="@string/export_label" />
    </LinearLayout>""", encoding="utf-8")

    manifest = source / "AndroidManifest.xml"
    split_required = ' android:isSplitRequired="true"' if split else ""
    manifest.write_text(f"""<manifest xmlns:android="http://schemas.android.com/apk/res/android"
        package="{PACKAGE}">
      <uses-sdk android:minSdkVersion="23" android:targetSdkVersion="35" />
      <uses-permission android:name="android.permission.INTERNET" />
      <application android:label="@string/app_name"{split_required}>
        <activity android:name=".MainActivity" android:exported="true">
          <intent-filter>
            <action android:name="android.intent.action.MAIN" />
            <category android:name="android.intent.category.LAUNCHER" />
          </intent-filter>
          <intent-filter>
            <action android:name="android.intent.action.VIEW" />
            <category android:name="android.intent.category.DEFAULT" />
            <category android:name="android.intent.category.BROWSABLE" />
            <data android:scheme="secondbuild" android:host="fixture" />
          </intent-filter>
        </activity>
      </application>
    </manifest>""", encoding="utf-8")
    activity = source / "MainActivity.java"
    activity.write_text(f"""package {PACKAGE};
    public class MainActivity extends android.app.Activity {{
      protected void onCreate(android.os.Bundle saved) {{
        super.onCreate(saved);
        android.content.SharedPreferences prefs = getSharedPreferences("fixture", 0);
        prefs.edit().putBoolean("opened", true).apply();
        setContentView(getResources().getIdentifier("activity_main", "layout", getPackageName()));
      }}
    }}
    """, encoding="utf-8")
    compiled = source / "resources.zip"
    apk = source / "Workbench source.apk"
    execute([tools / "aapt2.exe", "compile", "--dir", source / "res", "-o", compiled], source)
    execute([tools / "aapt2.exe", "link", "-I", platform, "--manifest", manifest,
             "-o", apk, compiled], source)
    execute([java("javac"), "--release", "8", "-cp", platform, "-d", source, activity], source)
    activity_class = source / Path(*PACKAGE.split(".")) / "MainActivity.class"
    execute([java("java"), "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8",
             "--lib", platform, "--min-api", "23", "--output", source, activity_class], source)
    with ZipFile(apk, "a") as archive:
        archive.write(source / "classes.dex", "classes.dex")
    return apk


def verify_android(app, root, platform, adb, serial):
    source = android_input(root, platform)
    digest = hashlib.sha256(source.read_bytes()).digest()
    app.output.set(str(root / "Recovered projects"))
    app.online.set(False)
    assert app.winfo_toplevel().tk.call("bind", app.drop._w, "<<Drop>>")
    assert app.on_drop(SimpleNamespace(data="{" + str(source) + "}")) == "copy"
    wait_for_gui(app)
    workspace = app.workspace
    assert workspace and workspace.kind == "apk"
    assert hashlib.sha256(source.read_bytes()).digest() == digest
    assert any(workspace.reference.rglob("MainActivity.java"))
    from apk_analysis import DATA, MARKDOWN
    report = json.loads((workspace.root / DATA).read_text(encoding="utf-8"))
    assert (workspace.root / MARKDOWN).is_file()
    assert report["name"] == "Original Workbench Label"
    assert report["package"] == PACKAGE
    assert any(item["launcher"] for item in report["components"])
    assert any(item["name"] == "Network access" for item in report["declared_capabilities"])
    assert report["deep_links"][0]["data_elements"][0]["scheme"] == "secondbuild"
    assert any(item["name"] == "Local data storage" for item in report["code_indicators"])
    assert any(label["text"] == "Export report" for item in report["ui_resources"]
               for label in item["labels"])
    assert "Export report" in app.review.get("1.0", "end")
    assert app.report_button.instate(("!disabled",))
    assert app.artifact is None
    assert not (workspace.root / "builds").exists()
    print("APK feature review verified before editing or building.", flush=True)

    strings = workspace.editable / "res" / "values" / "strings.xml"
    original = strings.read_text(encoding="utf-8")
    edited = original.replace("Original Workbench Label", "Edited Workbench Label")
    assert edited != original
    strings.write_text(edited, encoding="utf-8")
    artifact = build(app)
    adb = [adb, "-s", serial]
    assert output([*adb, "shell", "getprop", "sys.boot_completed"]).strip() == "1"
    existing = output([*adb, "shell", "pm", "list", "packages", PACKAGE])
    if f"package:{PACKAGE}" in existing.splitlines():
        raise RuntimeError(f"The emulator already has {PACKAGE}. Use a clean emulator.")
    execute([*adb, "install", artifact], root)
    try:
        execute([*adb, "shell", "am", "start", "-W", "-n", f"{PACKAGE}/.MainActivity"], root)
        tree = output([*adb, "exec-out", "uiautomator", "dump", "/dev/tty"])
        hierarchy = tree[tree.index("<?xml"):tree.rindex("</hierarchy>") + len("</hierarchy>")]
        labels = [node.get("text") for node in ElementTree.fromstring(hierarchy).iter("node")]
        assert "Edited Workbench Label" in labels, labels
        print("Emulator visible label: Edited Workbench Label", flush=True)
    finally:
        execute([*adb, "uninstall", PACKAGE], root)
    try:
        strings.write_text("<resources><string>", encoding="utf-8")
        assert_failed_build(app)
    finally:
        strings.write_text(edited, encoding="utf-8")
    assert artifact.is_file()
    assert build(app) != artifact
    verify_partial_apk(app, source, root)


def verify_partial_apk(app, source, root):
    from apk_analysis import DATA

    partial = root / "unreadable-resources.apk"
    with ZipFile(source) as package, ZipFile(partial, "w") as damaged:
        for entry in package.infolist():
            data = package.read(entry)
            damaged.writestr(entry, b"invalid resources" if entry.filename == "resources.arsc" else data)
    workspace = inspect(app, partial, root)
    report = json.loads((workspace.root / DATA).read_text(encoding="utf-8"))
    assert report["manifest_only"] and report["package"] == PACKAGE
    assert not workspace.rebuildable and app.build_button.instate(("disabled",))
    assert "Partial APK decode" in app.review.get("1.0", "end")
    print("Manifest-only fallback preserved the package review and disabled Build.", flush=True)


def dotnet_input(root, framework):
    dotnet = configured_file("ARB_DOTNET", "dotnet.exe")
    fixture = root / "Desktop fixture"
    for folder, name, body in (
        (fixture / "library", "FixtureLibrary",
         'namespace FixtureLibrary; public static class Answer { public static int Get() => 21; }'),
        (fixture / "main", "FixtureApp",
         'using System; using FixtureLibrary; '
         'internal class Program { static void Main() => Console.WriteLine(Answer.Get() + 1); }'),
    ):
        is_app = name == "FixtureApp"
        folder.mkdir(parents=True)
        (folder / "Program.cs").write_text(body, encoding="utf-8")
        reference = ('<ItemGroup><ProjectReference Include="../library/FixtureLibrary.csproj" />'
                     '</ItemGroup>') if is_app else ""
        output_type = "<OutputType>Exe</OutputType>" if is_app else ""
        (folder / f"{name}.csproj").write_text(
            f'<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>{output_type}'
            f'<TargetFramework>{framework}</TargetFramework></PropertyGroup>{reference}</Project>',
            encoding="utf-8")
    binary = fixture / "Published files"
    execute([dotnet, "build", fixture / "main/FixtureApp.csproj", "-o", binary], fixture)
    env = dict(os.environ, DOTNET_ROOT=str(dotnet.parent))
    original = output([binary / "FixtureApp.exe"], cwd=binary, env=env).strip()
    assert original == "22", original
    return binary


def verify_dotnet(app, root, framework, native):
    binary = dotnet_input(root, framework)
    launcher = binary / "FixtureApp.exe"
    assembly = binary / "FixtureApp.dll"
    assert pe_kind(launcher) == "native" and pe_kind(assembly) == "managed"
    if native:
        workspace = inspect(app, launcher, root, native=True)
        assert workspace.kind == "native"
        assert (workspace.reference / "pe-resources.json").stat().st_size > 0
        assert app.build_button.instate(("disabled",))
        print("REA PE resources report created.", flush=True)
        return

    companions = root / "Companion DLLs"
    companions.mkdir()
    (binary / "FixtureLibrary.dll").rename(companions / "FixtureLibrary.dll")
    workspace = inspect(app, launcher, root, companions)
    assert workspace.kind == "managed"
    assert (workspace.root / "companions/FixtureLibrary.dll").is_file()
    program = next(workspace.editable.rglob("Program.cs"))
    original = program.read_text(encoding="utf-8")
    edited = original.replace("Answer.Get() + 1", "Answer.Get() * 2")
    assert edited != original, original
    program.write_text(edited, encoding="utf-8")
    artifact = build(app)
    dotnet = configured_file("ARB_DOTNET", "dotnet.exe")
    result = output([dotnet, artifact / "FixtureApp.dll"]).strip()
    assert result == "42", result
    print("Rebuilt .NET app output: 42 (original: 22)", flush=True)
    try:
        program.write_text(edited + "\nnot valid C#", encoding="utf-8")
        assert_failed_build(app)
    finally:
        program.write_text(edited, encoding="utf-8")
    assert (artifact / "FixtureApp.dll").is_file()
    assert build(app) != artifact
    direct = inspect(app, assembly, root, companions)
    assert direct.kind == "managed"


def verify_web(root: Path | None = None) -> None:
    """Verify the static web workflow end-to-end without requiring Playwright or a GUI."""
    if root is None:
        with tempfile.TemporaryDirectory(prefix="workbench-web-") as temporary:
            verify_web(Path(temporary))
        return

    site = root / "static-site"
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text(
        "<!doctype html><html><head><title>SecondBuild Web Check</title></head>"
        "<body><h1>Hello SecondBuild</h1></body></html>\n",
        encoding="utf-8",
    )

    ws_root = project_memory.new_project(root, "WebVerify", source=site)
    interview.approve_full_view(ws_root, note="Approved for web verification")
    ws = workbench.Workspace.load(ws_root)
    artifact = workbench.build(ws, lambda text: print(text, end="", flush=True))
    assert artifact.is_dir() and (artifact / "index.html").is_file(), artifact

    with web.serve_static(artifact) as (base_url, _server):
        with urlopen(base_url, timeout=10) as response:
            assert response.status == 200, response.status
            body = response.read().decode("utf-8")
            assert "Hello SecondBuild" in body, body

    rel_path = release.write_release(ws_root)
    assert rel_path.is_file(), rel_path
    rel_text = rel_path.read_text(encoding="utf-8")
    assert "Pen latency: not measured" in rel_text, rel_text
    print("Static web workflow, local server, and release summary verified.", flush=True)


def verify_android_project(root: Path | None = None) -> None:
    """Verify Gradle source classification, inspection, and versionCode bumping."""
    if root is None:
        with tempfile.TemporaryDirectory(prefix="workbench-gradle-") as temporary:
            verify_android_project(Path(temporary))
        return

    project_dir = root / "gradle-fixture"
    java_dir = project_dir / "app" / "src" / "main" / "java" / "local" / "workbench" / "gradleverify"
    java_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "settings.gradle").write_text("rootProject.name = 'GradleVerify'\n", encoding="utf-8")
    gradle_file = project_dir / "app" / "build.gradle"
    gradle_file.write_text(
        "android {\n"
        "    namespace 'local.workbench.gradleverify'\n"
        "    defaultConfig {\n"
        "        applicationId 'local.workbench.gradleverify'\n"
        "        minSdk 26\n"
        "        targetSdk 35\n"
        "        versionCode 10\n"
        "        versionName '1.0.0'\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )
    (project_dir / "app" / "src" / "main" / "AndroidManifest.xml").write_text(
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '  <application>\n'
        '    <activity android:name=".MainActivity" android:exported="true" />\n'
        '  </application>\n'
        '</manifest>\n',
        encoding="utf-8",
    )
    (java_dir / "MainActivity.java").write_text(
        "package local.workbench.gradleverify;\n"
        "public class MainActivity extends android.app.Activity {}\n",
        encoding="utf-8",
    )

    classified = resolver.classify(str(project_dir))
    assert classified["type"] == "gradle_dir", classified

    info = discovery.inspect_gradle_source(project_dir)
    assert info["applicationId"] == "local.workbench.gradleverify", info
    assert info["versionCode"] == 10, info
    assert "MainActivity" in info["activities"], info

    new_code = workbench.bump_version_code(gradle_file)
    assert new_code == 11, new_code
    updated = discovery.inspect_gradle_source(project_dir)
    assert updated["versionCode"] == 11, updated
    print("Android Gradle project classification, inspection, and versionCode bump verified.", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workflow", choices=["android", "dotnet", "native", "web", "android-project"])
    parser.add_argument("--android-jar", type=Path)
    parser.add_argument("--adb", type=Path)
    parser.add_argument("--serial")
    parser.add_argument("--framework", default="net10.0")
    args = parser.parse_args()
    if args.workflow == "android" and not all((args.android_jar, args.adb, args.serial)):
        parser.error("Android requires --android-jar, --adb and --serial.")
    if args.workflow in ("web", "android-project"):
        with tempfile.TemporaryDirectory(prefix="workbench-verification-") as temporary:
            root = Path(temporary)
            if args.workflow == "web":
                verify_web(root)
            else:
                verify_android_project(root)
        return
    window = desktop_root() if args.workflow == "android" else tk.Tk()
    window.withdraw()
    app = App(window)
    try:
        with tempfile.TemporaryDirectory(prefix="workbench-verification-") as temporary:
            root = Path(temporary)
            if args.workflow == "android":
                verify_android(app, root, args.android_jar, args.adb, args.serial)
            else:
                verify_dotnet(app, root, args.framework, args.workflow == "native")
    finally:
        window.destroy()


if __name__ == "__main__":
    main()
