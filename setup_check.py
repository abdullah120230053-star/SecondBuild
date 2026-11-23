"""Discover the local paths used by SecondBuild workflows."""

from importlib.util import find_spec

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
    }
    for name, resolve in resolvers.items():
        try:
            checks[name] = {"found": True, "location": str(resolve())}
        except (OSError, WorkbenchError) as error:
            checks[name] = {"found": False, "detail": str(error)}

    drop = find_spec("tkinterdnd2")
    checks["tkinterdnd2"] = (
        {"found": True, "location": drop.origin} if drop else
        {"found": False, "detail": "For file drops, run python -m pip install -r requirements.txt. "
         "The file picker also works with Tkinter alone."}
    )
    workflows = {name: {"paths_found": all(checks[key]["found"] for key in needed),
                        "requires": needed}
                 for name, needed in WORKFLOWS.items()}
    return {
        "scope": "Local path and Python module discovery. Run a sample to verify tool execution, "
                 "SDK versions, targeting packs, or native DLLs.",
        "workflows": workflows,
        "checks": checks,
    }
