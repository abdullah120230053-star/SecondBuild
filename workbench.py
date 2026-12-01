from __future__ import annotations

import json
import msvcrt
import os
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from apk_analysis import write_reports

Log = Callable[[str], None]


class WorkbenchError(Exception):
    pass


def setting(name: str) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    config = Path(__file__).with_name("tools.local.json")
    if config.is_file():
        try:
            value = json.loads(config.read_text(encoding="utf-8-sig"))[name]
        except KeyError:
            return None
        except (ValueError, TypeError) as exc:
            raise WorkbenchError(f"Invalid tool configuration in {config}.") from exc
        if not isinstance(value, str):
            raise WorkbenchError(f"{name} in {config} must be a path string.")
    return value


def configured_file(variable: str, default: str) -> Path:
    configured = setting(variable)
    found = configured or shutil.which(default)
    if found and Path(found).is_file():
        return Path(found).resolve()
    raise WorkbenchError(f"Install {default} or set {variable} to its full file path.")


def java(tool: str) -> str:
    home = setting("JAVA_HOME")
    if home:
        candidate = Path(home) / "bin" / f"{tool}.exe"
        if candidate.is_file():
            return str(candidate.resolve())
    return str(configured_file(f"ARB_{tool.upper()}", f"{tool}.exe"))


def run(command, log: Log, cwd: Path, *, output: Path | None = None,
        check: bool = True, env: dict[str, str] | None = None) -> int:
    args = [str(arg) for arg in command]
    log(f"> {subprocess.list2cmdline(args)}\n")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with _process(args, cwd, flags, output, env) as process:
        if output is None:
            assert process.stdout is not None
            for line in process.stdout:
                log(line.decode("utf-8", errors="replace"))
        assert process.stderr is None or output is not None
        if output is not None and process.stderr is not None:
            for line in process.stderr:
                log(line.decode("utf-8", errors="replace"))
        code = process.wait()
    if code and check:
        raise WorkbenchError(f"{Path(args[0]).name} exited with code {code}. See output above.")
    return code


@contextmanager
def _process(args, cwd, flags, output, env):
    if output is None:
        with subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              creationflags=flags, env=env) as process:
            yield process
    else:
        with output.open("wb") as report, subprocess.Popen(
            args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=report,
            stderr=subprocess.PIPE, creationflags=flags, env=env,
        ) as process:
            yield process


def pe_kind(path: Path) -> str | None:
    """Classify Windows PE images using the CLI header and mapped metadata."""
    with path.open("rb") as stream:
        def read(offset: int, count: int) -> bytes:
            stream.seek(offset)
            return stream.read(count)

        dos = read(0, 64)
        if len(dos) < 64 or dos[:2] != b"MZ":
            return None
        offset = struct.unpack_from("<I", dos, 60)[0]
        header = read(offset, 24)
        if len(header) != 24 or header[:4] != b"PE\0\0":
            return None
        sections, size = struct.unpack_from("<H12xH", header, 6)
        optional = read(offset + 24, size)
        directory = {b"\x0b\x01": 96, b"\x0b\x02": 112}.get(optional[:2])
        if directory is None or len(optional) < directory:
            return None
        cli = directory + 14 * 8
        directories = struct.unpack_from("<I", optional, directory - 4)[0]
        if directories <= 14 or len(optional) < cli + 8:
            return "native"
        rva, length = struct.unpack_from("<II", optional, cli)
        if not rva or length < 72:
            return "native"
        table = read(offset + 24 + size, sections * 40)
        mappings = [struct.unpack_from("<III", table, row + 12)
                    for row in range(0, len(table) - 39, 40)]

        def mapped(address: int, count: int) -> bytes:
            for start, raw_size, raw_offset in mappings:
                if 0 <= address - start <= raw_size - count:
                    return read(raw_offset + address - start, count)
            return b""

        clr = mapped(rva, 72)
        if len(clr) == 72:
            metadata_rva, metadata_size = struct.unpack_from("<II", clr, 8)
            if metadata_size >= 4 and mapped(metadata_rva, 4) == b"BSJB":
                return "managed"
        return "native"


