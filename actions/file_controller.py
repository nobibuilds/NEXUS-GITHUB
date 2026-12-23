import os
import shutil
import platform
from pathlib import Path
from datetime import datetime

try:
    import send2trash
    _SEND2TRASH = True
except ImportError:
    _SEND2TRASH = False

from core.undo import push_undo
from core import desktop_session, outcome

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

# Undo keeps a file's previous contents in memory so `write` can be reversed.
# Above this size it does not — a 200 MB log would sit in RAM for the rest of
# the session to protect an edit nobody is going to take back.
_UNDO_CONTENT_LIMIT = 1_000_000


def _identity(path: Path):
    """Capture the object as well as its name. Reject replacement links."""
    if path.is_symlink() or not _is_safe_path(path):
        return None
    info = path.stat()
    return (path.resolve(), info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size)


def _undo_move(src: Path, dst: Path):
    saved = _identity(dst)

    def restore():
        if src.exists() or src.is_symlink() or not _is_safe_path(src):
            return outcome.failed("undo", "Original location is occupied or unavailable")
        if not saved or not dst.exists() or _identity(dst) != saved:
            return outcome.failed("undo", "Moved item changed or disappeared")
        src.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(src))
        if dst.exists() or not src.exists():
            return outcome.unverified("undo", "Move back could not be verified")
        return outcome.done("undo", verified=True, restored=src.name)
    return restore


def _undo_create(target: Path):
    return _undo_write(target, None)


def _undo_write(target: Path, previous: bytes | None):
    saved = _identity(target)

    def restore():
        if not saved or not target.exists() or _identity(target) != saved:
            return outcome.failed("undo", "Item changed or disappeared since the original action")
        if previous is None:
            if target.is_dir():
                target.rmdir()  # refuses nonempty directories
            else:
                target.unlink()
            if target.exists():
                return outcome.unverified("undo", "Item still exists")
            return outcome.done("undo", verified=True, removed=target.name)
        target.write_bytes(previous)
        if target.read_bytes() != previous:
            return outcome.unverified("undo", "Restored bytes differ")
        return outcome.done("undo", verified=True, restored=target.name)
    return restore


def _restore_from_trash(original: Path) -> str:
    """Best-effort undelete.

    delete_file uses send2trash, which is the right call: the file lands in the
    Recycle Bin / Trash where the person can also find it themselves. Getting it
    back out again is shell work and only reliable on Windows, where pywin32 is
    already a dependency. Everywhere else this says where the file is instead of
    pretending it failed — the file is not lost either way."""
    if _OS == "Windows":
        try:
            import win32com.client
            shell = win32com.client.Dispatch("Shell.Application")
            bin_folder = shell.NameSpace(10)      # ssfBITBUCKET
            for item in bin_folder.Items():
                if str(bin_folder.GetDetailsOf(item, 1)).strip().lower() == \
                        str(original.parent).strip().lower():
                    if str(item.Name).strip().lower() == original.name.strip().lower():
                        item.InvokeVerb("UNDELETE")
                        if original.exists():
                            return outcome.done("undo", verified=True, restored=original.name)
                        return outcome.unverified("undo", "Restore requested, original path not yet visible")
        except Exception as e:
            print(f"[file] Recycle Bin restore failed: {e}")
    return outcome.unverified("undo", "Could not confirm recovery. Check the Recycle Bin.")


from core import saving
from core.saving import known_folder

_SAFE_ROOTS: list[Path] = [
    Path.home(),
]
if _OS == "Windows":
    for _name in ("desktop", "documents", "downloads"):
        try:
            _root = known_folder(_name)
            if _root.parent != _root and not _root.drive.startswith(chr(92)):
                _SAFE_ROOTS.append(_root)
        except OSError:
            pass

def _is_safe_path(target: Path) -> bool:
    """Is the given path inside _SAFE_ROOTS? If not, reject the operation."""
    try:
        resolved = target.resolve()
        return any(
            resolved == root.resolve() or resolved.is_relative_to(root.resolve())
            for root in _SAFE_ROOTS
        )
    except Exception:
        return False

def _get_desktop() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DESKTOP_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return known_folder("desktop")

def _get_downloads() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DOWNLOAD_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return known_folder("downloads")

def _get_documents() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_DOCUMENTS_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return known_folder("documents")

def _get_pictures() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_PICTURES_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Pictures"

