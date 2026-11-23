"""Evidence-backed feature inventory for a decoded Android APK."""

import html
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import public_app

ANDROID = "{http://schemas.android.com/apk/res/android}"
MARKDOWN = "apk-features.md"
DATA = "apk-features.json"
PERMISSIONS = {
    "Camera": ("CAMERA",),
    "Microphone": ("RECORD_AUDIO",),
    "Location": ("ACCESS_FINE_LOCATION", "ACCESS_COARSE_LOCATION", "ACCESS_BACKGROUND_LOCATION"),
    "Notifications": ("POST_NOTIFICATIONS",),
    "Media and files": ("READ_MEDIA_IMAGES", "READ_MEDIA_VIDEO", "READ_MEDIA_AUDIO",
                        "READ_EXTERNAL_STORAGE", "MANAGE_EXTERNAL_STORAGE"),
    "Bluetooth": ("BLUETOOTH_CONNECT", "BLUETOOTH_SCAN", "BLUETOOTH_ADVERTISE"),
    "Contacts and calendar": ("READ_CONTACTS", "WRITE_CONTACTS", "READ_CALENDAR", "WRITE_CALENDAR"),
    "Network access": ("INTERNET",),
    "Biometric authentication": ("USE_BIOMETRIC", "USE_FINGERPRINT"),
    "Purchases": ("BILLING",),
}
CODE = {
    "Camera capture": r"\b(?:CameraManager|CameraX|ImageCapture|ACTION_IMAGE_CAPTURE)\b",
    "Audio recording": r"\b(?:MediaRecorder|AudioRecord)\b",
    "Media playback": r"\b(?:ExoPlayer|MediaPlayer)\b",
    "Notifications": r"\b(?:NotificationChannel|NotificationManagerCompat|FirebaseMessaging)\b",
    "Network requests or web content": r"\b(?:OkHttpClient|Retrofit|HttpURLConnection|WebView)\b",
    "Location or maps": r"\b(?:FusedLocationProviderClient|LocationManager|GoogleMap|MapView)\b",
    "Local data storage": r"\b(?:RoomDatabase|SQLiteOpenHelper|SharedPreferences|getSharedPreferences|DataStore)\b",
    "Sharing or file selection": r"\b(?:ACTION_SEND|ACTION_SEND_MULTIPLE|ACTION_GET_CONTENT|ACTION_OPEN_DOCUMENT)\b",
    "Authentication": r"\b(?:FirebaseAuth|BiometricPrompt|CredentialManager|GoogleSignInClient)\b",
    "Purchases or subscriptions": r"\b(?:BillingClient|PurchasesUpdatedListener|SubscriptionOfferDetails)\b",
    "Background work": r"\b(?:WorkManager|JobScheduler|AlarmManager)\b",
    "PDF or printing": r"\b(?:PdfDocument|PdfRenderer|PrintManager)\b",
    "QR or barcode scanning": r"\b(?:BarcodeScanner|BarcodeScanning|QRCodeReader)\b",
}
SOURCE_BYTES = 64 * 1024 * 1024
FILE_BYTES = 2 * 1024 * 1024
MAX_RESOURCES = 1500


def qualify(package, name):
    if name.startswith("."):
        return package + name
    return f"{package}.{name}" if name and "." not in name and package else name