def tool_directory() -> Path:
    override = setting("ARB_ANDROID_BUILD_TOOLS")
    if override:
        candidates = [Path(override)]
    else:
        sdk = setting("ANDROID_HOME") or setting("ANDROID_SDK_ROOT")
        root = Path(sdk) if sdk else Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk"
        versions = (root / "build-tools").glob("*")
        candidates = sorted(versions,
                            key=lambda path: tuple(map(int, re.findall(r"\d+", path.name))),
                            reverse=True)
    for directory in candidates:
        if all((directory / file).is_file() for file in ("aapt2.exe", "zipalign.exe", "lib/apksigner.jar")):
            return directory.resolve()
    raise WorkbenchError("Install Android SDK Build Tools and set ANDROID_HOME or "
                         "ARB_ANDROID_BUILD_TOOLS to the version directory.")


def jadx_command() -> list[str]:
    return [java("java"), "-cp", str(configured_file("ARB_JADX_JAR", "jadx-cli.jar")),
            "jadx.cli.JadxCLI"]


def rea_command() -> list[str]:
    configured = setting("ARB_REA_CLI")
    if configured:
        path = configured_file("ARB_REA_CLI", "rea")
        if path.suffix in {".js", ".mjs", ".cjs"}:
            return [str(configured_file("ARB_NODE", "node.exe")), str(path)]
        if path.suffix.lower() == ".exe":
            return [str(path)]
    shim = shutil.which("rea.cmd")
    if shim and not configured:
        path = Path(shim).parent / "node_modules" / "rea-agents" / "scripts" / "rea.mjs"
        if not path.is_file():
            path = Path(shim).parent.parent / "rea-agents" / "scripts" / "rea.mjs"
        if path.is_file():
            return [str(configured_file("ARB_NODE", "node.exe")), str(path)]
    raise WorkbenchError("Install rea-agents locally and set ARB_REA_CLI to its scripts/rea.mjs "
                         "or a standalone REA executable.")


@dataclass(frozen=True)
class Workspace:
    root: Path
    kind: str
    project: str = ""
    rebuildable: bool = True

    @property
    def editable(self) -> Path:
        return self.root / "editable"

    @property
    def reference(self) -> Path:
        return self.root / "reference"

    @classmethod
    def load(cls, root: Path) -> Workspace:
        info = json.loads((root / "workspace.json").read_text(encoding="utf-8"))
        kind, project = info["kind"], info.get("project", "")
        if kind not in {"apk", "managed", "native", "project"} or Path(project).name != project:
            raise WorkbenchError("Invalid workspace metadata.")
        return cls(root.resolve(), kind, project, info.get("rebuildable", kind not in {"native", "project"}))


def managed_input(source: Path, companions: Path | None, kind: str) -> Path | None:
    if kind == "managed":
        return source
    if source.suffix.lower() == ".exe":
        for folder in dict.fromkeys([source.parent, companions]):
            if folder is not None:
                candidate = folder / source.with_suffix(".dll").name
                if candidate.is_file() and pe_kind(candidate) == "managed":
                    return candidate
    return None


def localize_references(project: Path, folders: list[Path], log: Log) -> None:
    """Keep companion assemblies used by the exported project in the workspace."""
    tree = ET.parse(project)
    changed = False
    for reference in tree.findall(".//Reference"):
        name = reference.get("Include", "").partition(",")[0]
        if not name or Path(name).name != name or ":" in name:
            continue
        hint = reference.find("HintPath")
        if hint is not None and hint.text:
            candidate = (project.parent / hint.text).resolve()
            if candidate.is_file() and candidate.is_relative_to(project.parent):
                continue
            # Framework packs should resolve through MSBuild.
            if candidate.is_file() and candidate.parent not in folders:
                continue
        candidate = next((folder / f"{name}.dll" for folder in folders
                          if (folder / f"{name}.dll").is_file()), None)
        if candidate is None:
            continue
        destination = project.parent.parent / "companions" / candidate.name
        destination.parent.mkdir(exist_ok=True)
        shutil.copy2(candidate, destination)
        if hint is None:
            hint = ET.SubElement(reference, "HintPath")
        hint.text = f"../companions/{destination.name}"
        changed = True
        log(f"Copied companion reference: {candidate.name}\n")
    if changed:
        tree.write(project, encoding="utf-8", xml_declaration=True)