def _get_music() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_MUSIC_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Music"

def _get_videos() -> Path:
    if _OS == "Linux":
        xdg = os.environ.get("XDG_VIDEOS_DIR", "")
        if xdg and Path(xdg).exists():
            return Path(xdg)
    return Path.home() / "Videos"


def _resolve_path(raw: str) -> Path:
    shortcuts = {
        "desktop":   _get_desktop,
        "downloads": _get_downloads,
        "documents": _get_documents,
        "pictures":  _get_pictures,
        "music":     _get_music,
        "videos":    _get_videos,
        "home":      Path.home,
    }
    raw   = raw.strip().strip('"').strip("'")
    lower = raw.lower()
    if lower in shortcuts:
        return shortcuts[lower]()

    # "desktop/notes/a.md" and "desktop\notes\a.md" — a shortcut followed by a
    # sub-path.  Without this branch the whole string falls through to the
    # relative-path return below and is resolved against the process CWD instead
    # of the real Desktop: an "Access denied" when the project lives outside the
    # home directory, or — worse — a silent write into a stray "desktop" folder
    # inside the project when it lives inside it.
    head, sep, rest = raw.replace("\\", "/").partition("/")
    if sep and head.lower() in shortcuts:
        rest = rest.strip("/")
        root = shortcuts[head.lower()]()
        return root / rest if rest else root

    return Path(raw).expanduser()

def _format_size(b: int) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"

def _safe_trash(target: Path) -> str:

    if not _SEND2TRASH:
        return (
            "send2trash is not installed. "
            "Run: pip install send2trash — "
            "Permanent deletion is disabled for safety."
        )
    send2trash.send2trash(str(target))
    return f"Moved to Trash: {target.name}"


def list_files(path: str = "desktop", show_hidden: bool = False) -> str:
    try:
        target = _resolve_path(path)
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Path not found: {target}"
        if not target.is_dir():
            return f"Not a directory: {target}"

        items = []
        for item in sorted(target.iterdir()):
            if not show_hidden and item.name.startswith("."):
                continue
            if item.is_dir():
                items.append(f"📁 {item.name}/")
            else:
                size = _format_size(item.stat().st_size)
                items.append(f"📄 {item.name} ({size})")

        if not items:
            return f"Directory is empty: {target.name}/"

        return f"Contents of {target.name}/ ({len(items)} items):\n" + "\n".join(items)

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Error listing files: {e}"


def create_file(path: str, name: str = "", content: str = "") -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            raise PermissionError("Destination outside the allowed folders")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.lower() == ".docx":
            from io import BytesIO
            from docx import Document
            document = Document()
            for line in content.splitlines() or [""]:
                document.add_paragraph(line)
            buffer = BytesIO()
            document.save(buffer)
            saving.create_new(target, buffer.getvalue())
            reopened = Document(target)
            if [p.text for p in reopened.paragraphs] != (content.splitlines() or [""]):
                return outcome.unverified("create_file", "Word document read-back differed")
            push_undo(f"created {target.name}", _undo_create(target))
            return outcome.done("create_file", path=str(target), verified=True)
        saving.create_new(target, content.encode("utf-8"))
        push_undo(f"created {target.name}", _undo_create(target))
        if target.read_bytes() != content.encode("utf-8"):
            return f"File write could not be verified: {target.name}"
        return outcome.done("create_file", verified=True, path=target.name)
    except Exception as e:
        return saving.failure("create_file", "create_file", "filesystem", locals().get("target", path), e)


def create_folder(path: str, name: str = "") -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        already = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        # Only offer to undo a folder we actually made. "mkdir -p" on something
        # that was already there is not a change, and undoing it would delete a
        # directory the user has had for years.
        if not already:
            push_undo(f"created folder {target.name}", _undo_create(target))
        return outcome.done("create_folder", verified=target.is_dir(), created=not already, folder=target.name)
    except Exception as e:
        return f"Could not create folder: {e}"


def delete_file(path: str, name: str = "") -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"

        # Safe-directory check — protect critical user folders
        protected = {
            _get_desktop(), _get_downloads(), _get_documents(),
            _get_pictures(), _get_music(), _get_videos(), Path.home()
        }
        if target.resolve() in {p.resolve() for p in protected}:
            return f"Protected directory, cannot delete: {target.name}"

        original = target.resolve()
        result   = _safe_trash(target)
        if result.startswith("Moved to Trash"):
            push_undo(f"deleted {original.name}",
                      lambda p=original: _restore_from_trash(p))
            if not target.exists():
                return outcome.done("delete", verified=True, observed="original path gone after trash request")
            return outcome.unverified("delete", "Original path still exists")
        return result

    except PermissionError:
        return f"Permission denied: {path}"
    except Exception as e:
        return f"Could not delete: {e}"


