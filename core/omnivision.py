"""Process-local, grant-bound foreground perception. Coordinates are physical pixels."""
from contextlib import contextmanager
from dataclasses import dataclass
import ctypes
import hashlib
import re
import threading
import time

from core import desktop_session as session, features, inputlock, screenview

PRIVATE = re.compile(r"(?i)password|passcode|one.time (code|password)|security code|verification code|"
                     r"\b(?:otp|cvv|2fa|secret)\b|\bpin(?:\s*[:=]|\s+\d| code\b)|api[_ -]?key|bearer\s|private key|\b(?:code|login)\s*[:=]?\s*\d{4,}\b")
ERRORS = {"access denied": "permission", "permission denied": "permission", "save as": "save dialog",
          "not responding": "unresponsive", "offline": "network", "connection failed": "network",
          "loading": "loading", "traceback": "program error", "exception": "program error",
          "error": "error", "failed": "failure"}
EXCLUDED = frozenset({"keepass.exe", "1password.exe", "bitwarden.exe", "credentialuibroker.exe",
                      "logonui.exe", "consent.exe", "keepassxc.exe"})


@dataclass(frozen=True)
class Item:
    uid: str
    app: str
    hwnd: int
    role: str
    text: str
    rect: tuple
    enabled: bool
    actions: tuple
    confidence: float | None
    observed: float
    source: str
    checked: bool | None = None
    selected: bool | None = None

    def covers(self, pos):
        x, y, w, h = self.rect
        return x <= pos[0] < x+w and y <= pos[1] < y+h


@dataclass(frozen=True)
class Scene:
    target: tuple
    rect: tuple
    monitor: str
    observed: float
    items: tuple
    issue: str
    digest: str
    preview: bytes = b""
    warning: str = ""

    def at(self, pos):
        return min((e for e in self.items if e.covers(pos)),
                   key=lambda e: (not e.actions, e.rect[2]*e.rect[3]), default=None)

    def unique(self, label):
        hits = [e for e in self.items if e.enabled and e.text.casefold() == label.strip().casefold()]
        native = [e for e in hits if e.source == "uia" and e.actions]
        hits = native or hits
        if len(hits) != 1:
            raise ValueError("No unique enabled control with that label")
        return hits[0]

    def text(self):
        return "\n".join(f"{e.role} | {e.text}" for e in self.items if e.text)[:10000]


def unlocked():
    if inputlock.held():
        return False
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    user.OpenInputDesktop.restype = wintypes.HANDLE
    handle = user.OpenInputDesktop(0, False, 0x0100 | 1)
    if not handle:
        return False
    try:
        name = ctypes.create_unicode_buffer(128)
        size = wintypes.DWORD()
        return bool(user.GetUserObjectInformationW(wintypes.HANDLE(handle), 2, name,
                    ctypes.sizeof(name), ctypes.byref(size))) and name.value.lower() == "default"
    finally:
        user.CloseDesktop(wintypes.HANDLE(handle))


def foreground():
    import win32api
    import win32gui
    screenview.ensure_per_monitor_dpi()
    target = screenview._foreground()
    app, title, pid, hwnd = target
    if (not hwnd or not pid or not app or screenview.is_own_pid(pid) or not unlocked()
            or not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd)):
        raise PermissionError("Focus an unlocked application outside NEXUS")
    if app.casefold() in EXCLUDED | engine.exclusions or PRIVATE.search(title):
        raise PermissionError("Protected application or window")
    if app.casefold() == "applicationframehost.exe":
        import psutil
        import win32process
        children = []
        win32gui.EnumChildWindows(hwnd, lambda child, _: children.append(child), None)
        for child in children:
            child_pid = win32process.GetWindowThreadProcessId(child)[1]
            if child_pid != pid and psutil.Process(child_pid).name().casefold() in EXCLUDED | engine.exclusions:
                raise PermissionError("Excluded Store application")
    x,y,r,b = win32gui.GetWindowRect(hwnd)
    mon = win32api.GetMonitorInfo(win32api.MonitorFromWindow(hwnd, 2))
    if not 0 < (r-x)*(b-y) <= 24000000:
        raise ValueError("Invalid or oversized capture area")
    return target, (x,y,r-x,b-y), str(mon["Device"]), tuple(mon["Monitor"])


