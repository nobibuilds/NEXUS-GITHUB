"""Windows Calculator adapter. Only known Standard-mode controls may be invoked."""
import re
import time
from types import SimpleNamespace
from core import arithmetic, desktop_session as session, omnivision, outcome

NAME = "desktop_context"


def _ready_controls(resolve, required, check, timeout=4):
    """The Store window may be visible while its XAML tree is still empty."""
    end = time.monotonic() + timeout
    while True:
        check()
        controls = {}
        try:
            for control in resolve().descendants():
                key = control.element_info.automation_id
                if key and (key == "CalculatorExpression" or control.is_visible()):
                    controls[key] = control if key not in controls else None
            ready = all(controls.get(key) is not None for key in required)
        except Exception:
            if time.monotonic() >= end:
                raise
            ready = False
        check()
        if ready:
            return controls
        if time.monotonic() >= end:
            raise RuntimeError("Standard Calculator controls did not become available")
        session.wait(.08)


def execute(args, player, fresh=False):
    from actions.open_app import _open_calculator, _calculator_window
    from core.omni_tools import guide
    from pywinauto import Desktop

    label = args["label"]
    highlight = args["action"] == "digit"
    if not highlight:
        expr, explicit = arithmetic.parse(label)
        if not explicit:
            return arithmetic.local_result(label, NAME)
        expected = arithmetic.solve(expr)
        if not re.fullmatch(r"\d{1,12}[+*/-]\d{1,12}",expr) or "/" in expected or len(expected)>16:
            return outcome.blocked(NAME,"Calculator requires two integer operands and an exact integer result")
    if fresh:
        from core import appidentity
        hwnd = fresh
        appidentity.raise_hwnd(hwnd)
    else:
        opened = _open_calculator(player)
        if not outcome.verified(opened):
            return opened
        hwnd = _calculator_window()

    def check():
        session.check()
        if not hwnd or omnivision.foreground()[0][3] != hwnd:
            raise RuntimeError("Calculator lost focus")
        omnivision.guarded_window(hwnd)

    desktop = Desktop(backend="uia")
    required = {"CalculatorResults", "num"+label+"Button"} if highlight else {
        "CalculatorResults", "CalculatorExpression", "equalButton"}
    ids = _ready_controls(lambda: desktop.window(handle=hwnd).wrapper_object(), required, check)

    def button(key):
        check()
        obj = ids.get(key)
        if not obj or not obj.is_enabled() or not obj.is_visible() or obj.element_info.control_type!="Button":
            raise RuntimeError("Unavailable Calculator button "+key)
        return obj

    def display():
        check()
        result = ids.get("CalculatorResults")
        if not result or not result.is_visible():
            raise RuntimeError("Standard Calculator display unavailable")
        raw = result.element_info.element.CurrentName.replace("−","-")
        return re.sub(r"^Display is\s*", "",raw).replace(",","").strip()

    before = display()
    if highlight:
        key = "num"+label+"Button"
        def rect():
            box = button(key).rectangle()
            return box.left,box.top,box.width(),box.height()
        area = rect()
        if min(area[2:])>0 and guide(player,SimpleNamespace(rect=area,hwnd=hwnd,role="button")):
            if rect()==area and display()==before:
                return outcome.done(NAME,verified=True,app="Calculator",evidence=f"{key} overlay at {area}, display unchanged")
        return outcome.unverified(NAME,"Overlay or target position changed")
    history = ids.get("CalculatorExpression")
    if not history:
        return outcome.blocked(NAME,"No Standard Calculator expression")
    if before!="0" or re.search(r"\d",history.element_info.element.CurrentName):
        if fresh:
            return outcome.blocked(NAME,"Existing calculation preserved")
        import os, subprocess, win32api
        from core import screenview
        existing = {w["hwnd"] for w in screenview.taskbar_windows()}
        subprocess.Popen([os.path.join(win32api.GetSystemDirectory(),"calc.exe")])
        deadline = time.monotonic()+4
        while time.monotonic()<deadline:
            session.wait(.12)
            current = _calculator_window(existing)
            if current:
                return execute(args,player,current)
        return outcome.blocked(NAME,"No fresh Calculator window. Existing calculation preserved")
    keys = {"+":"plusButton","-":"minusButton","*":"multiplyButton","/":"divideButton","=":"equalButton"}
    sequence = [keys.get(c,"num"+c+"Button") for c in expr+"="]
    for key in sequence:
        button(key)
    if display()!=before or re.search(r"\d",history.element_info.element.CurrentName):
        return outcome.blocked(NAME,"Calculator changed before input")
    for key in sequence:
        button(key).iface_invoke.Invoke()
    end = time.monotonic()+2
    while True:
        actual = display()
        shown = history.element_info.element.CurrentName.translate(str.maketrans("×÷−","*/-"))
        shown = re.sub(r"[,\s]","",shown.removeprefix("Expression is"))
        if actual==expected and shown==expr+"=":
            claimed = re.search(r"(?i)result is (-?[\d,]+)",label)
            if claimed and claimed[1].replace(",","")!=actual:
                return outcome.failed(NAME,"Requested equality is false",evidence=f"{expr} = {actual}")
            return outcome.done(NAME,verified=True,app="Calculator",evidence=f"{expr} = {actual} (UI Automation display)")
        if time.monotonic()>=end:
            return outcome.unverified(NAME,"Calculator display or equality state did not match")
        session.wait(.06)