def move_file(path: str, name: str = "", destination: str = "") -> str:
    try:
        base   = _resolve_path(path)
        src    = (base / name) if name else base
        dst    = _resolve_path(destination) if destination else None

        if not src.exists():
            return f"Source not found: {src.name}"
        if dst is None:
            return "No destination specified."
        if not _is_safe_path(src):
            return f"Access denied (source): {src}"
        if not _is_safe_path(dst):
            return f"Access denied (destination): {dst}"

        if dst.is_dir():
            dst = dst / src.name
        if src.is_symlink() or dst.exists() or dst.is_symlink() or not _is_safe_path(dst):
            return outcome.failed("file_controller", "Invalid or occupied destination, no changes made")

        dst.parent.mkdir(parents=True, exist_ok=True)
        origin = src.resolve()
        shutil.move(str(src), str(dst))
        push_undo(f"moved {origin.name} to {dst.parent.name}/",
                  _undo_move(origin, dst.resolve()))
        return outcome.done("move", verified=dst.exists() and not src.exists(), destination=dst.name)

    except Exception as e:
        return f"Could not move: {e}"


def copy_file(path: str, name: str = "", destination: str = "") -> str:
    try:
        base = _resolve_path(path)
        src  = (base / name) if name else base
        dst  = _resolve_path(destination) if destination else None

        if not src.exists():
            return f"Source not found: {src.name}"
        if dst is None:
            return "No destination specified."
        if not _is_safe_path(src):
            return f"Access denied (source): {src}"
        if not _is_safe_path(dst):
            return f"Access denied (destination): {dst}"

        if dst.is_dir():
            dst = dst / src.name
        if src.is_symlink() or dst.exists() or dst.is_symlink() or not _is_safe_path(dst):
            return outcome.failed("file_controller", "Invalid or occupied destination, no changes made")

        dst.parent.mkdir(parents=True, exist_ok=True)

        if src.is_dir():
            shutil.copytree(str(src), str(dst))
        else:
            shutil.copy2(str(src), str(dst))

        if not dst.exists():
            return outcome.unverified("copy", "Destination missing after copy")
        if dst.is_dir():
            # An edited directory must never be recursively deleted by undo.
            saved = _identity(dst)
            entries = {p: _identity(p) for p in dst.rglob("*")}

            def undo_copy():
                if not saved or _identity(dst) != saved or entries != {p: _identity(p) for p in dst.rglob("*")}:
                    return outcome.failed("undo", "Copied directory has changed")
                if not _SEND2TRASH or None in entries.values():
                    return outcome.failed("undo", "No safe recycle operation available")
                _safe_trash(dst)
                if dst.exists():
                    return outcome.unverified("undo", "Directory still exists")
                return outcome.done("undo", verified=True, removed=dst.name)
            push_undo(f"copied {src.name} to {dst.parent.name}/", undo_copy)
        else:
            push_undo(f"copied {src.name} to {dst.parent.name}/", _undo_create(dst))
        return outcome.done("copy", verified=True, observed="destination exists", destination=dst.name)

    except Exception as e:
        return f"Could not copy: {e}"


def rename_file(path: str, name: str = "", new_name: str = "") -> str:
    try:
        base     = _resolve_path(path)
        target   = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"
        if not new_name:
            return "No new name provided."

        if Path(new_name).name != new_name or new_name in {".", ".."} or ":" in new_name or target.is_symlink():
            return outcome.failed("rename", "Supply a single new filename, without a path")
        new_path = target.parent / new_name
        if new_path.exists():
            return f"A file named '{new_name}' already exists here."

        old_path = target.resolve()
        target.rename(new_path)
        push_undo(f"renamed {old_path.name} to {new_name}",
                  _undo_move(old_path, new_path.resolve()))
        return outcome.done("rename", verified=new_path.exists() and not target.exists(), destination=new_name)

    except Exception as e:
        return f"Could not rename: {e}"


