"""Discover the local paths used by SecondBuild workflows."""

from importlib.util import find_spec

import devices
import emulators
from workbench import (
    WorkbenchError,
    configured_file,
    ilspy_executable,
    jadx_command,
    java,
    rea_command,
    tool_directory,
)

WORKFLOWS = {
    "apk-inspect": ("java", "apktool", "jadx"),
    "apk-build": ("java", "apktool", "keytool", "android-build-tools"),
    "dotnet": ("dotnet", "ilspycmd"),
    "rea": ("rea",),
    "drag-drop": ("tkinterdnd2",),
    "gradle": ("java", "android-sdk"),
    "emulator": ("adb", "emulator", "avdmanager"),
    "compare": ("pillow",),
    "web": ("playwright",),
}


def check_setup():
    checks = {}
    resolvers = {
        "java": lambda: java("java"),
        "keytool": lambda: java("keytool"),
        "apktool": lambda: configured_file("ARB_APKTOOL_JAR", "apktool.jar"),
        "jadx": lambda: jadx_command()[2],
        "android-build-tools": tool_directory,
        "dotnet": lambda: configured_file("ARB_DOTNET", "dotnet.exe"),
        "ilspycmd": ilspy_executable,
        "rea": lambda: rea_command()[-1],
        "android-sdk": emulators.sdk_root,
        "adb": devices.adb_executable,
        "emulator": lambda: emulators.sdk_tool(emulators.sdk_root(), "emulator/emulator.exe"),
        "avdmanager": lambda: emulators.cmdline_tools_dir(emulators.sdk_root()),
    }
    for name, resolve in resolvers.items():
        try:
            checks[name] = {"found": True, "location": str(resolve())}
        except (OSError, WorkbenchError) as error:
            checks[name] = {"found": False, "detail": str(error)}

    module_checks = (
        (
            "tkinterdnd2",
            "tkinterdnd2",
            "For file drops, run python -m pip install -r requirements.txt. "
            "The file picker also works with Tkinter alone.",
        ),
        (
            "pillow",
            "PIL",
            "Optional for image comparison: pip install pillow.",
        ),
        (
            "playwright",
            "playwright",
            "Optional for website crawl and replay: pip install playwright && playwright install chromium.",
        ),
    )
    for key, module_name, missing_detail in module_checks:
        spec = find_spec(module_name)
        if spec is not None:
            location = spec.origin or (
                str(spec.submodule_search_locations[0])
                if spec.submodule_search_locations
                else module_name
            )
            checks[key] = {"found": True, "location": location}
        else:
            checks[key] = {"found": False, "detail": missing_detail}
    workflows = {name: {"paths_found": all(checks[key]["found"] for key in needed),
                        "requires": needed}
                 for name, needed in WORKFLOWS.items()}
    return {
        "scope": "Local path and Python module discovery. Run a sample to verify tool execution, "
                 "SDK versions, targeting packs, or native DLLs.",
        "workflows": workflows,
        "checks": checks,
    }
