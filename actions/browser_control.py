
from __future__ import annotations

import asyncio
import concurrent.futures
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import threading
import webbrowser
from core.saving import known_folder
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from core import appidentity, outcome

# Importing playwright cost 198 ms at every launch, paid by action discovery
# whether or not a browser was ever opened. It is the second-largest import in
# the project after pyautogui, and together the two were 78% of all module
# import time on the boot path.
#
# WHY THIS STILL RAISES WHEN PLAYWRIGHT IS MISSING
#     The eager import had a second job nobody wrote down: when playwright was
#     absent this module failed to load, action_loader dropped it, and the model
#     was never offered a browser tool it could not serve. Deferring the import
#     without keeping that would declare `browser_control` on a machine that
#     cannot run it — the model would call it, get an exception, and describe a
#     page it never opened. Exactly the failure mode this project spent Mark LVI
#     removing from local engines.
#
#     So the check stays at module scope and still stops the module loading; it
#     just asks find_spec instead of executing the package. 1 ms instead of 198,
#     same outcome, and a sentence that says what to install.
if importlib.util.find_spec("playwright") is None:      # pragma: no cover
    raise ImportError(
        "browser_control needs playwright, which is not installed. "
        "Run: pip install playwright  &&  playwright install chromium"
    )

# Annotations only — `from __future__ import annotations` above makes every one
# of them a string, so these names are never looked up at runtime and cost
# nothing outside a type checker.
if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Page, Playwright

# WHY THIS FILE DOES NOT USE core/lazyimport.py's LazyModule LIKE THE OTHERS
#     Every other deferral in this project stands a proxy in for a whole module,
#     because the call sites say `pyautogui.press(...)` and a proxy answers that
#     the same way the module would. What this file needs are two SYMBOLS out of
#     a module: a factory function, and an exception class used in `except`.
#
#     `except` will not take a proxy. It requires a real class inheriting from
#     BaseException, checked by the interpreter at the moment the exception is
#     raised, and a LazyModule there raises TypeError instead of catching
#     anything — the original error then disappears underneath a complaint about
#     the except clause. So these two are bound as real globals instead.
#
# PlaywrightTimeout starts as a private class that is never raised, so an
# `except PlaywrightTimeout:` somehow reached before a session exists catches
# nothing rather than failing that same way.
class _PlaywrightNotLoaded(Exception):
    """Placeholder exception — declared so `except` clauses stay valid, and
    deliberately never raised anywhere."""


async_playwright = None
PlaywrightTimeout: type[BaseException] = _PlaywrightNotLoaded


def _load_playwright() -> None:
    """Import playwright and bind the two runtime symbols. Idempotent."""
    global async_playwright, PlaywrightTimeout
    if async_playwright is not None:
        return
    from playwright.async_api import (          # noqa: PLC0415 — deliberate
        async_playwright as _ap,
        TimeoutError as _timeout,
    )
    async_playwright = _ap
    PlaywrightTimeout = _timeout


_OS = platform.system()   # "Windows" | "Darwin" | "Linux"

def _normalize_url(url: str) -> str:
    """
    Bare words like "instagram" → "https://instagram.com"
    Domains like "instagram.com" → "https://instagram.com"
    Full URLs pass through unchanged.
    """
    url = url.strip()
    # Trailing sentence punctuation is never part of an address, and it arrives
    # more often than anyone would guess: a name lifted out of a sentence brings
    # the full stop with it, and youtube.com/@name./videos opens an error page
    # that looks like a page. Stripping it costs nothing and is true of every
    # site in every language.
    url = url.rstrip(".,;:!?'\"")
    if not url:
        return "about:blank"
    if url == "about:blank" or "://" in url:
        return url
    # No dot at all → assume .com  (e.g. "instagram" → "instagram.com")
    if "." not in url:
        url = url + ".com"
    return "https://" + url