def read_file(path: str, name: str = "", max_chars: int = 4000) -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"File not found: {target.name}"
        if not target.is_file():
            return f"Not a file: {target.name}"

        with target.open(encoding="utf-8",errors="replace") as source:
            content = source.read(max_chars+1)
        if len(content) > max_chars:
            content = content[:max_chars] + "\n\n[Truncated]"
        return outcome.done("read_file", verified=True) + "\n" + outcome.untrusted("file", content)

    except Exception as e:
        return outcome.failed("read_file", str(e))


def write_file(path: str, name: str = "", content: str = "",
               append: bool = False) -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        target.parent.mkdir(parents=True, exist_ok=True)

        # Snapshot before writing. None means "did not exist", which is a
        # different undo (delete it) from "existed and had this in it".
        if target.is_symlink():
            return outcome.failed("write_file", "Select the actual file instead of a link")
        exists = target.exists()
        size = target.stat().st_size if exists else 0
        undoable = size <= _UNDO_CONTENT_LIMIT
        previous = target.read_bytes() if exists and undoable else None
        data = content.encode("utf-8")
        with target.open("ab" if append else "wb") as stream:
            stream.write(data)
        with target.open("rb") as stream:
            if append and not undoable:
                stream.seek(size)
            expected = ((previous or b"") if append else b"") + data
            if stream.read(len(expected) + 1) != expected:
                return outcome.unverified("write_file", "Readback differed")
        if undoable:
            push_undo(f"wrote to {target.name}", _undo_write(target, previous))
        return outcome.done("write_file", verified=True, path=target.name, append=append, undoable=undoable)
    except Exception as e:
        return f"Could not write file: {e}"


def find_files(name: str = "", extension: str = "",
               path: str = "home", max_results: int = 20) -> str:
    try:
        search_path = _resolve_path(path)
        if not _is_safe_path(search_path):
            return f"Access denied: {search_path}"
        if not search_path.exists():
            return f"Search path not found: {path}"

        results    = []
        dir_count  = 0
        max_dirs   = 500  # performance + safety limit

        for item in search_path.rglob("*"):
            if item.is_dir():
                dir_count += 1
                if dir_count > max_dirs:
                    break
                continue
            if not item.is_file():
                continue
            if extension and item.suffix.lower() != extension.lower():
                continue
            if name and name.lower() not in item.name.lower():
                continue
            size = _format_size(item.stat().st_size)
            results.append(f"📄 {item.name} ({size}) — {item.parent}")
            if len(results) >= max_results:
                break

        if not results:
            query = name or extension or "files"
            return f"No {query} found in {search_path.name}/"

        return f"Found {len(results)} file(s):\n" + "\n".join(results)

    except Exception as e:
        return f"Search error: {e}"


def get_largest_files(path: str = "downloads", count: int = 10) -> str:
    count = min(count, 50)  # maksimum 50
    try:
        search_path = _resolve_path(path)
        if not _is_safe_path(search_path):
            return f"Access denied: {search_path}"
        if not search_path.exists():
            return f"Path not found: {path}"

        files = []
        for item in search_path.rglob("*"):
            if item.is_file():
                try:
                    files.append((item.stat().st_size, item))
                except Exception:
                    continue

        files.sort(reverse=True)
        top = files[:count]

        if not top:
            return "No files found."

        lines = [f"Top {len(top)} largest files in {search_path.name}/:"]
        for size, f in top:
            lines.append(f"  {_format_size(size):>10}  {f.name}  ({f.parent})")

        return "\n".join(lines)

    except Exception as e:
        return f"Error: {e}"


def get_disk_usage(path: str = "home") -> str:
    try:
        target = _resolve_path(path)
        usage  = shutil.disk_usage(target)
        pct    = usage.used / usage.total * 100
        return (
            f"Disk usage ({target}):\n"
            f"  Total : {_format_size(usage.total)}\n"
            f"  Used  : {_format_size(usage.used)} ({pct:.1f}%)\n"
            f"  Free  : {_format_size(usage.free)}"
        )
    except Exception as e:
        return f"Could not get disk usage: {e}"


