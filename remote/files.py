"""remote/files.py — the sandboxed remote file manager.

Every path the phone sends is (root index, relative path). It is resolved
against that authorized root and must still be inside it AFTER resolving
symlinks and junctions — "..", absolute paths, drive letters, UNC paths,
alternate data streams and reserved device names are refused before that.

Sensitive locations are invisible and unreachable even inside a root: key
material, password vaults, browser profiles, cloud credentials, .env files,
NEXUS's own config/memory/remote folders, and similar (SENSITIVE_* below).

Uploads: streamed to a .part file, size-limited, never overwrite, executable
and script types refused, and on Windows marked as downloaded from the
internet (Zone.Identifier) so SmartScreen and Office treat them with care.
Deletes go to the Recycle Bin (send2trash) and need a confirmation.
"""
from __future__ import annotations

import fnmatch
import os
import re
import secrets
import shutil
import sys
import threading
import time
from pathlib import Path, PureWindowsPath

_WIN = sys.platform == "win32"

SENSITIVE_DIRS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "gcloud",
                  "appdata", "application data", ".password-store", "keychains",
                  ".venv", "venv", ".venv-nexus", "$recycle.bin", "system volume information",
                  "windows", "program files", "program files (x86)", "programdata"}
SENSITIVE_FILES = ["*.pem", "*.key", "*.pfx", "*.p12", "*.ppk", "id_rsa*", "id_ed25519*", "id_ecdsa*",
                   "*.kdbx", "*.kdb", "*.agilekeychain", "*.1pif", ".env", ".env.*", "*.env",
                   "api_keys.json", "api_keys.json.*", "credentials*.json", "client_secret*.json",
                   "token*.json", "secrets*.*", "*.keystore", "*.jks", "wallet.dat", "ntuser.dat*",
                   "login data", "cookies", "web data", ".netrc", ".git-credentials", ".npmrc",
                   ".pypirc", "*.ovpn", "known_hosts", "authorized_keys", "*.sqlite-wal",
                   "*.vlp", "*.vlr"]                  # NEXUS Voice Lock profile / recordings
EXEC_EXT = {".exe", ".dll", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
            ".wsf", ".wsh", ".msi", ".msp", ".scr", ".pif", ".lnk", ".reg", ".hta", ".cpl", ".jar",
            ".appx", ".msix", ".appxbundle", ".msixbundle", ".gadget", ".inf", ".sys", ".drv",
            ".application", ".url", ".scf", ".ws", ".psc1", ".msc", ".sh", ".py", ".pyw", ".iso",
            ".img", ".vhd", ".vhdx", ".xll", ".xlam", ".docm", ".xlsm", ".pptm", ".chm",
            ".appref-ms", ".settingcontent-ms", ".diagcab", ".library-ms", ".search-ms",
            ".searchconnector-ms", ".theme", ".themepack", ".deskthemepack", ".wsc", ".sct",
            ".jnlp", ".ins", ".isp", ".mde", ".accde", ".pyc", ".pyo", ".pyz", ".pyzw", ".ps1xml",
            ".psd1", ".mof", ".scf", ".xbap", ".application", ".mst", ".com"}
_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')


class FileError(ValueError):
    pass


def _protected_dirs() -> list[Path]:
    out = []
    try:
        from core.paths import data_dir
        d = data_dir()
        out += [d / "config", d / "memory", d / "remote", d / "logs", d / "cloud_state"]
    except Exception:
        pass
    return [p.resolve() for p in out]


def is_sensitive(path: Path) -> bool:
    parts = [p.lower() for p in path.parts]
    if path.anchor:
        parts = parts[1:]
    if any(p in SENSITIVE_DIRS for p in parts):
        return True
    name = path.name.lower()
    if any(fnmatch.fnmatch(name, pat) for pat in SENSITIVE_FILES):
        return True
    try:
        rp = path.resolve()
        for prot in _protected_dirs():
            if rp == prot or rp.is_relative_to(prot):
                return True
    except OSError:
        return True
    return False


def safe_name(raw: str) -> str:
    name = PureWindowsPath(str(raw or "")).name
    name = _BAD_CHARS.sub("_", name).strip(" .")
    if not name or name in (".", ".."):
        raise FileError("invalid file name")
    if PureWindowsPath(name).is_reserved():
        name = "_" + name
    return name[:200]