def _user_agent() -> str:
    if _OS == "Windows":
        return (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    if _OS == "Darwin":
        return (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    return (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )


def _real_profile_dir(browser: str) -> str:
    home  = Path.home()
    local = os.environ.get("LOCALAPPDATA", "")
    roam  = os.environ.get("APPDATA", "")

    candidates: list[Path] = []

    if _OS == "Windows":
        m = {
            "chrome":   [Path(local) / "Google"          / "Chrome"          / "User Data"],
            "edge":     [Path(local) / "Microsoft"        / "Edge"            / "User Data"],
            "brave":    [Path(local) / "BraveSoftware"    / "Brave-Browser"   / "User Data"],
            "vivaldi":  [Path(local) / "Vivaldi"          / "User Data"],
            "opera":    [Path(roam)  / "Opera Software"   / "Opera Stable",
                         Path(local) / "Opera Software"   / "Opera Stable"],
            "operagx":  [Path(roam)  / "Opera Software"   / "Opera GX Stable",
                         Path(local) / "Opera Software"   / "Opera GX Stable"],
        }
        candidates = m.get(browser, [])

    elif _OS == "Darwin":
        lib = home / "Library" / "Application Support"
        m = {
            "chrome":   [lib / "Google"             / "Chrome"],
            "edge":     [lib / "Microsoft Edge"],
            "brave":    [lib / "BraveSoftware"       / "Brave-Browser"],
            "vivaldi":  [lib / "Vivaldi"],
            "opera":    [lib / "com.operasoftware.Opera"],
            "operagx":  [lib / "com.operasoftware.OperaGX"],
        }
        candidates = m.get(browser, [])

    elif _OS == "Linux":
        cfg = home / ".config"
        m = {
            "chrome":   [cfg / "google-chrome", cfg / "chromium"],
            "edge":     [cfg / "microsoft-edge"],
            "brave":    [cfg / "BraveSoftware" / "Brave-Browser"],
            "vivaldi":  [cfg / "vivaldi"],
            "opera":    [cfg / "opera"],
            "operagx":  [cfg / "opera-gx"],
        }
        candidates = m.get(browser, [])

    for p in candidates:
        if p.exists():
            print(f"[Browser] ✅ Real profile found for {browser}: {p}")
            return str(p)

    fallback = home / ".jarvis_profiles" / browser
    fallback.mkdir(parents=True, exist_ok=True)
    print(f"[Browser] ⚠️  Real profile not found for {browser}, using: {fallback}")
    return str(fallback)

def _firefox_profile_dir() -> Optional[str]:
    home = Path.home()

    if _OS == "Windows":
        base = Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox"
    elif _OS == "Darwin":
        base = home / "Library" / "Application Support" / "Firefox"
    else:
        base = home / ".mozilla" / "firefox"

    ini = base / "profiles.ini"
    if not ini.exists():
        return None

    current: dict[str, str] = {}
    default_path: Optional[str] = None

    for line in ini.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line.startswith("["):
            p = current.get("Path", "")
            if p and current.get("Default") == "1":
                is_rel = current.get("IsRelative", "1") == "1"
                default_path = str(base / p) if is_rel else p
            current = {}
        elif "=" in line:
            k, _, v = line.partition("=")
            current[k.strip()] = v.strip()

    p = current.get("Path", "")
    if p and current.get("Default") == "1":
        is_rel = current.get("IsRelative", "1") == "1"
        default_path = str(base / p) if is_rel else p

    if default_path and Path(default_path).exists():
        print(f"[Browser] Firefox real profile: {default_path}")
        return default_path
    return None

def _find_opera_windows() -> Optional[str]:
    local  = os.environ.get("LOCALAPPDATA", "")
    prog   = os.environ.get("PROGRAMFILES", "")
    prog86 = os.environ.get("PROGRAMFILES(X86)", "")

    candidates = [
        Path(local)  / "Programs" / "Opera"    / "opera.exe",
        Path(local)  / "Programs" / "Opera GX" / "opera.exe",
        Path(prog)   / "Opera"    / "opera.exe",
        Path(prog86) / "Opera"    / "opera.exe",
    ]
    for p in candidates:
        if p.exists():
            print(f"[Browser] Opera found at: {p}")
            return str(p)

    try:
        import winreg
        keys = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\opera.exe",
            r"SOFTWARE\Clients\StartMenuInternet\OperaStable\shell\open\command",
            r"SOFTWARE\Clients\StartMenuInternet\OperaGXStable\shell\open\command",
            r"SOFTWARE\Clients\StartMenuInternet\opera\shell\open\command",
        ]
        for key_path in keys:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k   = winreg.OpenKey(hive, key_path)
                    val = winreg.QueryValue(k, None)
                    winreg.CloseKey(k)
                    exe = val.strip().strip('"').split('"')[0].split(" --")[0].strip()
                    if exe and Path(exe).exists():
                        print(f"[Browser] Opera found via registry: {exe}")
                        return exe
                except Exception:
                    continue
    except Exception:
        pass

    return shutil.which("opera") or None

def _find_exe_windows(prog_name: str) -> Optional[str]:
    try:
        import winreg
        paths_to_try = [
            rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{prog_name}.exe",
            rf"SOFTWARE\Clients\StartMenuInternet\{prog_name}\shell\open\command",
        ]
        for key_path in paths_to_try:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k   = winreg.OpenKey(hive, key_path)
                    val = winreg.QueryValue(k, None)
                    winreg.CloseKey(k)
                    exe = val.strip().strip('"').split('"')[0].split(" --")[0].strip()
                    if exe and Path(exe).exists():
                        return exe
                except Exception:
                    continue
    except Exception:
        pass
    return None

_BROWSER_SPECS: dict[str, dict] = {
    "Windows": {
        "chrome":   {"engine": "chromium", "channel": "chrome",  "bins": []},
        "edge":     {"engine": "chromium", "channel": "msedge",  "bins": []},
        "firefox":  {"engine": "firefox",  "channel": None,      "bins": ["firefox.exe"]},
        "opera":    {"engine": "chromium", "channel": None,      "bins": ["opera.exe"],  "special": "opera_windows"},
        "operagx":  {"engine": "chromium", "channel": None,      "bins": [],             "special": "opera_windows"},
        "brave":    {"engine": "chromium", "channel": None,      "bins": ["brave.exe"]},
        "vivaldi":  {"engine": "chromium", "channel": None,      "bins": ["vivaldi.exe"]},
        "safari":   None,
    },
    "Darwin": {
        "chrome":   {"engine": "chromium", "channel": "chrome",  "bins": []},
        "edge":     {"engine": "chromium", "channel": "msedge",  "bins": ["microsoft-edge"]},
        "firefox":  {"engine": "firefox",  "channel": None,      "bins": ["firefox"]},
        "opera":    {"engine": "chromium", "channel": None,      "bins": ["opera"]},
        "operagx":  {"engine": "chromium", "channel": None,      "bins": ["opera"]},
        "brave":    {"engine": "chromium", "channel": None,      "bins": ["brave browser", "brave"]},
        "vivaldi":  {"engine": "chromium", "channel": None,      "bins": ["vivaldi"]},
        "safari":   {"engine": "webkit",   "channel": None,      "bins": []},
    },
    "Linux": {
        "chrome":   {"engine": "chromium", "channel": None,
                     "bins": ["google-chrome", "google-chrome-stable", "chromium-browser", "chromium"]},
        "edge":     {"engine": "chromium", "channel": None,
                     "bins": ["microsoft-edge", "microsoft-edge-stable"]},
        "firefox":  {"engine": "firefox",  "channel": None, "bins": ["firefox"]},
        "opera":    {"engine": "chromium", "channel": None, "bins": ["opera", "opera-stable"]},
        "operagx":  {"engine": "chromium", "channel": None, "bins": ["opera", "opera-stable"]},
        "brave":    {"engine": "chromium", "channel": None, "bins": ["brave-browser", "brave"]},
        "vivaldi":  {"engine": "chromium", "channel": None, "bins": ["vivaldi-stable", "vivaldi"]},
        "safari":   None,
    },
}

_ALIASES: dict[str, str] = {
    "google chrome":   "chrome",
    "google-chrome":   "chrome",
    "microsoft edge":  "edge",
    "ms edge":         "edge",
    "msedge":          "edge",
    "mozilla firefox": "firefox",
    "opera gx":        "operagx",
    "opera_gx":        "operagx",
}


def _resolve_browser(name: str) -> dict | None:
    name   = _ALIASES.get(name.lower().strip(), name.lower().strip())
    os_map = _BROWSER_SPECS.get(_OS, {})
    spec   = os_map.get(name)
    if spec is None:
        return None

    engine  = spec["engine"]
    channel = spec.get("channel")
    bins    = spec.get("bins", [])
    exe     = None

    if spec.get("special") == "opera_windows":
        exe = _find_opera_windows()
        if not exe:
            print(f"[Browser] ⚠️  Opera executable not found on Windows.")
        return {"engine": engine, "exe": exe, "channel": channel}

    for b in bins:
        found = shutil.which(b)
        if found:
            exe = found
            break

    if not exe and _OS == "Darwin":
        app_names = {
            "chrome":  ["Google Chrome.app"],
            "edge":    ["Microsoft Edge.app"],
            "firefox": ["Firefox.app"],
            "opera":   ["Opera.app", "Opera GX.app"],
            "brave":   ["Brave Browser.app"],
            "vivaldi": ["Vivaldi.app"],
        }
        for app in app_names.get(name, []):
            app_dir = Path("/Applications") / app / "Contents" / "MacOS"
            if app_dir.exists():
                found_bins = list(app_dir.iterdir())
                if found_bins:
                    exe = str(found_bins[0])
                    break

    if not exe and _OS == "Windows" and not channel:
        exe = _find_exe_windows(name)

    return {"engine": engine, "exe": exe, "channel": channel}


def _detect_default_browser() -> str:
    try:
        if _OS == "Windows":
            import winreg
            k = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations"
                r"\UrlAssociations\http\UserChoice",
            )
            prog_id = winreg.QueryValueEx(k, "ProgId")[0].lower()
            winreg.CloseKey(k)
            for kw in ("edge", "firefox", "opera", "brave", "vivaldi", "chrome"):
                if kw in prog_id:
                    return kw
        elif _OS == "Darwin":
            out = subprocess.run(
                ["defaults", "read",
                 "com.apple.LaunchServices/com.apple.launchservices.secure",
                 "LSHandlers"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            ).stdout.lower()
            for kw in ("firefox", "opera", "brave", "vivaldi", "safari", "chrome", "edge"):
                if kw in out:
                    return kw
        elif _OS == "Linux":
            out = subprocess.run(
                ["xdg-settings", "get", "default-web-browser"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
            ).stdout.lower()
            for kw in ("firefox", "opera", "brave", "vivaldi", "chrome", "edge"):
                if kw in out:
                    return kw
    except Exception:
        pass
    return "chrome"


_SEARCH_ENGINES: dict[str, str] = {
    "google":     "https://www.google.com/search?q=",
    "bing":       "https://www.bing.com/search?q=",
    "duckduckgo": "https://duckduckgo.com/?q=",
    "yandex":     "https://yandex.com/search/?text=",
}

_MAC_APP_NAMES: dict[str, str] = {
    "chrome":  "Google Chrome",
    "edge":    "Microsoft Edge",
    "firefox": "Firefox",
    "opera":   "Opera",
    "operagx": "Opera GX",
    "brave":   "Brave Browser",
    "vivaldi": "Vivaldi",
    "safari":  "Safari",
}

# Windows registry lookup names for browsers whose spec has no explicit binary
_WIN_EXE_HINTS: dict[str, str] = {"chrome": "chrome", "edge": "msedge"}


# Chromium builds the accessibility tree for a PAGE only when it believes
# something is listening. Nothing an outside program can do convinces it — both
# a UIA walk and a WM_GETOBJECT probe were tried against a running browser and
# returned the same empty panes.
#
# But the browser we START is ours to configure, and one flag changes the whole
# picture. Measured on Edge, same page, same profile:
#
#     plain                                21 elements, page text: 4
#     --force-renderer-accessibility       25 elements, page text: 7,
#                                          including a clickable link
#
# That is the difference between a page the assistant can read and click by
# name, in the user's OWN signed-in browser, and one it has to guess at from a
# screenshot or drive from a second window where nobody is logged in.
#
# It applies only when this launches the browser. A browser already running
# ignores the flag and simply takes the URL, which is correct: we are not
# restarting somebody's browser to gain a feature.
_CHROMIUM_FAMILY = frozenset({"chrome", "edge", "opera", "operagx", "brave",
                              "vivaldi"})


def _launch_flags(name: str) -> list[str]:
    return (["--force-renderer-accessibility"]
            if name in _CHROMIUM_FAMILY else [])


def _native_outcome(name: str, url: str) -> str:
    """What a native launch actually established, as opposed to what it asked for.

    THIS RETURNED A SENTENCE SAYING "Opened", AND IT WAS NOT TRUE ENOUGH
        Handing a URL to a browser executable proves one thing: the executable
        started. It proves nothing about the page. The address may 404, redirect
        to a sign-in wall, or - the case that exposed this - be an address the
        model invented because it did not know the real one.

        Asked to open a user's own YouTube channel, the model guessed a path
        that does not exist. The browser opened it, this function answered
        "Opened in operagx: <that address>", and the assistant reported the
        channel as open while the screen showed an error page. A bare success
        sentence is exactly the invitation to invent the rest that the rest of
        this project spent a release removing.

    The browser itself CAN be confirmed, cheaply, from the process table, so
    that part is reported as fact and the page is reported as unconfirmed. Two
    different things, said separately, which is the whole point of the outcome
    vocabulary.
    """
    running = bool(appidentity.running(name))
    if not url:
        if running:
            return outcome.done("browser_control", browser=name, opened=True,
                                verified=True)
        return outcome.unverified(
            "browser_control",
            "the browser was launched but has not appeared in the process list "
            "yet", browser=name)
    return outcome.unverified(
        "browser_control",
        "the address was handed to the browser, which does not report back - "
        "whether the page actually loaded, redirected or does not exist is NOT "
        "known, so it must not be described as open",
        browser=name, url=url, browser_running=running)


def _open_native(url: str, browser_name: Optional[str]) -> str:
    """
    Opens the user's REAL browser normally — with their own profile,
    logged-in accounts and extensions. No automation attaches, so an
    about:blank tab or a blank profile NEVER shows up.
    If url is empty the browser starts with no URL (its own start page /
    session restore) — exactly as if the user had opened it themselves.
    Works on all three of Windows / macOS / Linux.
    """
    url = _normalize_url(url) if url and url.strip() else ""
    if url == "about:blank":
        url = ""

    name = None
    if browser_name:
        name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
    elif not url:
        # No URL → only a window will open; needs the default browser's exe
        name = _detect_default_browser()

    # Specific browser → launch its own executable, exactly like the user would.
    if name:
        if _OS == "Darwin":
            app = _MAC_APP_NAMES.get(name)
            if app:
                cmd = ["open", "-a", app] + ([url] if url else [])
                try:
                    subprocess.run(cmd, check=True, timeout=10)
                    return _native_outcome(name, url)
                except Exception as e:
                    print(f"[Browser] 'open -a {app}' failed ({e}), trying binary…")

        spec = _resolve_browser(name)
        exe  = spec.get("exe") if spec else None
        if not exe and _OS == "Windows":
            if name in ("opera", "operagx"):
                exe = _find_opera_windows()
            else:
                exe = _find_exe_windows(_WIN_EXE_HINTS.get(name, name))
        if exe:
            try:
                subprocess.Popen(
                    [exe] + _launch_flags(name) + ([url] if url else []),
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                return _native_outcome(name, url)
            except Exception as e:
                print(f"[Browser] Native launch failed for {name}: {e}")
        print(f"[Browser] '{name}' not found — falling back to default browser.")

    if not url:
        return outcome.failed(
            "browser_control",
            "no browser was found and no address was given to open")

    # Default browser via the OS — exactly like the user clicking a link.
    try:
        if _OS == "Windows":
            os.startfile(url)                       # ShellExecute → default browser
        elif _OS == "Darwin":
            subprocess.run(["open", url], check=True, timeout=10)
        else:
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        # HANDED TO THE OPERATING SYSTEM, NOT CONFIRMED.
        #
        # os.startfile / open / xdg-open all return as soon as the request is
        # accepted. None of them waits for a browser, and none reports whether
        # the page loaded — the same gap that made open_app say "Opened
        # Spotify." off the back of a shell starting. Unlike the playwright
        # path above there is no page object here to read a url from, so this
        # says what it actually knows.
        return outcome.unverified(
            "browser_control",
            "the address was handed to the system's default browser, which "
            "does not report back - the page is not confirmed open",
            url=url)
    except Exception:
        try:
            if webbrowser.open(url):
                return outcome.unverified(
                    "browser_control",
                    "the address was handed to the default browser, which does "
                    "not report back - the page is not confirmed open",
                    url=url)
        except Exception:
            pass
        return outcome.failed(
            "browser_control",
            "no browser on this system could be opened", url=url)


def _bare_url(url: str) -> str:
    """An address without its query and fragment. A sign-in form sent with GET
    puts the username and password in the query, and an address goes back to
    the model and into the transcript."""
    try:
        from urllib.parse import urlsplit, urlunsplit
        p = urlsplit(str(url or ""))
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except Exception:
        return ""


class _BrowserSession:
    """
    A full session for one browser instance.
    All browsers open on the real profile via launch_persistent_context.
    """

    def __init__(self, browser_name: str):
        self.browser_name = browser_name
        self._spec        = _resolve_browser(browser_name)

        self._loop:    asyncio.AbstractEventLoop | None = None
        self._thread:  threading.Thread | None          = None
        self._ready    = threading.Event()

        self._pw:      Playwright     | None = None
        self._context: BrowserContext | None = None
        self._page:    Page           | None = None
        # "real" when the user's own browser profile was opened, "separate"
        # when their browser was already running and a private automation
        # profile had to be used instead. The difference is every sign-in they
        # have, so it is reported rather than only printed.
        self.profile_kind: str = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name=f"BrowserThread-{self.browser_name}",
        )
        self._error = None
        self._ready.clear()
        self._thread.start()
        if not self._ready.wait(timeout=20):
            if self._loop and self._loop.is_running():
                self._loop.call_soon_threadsafe(self._loop.stop)
            raise TimeoutError("Browser automation startup timed out")
        if self._error:
            self._thread.join(timeout=1)
            raise RuntimeError(f"Browser automation startup failed: {self._error}") from self._error

    def _run_loop(self):
        loop = self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(asyncio.wait_for(self._async_init(), timeout=18))
            loop.call_soon(self._ready.set)
            loop.run_forever()
        except Exception as exc:
            self._error = exc
            print(f"[Browser] Worker failed ({type(exc).__name__})")
        finally:
            self._ready.set()
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()

    async def _async_init(self):
        # The one door into a live session: nothing in this class reaches
        # async_playwright or PlaywrightTimeout without coming through here
        # first, so binding them at this point is enough for the whole file.
        _load_playwright()
        self._pw = await async_playwright().start()

    def run(self, coro, timeout: int = 60) -> str:
        from core.desktop_session import check
        import time
        if not self._loop or not self._loop.is_running():
            coro.close()
            raise RuntimeError(f"Session for '{self.browser_name}' not started.")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        deadline = time.monotonic() + timeout
        try:
            while not future.done():
                check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Browser operation timed out")
                concurrent.futures.wait([future], timeout=min(.1, remaining))
            return future.result()
        finally:
            if not future.done():
                future.cancel()

    def close(self):
        if self._loop and self._loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self._async_close(), self._loop).result(10)
            finally:
                self._loop.call_soon_threadsafe(self._loop.stop)
                self._thread.join(timeout=2)
            if self._thread.is_alive():
                raise RuntimeError("Browser worker did not stop")

    async def _async_close(self):
        try:
            if self._context:
                await self._context.close()
        finally:
            if self._pw:
                await self._pw.stop()
        self._pw = self._context = self._page = None

    async def _adopt_page(self) -> Page:
        """
        launch_persistent_context already opens a starting tab.
        Instead of opening a new blank tab (about:blank), it adopts that tab —
        so the user never sees an extra blank tab.
        """
        await asyncio.sleep(0.3)
        pages = self._context.pages
        return pages[0] if pages else await self._context.new_page()

    async def _launch(self):
        """
        Launches the browser with the real user profile.
        Does nothing if the context is already open.
        """
        if self._context is not None:
            return

        if self._spec is None:
            raise RuntimeError(
                f"'{self.browser_name}' bu platformda ({_OS}) desteklenmiyor."
            )

        engine_name = self._spec["engine"]
        exe         = self._spec["exe"]
        channel     = self._spec["channel"]
        engine_obj  = getattr(self._pw, engine_name)

        if engine_name == "firefox":
            profile = _firefox_profile_dir() or str(
                Path.home() / ".jarvis_profiles" / "firefox"
            )
            kwargs: dict = {
                "headless":    False,
                "slow_mo":     0,
                "viewport":    None,
                "no_viewport": True,
                "timeout":     25_000,
            }
            if exe:
                kwargs["executable_path"] = exe
            try:
                self._context = await engine_obj.launch_persistent_context(profile, **kwargs)
            except Exception as e:
                print(f"[Browser] Firefox real profile failed ({e}), using NEXUS profile")
                jarvis = str(Path.home() / ".jarvis_profiles" / "firefox_jarvis")
                Path(jarvis).mkdir(parents=True, exist_ok=True)
                self._context = await engine_obj.launch_persistent_context(jarvis, **kwargs)

            self._page = await self._adopt_page()
            print(f"[Browser] ✅ Firefox launched")
            return

        if engine_name == "webkit":
            safari_profile = str(Path.home() / ".jarvis_profiles" / "safari")
            Path(safari_profile).mkdir(parents=True, exist_ok=True)
            kwargs = {
                "headless":    False,
                "slow_mo":     0,
                "viewport":    None,
                "no_viewport": True,
                "timeout":     25_000,
            }
            self._context = await engine_obj.launch_persistent_context(safari_profile, **kwargs)
            self._page = await self._adopt_page()
            print(f"[Browser] ✅ Safari launched")
            return

        profile = _real_profile_dir(self.browser_name)

        kwargs = {
            "headless":    False,
            "slow_mo":     0,
            "viewport":    None,
            "no_viewport": True,
            "timeout":     25_000,
            "args": [
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--disable-default-apps",
                "--no-default-browser-check",
            ],
        }

        if exe:
            kwargs["executable_path"] = exe
        elif channel:
            kwargs["channel"] = channel

        label = (
            f"{self.browser_name}"
            + (f"/{channel}" if channel else "")
            + (f" @ {exe}" if exe else "")
        )

        # ASK FIRST, INSTEAD OF WAITING 25 SECONDS TO BE TOLD.
        #
        # A Chromium profile can only be open once. If the user already has the
        # browser running — which is the normal state of a browser — then
        # launch_persistent_context on their real profile cannot succeed, and
        # the way it fails is by sitting on the timeout above before raising.
        # Every "open this page" then cost twenty-five seconds of nothing
        # before the fallback even started, and the fallback is a profile with
        # none of their sign-ins in it.
        #
        # Whether the browser is running is a question the process table
        # answers in milliseconds, and core/appidentity was already built to
        # ask it. Knowing up front turns a long silence into an immediate,
        # explainable outcome.
        already = appidentity.running(self.browser_name)
        if already:
            print(f"[Browser] {self.browser_name} is already running "
                  f"({len(already)} processes) — its profile is locked, so the "
                  f"separate automation profile will be used.")
        else:
            try:
                self._context = await engine_obj.launch_persistent_context(profile, **kwargs)
                self._page = await self._adopt_page()
                self.profile_kind = "real"
                print(f"[Browser] ✅ Launched [{label}] profile={profile}")
                return
            except Exception as e:
                print(f"[Browser] ⚠️  Real profile failed for {label}: {e}")

        # The real profile could not be opened (browser already open / locked
        # profile / newer Chrome versions block the real profile under
        # automation). Fall back to a persistent JARVIS automation profile —
        # accounts logged in here once stay logged in on later sessions too.
        jarvis_profile = str(Path.home() / ".jarvis_profiles" / self.browser_name)
        Path(jarvis_profile).mkdir(parents=True, exist_ok=True)
        print(f"[Browser] Retrying with NEXUS profile: {jarvis_profile}")

        try:
            self._context = await engine_obj.launch_persistent_context(jarvis_profile, **kwargs)
            self._page = await self._adopt_page()
            self.profile_kind = "separate"
            print(f"[Browser] ✅ Launched [{label}] with NEXUS profile "
                  f"(sign-ins persist across sessions)")
        except Exception as e2:
            raise RuntimeError(f"Could not launch {self.browser_name}: {e2}") from e2


    async def _get_page(self) -> Page:
        await self._launch()
        # If somehow page got closed, open a fresh one
        if self._page is None or self._page.is_closed():
            self._page = await self._context.new_page()
            await asyncio.sleep(0.2)
        return self._page

    async def open_portal(self, url: str) -> str:
        """Verify only navigation. Never inspect field values or submit the form."""
        from urllib.parse import urlsplit
        page = await self._get_page()
        if page.url != "about:blank":
            page = self._page = await self._context.new_page()
        response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if response is None or not response.ok:
            reason = f"HTTP {response.status}" if response else "No navigation response"
            return outcome.failed("browser_control", reason, browser="chrome", site="LMS")
        await page.bring_to_front()
        expected = urlsplit(url)
        def matches(address):
            actual = urlsplit(address)
            return (actual.scheme, actual.netloc.lower(), actual.path or "/") == (
                "https", expected.netloc.lower(), expected.path or "/")
        if not matches(response.url):
            return outcome.unverified("browser_control", "LMS redirected to a different page")
        try:
            await page.locator("input[type=password]:visible").first.wait_for(timeout=6000)
        except PlaywrightTimeout:
            return outcome.unverified("browser_control", "LMS sign-in form was not visible in Chrome")
        if (matches(page.url) and await page.evaluate("document.visibilityState === 'visible'")):
            return outcome.done("browser_control", verified=True, profile=self.profile_kind,
                                browser="chrome", site="LMS",
                                evidence="LMS address and visible sign-in form verified in Chrome. Sign-in left to you.")
        return outcome.unverified("browser_control", "Could not verify the active LMS page in Chrome")

    async def go_to(self, url: str) -> str:

        url      = _normalize_url(url)
        page     = await self._get_page()
        prev_url = page.url

        async def _do_goto(p: Page) -> str:
            """Attempt navigation and return the resulting URL (may still be blank)."""
            try:
                response = await p.goto(url, wait_until="domcontentloaded", timeout=30_000)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"HTTP {response.status}")
                await asyncio.sleep(0.3)
            except PlaywrightTimeout:
                raise RuntimeError("Navigation timed out before DOM verification")
            except Exception as e:
                raise RuntimeError(f"Navigation failed: {e}") from e
            return p.url

        result_url = await _do_goto(page)
        if url in {"about:blank","chrome://settings/"}:
            if url=="chrome://settings/":
                await page.locator("settings-ui").wait_for(state="visible",timeout=6000)
            await page.bring_to_front()
            if page.url==url and await page.evaluate("document.readyState !== 'loading' && !!document.body") and (
                    url!="about:blank" or await page.evaluate("document.body.childElementCount===0 && !document.body.textContent")):
                return outcome.done("browser_control",verified=True,profile=self.profile_kind,
                                    evidence="Page URL and DOM verified "+url)
            return outcome.unverified("browser_control","Unexpected internal page or DOM")

        if result_url in ("about:blank", "", None, prev_url) and prev_url in ("about:blank", "", None):
            print("[Browser] Still blank after navigation. Retrying on new tab.")
            try:
                new_page   = await self._context.new_page()
                self._page = new_page
                result_url = await _do_goto(new_page)
            except Exception as e:
                print(f"[Browser] New-tab retry failed: {e}")

        if result_url == prev_url and result_url != url:
            return outcome.unverified("browser_control", "navigation left the browser on its previous URL", opened=result_url)
        if result_url and result_url not in ("about:blank", "", None):
            # Verified, and cheaply: this is the page's OWN url read back after
            # navigation, not the one we asked for. A redirect, a login wall or
            # a captive portal all show up here as a different address, which
            # is exactly what the user needs to hear about.
            #
            # The profile is reported for the same reason. When the user's
            # browser was already running its profile is locked, so the page
            # opens in a separate one where they are signed in to nothing —
            # and a Gmail that asks them to log in looks like a broken
            # assistant unless somebody says why.
            if self.profile_kind == "separate":
                return outcome.unverified(
                    "browser_control",
                    f"the page opened at {result_url}, but "
                    f"{self.browser_name} was already running so its profile "
                    f"was locked - this window uses a separate profile where "
                    f"the user is NOT signed in to anything. Closing "
                    f"{self.browser_name} first would let their own profile be "
                    f"used",
                    opened=result_url, profile="separate")
            return outcome.done("browser_control", opened=result_url,
                                profile=self.profile_kind or "real",
                                verified=True)
        return outcome.failed(
            "browser_control",
            "the page stayed blank - the address may be wrong, or the site may "
            "not have answered", url=url)

    async def search(self, query: str, engine: str = "google") -> str:
        base = _SEARCH_ENGINES.get(engine.lower(), _SEARCH_ENGINES["google"])
        from urllib.parse import quote_plus
        return await self.go_to(base + quote_plus(query))

    async def click(self, selector: str = None, text: str = None) -> str:
        page = await self._get_page()
        try:
            if text:
                await page.get_by_text(text, exact=False).first.click(timeout=8_000)
                return f"Clicked text: '{text}'"
            if selector:
                await page.click(selector, timeout=8_000)
                return f"Clicked selector: {selector}"
            return outcome.failed("browser_control",
                                  "no element was named to click")
        except PlaywrightTimeout:
            return outcome.failed(
                "browser_control",
                "no element matching that appeared on the page in time",
                selector=selector or text)
        except Exception as e:
            return f"Click error: {e}"

    async def type_text(self, selector: str = None, text: str = "",
                        clear_first: bool = True) -> str:
        page = await self._get_page()
        try:
            el = page.locator(selector).first if selector else page.locator(":focus")
            if clear_first:
                await el.clear()
            await el.type(text, delay=50)
            try:
                observed = await el.input_value(timeout=1500)
            except Exception:
                return outcome.unverified("browser_control", "Input dispatched without readable value")
            if not text or (observed != text if clear_first else not observed.endswith(text)):
                return outcome.unverified("browser_control", "Field value differs from requested text")
            return outcome.done("browser_control", typed=True, verified=True)
        except Exception as e:
            return f"Type error: {e}"

    async def scroll(self, direction: str = "down", amount: int = 500) -> str:
        page = await self._get_page()
        try:
            y = amount if direction == "down" else -amount
            await page.mouse.wheel(0, y)
            return f"Scrolled {direction}."
        except Exception as e:
            return f"Scroll error: {e}"

    async def press(self, key: str) -> str:
        page = await self._get_page()
        try:
            await page.keyboard.press(key)
            return f"Pressed: {key}"
        except Exception as e:
            return f"Key error: {e}"

    async def get_text(self) -> str:
        page = await self._get_page()
        try:
            text = await page.inner_text("body")
            return text[:4_000]
        except Exception as e:
            return f"Could not get page text: {e}"

    async def get_url(self) -> str:
        page = await self._get_page()
        return page.url

    async def fill_form(self, fields: dict) -> str:
        page    = await self._get_page()
        if not fields or len(fields) > 20:
            return outcome.failed("browser_control", "Choose one to twenty fields")
        original = page.url
        controls = []
        try:
            for selector, value in fields.items():
                el = page.locator(selector)
                if (await el.count() != 1 or not await el.is_visible() or not await el.is_editable()
                        or not await el.evaluate("""e => e.matches('textarea,input[type=text],input:not([type]),input[type=search],input[type=email]')
                            && !/password|card|cc-|otp|token|secret|one-time-code/i.test([e.name,e.id,e.autocomplete].join(' '))""")):
                    return outcome.failed("browser_control", "Ambiguous, protected or unavailable field")
                controls.append((el, str(value)))
            for el, value in controls:
                if page.url != original:
                    return outcome.unverified("browser_control", "Form changed during input")
                await el.fill(value, timeout=4000)
            for el, value in controls:
                if page.url != original or await el.input_value(timeout=1500) != value:
                    return outcome.unverified("browser_control", "Form values did not match")
            return outcome.done("browser_control", verified=True, fields=len(controls), submitted=False)
        except Exception:
            return outcome.unverified("browser_control", "Check partially filled fields before continuing")

    # ── Signing in with a saved login (core/site_logins) ─────────────────────
    # The username and password come from the encrypted store, are typed into
    # the page here and never appear in what this returns — the model only
    # ever sees the page that was reached.
    _USER_FIELDS = (
        'input[autocomplete="username"]:visible',
        'input[type="email"]:visible',
        'input[name*="user" i]:visible', 'input[id*="user" i]:visible',
        'input[name*="login" i]:not([type="password"]):not([type="submit"]):not([type="hidden"]):visible',
        'input[name*="email" i]:visible', 'input[id*="email" i]:visible',
        'input[name*="roll" i]:visible', 'input[name*="reg" i]:visible',
        'input[name*="student" i]:visible', 'input[id*="student" i]:visible',
        'input[name*="cnic" i]:visible', 'input[name*="id" i][type="text"]:visible',
        'input[type="text"]:visible', 'input:not([type]):visible', 'input[type="tel"]:visible',
    )
    _SIGNIN_LINKS = ("Log in", "Login", "Sign in", "Signin", "Log In", "Sign In",
                     "Student Login", "Student login", "Portal Login")

    async def _first_visible(self, page: Page, selectors) -> "object | None":
        for sel in selectors:
            try:
                loc = page.locator(sel)
                if await loc.count() > 0:
                    return loc.first
            except Exception:
                continue
        return None

    async def _wait_for_password(self, page: Page, ms: int) -> "object | None":
        try:
            loc = page.locator('input[type="password"]:visible').first
            await loc.wait_for(state="visible", timeout=ms)
            return loc
        except Exception:
            return None

    async def campus_login(self, entry, command):
        """Submit once, only on the pinned Bahria student form."""
        from core.site_logins import BAHRIA
        from urllib.parse import urlsplit
        action = "browser_control"
        opened = await self.open_portal(BAHRIA)
        if not outcome.verified(opened):
            return opened
        page = self._page
        form = page.locator("form#form1")
        # Bind to the current document. Navigation detaches the handles.
        fields = []
        for selector in ("input#BodyPH_tbEnrollment[type=text]", "input#BodyPH_tbPassword[type=password]",
                         "select#BodyPH_ddlInstituteID", "select#BodyPH_ddlSubUserType", "a#BodyPH_btnLogin"):
            field = form.locator(selector + ":visible")
            if await field.count() != 1:
                return outcome.unverified(action, "Bahria student form changed. Nothing submitted.")
            fields.append(await field.element_handle(timeout=2000))
        user, secret, campus, role, button = fields

        async def trusted():
            return (page.url == BAHRIA and command.valid() and
                    await secret.evaluate("""(e, url) => e.isConnected && e.form &&
                      e.form.action === url && e.form.method === 'post' &&
                      location.href === url && document.visibilityState === 'visible'""", BAHRIA))

        if not await trusted():
            return outcome.failed(action, "Unexpected student form or expired command")
        await campus.select_option(label=entry["institute"], timeout=3000)
        await role.select_option(label="Student", timeout=3000)
        if (not await trusted() or await campus.evaluate("e => e.selectedOptions[0].text") != entry["institute"]
                or await role.evaluate("e => e.selectedOptions[0].text") != "Student"):
            return outcome.failed(action, "Could not verify campus and student role")
        submitted = False
        try:
            await user.fill(entry["username"], timeout=3000)
            if not await trusted():
                return outcome.failed(action, "Student form changed")
            await secret.fill(entry["password"], timeout=3000)
            if not await trusted():
                return outcome.failed(action, "Student form changed")
            await button.click(timeout=8000)
            submitted = True
            try:
                await page.wait_for_function("""() => document.body &&
                    /dashboard/i.test(document.body.innerText) &&
                    !document.querySelector('input[type=password]')""", timeout=12000)
            except PlaywrightTimeout:
                return outcome.unverified(action, "Bahria did not confirm sign-in. Check the open page. No retry.")
            current = urlsplit(page.url)
            if (current.scheme == "https" and current.netloc == urlsplit(BAHRIA).netloc
                    and current.path != urlsplit(BAHRIA).path
                    and entry["username"] in await page.locator("body").inner_text(timeout=3000)
                    and not await page.locator("input[type=password]:visible").count()):
                return outcome.done(action, verified=True, browser="chrome", site="LMS",
                                    evidence="Bahria student dashboard and enrollment verified in Chrome")
            return outcome.unverified(action, "Could not verify Bahria student session")
        finally:
            if not submitted or page.url == BAHRIA:
                try:
                    await secret.evaluate("e => { e.value = ''; }")
                except Exception:
                    pass  # The original document was unloaded.

    async def login(self, url: str, username: str, password: str) -> str:
        opened = await self.go_to(url)
        if opened.startswith(f"status={outcome.FAILED} "):
            return opened
        page = await self._get_page()
        start_url = page.url
        pw = await self._wait_for_password(page, 8_000)

        if pw is None:
            # Two-step forms (username, Next, then password) and home pages
            # with a "Log in" link before the form.
            user = await self._first_visible(page, self._USER_FIELDS)
            if user is not None:
                try:
                    await user.fill(username, timeout=5_000)
                    await user.press("Enter")
                except Exception:
                    pass
                pw = await self._wait_for_password(page, 10_000)
            if pw is None:
                for label in self._SIGNIN_LINKS:
                    try:
                        loc = page.get_by_role("link", name=label, exact=False)
                        if await loc.count() == 0:
                            loc = page.get_by_role("button", name=label, exact=False)
                        if await loc.count() == 0:
                            continue
                        await loc.first.click(timeout=5_000)
                        break
                    except Exception:
                        continue
                pw = await self._wait_for_password(page, 10_000)

        if pw is None:
            # Already signed in (a remembered session) looks exactly like this.
            return outcome.unverified(
                "browser_control",
                "no password box appeared on the page, so nothing was typed. "
                "The user may already be signed in, or the site signs in some "
                "other way (a button such as 'Sign in with Google'). Read the "
                "page with get_text to see which, and tell the user",
                opened=_bare_url(page.url), site_login="no_form")

        # The username box nearest the password box: the last visible text-like
        # input that comes before it in the form, or the best guess on the page.
        user = None
        try:
            form = pw.locator("xpath=ancestor::form[1]")
            if await form.count() > 0:
                user = await self._first_visible(form.first, self._USER_FIELDS)
        except Exception:
            user = None
        if user is None:
            user = await self._first_visible(page, self._USER_FIELDS)
        try:
            if user is not None:
                current = ""
                try:
                    current = await user.input_value(timeout=1_000)
                except Exception:
                    pass
                if current != username:
                    await user.fill(username, timeout=5_000)
            await pw.fill(password, timeout=5_000)
        except Exception as e:
            return outcome.failed("browser_control",
                                  f"could not type into the sign-in form ({type(e).__name__})",
                                  opened=_bare_url(page.url))

        # A CAPTCHA is the user's to solve. Pressing Enter past one only
        # produces an error page and often empties the form, so stop here with
        # everything else filled in.
        _CAPTCHA = ('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],iframe[src*="turnstile"],'
                    '[class*="captcha" i],[id*="captcha" i],img[src*="captcha" i],'
                    'input[name*="captcha" i]')
        try:
            if await page.locator(_CAPTCHA).count() > 0:
                return outcome.unverified(
                    "browser_control",
                    "the username and password are filled in, but the page has a "
                    "CAPTCHA, which the user must solve themselves and then press "
                    "the sign-in button. Tell them so in one sentence",
                    opened=_bare_url(page.url), site_login="captcha")
        except Exception:
            pass

        async def _settle() -> None:
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=15_000)
            except Exception:
                pass
            await asyncio.sleep(2.0)

        async def _password_box_left() -> "object | None":
            try:
                loc = page.locator('input[type="password"]:visible')
                return loc.first if await loc.count() > 0 else None
            except Exception:
                return None

        try:
            await pw.press("Enter")
        except Exception:
            pass
        await _settle()

        if await _password_box_left() is not None and page.url == start_url:
            # Some forms ignore Enter and only listen to their button.
            for sel in ('button[type="submit"]:visible', 'input[type="submit"]:visible',
                        'button:has-text("Log in"):visible', 'button:has-text("Login"):visible',
                        'button:has-text("Sign in"):visible', 'button:has-text("Submit"):visible',
                        'a:has-text("Login"):visible', 'a:has-text("Sign in"):visible'):
                try:
                    btn = page.locator(sel)
                    if await btn.count() > 0:
                        await btn.first.click(timeout=5_000)
                        await _settle()
                        break
                except Exception:
                    continue

        still = await _password_box_left()
        if still is not None:
            captcha = False
            try:
                captcha = await page.locator(_CAPTCHA).count() > 0
            except Exception:
                pass
            why = ("a CAPTCHA appeared after submitting, which the user must solve "
                   "themselves and then press the sign-in button" if captcha else
                   "the page still shows a password box after signing in, so the "
                   "saved password may be wrong or the site wants something else "
                   "(a code or a different field). Ask the user to look at the "
                   "browser; if the password changed they can update it with "
                   "NEXUS_SAVE_LOGIN.bat")
            return outcome.unverified("browser_control", why, opened=_bare_url(page.url),
                                      site_login="still_on_form")
        try:
            title = await page.title()
        except Exception:
            title = ""
        return outcome.done("browser_control", signed_in=True, opened=_bare_url(page.url),
                            title=title[:120] or None, from_page=_bare_url(start_url),
                            verified="password box gone after submitting")

    async def smart_click(self, description: str) -> str:
        page = await self._get_page()
        for role in ("button", "link", "searchbox", "textbox", "menuitem", "tab"):
            try:
                loc = page.get_by_role(role, name=description)
                if await loc.count() > 0:
                    await loc.first.click(timeout=5_000)
                    return f"Clicked ({role}): '{description}'"
            except Exception:
                pass
        for attempt in (
            lambda: page.get_by_text(description, exact=False).first.click(timeout=5_000),
            lambda: page.get_by_placeholder(description, exact=False).first.click(timeout=5_000),
            lambda: page.locator(
                f'[alt*="{description}" i],[title*="{description}" i],'
                f'[aria-label*="{description}" i]'
            ).first.click(timeout=5_000),
        ):
            try:
                await attempt()
                return f"Clicked: '{description}'"
            except Exception:
                pass
        return f"Could not find element: '{description}'"

    async def smart_type(self, description: str, text: str) -> str:
        page = await self._get_page()
        candidates = [
            ("placeholder", page.get_by_placeholder(description, exact=False)),
            ("label",       page.get_by_label(description, exact=False)),
            ("role",        page.get_by_role("textbox", name=description)),
            ("searchbox",   page.get_by_role("searchbox")),
            ("combobox",    page.get_by_role("combobox", name=description)),
        ]
        for method, loc in candidates:
            try:
                el = loc.first
                if await el.count() == 0:
                    continue
                await el.clear()
                await el.type(text, delay=50)
                return f"Typed into ({method}): '{description}'"
            except Exception:
                continue
        return f"Could not find input: '{description}'"

    async def new_tab(self, url: str = "") -> str:
        page = await self._get_page()
        ctx  = page.context
        new  = await ctx.new_page()
        self._page = new
        if url:
            return await self.go_to(url)
        if new in ctx.pages and not new.is_closed() and new.url=="about:blank":
            return outcome.done("browser_control",verified=True,evidence="New blank tab in context")
        return outcome.unverified("browser_control","New blank tab unavailable")

    async def close_tab(self) -> str:
        page = self._page
        if page and not page.is_closed():
            ctx   = page.context
            await page.close()
            pages = ctx.pages
            self._page = pages[-1] if pages else None
            return "Tab closed."
        return "No active tab to close."

    async def screenshot(self, path: str = None) -> str:
        page = await self._get_page()
        try:
            from uuid import uuid4
            from core.desktop_session import capture
            from actions.file_controller import _is_safe_path
            target = Path(path) if path else known_folder("desktop") / f"NEXUS-{uuid4().hex[:12]}.png"
            if target.suffix.lower() != ".png" or not _is_safe_path(target):
                return outcome.failed("browser_control", "Choose a new PNG in an allowed folder")
            capture("screen")
            data = await page.screenshot(type="png", full_page=False)
            capture("screen")
            with target.open("xb") as stream:
                stream.write(data)
            if not data or target.stat().st_size != len(data):
                return outcome.unverified("browser_control", "Screenshot write incomplete")
            return outcome.done("browser_control", verified=True, path=str(target))
        except Exception as e:
            return outcome.failed("browser_control", f"Screenshot error: {e}")

    async def back(self) -> str:
        page = await self._get_page()
        try:
            await page.go_back(timeout=10_000)
            return f"Navigated back: {page.url}"
        except Exception as e:
            return f"Back error: {e}"

    async def forward(self) -> str:
        page = await self._get_page()
        try:
            await page.go_forward(timeout=10_000)
            return f"Navigated forward: {page.url}"
        except Exception as e:
            return f"Forward error: {e}"

    async def reload(self) -> str:
        page = await self._get_page()
        try:
            await page.reload(timeout=15_000)
            return f"Page reloaded: {page.url}"
        except Exception as e:
            return f"Reload error: {e}"

    async def close_browser(self) -> str:
        await self._async_close()
        return f"{self.browser_name} closed."