def ilspy_executable() -> Path:
    path = setting("ARB_ILSPYCMD") or shutil.which("ilspycmd.exe") or shutil.which("ilspycmd.cmd")
    if not path:
        path = Path(os.environ["USERPROFILE"]) / ".dotnet" / "tools" / "ilspycmd.cmd"
    candidate = Path(path).resolve()
    if candidate.suffix.lower() == ".cmd" and candidate.is_file():
        # .NET 10 may generate a shim for a native tool. Resolve it without cmd.exe.
        shim = candidate.read_text(encoding="utf-8-sig")
        match = re.search(r'^"%~dp0([^"\r\n]+\.exe)"[ \t]+%\*\s*$', shim,
                          re.IGNORECASE | re.MULTILINE)
        if match:
            executable = (candidate.parent / match[1]).resolve()
            if executable.is_relative_to(candidate.parent) and executable.is_file():
                return executable
    if candidate.suffix.lower() == ".exe" and candidate.is_file():
        return candidate
    raise WorkbenchError("Install ILSpyCmd or set ARB_ILSPYCMD to its executable or .NET tool shim.")



def export_dotnet(workspace: Workspace, source: Path, managed: Path,
                  companions: Path | None, log: Log) -> str:
    ilspy = ilspy_executable()
    folders = list(dict.fromkeys(folder for folder in
                   (companions, source.parent, managed.parent) if folder is not None))
    command = [ilspy, "--disable-updatecheck", "-p", "-o", workspace.editable]
    for folder in folders:
        command.extend(["-r", folder])
    # Keep ILSpy project paths stable after the workspace is published.
    dotnet = setting("ARB_DOTNET")
    env = dict(os.environ, DOTNET_ROOT=str(Path(dotnet).resolve().parent),
               DOTNET_CLI_TELEMETRY_OPTOUT="1") if dotnet else None
    run([*command, managed], log, workspace.root, env=env)
    projects = list(workspace.editable.glob("*.csproj"))
    if len(projects) != 1:
        raise WorkbenchError("ILSpy did not export one C# project. See its output above.")
    localize_references(projects[0], folders, log)
    return projects[0].name


def inspect_apk(workspace: Workspace, source: Path, log: Log, *, online=False) -> bool:
    try:
        with ZipFile(source) as package:
            if "AndroidManifest.xml" not in package.namelist():
                raise WorkbenchError("The APK has no AndroidManifest.xml.")
    except BadZipFile as exc:
        raise WorkbenchError("The input is not a readable APK archive.") from exc
    jadx = jadx_command()
    jar = configured_file("ARB_APKTOOL_JAR", "apktool.jar")
    framework = workspace.root / "framework"
    framework.mkdir()
    decode = [java("java"), "-jar", jar, "decode", "-p", framework]
    manifest_only = bool(run([*decode, "-o", workspace.editable, source], log,
                             workspace.root, check=False))
    if manifest_only:
        if workspace.editable.exists():
            workspace.editable.rename(workspace.root / "partial-decode")
        log("Full APK decode failed. Trying to recover the manifest for a partial review.\n")
        run([*decode, "--only-manifest", "-o", workspace.editable, source],
            log, workspace.root)
    try:
        manifest = ET.parse(workspace.editable / "AndroidManifest.xml").getroot()
    except ET.ParseError as exc:
        raise WorkbenchError("The decoded Android manifest is not readable.") from exc
    android = "{http://schemas.android.com/apk/res/android}"
    application = manifest.find("application")
    split = bool(manifest.get("split") or manifest.find("uses-split") is not None or
                 manifest.get(f"{android}requiredSplitTypes") or
                 (application is not None and application.get(f"{android}isSplitRequired") == "true"))
    if split:
        log("This APK is part of a split install. The review covers this file. Build is unavailable.\n")
    code = run([*jadx, "-d", workspace.reference, source], log, workspace.root,
               check=False)
    if code:
        log("JADX reported errors. Any reference files it recovered are available.\n")
    log("Analyzing declared screens, resources and code indicators…\n")
    write_reports(workspace.root, online=online, log=log, split=split,
                  manifest_only=manifest_only)
    return not (split or manifest_only)


def inspect_native(workspace: Workspace, source: Path, symbol: str, log: Log) -> None:
    rea = rea_command()
    workspace.reference.mkdir()
    run([*rea, "inspect-pe-resources", source, "--format", "json"], log, workspace.root,
        output=workspace.reference / "pe-resources.json")
    if symbol:
        report = workspace.reference / "pseudocode-reference.json"
        code = run([*rea, "decompile", source, "--procedure=" + symbol, "--provider", "ghidra", "--format", "json"],
                   log, workspace.root, output=report, check=False)
        if code:
            report.rename(workspace.reference / "ghidra-error.json")
            log("Ghidra pseudocode could not be recovered. See reference/ghidra-error.json "
                "and check the configured Ghidra provider and function name or address.\n")