class FileManager:
    def __init__(self, roots_fn):
        self._roots_fn = roots_fn

    # ── path resolution ──────────────────────────────────────────────────────
    def roots(self) -> list[dict]:
        out = []
        for i, r in enumerate(self._roots_fn()):
            p = Path(r).expanduser()
            out.append({"id": i, "name": p.name or str(p), "path": str(p), "exists": p.is_dir()})
        return out

    def _root(self, root_id) -> Path:
        roots = self._roots_fn()
        try:
            r = Path(roots[int(root_id)]).expanduser().resolve()
        except (IndexError, ValueError, TypeError):
            raise FileError("unknown folder")
        if not r.is_dir():
            raise FileError("that authorized folder does not exist on this computer")
        return r

    def resolve(self, root_id, rel: str = "", must_exist: bool = True) -> tuple[Path, Path]:
        base = self._root(root_id)
        rel = str(rel or "").replace("\\", "/").strip("/")
        if len(rel) > 1024:
            raise FileError("path too long")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        for p in parts:
            if p == ".." or ":" in p or _BAD_CHARS.search(p) or p.endswith((" ", ".")):
                raise FileError("invalid path")
        target = base.joinpath(*parts)
        try:
            real = target.resolve(strict=must_exist)
        except (OSError, RuntimeError):
            raise FileError("not found")
        if real != base and not real.is_relative_to(base):
            raise FileError("that path is outside the authorized folder")
        if is_sensitive(real.relative_to(base)) or is_sensitive(real):
            raise FileError("that location is protected")
        return base, real

    def rel(self, base: Path, p: Path) -> str:
        return "" if p == base else p.relative_to(base).as_posix()

    # ── reading ──────────────────────────────────────────────────────────────
    def _row(self, base, p: Path) -> dict | None:
        try:
            st = p.stat()
            is_dir = p.is_dir()
        except OSError:
            return None
        return {"name": p.name, "path": self.rel(base, p), "dir": is_dir,
                "size": 0 if is_dir else st.st_size, "mtime": st.st_mtime,
                "ext": "" if is_dir else p.suffix.lower()}

    def list(self, root_id, rel: str = "", show_hidden: bool = False) -> dict:
        base, d = self.resolve(root_id, rel)
        if not d.is_dir():
            raise FileError("not a folder")
        rows = []
        try:
            for c in d.iterdir():
                if not show_hidden and c.name.startswith(("." , "~$")):
                    continue
                if c.name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                try:
                    if is_sensitive(c.relative_to(base)) or is_sensitive(c):
                        continue
                    if c.is_symlink() and not c.resolve().is_relative_to(base):
                        continue
                except OSError:
                    continue
                r = self._row(base, c)
                if r:
                    rows.append(r)
                if len(rows) >= 2000:
                    break
        except PermissionError:
            raise FileError("Windows denied access to that folder")
        rows.sort(key=lambda r: (not r["dir"], r["name"].lower()))
        return {"root": int(root_id), "path": self.rel(base, d), "entries": rows,
                "truncated": len(rows) >= 2000}

    def search(self, root_id, rel: str, query: str, limit: int = 200, budget_s: float = 5.0) -> dict:
        q = str(query or "").strip().lower()
        if len(q) < 2:
            raise FileError("type at least 2 characters")
        base, d = self.resolve(root_id, rel)
        t0 = time.monotonic()
        hits, scanned = [], 0
        for cur, dirs, files in os.walk(d):
            curp = Path(cur)
            dirs[:] = [x for x in dirs if not x.startswith(".")
                       and not is_sensitive((curp / x).relative_to(base))
                       and x.lower() not in ("node_modules", "__pycache__")]
            for name in dirs + files:
                scanned += 1
                if q in name.lower():
                    p = curp / name
                    if not is_sensitive(p.relative_to(base)):
                        r = self._row(base, p)
                        if r:
                            hits.append(r)
                if len(hits) >= limit:
                    break
            if len(hits) >= limit or time.monotonic() - t0 > budget_s or scanned > 200_000:
                break
        return {"results": hits, "scanned": scanned, "complete": time.monotonic() - t0 <= budget_s
                and len(hits) < limit}

    def open(self, root_id, rel: str) -> dict:
        base, p = self.resolve(root_id, rel)
        if p.is_file() and p.suffix.lower() in EXEC_EXT:
            raise FileError("programs and scripts cannot be started remotely")
        try:
            if _WIN:
                os.startfile(str(p))          # noqa: S606 - validated, non-executable
            elif sys.platform == "darwin":
                import subprocess
                subprocess.Popen(["open", str(p)])
            else:
                import subprocess
                subprocess.Popen(["xdg-open", str(p)])
        except OSError as exc:
            raise FileError(f"Windows could not open it: {exc.strerror or exc}")
        return {"ok": True, "message": f"Opened {p.name} on the computer"}

    # ── changing ─────────────────────────────────────────────────────────────
    def mkdir(self, root_id, rel: str, name: str) -> dict:
        base, d = self.resolve(root_id, rel)
        new = d / safe_name(name)
        if new.exists():
            raise FileError("something with that name already exists")
        new.mkdir()
        return {"ok": True, "path": self.rel(base, new)}

    def rename(self, root_id, rel: str, new_name: str) -> dict:
        base, p = self.resolve(root_id, rel)
        if p == base:
            raise FileError("the authorized folder itself cannot be renamed")
        dst = p.with_name(safe_name(new_name))
        if dst.suffix.lower() in EXEC_EXT and p.suffix.lower() not in EXEC_EXT:
            raise FileError("cannot rename a file into a program or script type")
        if dst.exists():
            raise FileError("something with that name already exists")
        p.rename(dst)
        return {"ok": True, "path": self.rel(base, dst)}

    def transfer(self, op: str, src_root, src_rel, dst_root, dst_rel, job=None) -> dict:
        base_s, src = self.resolve(src_root, src_rel)
        base_d, dst_dir = self.resolve(dst_root, dst_rel)
        if src == base_s:
            raise FileError("the authorized folder itself cannot be moved or copied")
        if not dst_dir.is_dir():
            raise FileError("destination is not a folder")
        dst = dst_dir / src.name
        if dst.exists():
            raise FileError(f"{src.name} already exists in the destination")
        if src.is_dir() and (dst_dir == src or dst_dir.is_relative_to(src)):
            raise FileError("cannot put a folder inside itself")
        if op == "move":
            shutil.move(str(src), str(dst))
        elif op == "copy":
            if src.is_dir():
                shutil.copytree(src, dst, copy_function=lambda a, b: _copy_file(a, b, job))
            else:
                _copy_file(src, dst, job)
        else:
            raise FileError("unknown operation")
        return {"ok": True, "path": self.rel(base_d, dst)}

    def delete(self, root_id, rel: str) -> dict:
        base, p = self.resolve(root_id, rel)
        if p == base:
            raise FileError("the authorized folder itself cannot be deleted")
        try:
            from send2trash import send2trash
        except ImportError:
            raise FileError("send2trash is not installed, so nothing is deleted (it would be permanent)")
        send2trash(str(p))
        if p.exists():
            raise FileError("Windows did not move it to the Recycle Bin")
        return {"ok": True, "message": f"{p.name} moved to the Recycle Bin"}

    def describe(self, root_id, rel) -> str:
        try:
            base, p = self.resolve(root_id, rel)
            return f"{p.name} ({'folder' if p.is_dir() else _size(p.stat().st_size)})"
        except FileError:
            return str(rel)


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _copy_file(src, dst, job=None):
    src, dst = Path(src), Path(dst)
    if job is not None:
        job["total"] = job.get("total", 0) + src.stat().st_size
    with open(src, "rb") as fi, open(dst, "xb") as fo:
        while True:
            if job is not None and job.get("cancel"):
                fo.close()
                dst.unlink(missing_ok=True)
                raise FileError("cancelled")
            b = fi.read(1 << 20)
            if not b:
                break
            fo.write(b)
            if job is not None:
                job["done"] = job.get("done", 0) + len(b)
    shutil.copystat(src, dst)
    return str(dst)