class _SessionRegistry:
    """Manages all active browser sessions."""

    def __init__(self):
        self._sessions:        dict[str, _BrowserSession] = {}
        self._active_browser:  str                        = ""
        self._lock             = threading.Lock()
        self._last_native_url: str                        = ""

    def has(self, browser_name: str | None = None) -> bool:
        """Is there an active automation session for this browser (or any)?"""
        with self._lock:
            if not browser_name:
                return bool(self._sessions)
            name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
            return name in self._sessions

    def note_native_url(self, url: str) -> None:
        self._last_native_url = url

    def pop_native_url(self) -> str:
        """Returns the last natively-opened URL once (consumed to avoid repeats)."""
        url, self._last_native_url = self._last_native_url, ""
        return url

    def _get_or_create(self, browser_name: str) -> _BrowserSession:
        with self._lock:
            if browser_name not in self._sessions:
                sess = _BrowserSession(browser_name)
                sess.start()
                self._sessions[browser_name] = sess
                print(f"[Registry] New session: {browser_name}")
            return self._sessions[browser_name]

    def get(self, browser_name: str | None = None) -> _BrowserSession:
        if not browser_name:
            browser_name = self._active_browser or _detect_default_browser()
        browser_name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
        sess = self._get_or_create(browser_name)
        self._active_browser = browser_name
        return sess

    def switch(self, browser_name: str) -> str:
        browser_name = _ALIASES.get(browser_name.lower().strip(), browser_name.lower().strip())
        self._get_or_create(browser_name)
        self._active_browser = browser_name
        return f"Active browser → {browser_name}"

    def close_one(self, browser_name: str) -> str:
        with self._lock:
            sess = self._sessions.pop(browser_name, None)
        if sess:
            sess.close()
            if self._active_browser == browser_name:
                self._active_browser = ""
            return f"{browser_name} closed."
        return f"No active session for: {browser_name}"

    def close_all(self) -> str:
        with self._lock:
            names    = list(self._sessions.keys())
            sessions = list(self._sessions.values())
            self._sessions.clear()
            self._active_browser = ""
        failures = []
        for s in sessions:
            try:
                s.close()
            except Exception as exc:
                failures.append(f"{s.browser_name} ({type(exc).__name__})")
        if failures:
            return outcome.unverified("browser_control", "Close failed: " + ", ".join(failures))
        return "All browsers closed: " + (", ".join(names) if names else "none")

    def list_sessions(self) -> str:
        with self._lock:
            if not self._sessions:
                return "No active browser sessions."
            lines = []
            for name in self._sessions:
                marker = " ◀ active" if name == self._active_browser else ""
                lines.append(f"  • {name}{marker}")
            return "Open browsers:\n" + "\n".join(lines)


