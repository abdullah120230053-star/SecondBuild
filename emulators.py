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
    configured = setting("ANDROID_AVD_HOME")
    return Path(configured) if configured else Path(os.environ["USERPROFILE"]) / ".android" / "avd"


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
    emulator = sdk_tool(sdk_root(), "emulator/emulator.exe")
    result = subprocess.run([str(emulator), "-list-avds"], capture_output=True, text=True,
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
    if config.is_file():
        log(f"Tablet emulator already exists: {name}. Refreshing its settings.\n")
    else:
        folder.parent.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, ANDROID_HOME=str(root), ANDROID_SDK_ROOT=str(root))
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