def feature_report(workspace: Path):
    editable = workspace / "editable"
    manifest_path = editable / "AndroidManifest.xml"
    parse_errors = 0

    def read_xml(path):
        nonlocal parse_errors
        try:
            if path.stat().st_size <= FILE_BYTES:
                return ET.parse(path).getroot()
        except (OSError, ET.ParseError):
            pass
        parse_errors += 1
        return None

    def relative(path):
        return path.relative_to(workspace).as_posix()

    strings = {}
    values_paths = sorted((editable / "res").glob("values*/strings.xml"),
                          key=lambda path: (path.parent.name != "values", path))
    for path in values_paths[:MAX_RESOURCES]:
        xml = read_xml(path)
        if xml is None:
            continue
        for node in xml.findall("string"):
            name = node.get("name")
            if name:
                strings.setdefault(f"@string/{name}", ("".join(node.itertext()), relative(path)))

    def label(value):
        text, evidence = strings.get(value, (value, ""))
        return " ".join(text.split())[:180], evidence

    manifest = ET.parse(manifest_path).getroot()
    package = manifest.get("package", "")
    application = manifest.find("application")
    sdk = manifest.find("uses-sdk")
    metadata_path = editable / "apktool.yml"
    options = {}
    if metadata_path.is_file():
        options = dict(re.findall(r"^[ \t]*(versionName|versionCode|minSdkVersion|targetSdkVersion):[ \t]*(.*?)[ \t]*$",
                                  metadata_path.read_text(encoding="utf-8"), flags=re.MULTILINE))
    def metadata(key, default=None):
        return default or options.get(key, "").strip("'\"")

    app_label, label_source = label(application.get(ANDROID + "label", "") if application is not None else "")
    if app_label.startswith(("@", "?")):
        app_label = ""
    manifest_source = relative(manifest_path)
    permissions = sorted({node.get(ANDROID + "name") for node in manifest
                          if node.tag.startswith("uses-permission") and node.get(ANDROID + "name")})
    hardware = sorted({node.get(ANDROID + "name") for node in manifest.findall("uses-feature")
                       if node.get(ANDROID + "name")})
    components = []
    links = []
    for node in application if application is not None else ():
        if node.tag not in {"activity", "activity-alias", "service", "provider", "receiver"}:
            continue
        name = qualify(package, node.get(ANDROID + "name", ""))
        filters = node.findall("intent-filter")
        actions = sorted({action.get(ANDROID + "name", "") for group in filters
                          for action in group.findall("action")} - {""})
        launcher = any(
            any(action.get(ANDROID + "name") == "android.intent.action.MAIN"
                for action in group.findall("action"))
            and any(category.get(ANDROID + "name") == "android.intent.category.LAUNCHER"
                    for category in group.findall("category"))
            for group in filters)
        title, title_source = label(node.get(ANDROID + "label", ""))
        components.append({"type": node.tag, "name": name, "label": title, "launcher": launcher,
                           "exported": node.get(ANDROID + "exported"),
                           "enabled": node.get(ANDROID + "enabled"),
                           "target": qualify(package, node.get(ANDROID + "targetActivity", "")),
                           "actions": actions, "evidence": [manifest_source, title_source] if title_source
                           else [manifest_source]})
        for group in filters:
            if not any(category.get(ANDROID + "name") == "android.intent.category.BROWSABLE"
                       for category in group.findall("category")):
                continue
            routes = [{key: data.get(ANDROID + key) for key in
                       ("scheme", "host", "port", "path", "pathPrefix", "pathPattern", "mimeType")
                       if data.get(ANDROID + key)} for data in group.findall("data")]
            links.append({"component": name, "data_elements": routes, "evidence": manifest_source})

    declared = [
        {"name": capability, "evidence": matches}
        for capability, names in PERMISSIONS.items()
        if (matches := [permission for permission in permissions
                        if permission.rpartition(".")[2] in names])
    ]

    resource_paths = sorted(path for path in (editable / "res").glob("*/*.xml")
                            if path.parent.name.split("-")[0] in ("layout", "navigation", "menu"))
    surfaces = []
    for path in resource_paths[:MAX_RESOURCES]:
        xml = read_xml(path)
        if xml is None:
            continue
        labels, handlers = {}, set()
        for node in xml.iter():
            for key in ("text", "title", "hint", "contentDescription", "label"):
                text, source = label(node.get(ANDROID + key, ""))
                if text and not text.startswith(("@", "?")):
                    labels.setdefault(text, source)
            handler = node.get(ANDROID + "onClick")
            if handler:
                handlers.add(handler)
        surfaces.append({"kind": path.parent.name, "name": path.stem,
                         "labels": [{"text": text, "evidence": source or relative(path)}
                                    for text, source in labels.items()],
                         "handlers": sorted(handlers), "evidence": relative(path)})

    source_root = workspace / "reference" / "sources"
    own_folder = source_root.joinpath(*package.split(".")) if re.fullmatch(r"[\w.]+", package) else None
    candidates = sorted(own_folder.rglob("*.java")) if own_folder and own_folder.is_dir() else []
    code_scope = "JADX sources in the manifest package"
    pattern = re.compile("|".join(f"(?P<F{index}>{rule})" for index, rule in enumerate(CODE.values())))
    feature_names = tuple(CODE)
    signals = {}
    scanned = skipped = total = 0
    for path in candidates:
        try:
            if path.stat().st_size > min(FILE_BYTES, SOURCE_BYTES - total):
                skipped += 1
                continue
            data = path.read_bytes()
        except OSError:
            skipped += 1
            continue
        total += len(data)
        scanned += 1
        for lineno, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith(("//", "*", "/*", "import ")):
                continue
            for match in pattern.finditer(line):
                hits = signals.setdefault(feature_names[int(match.lastgroup[1:])], {})
                if len(hits) < 8:
                    hits.setdefault(relative(path), {"line": lineno, "symbol": match[0]})
    return {
        "name": app_label or package or "Android app",
        "package": package,
        "version_name": metadata("versionName", manifest.get(ANDROID + "versionName")),
        "version_code": metadata("versionCode", manifest.get(ANDROID + "versionCode")),
        "minimum_sdk": metadata("minSdkVersion", sdk.get(ANDROID + "minSdkVersion") if sdk is not None else None),
        "target_sdk": metadata("targetSdkVersion", sdk.get(ANDROID + "targetSdkVersion") if sdk is not None else None),
        "manifest": manifest_source, "label_source": label_source,
        "permissions": permissions, "hardware_features": hardware, "declared_capabilities": declared,
        "components": components, "deep_links": links, "ui_resources": surfaces,
        "code_indicators": [{"name": name, "evidence": [{"file": path, **hit} for path, hit in hits.items()]}
                            for name, hits in sorted(signals.items())],
        "coverage": {"code_scope": code_scope, "code_files_found": len(candidates),
                     "code_files_read": scanned, "code_files_skipped": skipped,
                     "ui_xml_found": len(resource_paths), "ui_xml_read": len(surfaces),
                     "resource_xml_skipped": parse_errors,
                     "string_files_outside_limit": max(0, len(values_paths) - MAX_RESOURCES)},
    }