_registry = _SessionRegistry()

# Every action this tool answers to. One list, used by the failure message and
# by nothing else — it exists so that being told "that is not an action" also
# tells you what the actions ARE.
_ACTIONS = (
    "go_to", "search", "new_tab", "close_tab",
    "click", "smart_click", "type", "smart_type", "fill_form", "press",
    "scroll", "get_text", "get_url", "screenshot",
    "back", "forward", "reload",
    "switch", "list_browsers", "close", "close_all",
)


def _unknown_action(action: str) -> str:
    """Refuse an action this tool does not have, and say what it does have.

    THE OLD ANSWER WAS A SENTENCE, AND A SENTENCE IS NOT A FAILURE
        `f"Unknown browser action: '{action}'"` is a plain string. Nothing above
        this file could tell it apart from a success: it does not start with a
        status, so `outcome.is_problem` reads it as fine, the screen agent's
        loop counted the step as performed, and the assistant said the browser
        control function "couldn't understand the action" only because the model
        happened to read the English.

        Worse, it taught nothing. A caller told "unknown action 'open'" and
        nothing else has exactly one move available, which is to guess again.
        Observed doing precisely that: open, then "", then open.

    So this is a real failure with the valid list attached. A planner that
    reads it can correct itself on the next attempt instead of re-rolling.
    """
    return outcome.failed(
        "browser_control",
        f"there is no browser action called {action or '(empty)'!r}",
        valid_actions=", ".join(_ACTIONS))