def inspect(source: Path, output: Path, companions: Path | None, symbol: str,
            log: Log, *, native_only: bool = False, public_lookup: bool = False) -> Workspace:
    source, output = source.resolve(strict=True), output.resolve()
    companions = companions.resolve(strict=True) if companions is not None else None
    if not source.is_file() or (companions is not None and not companions.is_dir()):
        raise WorkbenchError("Select an application file and, optionally, a companion folder.")
    if source.suffix.lower() == ".apk" and not native_only:
        kind, managed = "apk", None
    else:
        pe = pe_kind(source)
        if pe is None:
            raise WorkbenchError("Select a standalone APK or a Windows PE executable or DLL.")
        managed = managed_input(source, companions, pe) if not native_only else None
        kind = "managed" if managed else "native"
    log(f"Input type: {kind}\n")
    output.mkdir(parents=True, exist_ok=True)
    stem = source.stem[:64]
    destination = output / f"{stem}-{kind}-{uuid4().hex[:10]}"
    with tempfile.TemporaryDirectory(prefix=".inspect-", dir=output) as scratch:
        workspace = Workspace(Path(scratch), kind)
        project = ""
        rebuildable = kind != "native"
        if kind == "apk":
            rebuildable = inspect_apk(workspace, source, log, online=public_lookup)
        elif managed is not None:
            log(f"Managed assembly: {managed}\n")
            project = export_dotnet(workspace, source, managed, companions, log)
        else:
            inspect_native(workspace, source, symbol, log)
        (workspace.root / "workspace.json").write_text(
            json.dumps({"kind": kind, "project": project, "input": str(source),
                        "rebuildable": rebuildable}, indent=2),
            encoding="utf-8")
        workspace.root.rename(destination)
    log(f"Workspace: {destination}\n")
    return Workspace(destination, kind, project, rebuildable)