def mark_from_internet(path: Path) -> None:
    """Windows Mark-of-the-Web so SmartScreen/Office treat the upload as untrusted."""
    if not _WIN:
        return
    try:
        with open(str(path) + ":Zone.Identifier", "w", encoding="utf-8") as f:
            f.write("[ZoneTransfer]\r\nZoneId=3\r\nReferrerUrl=nexus-remote\r\n")
    except OSError:
        pass


# ── transfers (progress + cancel) ────────────────────────────────────────────

class Transfers:
    def __init__(self, keep: int = 60):
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self.keep = keep
        self._tickets: dict[str, tuple] = {}

    def new(self, kind: str, name: str, total: int = 0, device: str = "") -> dict:
        job = {"id": "tx_" + secrets.token_urlsafe(8), "kind": kind, "name": name, "total": int(total),
               "done": 0, "state": "running", "error": "", "started": time.time(), "finished": 0.0,
               "device": device, "cancel": False}
        with self._lock:
            self._jobs[job["id"]] = job
            if len(self._jobs) > self.keep:
                for k in [k for k, j in self._jobs.items() if j["state"] != "running"][: len(self._jobs) - self.keep]:
                    self._jobs.pop(k, None)
        return job

    def finish(self, job: dict, state: str = "done", error: str = "") -> None:
        job.update(state=state, error=str(error)[:200], finished=time.time())

    def cancel(self, jid: str) -> bool:
        with self._lock:
            j = self._jobs.get(jid)
            if j and j["state"] == "running":
                j["cancel"] = True
                return True
        return False

    def cancel_device(self, device_id: str) -> None:
        with self._lock:
            for j in self._jobs.values():
                if j["device"] == device_id and j["state"] == "running":
                    j["cancel"] = True

    def list(self) -> list[dict]:
        with self._lock:
            return [{k: v for k, v in j.items() if k != "cancel"} for j in
                    sorted(self._jobs.values(), key=lambda j: -j["started"])]

    # single-use download tickets (a <a href> cannot send an auth header)
    def ticket(self, payload: tuple, ttl: float = 60.0) -> str:
        t = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            self._tickets = {k: v for k, v in self._tickets.items() if v[1] > now}
            self._tickets[t] = (payload, now + ttl)
        return t

    def redeem(self, t: str):
        with self._lock:
            item = self._tickets.pop(str(t or ""), None)
        if not item or item[1] < time.time():
            return None
        return item[0]