def _open_save_login_window(site: str, url: str) -> str:
    """The user types the password in a console prompt that does not echo —
    never into the conversation, where the model and the transcript would have
    it. Windows only; elsewhere the user runs tools/save_login.py."""
    import sys as _sys
    script = Path(__file__).resolve().parent.parent / "tools" / "save_login.py"
    if not script.exists():
        return outcome.failed("browser_control", "tools/save_login.py is missing - run NEXUS_REPAIR.bat")
    args = [_sys.executable, "-X", "utf8", str(script)]
    if site:
        args += ["--site", site]
    if url:
        args += ["--url", url]
    if _OS != "Windows":
        return outcome.failed("browser_control",
                              "the sign-in window opens only on Windows; run tools/save_login.py in a terminal")
    try:
        cmd = subprocess.list2cmdline(args)
        subprocess.Popen(["cmd.exe", "/c", f"{cmd} & echo. & pause"],
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10),
                         cwd=str(script.parent.parent))
    except Exception as e:
        return outcome.failed("browser_control", f"could not open the sign-in window ({type(e).__name__})")
    return outcome.started(
        "browser_control", window="save sign-in",
        note=("A window titled 'NEXUS - save a website sign-in' opened. Tell the user to "
              "type the site's address, their username and password THERE - never to say "
              "the password out loud or type it to you - and then ask you again to log in."))