_mta_lock = threading.Lock()
_mta_cookie = None


def prepare_ui_com():
    # comtypes registers a main-thread uninitializer on first import.
    # Initialize from Qt before any temporary worker can take that role.
    if threading.current_thread() is threading.main_thread():
        import comtypes


def _initialize_uia():
    # Create the process-wide client in the MTA even if Qt called us from an STA.
    ole = ctypes.windll.ole32
    hr = ole.CoInitializeEx(None, 0)
    if hr < 0:
        raise OSError(hr, "Cannot initialize UI Automation worker")
    try:
        from pywinauto.uia_defines import IUIA
        IUIA()
    finally:
        ole.CoUninitialize()


@contextmanager
def automation_com():
    """Keep pywinauto's shared UIA client alive across short-lived tool threads."""
    global _mta_cookie
    ole = ctypes.windll.ole32
    # Match the lifetime of the process-wide IUIA singleton. The OS drops
    # this reference at process exit, after COM wrappers have been collected.
    with _mta_lock:
        if _mta_cookie is None:
            prepare_ui_com()
            cookie = ctypes.c_void_p()
            hr = ole.CoIncrementMTAUsage(ctypes.byref(cookie))
            if hr < 0:
                raise OSError(hr, "Cannot initialize Windows accessibility")
            from concurrent.futures import ThreadPoolExecutor
            try:
                with ThreadPoolExecutor(1, thread_name_prefix="UIA-init") as pool:
                    pool.submit(_initialize_uia).result()
            except BaseException:
                ole.CoDecrementMTAUsage(cookie)
                raise
            _mta_cookie = cookie
    hr = ole.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    if hr < 0 and hr != -2147417850:  # RPC_E_CHANGED_MODE: existing STA
        raise OSError(hr, "COM initialization failed")
    try:
        yield
    finally:
        if hr >= 0:
            ole.CoUninitialize()


def guarded_window(hwnd):
    """Read only control metadata for the focused field, including rich password inputs."""
    from pywinauto.uia_defines import IUIA
    _check_focus(IUIA(), hwnd)


def _check_focus(client, hwnd):
    uia = client.iuia
    # Limit focus discovery to the verified application's Raw View. Global
    # GetFocusedElement may query unrelated Qt providers during a sync send.
    root = uia.ElementFromHandle(hwnd)
    condition = uia.CreatePropertyCondition(client.UIA_dll.UIA_HasKeyboardFocusPropertyId, True)
    focus = root.FindFirst(client.UIA_dll.TreeScope_Subtree, condition)
    if not focus:
        focus = uia.GetFocusedElement()
    if focus and focus.CurrentIsPassword:
        raise PermissionError("A secure input has focus")


def native(hwnd):
    with automation_com():
        try:
            guarded_window(hwnd)
            return screenview._scan_windows(hwnd, 1., time.monotonic()+1.8), ""
        except screenview.PartialScan as partial:
            return partial.elements, "Partial accessibility tree"


def stamp(value):
    return hashlib.blake2s(repr(value).encode("utf8", "replace"), digest_size=10).hexdigest()