def find_open(name, path=None):
    from core import screenview
    if not name.strip():
        return outcome.ask("file_controller", "What document name should I look for?")
    roots = [_resolve_path(path)] if path else [_get_documents(), _get_downloads()]
    matches = set()
    scanned = 0
    for root in roots:
        if not _is_safe_path(root) or not root.is_dir():
            continue
        for base, folders, files in os.walk(root):
            desktop_session.check()
            scanned += 1
            if scanned > 1200:
                return outcome.ask("file_controller", "Search limit reached. Specify a narrower folder.")
            folders[:] = [d for d in folders if not d.startswith(".") and
                          (Path(base) / d).resolve().parent == Path(base).resolve()]
            for filename in files:
                if name.casefold() not in filename.casefold():
                    continue
                p = Path(base) / filename
                if p.suffix.lower() not in {".pdf", ".txt", ".docx", ".odt", ".xlsx", ".pptx"}:
                    continue
                if not p.is_symlink() and p.resolve().is_relative_to(root.resolve()) and _is_safe_path(p):
                    matches.add(p.resolve())
    if len(matches) != 1:
        return outcome.ask("file_controller", "Specify a unique document or narrower folder", matches=len(matches)) + "\n" + outcome.untrusted("matches", "\n".join(map(str, sorted(matches)[:8])))
    doc = matches.pop()
    if not hasattr(os, "startfile"):
        return outcome.failed("file_controller", "Document opening requires Windows")
    desktop_session.capture("files")
    os.startfile(str(doc))
    for _ in range(8):
        desktop_session.wait(.25)
        if doc.name.casefold() in screenview._foreground()[1].casefold():
            return outcome.done("file_controller", verified=True, evidence="foreground filename") + "\n" + outcome.untrusted("document", str(doc))
    return outcome.unverified("file_controller", "Requested document open. Filename not confirmed in foreground.")