def _site_login_action(action: str, params: dict, browser: Optional[str]) -> str:
    from core import site_logins

    site = str(params.get("site") or params.get("text") or params.get("query") or "").strip()
    if action == "list_logins":
        saved = site_logins.names()
        return outcome.done("browser_control", saved_logins=", ".join(saved) if saved else "none")
    if action == "save_login":
        return _open_save_login_window(site, str(params.get("url") or "").strip())

    entry = site_logins.find(site or str(params.get("url") or ""))
    if not entry or not entry.get("password"):
        saved = site_logins.names()
        return outcome.ask(
            "browser_control",
            ("No saved sign-in matches that site"
             + (f" (saved: {', '.join(saved)})" if saved else " (none saved yet)")
             + ". Offer to open the save-login window (browser_control action='save_login' "
               "with site and, if known, url) where the user types the password privately; "
               "or open the site's page so they sign in themselves. Never ask them to say "
               "or type the password to you."),
            site=site or None)
    url = entry.get("url") or str(params.get("url") or "")
    if not url:
        return outcome.failed("browser_control", "the saved sign-in has no web address; save it again")
    try:
        if "institute" in entry:
            from core import command_scope
            from core.site_shortcuts import portal_url, wants_login
            command = command_scope.current()
            if (not command or not wants_login(command.text) or site.casefold() != "lms"
                    or not entry["institute"] or browser not in (None, "chrome")
                    or url != site_logins.BAHRIA or portal_url() != url or params.get("url", url) != url
                    or not command.take("campus_login")):
                return outcome.failed("browser_control", "Use a fresh owner LMS command and the saved Bahria shortcut")
            sess = _registry.get("chrome")
            result = sess.run(sess.campus_login(entry, command), timeout=90)
        else:
            sess = _registry.get(browser)
            result = sess.run(sess.login(url, entry["username"], entry["password"]), timeout=90)
    except concurrent.futures.TimeoutError:
        result = outcome.unverified("browser_control", "signing in took longer than 90 seconds",
                                    site=entry["name"])
    except Exception as e:
        result = outcome.failed("browser_control", f"browser error while signing in ({type(e).__name__})",
                                site=entry["name"])
    # Belt and braces: whatever happened, the secret never goes back to the model.
    from urllib.parse import quote, quote_plus
    for secret in (entry.get("password"), entry.get("username")):
        if secret and len(secret) >= 3:
            for form in {secret, quote(secret, safe=""), quote_plus(secret)}:
                result = result.replace(form, "[saved]")
    return result


