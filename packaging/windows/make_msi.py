"""Build a per-user x64 Windows Installer database with an embedded cabinet.

Use CPython 3.12 on Windows. msilib is a build-time dependency only.
"""
import hashlib
import json
import sys
import uuid
from pathlib import Path

import msilib as msi
from msilib import schema, sequence

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "dist"
APP = DIST / "NEXUS"
VERSION = "1.1.0"
BASE = uuid.UUID("da786d9d-1749-4018-9c46-c16f23189dd9")


def guid(name):
    return "{" + str(uuid.uuid5(BASE, name)).upper() + "}"


def file_version(path):
    # MSI compares the installed version resource with the File table at
    # costing time. Missing metadata can cause every versioned PE to be skipped.
    import win32api
    import pywintypes
    try:
        info = win32api.GetFileVersionInfo(str(path), "\\")
    except pywintypes.error as exc:
        if exc.winerror in (1812, 1813, 1814, 1815):
            return None
        raise
    hi, lo = info["FileVersionMS"], info["FileVersionLS"]
    return f"{hi >> 16}.{hi & 65535}.{lo >> 16}.{lo & 65535}"


def verify():
    paths = sorted(p for p in APP.rglob("*") if p.is_file())
    manifest = {}
    for p in paths:
        rel = p.relative_to(APP).as_posix()
        name = p.name.lower()
        if (name.startswith((".env", "api_keys.json")) or name in {"token.json", "credentials.json",
                "long_term.json", "routines.json", "session.json"} or p.suffix.lower() in
                {".key", ".pfx", ".p12", ".sqlite", ".sqlite3", ".db", ".log", ".pyc"}
                or any(x in rel.lower() for x in ("mediapipe", "gesture_mouse", "hand_landmark",
                                                  "cloud_state/", "__pycache__/", ".venv/"))):
            raise ValueError(f"Unexpected payload: {rel}")
        if rel.startswith("_internal/config/") and name not in ("nexus.ico","settings.example.json"):
            raise ValueError(f"Non-template configuration: {rel}")
        if rel.startswith("_internal/memory/"):
            raise ValueError("Never bundle user memory")
        with p.open("rb") as source:
            manifest[rel] = hashlib.file_digest(source, "sha256").hexdigest()
    required = ["python312.dll", "config/nexus.ico", "config/settings.example.json",
                "core/prompt.txt", "core/face_model.obj", "core/windows_wake.ps1",
                "plugins/_template.py", "plugins/__init__.py", "locales/en.json",
                "PyQt6/Qt6/plugins/platforms/qwindows.dll", "dashboard/static/app.html",
                "dashboard/static/login.html", "dashboard/static/crypto-js.min.js",
                "playwright/driver/node.exe", "LICENSE"]
    for rel in ["NEXUS.exe"] + ["_internal/"+p for p in required]:
        if rel not in manifest:
            raise ValueError(f"Required resource missing: {rel}")
    for folder, glob in [("actions", "*.py"), ("agents", "*.md"), ("models/face", "*.onnx")]:
        for src in (ROOT/folder).glob(glob):
            rel = f"_internal/{folder}/{src.name}"
            if manifest.get(rel) != hashlib.sha256(src.read_bytes()).hexdigest():
                raise ValueError(f"Missing or stale runtime file: {rel}")
    (DIST/"NEXUS-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    return paths


def build():
    if sys.version_info[:2] != (3, 12) or not msi.AMD64:
        raise RuntimeError("Use 64-bit CPython 3.12")
    paths = verify()
    target = DIST / f"NEXUS-{VERSION}-x64.msi"
    db = msi.init_database(str(target), schema, "NEXUS", guid(VERSION), VERSION, "NEXUS AI")
    def put(table, *data):
        msi.add_data(db, table, list(data))

    for table in sequence.tables:
        rows = [(action, cond, 1450 if action == "RemoveExistingProducts" else number)
                for action, cond, number in getattr(sequence, table) if number > 0]
        put(table, *rows)
    upgrade = "{" + str(BASE).upper() + "}"
    # Costing sees old versioned DLLs before RemoveExistingProducts deletes
    # them. Always lay down the complete private runtime on a major upgrade.
    # Settings and user records live outside INSTALLDIR.
    put("Property", ("REINSTALLMODE", "amus"), ("UpgradeCode", upgrade), ("ARPPRODUCTICON", "NEXUS.ico"),
        ("ARPINSTALLLOCATION", "[INSTALLDIR]"), ("ARPNOMODIFY", "1"),
        ("SecureCustomProperties", "OLDNEXUS;NEWNEXUS"), ("INSTALLLEVEL", "1"))
    put("Upgrade", (upgrade, None, VERSION, None, 0, None, "OLDNEXUS"),
        (upgrade, VERSION, None, None, 2, None, "NEWNEXUS"))
    put("LaunchCondition", ("VersionNT64 >= 603", "NEXUS requires 64-bit Windows."),
        ("NOT NEWNEXUS OR Installed", "A newer version is already installed."))
    put("Icon", ("NEXUS.ico", msi.Binary(str(ROOT/"config/nexus.ico"))))
    put("Directory", ("TARGETDIR", None, "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."), ("Programs", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "Programs", "NEXUS"), ("DesktopFolder", "TARGETDIR", "."),
        ("ProgramMenuFolder", "TARGETDIR", "."))
    put("Feature", ("DesktopApp", None, "NEXUS", "NEXUS desktop assistant", 1, 1, "INSTALLDIR", 0))
    cab = msi.CAB("NEXUS.cab")
    dirs = {APP: "INSTALLDIR"}
    for i, p in enumerate(sorted(set(q.parent for q in paths) |
                                 {q for q in APP.rglob("*") if q.is_dir()})):
        if p == APP:
            continue
        dirs[p] = f"D{i}"
        put("Directory", (dirs[p], dirs[p.parent], f"D{i:07}|{p.name}"))
    for i, p in enumerate(paths):
        component = f"C{i}"
        ident = "NexusExe" if p == APP/"NEXUS.exe" else f"F{i}"
        pos, _ = cab.append(str(p), p.name, ident)
        put("Component", (component, guid(p.relative_to(APP).as_posix()), dirs[p.parent], 256, None, ident))
        put("FeatureComponents", ("DesktopApp", component))
        put("File", (ident, component, f"F{i:07}|{p.name}", p.stat().st_size,
                     file_version(p) if p.suffix.lower() in {".exe", ".dll", ".pyd"} else None,
                     None, 512, pos))
        if ident == "NexusExe":
            for folder in ("DesktopFolder", "ProgramMenuFolder"):
                put("Shortcut", ("Link"+folder, folder, "NEXUS", component, "[#NexusExe]",
                    None, "NEXUS personal assistant", None, "NEXUS.ico", 0, 1, "INSTALLDIR"))
    print(f"Compressing {len(paths)} files", flush=True)
    cab.commit(db)
    print(target, target.stat().st_size, "bytes")


if __name__ == "__main__":
    build()