@contextmanager
def workspace_lock(root: Path):
    # Windows releases the lock if this process exits during a build.
    with (root / ".build.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise WorkbenchError("Another process is building this workspace.") from exc
        yield


def build_apk(workspace: Workspace, scratch: Path, log: Log) -> Path:
    jar = configured_file("ARB_APKTOOL_JAR", "apktool.jar")
    tools = tool_directory()
    runtime = java("java")
    # Keep the local test identity stable across rebuilds of this workspace.
    key = workspace.root / "development.p12"
    if not key.exists():
        temporary_key = workspace.root / f".development-{uuid4().hex}.p12"
        try:
            run([java("keytool"), "-genkeypair", "-keystore", temporary_key,
                 "-storetype", "PKCS12", "-storepass", "android", "-alias", "development",
                 "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650",
                 "-dname", "CN=SecondBuild Development"], log, workspace.root)
            temporary_key.rename(key)
        finally:
            temporary_key.unlink(missing_ok=True)
    unsigned = scratch / "unsigned.apk"
    aligned = scratch / "aligned.apk"
    signed = scratch / "rebuilt-test.apk"
    run([runtime, "-jar", jar, "build", "-f", "--aapt", tools / "aapt2.exe", "-p", workspace.root / "framework",
         "-o", unsigned, workspace.editable], log, workspace.root)
    run([tools / "zipalign.exe", "-P", "16", "-f", "4", unsigned, aligned],
        log, workspace.root)
    signer = [runtime, "-jar", tools / "lib/apksigner.jar"]
    run([*signer, "sign", "--ks", key, "--ks-key-alias", "development",
         "--ks-pass", "pass:android", "--v4-signing-enabled", "false",
         "--out", signed, aligned], log, workspace.root)
    run([*signer, "verify", "--verbose", "--print-certs", signed], log, workspace.root)
    return signed


def build_dotnet(workspace: Workspace, scratch: Path, log: Log) -> Path:
    dotnet = configured_file("ARB_DOTNET", "dotnet.exe")
    project = workspace.editable / workspace.project
    try:
        run([dotnet, "build", project, "--configuration", "Release",
             "--no-incremental", "--output", scratch, "-p:WarningsAsErrors=MSB3245"],
            log, workspace.editable, env=dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1"))
    except WorkbenchError:
        log("For a missing reference, check the .csproj HintPath and companion DLLs. "
            "For a missing targeting pack, install the SDK or reference assemblies "
            "for the project's TargetFramework. See the MSBuild diagnostic above.\n")
        raise
    if not any(scratch.iterdir()):
        raise WorkbenchError("MSBuild returned without publishing any build outputs.")
    return scratch


_GRADLE_VERSION_TOKEN = re.compile(
    r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\''
    r'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/'
    r'|(\bversionCode\b(?:\s*\.\s*set\s*\(\s*|\s*=\s*|\s*\(\s*|\s+))(\d+)\b',
    re.DOTALL,
)
_GRADLE_VERSION_NAME_TOKEN = re.compile(
    r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\''
    r'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/'
    r'|(\bversionName\b(?:\s*\.\s*set\s*\(\s*|\s*=\s*|\s*\(\s*|\s+))(["\'])((?:\\.|(?!\2)[^\\\r\n])*)\2',
    re.DOTALL,
)


def _read_version_code(text: str) -> int | None:
    for match in _GRADLE_VERSION_TOKEN.finditer(text):
        if match.group(1) is not None:
            return int(match.group(2))
    return None


def _read_version_name(text: str) -> str | None:
    for match in _GRADLE_VERSION_NAME_TOKEN.finditer(text):
        if match.group(1) is not None:
            value = match.group(3).strip()
            if value:
                return value
    return None


def _write_text_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _app_gradle_file(source: Path) -> Path | None:
    for name in ("build.gradle", "build.gradle.kts"):
        candidate = source / "app" / name
        if candidate.is_file():
            return candidate
    return None


def detect_project_source(source: Path) -> str:
    """Classify a linked project source directory as 'gradle' or 'web'."""
    import web

    root = Path(source)
    if not root.is_dir():
        raise WorkbenchError(f"Project source folder not found: {source}")
    root = root.resolve()
    if (root / "settings.gradle").is_file() or (root / "settings.gradle.kts").is_file():
        return "gradle"
    web.detect_web_project(root)
    return "web"


def bump_version_code(gradle_file: Path) -> int:
    """Increment integer versionCode in a Groovy or Kotlin DSL build.gradle(.kts) file."""
    path = Path(gradle_file)
    if not path.is_file():
        raise WorkbenchError(f"Gradle build file not found: {gradle_file}")
    with path.open("r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    new_code: int | None = None

    def replace(match: re.Match[str]) -> str:
        nonlocal new_code
        if match.group(1) is None or new_code is not None:
            return match.group(0)
        new_code = int(match.group(2)) + 1
        return f"{match.group(1)}{new_code}"

    updated = _GRADLE_VERSION_TOKEN.sub(replace, text)
    if new_code is None:
        raise WorkbenchError(f"No integer versionCode found in {path}.")
    _write_text_atomic(path, updated)
    return new_code


def next_build_dir(builds_root: Path) -> tuple[int, Path]:
    """Return the next sequential (number, build-NNNN path) under builds_root."""
    root = Path(builds_root)
    highest = 0
    if root.is_dir():
        for entry in root.iterdir():
            if entry.is_dir():
                match = re.fullmatch(r"build-(\d+)", entry.name)
                if match:
                    highest = max(highest, int(match.group(1)))
    next_number = highest + 1
    return next_number, root / f"build-{next_number:04d}"


def build_gradle(workspace: Workspace, source: Path, scratch: Path, log: Log,
                 *, bump: bool = True) -> tuple[Path, dict]:
    """Build an Android Gradle project debug APK and copy it into scratch."""
    source_root = Path(source).resolve()
    scratch_dir = Path(scratch)
    gradlew = source_root / "gradlew.bat"
    if not gradlew.is_file():
        raise WorkbenchError(f"Gradle wrapper not found: {gradlew}")

    gradle_file = _app_gradle_file(source_root)
    original_gradle_text: str | None = None
    version_name: str | None = None
    if bump:
        if gradle_file is None:
            raise WorkbenchError(
                f"Missing app/build.gradle or app/build.gradle.kts in {source_root}."
            )
        with gradle_file.open("r", encoding="utf-8", newline="") as handle:
            original_gradle_text = handle.read()
        version_name = _read_version_name(original_gradle_text)
        version_code: int | None = bump_version_code(gradle_file)
    elif gradle_file is not None:
        gradle_text = gradle_file.read_text(encoding="utf-8")
        version_code = _read_version_code(gradle_text)
        version_name = _read_version_name(gradle_text)
    else:
        version_code = None

    try:
        env = dict(os.environ)
        env["JAVA_HOME"] = str(Path(java("java")).parent.parent)
        sdk = setting("ANDROID_HOME") or setting("ANDROID_SDK_ROOT")
        if sdk:
            env["ANDROID_HOME"] = sdk
            env["ANDROID_SDK_ROOT"] = sdk

        run([str(gradlew), ":app:assembleDebug", ":app:lintDebug"], log, source_root, env=env)

        debug_dir = source_root / "app" / "build" / "outputs" / "apk" / "debug"
        apks = (
            sorted(
                (path for path in debug_dir.glob("*.apk") if path.is_file()),
                key=lambda path: (path.stat().st_mtime, path.name == "app-debug.apk", path.name),
                reverse=True,
            )
            if debug_dir.is_dir()
            else []
        )
        if not apks:
            raise WorkbenchError(f"Gradle build finished, but no debug APK was found in {debug_dir}.")
        apk = apks[0]
        scratch_dir.mkdir(parents=True, exist_ok=True)
        copied = scratch_dir / apk.name
        shutil.copy2(apk, copied)
    except BaseException:
        if original_gradle_text is not None and gradle_file is not None:
            _write_text_atomic(gradle_file, original_gradle_text)
        raise
    return copied, {"kind": "gradle", "version_code": version_code, "version_name": version_name}


def _build_project(workspace: Workspace, log: Log, *, force: bool, bump: bool) -> Path:
    import interview
    import web

    info = json.loads((workspace.root / "workspace.json").read_text(encoding="utf-8"))
    source_text = str(info.get("source") or "").strip()
    if not source_text:
        raise WorkbenchError(
            "This project workspace has no linked source folder. "
            "Link a Gradle or web source folder before building."
        )
    source = Path(source_text).resolve()
    if not source.is_dir():
        raise WorkbenchError(
            f"The source folder for this project workspace does not exist: {source_text}"
        )

    if not force:
        try:
            approved = interview.is_approved(workspace.root)
        except ValueError as exc:
            raise WorkbenchError(
                "Approve the Full View first (fullview approve) or pass --force."
            ) from exc
        if not approved:
            raise WorkbenchError(
                "Approve the Full View first (fullview approve) or pass --force."
            )

    src_kind = detect_project_source(source)
    builds = workspace.root / "builds"
    builds.mkdir(exist_ok=True)
    with workspace_lock(workspace.root):
        num, destination = next_build_dir(builds)
        with tempfile.TemporaryDirectory(prefix=".build-", dir=builds) as temporary:
            scratch = Path(temporary) / "result"
            scratch.mkdir()
            if src_kind == "gradle":
                artifact, meta = build_gradle(workspace, source, scratch, log, bump=bump)
                result = destination / artifact.name
            else:
                web.build_web(source, scratch, log)
                try:
                    web_info = web.detect_web_project(source)
                    meta = {
                        "kind": "web",
                        "mode": web_info["mode"],
                        "framework": web_info["framework"],
                    }
                except WorkbenchError:
                    meta = {"kind": "web"}
                result = destination
            build_meta = {
                "build": num,
                "kind": src_kind,
                "source": str(source),
                "artifact": str(result),
                "forced": bool(force),
                "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                **meta,
            }
            (scratch / "build.json").write_text(
                json.dumps(build_meta, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            scratch.rename(destination)
    log(f"Build succeeded: {result}\n")
    return result


def build(workspace: Workspace, log: Log, *, force: bool = False, bump: bool = True) -> Path:
    workspace = Workspace.load(workspace.root)
    if workspace.kind == "native":
        raise WorkbenchError("Native inspection workspaces contain reference reports only.")
    if workspace.kind == "project":
        return _build_project(workspace, log, force=force, bump=bump)
    if not workspace.rebuildable:
        raise WorkbenchError("This workspace contains a partial APK review. "
                             "Building requires a fully decoded standalone APK.")
    if not workspace.editable.is_dir():
        raise WorkbenchError("The workspace's editable folder is missing.")
    builds = workspace.root / "builds"
    builds.mkdir(exist_ok=True)
    destination = builds / f"build-{uuid4().hex[:12]}"
    with workspace_lock(workspace.root), tempfile.TemporaryDirectory(
        prefix=".build-", dir=builds
    ) as temporary:
        scratch = Path(temporary) / "result"
        scratch.mkdir()
        if workspace.kind == "apk":
            artifact = build_apk(workspace, scratch, log)
            for name in ("unsigned.apk", "aligned.apk"):
                (scratch / name).unlink()
            result = destination / artifact.name
        else:
            build_dotnet(workspace, scratch, log)
            result = destination
        scratch.rename(destination)
    log(f"Build succeeded: {result}\n")
    return result