def assemble(state, elements, pixels=(), preview=b"", warning=""):
    target, rect, mon, _ = state
    now = time.monotonic()
    items = []
    def add(role, text, box, enabled, actions, source, checked=None, selected=None):
        x,y,w,h = box
        l,t,width,height = rect
        if w <= 0 or h <= 0 or x+w<=l or y+h<=t or x>=l+width or y>=t+height:
            return
        uid = stamp((target[2:], role, text, box, source, len(items)))
        items.append(Item(uid, target[0], target[3], role, text, box, enabled, tuple(actions),
                          1. if source=="uia" else None, now, source, checked, selected))
    for e in elements:
        if e.protected or PRIVATE.search(e.name+" "+e.value):
            raise PermissionError("Sensitive content detected. Observation discarded.")
        actions = []
        if e.enabled and e.role in ("button", "menuitem", "tab", "checkbox", "link"):
            actions.append("invoke")
        if e.enabled and e.role == "edit":
            actions.append("set_value")
        if e.scrollable:
            actions.append("scroll")
        add(e.role, " ".join(dict.fromkeys(s.strip() for s in [e.name,e.value] if s.strip()))[:1400],
            e.rect, e.enabled, actions, "uia", e.checked, e.selected)
    for label, box, src in pixels:
        if PRIVATE.search(label):
            raise PermissionError("Sensitive OCR result discarded")
        add("text" if src=="ocr" else "shape", label, box, src=="ocr", (), src)
    message = (target[1]+" "+" ".join(e.text for e in items)).casefold()
    if PRIVATE.search(message):
        raise PermissionError("Sensitive text discarded")
    issue = next((v for k,v in ERRORS.items() if k in message), "")
    digest = stamp((state, [(e.uid,e.enabled,e.checked,e.selected) for e in items]))
    issue = issue or ("dialog" if any(e.role=="dialog" for e in items) else "")
    return Scene(target, rect, mon, now, tuple(items), issue, digest, preview, warning)


def inspect_pixels(state, roi, ocr):
    from PIL import ImageGrab
    from core.omni_pixels import png, words, shapes
    hwnd = state[0][3]
    try:
        image = ImageGrab.grab(window=hwnd, all_screens=True)
        if ocr and image.convert("L").getextrema() in ((0,0),(255,255)):
            raise OSError("Blank foreground frame")
    except OSError:
        from core.omni_pixels import client_image
        session.capture("screen")
        if foreground()!=state:
            raise RuntimeError("Window moved before client capture")
        with automation_com():
            guarded_window(hwnd)
        image = client_image(hwnd)
    x,y,w,h = state[1]
    if image.size != (w,h):
        import win32gui
        _,_,cw,ch = win32gui.GetClientRect(state[0][3])
        if image.size!=(cw,ch):
            raise RuntimeError(f"Capture dimensions changed {image.size} vs {(cw,ch)} or {(w,h)}")
        x,y = win32gui.ClientToScreen(state[0][3],(0,0))
        w,h = cw,ch
    if roi:
        a,b = roi[0]-x, roi[1]-y
        box = max(0,a-320),max(0,b-160),min(w,a+320),min(h,b+160)
        image = image.crop(box)
        x += box[0]
        y += box[1]
    if ocr and image.width<900 and image.height<750:
        image = image.resize((image.width*2,image.height*2))
    image.thumbnail((2000,1800))
    sx = (box[2]-box[0] if roi else w)/image.width
    sy = (box[3]-box[1] if roi else h)/image.height
    def absolute(r):
        return x+round(r[0]*sx), y+round(r[1]*sy), round(r[2]*sx), round(r[3]*sy)
    digest = hashlib.blake2s(image.tobytes(), digest_size=12).digest()
    key = (digest,state,x,y,ocr)
    cache = engine.cache
    if cache and cache[0] == key:
        return cache[1]
    pixels = [("",absolute(box),"cv") for box in shapes(image)]
    if ocr:
        pixels.extend((word,absolute(bounds),"ocr") for word,bounds in words(image))
    return pixels, png(image), key


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        from memory.config_manager import get_plugin_config
        self.exclusions = frozenset(get_plugin_config("omnivision").get("excluded",[]))
        self.expiry = None
        self.mode = "On demand"
        self.generation = 0
        self.latest = self.previous = self.cache = self.point = None
        self.status = "Idle"
        self.live = False
        self.overlay = False
        self.requests = 0

    def expire(self):
        self.latest = self.previous = self.cache = None

    def clear(self):
        self.generation += 1
        self.latest = self.previous = self.cache = self.point = None
        self.live = False
        self.status = "Stopped"

    def recent(self, previous=False):
        session.capture("screen")
        s = self.previous if previous else self.latest
        if s and time.monotonic()-s.observed <= 45:
            return s

    def observe(self, *, pixels=False, ocr=False, roi=None, fallback=False, publish=True):
        if not features.enabled("omnivision"):
            raise PermissionError("Omnivision disabled")
        session.capture("screen")
        version = self.generation
        if not self.lock.acquire(timeout=2):
            raise RuntimeError("Observation busy")
        try:
            if version != self.generation:
                raise RuntimeError("Capture stopped")
            self.status = "Reading accessibility"
            state = foreground()
            bound = getattr(getattr(session._current,"operator",None),"visual_target",None)
            if isinstance(bound,tuple) and bound!=state[0][2:]:
                raise PermissionError("Visual target changed before capture")
            elements, warning = native(state[0][3])
            scene = assemble(state,elements,warning=warning)
            ocr = ocr or (fallback and not any(e.text and e.role in {"text","edit","cell","document","listitem","paragraph"} for e in scene.items))
            cache = None
            if pixels or ocr:
                if warning or not elements:
                    raise PermissionError("Cannot check protected controls on this surface")
                session.capture("screen")
                if state != foreground() or version != self.generation:
                    raise RuntimeError("Window moved before capture")
                self.status = "Local OCR" if ocr else "Window preview"
                cache = inspect_pixels(state,roi,ocr)
                if ocr:
                    # OCR may outlive a window transition. Never combine two layouts.
                    fresh, changed = native(state[0][3])
                    if changed or assemble(state,fresh).digest != scene.digest:
                        raise RuntimeError("Layout changed during OCR")
                scene = assemble(state,elements,cache[0],cache[1])
            session.capture("screen")
            if state != foreground() or version != self.generation:
                raise RuntimeError("Observation stale. Window or session changed")
            if publish:
                if self.latest and self.latest.digest != scene.digest:
                    self.previous = self.latest
                if self.expiry:
                    self.expiry.cancel()
                if self.previous and time.monotonic()-self.previous.observed > 45:
                    self.previous = None
                self.expiry = threading.Timer(45,self.expire)
                self.expiry.daemon = True
                self.expiry.start()
                self.latest = scene
                self.cache = (cache[2],cache) if cache else None
                if version != self.generation:
                    self.expire()
                    raise RuntimeError("Capture stopped")
                self.status = scene.issue or scene.warning or "Observed"
            return scene
        except Exception:
            self.expire()
            self.status = "Observation unavailable"
            raise
        finally:
            self.lock.release()