def organize_desktop(downloads=False) -> str:
    type_map = {
        "Images":    {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".heic"},
        "Documents": {".pdf", ".doc", ".docx", ".txt", ".xls", ".xlsx",
                      ".ppt", ".pptx", ".csv", ".odt", ".ods", ".odp"},
        "Videos":    {".mp4", ".avi", ".mkv", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
        "Music":     {".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a"},
        "Archives":  {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"},
        "Code":      {".py", ".js", ".ts", ".html", ".css", ".json", ".xml",
                      ".cpp", ".java", ".cs", ".go", ".rs", ".sh"},
    }

    desktop = _get_downloads() if downloads else _get_desktop()
    moved, skipped = [], []
    created_dirs = set()
    journal: list[tuple[Path, Path]] = []   # (where it was, where it went)

    try:
        for item in desktop.iterdir():
            # Leave folders, hidden files and organize-folders untouched
            desktop_session.check()
            if item.is_symlink() or item.suffix.lower() in {".part", ".crdownload", ".tmp"}:
                continue
            if item.is_dir() or item.name.startswith("."):
                continue
            if item.name in {k for k in type_map}:
                continue

            ext        = item.suffix.lower()
            target_dir = desktop / "Others"
            for folder, exts in type_map.items():
                if ext in exts:
                    target_dir = desktop / folder
                    break

            if target_dir.resolve().parent != desktop.resolve() or target_dir.is_symlink():
                skipped.append(item.name)
                continue
            if not target_dir.exists():
                target_dir.mkdir()
                created_dirs.add(target_dir.resolve())
            new_path = target_dir / item.name

            if new_path.exists() or new_path.is_symlink():
                skipped.append(item.name)
                continue

            origin = item.resolve()
            item.rename(new_path)
            if item.exists() or not new_path.is_file():
                raise OSError("Move could not be verified")
            journal.append((origin, new_path.resolve()))
            moved.append(f"{item.name} → {target_dir.name}/")

    except Exception as exc:
        return outcome.unverified("file_controller", str(exc), moved=len(journal))
    finally:
        # One command, dozens of moves — so one undo that reverses all of them.
        # Without this, "organize my desktop" is the single least reversible
        # thing the assistant can do to a person's files, and it was completely
        # ungated.
        if journal:
            def _undo_organize(entries=tuple(journal)):
                restored = 0
                for origin, moved_to in entries:
                    try:
                        if moved_to.exists() and not origin.exists() and not origin.is_symlink() and moved_to.resolve().parent.parent == desktop.resolve():
                            origin.parent.mkdir(parents=True, exist_ok=True)
                            moved_to.rename(origin)
                            restored += int(origin.is_file() and not moved_to.exists())
                    except Exception as e:
                        print(f"[file] undo organize: {moved_to.name}: {e}")
                # Clear away the folders we created, but only while they are
                # empty — anything the user put in since stays.
                for folder in created_dirs:
                    try:
                        if folder.resolve() == folder and folder.is_dir() and not any(folder.iterdir()):
                            folder.rmdir()
                    except Exception:
                        pass
                if restored != len(entries):
                    return outcome.unverified("undo", "Some original destinations unavailable", restored=restored)
                return outcome.done("undo", verified=True, restored=restored)
            push_undo(f"organized {desktop.name} ({len(journal)} files)", _undo_organize)

    try:
        result = f"{desktop.name} organized: {len(moved)} files moved."
        if moved:
            preview = moved[:8]
            result += "\n" + "\n".join(preview)
            if len(moved) > 8:
                result += f"\n... and {len(moved) - 8} more."
        if skipped:
            result += f"\n{len(skipped)} file(s) skipped (name conflict)."
        return outcome.done("file_controller", verified=True, moved=len(moved), skipped=len(skipped)) + "\n" + outcome.untrusted("moves", result)
    except Exception as e:
        return outcome.unverified("file_controller", str(e))


def get_file_info(path: str, name: str = "") -> str:
    try:
        base   = _resolve_path(path)
        target = (base / name) if name else base
        if not _is_safe_path(target):
            return f"Access denied: {target}"
        if not target.exists():
            return f"Not found: {target.name}"

        stat = target.stat()
        info = {
            "Name":      target.name,
            "Type":      "Folder" if target.is_dir() else "File",
            "Size":      _format_size(stat.st_size),
            "Location":  str(target.parent),
            "Created":   datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M"),
            "Modified":  datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "Extension": target.suffix or "—",
        }
        return "\n".join(f"  {k}: {v}" for k, v in info.items())

    except Exception as e:
        return f"Could not get file info: {e}"

def file_controller(
    parameters: dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params = parameters or {}
    action = params.get("action", "").lower().strip()
    path   = params.get("path", "desktop")
    name   = params.get("name", "")

    if player:
        print(f"[File] {action} {name or path}")  # terminal, not the HUD

    try:
        if action == "list":
            return list_files(path)

        elif action == "create_file":
            return create_file(path, name=name, content=params.get("content", ""))

        elif action == "create_folder":
            return create_folder(path, name=name)

        elif action == "delete":
            return delete_file(path, name=name)

        elif action == "move":
            return move_file(path, name=name, destination=params.get("destination", ""))

        elif action == "copy":
            return copy_file(path, name=name, destination=params.get("destination", ""))

        elif action == "rename":
            return rename_file(path, name=name, new_name=params.get("new_name", ""))

        elif action == "read":
            return read_file(path, name=name)

        elif action == "write":
            return write_file(
                path, name=name,
                content=params.get("content", ""),
                append=params.get("append", False)
            )

        elif action == "find":
            return find_files(
                name=name or params.get("name", ""),
                extension=params.get("extension", ""),
                path=path,
                max_results=min(int(params.get("max_results", 20)), 50),
            )

        elif action == "largest":
            return get_largest_files(
                path=path,
                count=int(params.get("count", 10)),
            )

        elif action == "disk_usage":
            return get_disk_usage(path)

        elif action == "find_open":
            return find_open(name, params.get("path"))
        elif action == "organize_downloads":
            return organize_desktop(downloads=True)
        elif action == "organize_desktop":
            return organize_desktop()

        elif action == "info":
            return get_file_info(path, name=name)

        else:
            return f"Unknown action: '{action}'"

    except Exception as e:
        return f"File controller error ({action}): {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "file_controller",
    "description": "Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "list | create_file | create_folder | delete | move | copy | rename | read | write | find | largest | disk_usage | organize_desktop | organize_downloads | find_open | info"
            },
            "path": {
                "type": "STRING",
                "description": "File/folder path or shortcut: desktop, downloads, documents, home"
            },
            "destination": {
                "type": "STRING",
                "description": "Destination path for move/copy"
            },
            "new_name": {
                "type": "STRING",
                "description": "New name for rename"
            },
            "content": {
                "type": "STRING",
                "description": "Content for create_file/write"
            },
            "name": {
                "type": "STRING",
                "description": "File name to search for"
            },
            "extension": {
                "type": "STRING",
                "description": "File extension to search (e.g. .pdf)"
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of results for largest"
            }
        },
        "required": [
            "action"
        ]
    },
    "handler": file_controller,
}
