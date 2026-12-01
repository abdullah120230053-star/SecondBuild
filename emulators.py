"""Android emulator helpers: SDK tools and the SecondBuild tablet AVD."""

from __future__ import annotations

import io
import os
import re
import subprocess
import threading
import time
from collections import deque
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
    configured = setting("ANDROID_AVD_HOME")
    if configured:
        return Path(configured)
    home = os.environ.get("USERPROFILE")
    return (Path(home) if home else Path.home()) / ".android" / "avd"


def _sdk_env(root: Path) -> dict[str, str]:
    env = dict(os.environ, ANDROID_HOME=str(root), ANDROID_SDK_ROOT=str(root))
    configured = setting("ANDROID_AVD_HOME")
    if configured:
        env["ANDROID_AVD_HOME"] = configured
    else:
        default_avd_home = avd_home()
        if default_avd_home.is_dir():
            env["ANDROID_AVD_HOME"] = str(default_avd_home)
    return env


def _sdk_env(root: Path) -> dict[str, str]:
    env = dict(os.environ, ANDROID_HOME=str(root), ANDROID_SDK_ROOT=str(root))
    configured_avd_home = setting("ANDROID_AVD_HOME")
    if configured_avd_home:
        env["ANDROID_AVD_HOME"] = configured_avd_home
    return env


def avd_folder(name: str, path: Path | None = None) -> Path:
    if path is not None:
        return Path(path).resolve()
    configured = setting("ARB_AVD_DIR")
    if configured:
        return (Path(configured) / f"{name}.avd").resolve()
    return avd_home() / f"{name}.avd"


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
    root = sdk_root()
    emulator = sdk_tool(root, "emulator/emulator.exe")
    result = subprocess.run([str(emulator), "-list-avds"], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", env=_sdk_env(root),
                            check=True, creationflags=NO_WINDOW)
    return [line.strip() for line in result.stdout.splitlines()
            if line.strip() and not line.startswith(("INFO", "WARNING"))]


def create_tablet(log: Log, name: str = TABLET_NAME, api: int | None = 36,
                  path: Path | None = None) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise WorkbenchError("Use letters, digits, dot, dash or underscore in the emulator name.")
    root = sdk_root()
    tools = cmdline_tools_dir(root)
    package, _ = newest_system_image(root, api)
    folder = avd_folder(name, path)
    config = folder / "config.ini"
    ini_file = avd_home() / f"{name}.ini"
    if config.is_file():
        log(f"Tablet emulator already exists: {name}. Refreshing its settings.\n")
        if not ini_file.is_file():
            ini_file.parent.mkdir(parents=True, exist_ok=True)
            ini_file.write_text(
                f"avd.ini.encoding=UTF-8\npath={folder}\ntarget=android-{api or 36}\n",
                encoding="utf-8",
            )
    else:
        folder.parent.mkdir(parents=True, exist_ok=True)
        env = _sdk_env(root)
        # Invoke AvdManagerCli via java.exe so cmd.exe does not split semicolons in --package.
        command = [
            java("java"),
            f"-Dcom.android.sdkmanager.toolsdir={tools}",
            "-cp", str(tools / "lib" / "avdmanager-classpath.jar"),
            "com.android.sdklib.tool.AvdManagerCli",
            "create", "avd", "--name", name, "--package", package,
            "--device", TABLET_DEVICE, "--path", str(folder),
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


def _adb_devices(adb: Path) -> list[tuple[str, str]]:
    try:
        result = subprocess.run(
            [str(adb), "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WorkbenchError(f"Failed to query adb devices: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise WorkbenchError(f"adb devices failed: {detail or f'exit code {result.returncode}'}")
    entries: list[tuple[str, str]] = []
    for raw_line in (result.stdout or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*") or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            entries.append((parts[0], parts[1]))
    return entries


def _emu_avd_name(adb: Path, serial: str) -> str:
    try:
        result = subprocess.run(
            [str(adb), "-s", serial, "emu", "avd", "name"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode:
        return ""
    lines = [
        line.strip()
        for line in (result.stdout or "").splitlines()
        if line.strip() and line.strip() != "OK"
    ]
    return lines[0] if lines else ""


def _boot_completed(adb: Path, serial: str) -> bool:
    try:
        result = subprocess.run(
            [str(adb), "-s", serial, "shell", "getprop", "sys.boot_completed"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and (result.stdout or "").strip() == "1"


def boot(name: str = TABLET_NAME, log: Log = lambda _: None, timeout: int = 180) -> str:
    """Return the serial of a booted emulator for `name`, launching it if needed."""
    if not name or not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise WorkbenchError("Use letters, digits, dot, dash or underscore in the emulator name.")
    if timeout < 0:
        raise WorkbenchError("Boot timeout must be non-negative.")

    root = sdk_root()
    adb = sdk_tool(root, "platform-tools/adb.exe")
    emulator = sdk_tool(root, "emulator/emulator.exe")

    pre_devices = _adb_devices(adb)
    booting_serial: str | None = None
    for serial, state in pre_devices:
        if serial.startswith("emulator-") and _emu_avd_name(adb, serial) == name:
            if state == "device" and _boot_completed(adb, serial):
                log(f"Emulator {name} already booted ({serial}).\n")
                return serial
            booting_serial = serial
            break
    if booting_serial is not None:
        log(f"Emulator {name} is still booting ({booting_serial}); waiting.\n")
        deadline = time.monotonic() + timeout
        while True:
            current = dict(_adb_devices(adb))
            if current.get(booting_serial) == "device" and _boot_completed(adb, booting_serial):
                log(f"Emulator {name} booted ({booting_serial}).\n")
                return booting_serial
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WorkbenchError(f"Timed out after {timeout}s waiting for emulator {name} to boot.")
            time.sleep(min(2.0, remaining))
    existing = {serial for serial, _ in pre_devices}

    env = _sdk_env(root)

    command = [str(emulator), "-avd", name, "-no-snapshot-save"]
    log(f"> {subprocess.list2cmdline(command)}\n")
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=NO_WINDOW,
    )

    tail: deque[str] = deque(maxlen=100)
    reader: threading.Thread | None = None
    if isinstance(getattr(process, "stdout", None), io.IOBase):
        def _drain() -> None:
            assert process.stdout is not None
            try:
                for line in process.stdout:
                    tail.append(line)
            except OSError:
                pass

        reader = threading.Thread(target=_drain, daemon=True)
        reader.start()

    deadline = time.monotonic() + timeout
    while True:
        code = process.poll()
        if code is not None:
            if reader is not None:
                reader.join(timeout=1.0)
            output = "".join(tail).strip()
            if output:
                log(output + "\n")
            raise WorkbenchError(f"Emulator {name} exited early with code {code}.")

        current = _adb_devices(adb)
        candidates = [
            serial
            for serial, state in current
            if state == "device" and serial.startswith("emulator-") and serial not in existing
        ]
        if len(candidates) > 1:
            named = [s for s in candidates if _emu_avd_name(adb, s) == name]
            if named:
                candidates = named

        for serial in candidates:
            if _boot_completed(adb, serial):
                log(f"Emulator {name} booted ({serial}).\n")
                return serial

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2.0, remaining))

    try:
        if process.poll() is None:
            process.terminate()
    except OSError:
        pass
    raise WorkbenchError(f"Timed out after {timeout}s waiting for emulator {name} to boot.")
