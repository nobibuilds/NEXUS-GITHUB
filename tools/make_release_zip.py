"""Build NEXUS_FINAL.zip from this folder — without anything personal.

    python tools/make_release_zip.py [output.zip]

Never packed: virtual environments, git data, caches, logs, backups, build
output, API keys, NEXUS Remote pairing data and certificates, memories, and
— above all — the NEXUS Voice Lock profile, its settings and any retained
enrollment recordings (config/voicelock/, *.vlp, *.vlr). The script refuses
to finish if any of those would end up in the archive.
"""
from __future__ import annotations

import fnmatch
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDE_DIRS = (".git", ".venv", ".venv-nexus", "venv", "env", "__pycache__", "build", "dist",
                "logs", "downloads", "screenshots", "reports", "uploads", "cloud_state",
                "workspace", ".idea", ".vscode", "node_modules", ".pytest_cache", ".mypy_cache")
EXCLUDE_PREFIXES = ("config/voicelock/", "config/remote/", "config/certs/",
                    "config/whatsapp_web/", "memory/tasks/", "backup-before-",
                    "models/voicelock/speechbrain_ecapa/")
EXCLUDE_FILES = ("config/api_keys.json", "config/api_keys.json.*", "memory/*.json*",
                 "memory/*.db*", "*.vlp", "*.vlr", "*.pyc", "*.log", "*.part",
                 "**/token*.json", "token*.json", "*credentials*.json", "client_secret*.json",
                 ".env", ".env.*", "nexus.pid", "*.tmp")
# Personal Voice Lock data: if any of this is ever about to be zipped, stop.
FORBIDDEN = ("config/voicelock/", ".vlp", ".vlr")


PROJECT = set("actions agents config core dashboard docs gui locales memory models packaging plugins providers remote tools".split())
ASSETS = set("""config/api_keys.example.json config/jarvis.ico config/nexus.ico config/nexus_remote.example.json
core/face_model.obj core/prompt.txt locales/en.json locales/names/language_names.json
models/face/face_detection_yunet_2023mar.onnx models/face/face_recognition_sface_2021dec_int8.onnx
models/voicelock/cohort_wespeaker_resnet34_lm.npy models/voicelock/wespeaker_en_voxceleb_resnet34_lm.onnx
packaging/windows/settings.example.json tools/benchmark/cases_dev.jsonl tools/benchmark/cases_heldout.jsonl""".split())


def include(rel: str) -> bool:
    rel = rel.replace("\\", "/")
    rel = rel.casefold()
    parts = rel.split("/")
    if len(parts) > 1 and parts[0] not in PROJECT:
        return False
    if any(p.startswith((".", "backup-", "nexus-ai-before-")) or p in ("", "backups") for p in parts if p != ".gitignore"):
        return False
    if rel in ASSETS:
        return True
    if parts[0] in ("config", "memory"):
        return len(parts) == 2 and rel.endswith(".py")
    if rel not in (".gitignore", "license", "version", "requirements.txt") and not rel.endswith(
            (".py", ".md", ".bat", ".ps1", ".cmd", ".css", ".html", ".js", ".spec", ".webmanifest")):
        if not (rel.startswith(("docs/", "tools/remote/screens/", "remote/static/icons/")) and rel.endswith(".png")
                or rel.startswith(("models/face/license-", "packaging/windows/")) and rel.endswith(".txt")):
            return False
    if any(p in EXCLUDE_DIRS for p in parts[:-1]):
        return False
    if any(rel.startswith(p) for p in EXCLUDE_PREFIXES):
        return False
    name = parts[-1]
    for pat in EXCLUDE_FILES:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat):
            return False
    return True


def build(out: Path, root: Path = ROOT) -> int:
    files = []
    def ordinary(path):
        return not (path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 1024)
    def fail(exc):
        raise exc
    for base, dirs, names in os.walk(root, onerror=fail):
        here = Path(base)
        dirs[:] = [d for d in dirs if (here != root or d in PROJECT)
                   and d.lower() not in EXCLUDE_DIRS and not d.startswith(".") and ordinary(here/d)]
        files.extend(here/name for name in names if ordinary(here/name))
    files.sort()
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            rel = p.relative_to(root).as_posix()
            if p.resolve() == out.resolve() or not include(rel):
                continue
            if any(f in rel for f in FORBIDDEN):
                raise SystemExit(f"refusing to pack personal Voice Lock data: {rel}")
            z.write(p, rel)
            n += 1
    with zipfile.ZipFile(out) as z:
        bad = [i for i in z.namelist() if not include(i) or any(f in i for f in FORBIDDEN)]
        if z.testzip():
            raise SystemExit("Archive failed CRC check")
    if bad:
        out.unlink()
        raise SystemExit(f"voice profile data found in the archive: {bad}")
    return n


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "NEXUS_FINAL.zip"
    count = build(target)
    print(f"{target}: {count} files, no voice profile or recordings.")