def browser_control(
    parameters:    dict = None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params  = parameters or {}
    action  = params.get("action", "").lower().strip()
    browser = params.get("browser", "").lower().strip() or None
    result  = _unknown_action(action)

    if action == "switch":
        target = browser or params.get("target", "").lower().strip()
        result = _registry.switch(target) if target else "Please specify a browser."
        _log(player, result)
        return result

    if action == "list_browsers":
        result = _registry.list_sessions()
        _log(player, result)
        return result

    if action in ("close", "close_all") and not _registry.has(browser if action == "close" else None):
        # "Close my browser windows" reached this tool, which only ever closes
        # windows it opened itself - and there are none. Answering "All
        # browsers closed: none" left the user's browser open and the model
        # believing it was done (bench 2026-11-03, half the runs). Said
        # plainly, with the call that does it: the model makes it next.
        name = browser or _registry._active_browser or _detect_default_browser()
        result = outcome.failed(
            "browser_control",
            "this tool closes only windows it opened itself, and it has none open. "
            f"To close the user's own browser, call computer_control with "
            f"action='close_app' and app_name='{name}' now",
            browser=name)
        _log(player, result)
        return result

    if action == "close_all":
        result = _registry.close_all()
        _log(player, result)
        return result

    if action == "close":
        target = browser or _registry._active_browser
        result = _registry.close_one(target) if target else "No browser specified."
        _log(player, result)
        return result

    # ── Saved sign-ins (core/site_logins) ────────────────────────────────────
    if action in ("login", "save_login", "list_logins"):
        result = _site_login_action(action, params, browser)
        _log(player, result)
        return result

    if action == "go_to" and str(params.get("site", "")).casefold() == "lms":
        from core.site_shortcuts import portal_url
        from core import features
        url = portal_url()
        if not url:
            return outcome.ask("browser_control", "What is the public HTTPS address of your LMS page?")
        if not features.enabled("site_shortcuts") or browser != "chrome" or params.get("url") != url:
            return outcome.failed("browser_control", "LMS shortcut does not match the approved navigation")
        try:
            sess = _registry.get("chrome")
            return sess.run(sess.open_portal(url))
        except Exception as exc:
            # Browser exceptions may contain redirect URLs with session tokens.
            error = re.search(r"net::ERR_[A-Z_]+", str(exc))
            return outcome.failed("browser_control", error.group() if error else type(exc).__name__,
                                  browser="chrome", site="LMS")

    # ── Navigation is ALWAYS native ──────────────────────────────────────────
    # go_to / search / new_tab open the site in the user's own browser —
    # their own profile, logged-in accounts and start page; exactly as if the
    # user had opened it themselves. A controlled window with about:blank never
    # opens here. The only exception: if an automation flow is already running,
    # navigation continues in that window (so multi-step tasks aren't split).
    if action in ("go_to", "search", "new_tab"):
        from core import desktop_session
        if action=="search":
            from core.arithmetic import local_result
            answer = local_result(params.get("query",""),"browser_control")
            if answer:
                return answer
        if params.get("url") in ("about:blank","chrome://settings/") or _registry.has(browser) or getattr(desktop_session._current, "operator", None):
            sess = _registry.get(browser)
            _registry.pop_native_url()
            try:
                if action == "search":
                    result = sess.run(sess.search(params.get("query", ""),
                                                  params.get("engine", "google")))
                elif action == "new_tab":
                    result = sess.run(sess.new_tab(params.get("url", "")))
                else:
                    result = sess.run(sess.go_to(params.get("url", "")))
            except concurrent.futures.TimeoutError:
                result = f"Browser action '{action}' timed out (60s)."
            except Exception as e:
                result = f"Browser error ({action}): {e}"
            _log(player, result)
            return result

        if action == "search":
            base    = _SEARCH_ENGINES.get(params.get("engine", "google").lower(),
                                          _SEARCH_ENGINES["google"])
            from urllib.parse import quote_plus
            nav_url = base + quote_plus(params.get("query", ""))
        else:
            nav_url = params.get("url", "").strip()

        result = _open_native(nav_url, browser)
        # Remembered unless it outright FAILED. `unverified` is now the normal
        # answer for a native open - the browser does not report back - and
        # treating that as a problem would stop the automation session ever
        # resuming the page the user is actually looking at.
        if nav_url and not result.startswith(f"status={outcome.FAILED} "):
            _registry.note_native_url(_normalize_url(nav_url))
        _log(player, result)
        return result

    # ── Interactive actions (click/type/read…) ───────────────────────────────
    # These require a physically controllable browser; the automation window
    # only opens here, and as soon as it opens it goes to the user's last
    # navigated page — it doesn't sit on a blank page.
    try:
        sess = _registry.get(browser)
    except Exception as e:
        result = f"Could not start browser session: {e}"
        _log(player, result)
        return result

    try:
        last = _registry.pop_native_url()
        if last:
            try:
                sess.run(sess.go_to(last))
            except Exception as e:
                print(f"[Browser] Could not resume last page ({last}): {e}")

        if action == "click":
            result = sess.run(sess.click(params.get("selector"), params.get("text")))
        elif action == "type":
            result = sess.run(sess.type_text(
                params.get("selector"), params.get("text", ""), params.get("clear_first", True)))
        elif action == "scroll":
            result = sess.run(sess.scroll(params.get("direction", "down"), int(params.get("amount", 500))))
        elif action == "fill_form":
            result = sess.run(sess.fill_form(params.get("fields", {})))
        elif action == "smart_click":
            result = sess.run(sess.smart_click(params.get("description", "")))
        elif action == "smart_type":
            result = sess.run(sess.smart_type(params.get("description", ""), params.get("text", "")))
        elif action == "get_text":
            result = sess.run(sess.get_text())
        elif action == "get_url":
            result = sess.run(sess.get_url())
        elif action == "press":
            result = sess.run(sess.press(params.get("key", "Enter")))
        elif action == "close_tab":
            result = sess.run(sess.close_tab())
        elif action == "screenshot":
            result = sess.run(sess.screenshot(params.get("path")))
        elif action == "back":
            result = sess.run(sess.back())
        elif action == "forward":
            result = sess.run(sess.forward())
        elif action == "reload":
            result = sess.run(sess.reload())
        else:
            result = _unknown_action(action)

    except concurrent.futures.TimeoutError:
        result = f"Browser action '{action}' timed out (60s)."
    except Exception as e:
        result = f"Browser error ({action}): {e}"

    _log(player, result)
    return result


def _log(player, text: str):
    # Results may contain page content, form values or private URLs.
    state = "error" if str(text).startswith(("Could not", "Browser error", "Browser action")) else "result returned"
    print(f"[Browser] {state}")


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "browser_control",
    "description": (
        "Controls the web browser and everything INSIDE a web page: open an "
        "address, search, click, type, scroll, read the page, manage tabs, go "
        "back and forward. Anything happening on a website is this tool - it "
        "reads the page itself, which nothing else in the assistant can do. "
        "SIGNING IN: 'open my university portal and log in', 'login to my LMS' "
        "-> action='login' with site=<what the user called it>. It opens the "
        "page, types the username and password the user SAVED (encrypted on "
        "this computer) and presses sign in; you never see or need the "
        "password. If none is saved it says so: then use action='save_login' "
        "to open a private window where the user types it. Never refuse a "
        "sign-in request and never ask the user to tell you a password. After "
        "signing in, get_text reads their grades, attendance or other details. "
        "NOT FOR PLAYING A VIDEO OR SONG - on YouTube too, and in Chrome or any "
        "browser: that is video_player (where='browser' for the user's own "
        "browser); it finds the video itself instead of leaving a page of "
        "results. 'close' and 'close_all' close only windows THIS tool opened; "
        "to close the user's own browser or its windows, use computer_control "
        "action='close_app'. "
        "THIS TOOL OPENS THE BROWSER ITSELF. Never call open_app for the "
        "browser first - doing both launches it twice, the second copy on a "
        "different profile with none of the user's sign-ins. 'Open Chrome and "
        "go to YouTube' is ONE call to this tool. "
        "NEVER INVENT AN ADDRESS. Only pass a url you actually know. Anything "
        "belonging to the user personally - their own channel, profile, "
        "account page, inbox or playlist - has an address you do NOT know, and "
        "guessing a path produces an error page that looks like a working one. "
        "When the exact address is not known: open the site's own address "
        "(youtube.com, instagram.com) and get to the rest with smart_click on "
        "what the page shows, or use action='search', or ask the user. A "
        "guessed path is never acceptable. "
        "TO CLICK OR TYPE ON A PAGE, PREFER action='smart_click' or "
        "action='smart_type' with a 'description' of what the thing SAYS on "
        "screen - the visible label, in the page's own language. They search "
        "the page by role, label, placeholder and text and find it. Plain "
        "'click' with a 'selector' needs a CSS selector that is exactly right "
        "for that site's markup, which is not something to guess at; use it "
        "only when the selector is known. "
        "For a job on a page that takes several steps - open a site, then find "
        "and inspect the page - use operator_control for supported sequences. "
        "Read the status it returns. 'done' means it was confirmed - for an "
        "open, the url reported back is the page's OWN address, so if it "
        "differs from what was asked for the site redirected and the user "
        "should be told. 'unverified' means the address was handed to a browser "
        "that does not report back: whether the page loaded, redirected or does "
        "not exist is unknown, so say it was opened but NOT confirmed and never "
        "that the page is up. 'failed' means nothing happened."
    ),
    "brief": (
        "Controls the web browser: open a URL, navigate, click, read the page."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "go_to | search | login | save_login | list_logins | click | type | scroll | fill_form | smart_click | smart_type | get_text | get_url | press | new_tab | close_tab | screenshot | back | forward | reload | switch | list_browsers | close | close_all"
            },
            "browser": {
                "type": "STRING",
                "description": "Target browser: chrome | edge | firefox | opera | operagx | brave | vivaldi | safari. Omit to use the currently active browser."
            },
            "url": {
                "type": "STRING",
                "description": "URL for go_to / new_tab action"
            },
            "site": {
                "type": "STRING",
                "description": "For login / save_login: the site as the user calls it, e.g. 'university portal', 'LMS', 'facebook'"
            },
            "query": {
                "type": "STRING",
                "description": "Search query for search action"
            },
            "engine": {
                "type": "STRING",
                "description": "Search engine: google | bing | duckduckgo | yandex (default: google)"
            },
            "selector": {
                "type": "STRING",
                "description": "CSS selector for click/type"
            },
            "text": {
                "type": "STRING",
                "description": "Text to click or type"
            },
            "description": {
                "type": "STRING",
                "description": "Element description for smart_click/smart_type"
            },
            "direction": {
                "type": "STRING",
                "description": "up | down for scroll"
            },
            "amount": {
                "type": "INTEGER",
                "description": "Scroll amount in pixels (default: 500)"
            },
            "key": {
                "type": "STRING",
                "description": "Key name for press action (e.g. Enter, Escape, F5)"
            },
            "path": {
                "type": "STRING",
                "description": "Save path for screenshot"
            },
            "incognito": {
                "type": "BOOLEAN",
                "description": "Open in private/incognito mode"
            },
            "clear_first": {
                "type": "BOOLEAN",
                "description": "Clear field before typing (default: true)"
            }
        },
        "required": [
            "action"
        ]
    },
    "handler": browser_control,
}