engine = Engine()


def matches_window(name, row):
    from core import appidentity, screenact
    if name.casefold() in {"explorer","explorer.exe","windows explorer","file explorer"}:
        import win32gui
        return row["process"].casefold()=="explorer.exe" and win32gui.GetClassName(row["hwnd"]) in {"CabinetWClass","ExploreWClass"}
    aliases = {name, appidentity.launcher_name(name)}
    if name.casefold() in {"calculator","windows calculator","calc","calc.exe"}:
        if row["process"].casefold() not in {"applicationframehost.exe","calc.exe","calculatorapp.exe","calculator.exe"}:
            return False
        from actions.open_app import _calculator_window
        return row["hwnd"] == _calculator_window()
    if row["process"].casefold() == "applicationframehost.exe":
        from core import installed_apps
        identity = installed_apps.window_app_id(row["hwnd"])
        if identity:
            return any(item.kind=="appid" and item.launch.casefold()==identity
                       and appidentity.fold(item.name) in {appidentity.fold(a) for a in aliases if a}
                       for item in installed_apps.catalog())
        return appidentity.fold(row["title"]) == appidentity.fold(name)
    return any(screenact._taskbar_score(n, dict(row,title="")) >= 2 for n in aliases)


def verify_open(name, timeout=4):
    """A matching visible top-level window, including a reused application instance."""
    from core import screenact, appidentity
    until = time.monotonic()+timeout
    raised = set()
    while True:
        session.check()
        for row in screenview.taskbar_windows():
            if not matches_window(name,row):
                continue
            h = row["hwnd"]
            if h == screenact._front_hwnd() and not screenact._iconic(h) and not screenact._stays_cloaked(h):
                return h
            if h not in raised:
                raised.add(h)
                appidentity.raise_hwnd(h)
            break
        if time.monotonic() >= until:
            return None
        session.wait(.15)