def report_sections(report):
    """Return consistent content for the GUI and the portable Markdown report."""
    components = report["components"]
    screens = [item for item in components if item["type"] in ("activity", "activity-alias")]
    def describe(item):
        details = [item["type"]]
        if item["launcher"]:
            details.append("launcher")
        if item["exported"] is not None:
            details.append(f'exported {item["exported"]}')
        if item["enabled"] is not None:
            details.append(f'enabled {item["enabled"]}')
        if item["label"]:
            details.append(f'label {item["label"]}')
        if item["target"]:
            details.append(f'target {item["target"]}')
        if item["actions"]:
            details.append("actions " + ", ".join(item["actions"]))
        return (item["name"], " · ".join(details), ", ".join(item["evidence"]))

    ui = []
    for item in report["ui_resources"]:
        labels = ", ".join(label["text"] for label in item["labels"])
        handlers = ", ".join(item["handlers"])
        detail = " · ".join(part for part in (item["kind"], labels, handlers) if part)
        sources = dict.fromkeys([item["evidence"], *(label["evidence"] for label in item["labels"])])
        ui.append((item["name"], detail, ", ".join(sources)))

    coverage = report["coverage"]
    sections = [
        ("Declared screens", [describe(item) for item in screens]),
        ("Declared capabilities", [(item["name"], ", ".join(item["evidence"]), report["manifest"])
                                   for item in report["declared_capabilities"]]),
        ("Possible features in code", [(item["name"], "API reference",
                                        ", ".join(f'{hit["file"]}:{hit["line"]} ({hit["symbol"]})'
                                                  for hit in item["evidence"]))
                                       for item in report["code_indicators"]]),
        ("Layouts, menus and navigation", ui),
        ("Deep links", [(item["component"],
                         " · ".join(", ".join(f"{key} {value}" for key, value in data.items())
                                    for data in item["data_elements"] if data), item["evidence"])
                        for item in report["deep_links"]]),
        ("Other Android components", [describe(item) for item in components if item not in screens]),
        ("Permissions and device features", [(item, "Requested permission", report["manifest"])
                                              for item in report["permissions"]]
         + [(item, "Declared device feature", report["manifest"]) for item in report["hardware_features"]]),
        ("Analysis coverage", [
            ("Resources", f'{coverage["ui_xml_read"]} of {coverage["ui_xml_found"]} UI XML files read. '
             f'{coverage["resource_xml_skipped"]} resource XML files skipped or unreadable. '
             f'{coverage["string_files_outside_limit"]} string files outside the scan limit.', ""),
            ("Code", f'{coverage["code_files_read"]} of {coverage["code_files_found"]} Java files read. '
             f'{coverage["code_files_skipped"]} skipped. {coverage["code_scope"]}.', ""),
            ("Runtime", "Static evidence can include unused or restricted features. "
             "Features delivered by a server, hidden behind account state, or implemented in "
             "native code may need runtime or source inspection.", ""),
        ]),
    ]

    limits = []
    if report.get("split"):
        limits.append(("Split APK", "The review covers this APK file. Other parts of the app may "
                       "live in separate APK files.", report["manifest"]))
    if report.get("manifest_only"):
        limits.append(("Partial APK decode", "Full recovery failed. The review uses the manifest "
                       "and any code JADX could read. Build is unavailable.", report["manifest"]))
    if limits:
        sections.insert(0, ("Package coverage", limits))
    if "public_lookup" in report:
        sections.insert(3, ("Public app lookup", public_app.show_rows(report["public_lookup"])))
    return sections


def write_reports(workspace: Path, *, online=False, log=None, split=False, manifest_only=False):
    report = feature_report(workspace)
    report["split"] = split
    report["manifest_only"] = manifest_only
    if online:
        if log:
            log("Looking up the package ID on Google Play…\n")
        report["public_lookup"] = public_app.lookup(report["package"])
        if log:
            log("Public app lookup: " + report["public_lookup"]["state"] + "\n")
    (workspace / DATA).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    def escape(value):
        return re.sub(r"([\\\x60*_[\]|])", r"\\\1", html.escape(value, quote=False))
    lines = [f'# {escape(report["name"])}', "", "Static APK feature inventory", "",
             f'Package **{escape(report["package"])}** · Version **{escape(report["version_name"] or "unknown")}**']
    for heading, items in report_sections(report):
        lines.extend(("", f"## {heading}", ""))
        if not items:
            lines.append("No matching evidence recovered.")
        for name, detail, evidence in items:
            parts = [f"**{escape(name)}**", escape(detail), escape(evidence)]
            lines.append("- " + " · ".join(part for part in parts if part))
    (workspace / MARKDOWN).write_text("\n".join(lines) + "\n", encoding="utf-8")
