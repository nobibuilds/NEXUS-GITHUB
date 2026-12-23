"""Owner-bound Windows Save As adapter. No global keystrokes or blind clicks."""
import ctypes
import re

from core import desktop_session, screenview
from core.saving import SaveError, available, wait_until


def check_window(target):
    desktop_session.check()
    if screenview._foreground()[2:] != target[2:] or screenview.is_own_pid(target[2]):
        raise SaveError("focus", "The active window changed before the next interaction")


def save_command(target):
    """Discover the menu command on the active editor, before changing its contents."""
    import win32gui as gui
    check_window(target)
    hwnd = target[3]
    menu = gui.GetMenu(hwnd)
    if menu:
        submenu = gui.GetSubMenu(menu, 0)
        for i in range(gui.GetMenuItemCount(submenu)):
            text = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetMenuStringW(ctypes.c_void_p(submenu), i, text, len(text), 1024)
            label = text.value.replace("&", "").casefold()
            if label.startswith("save as") or label.endswith("\tctrl+shift+s"):
                command = gui.GetMenuItemID(submenu, i)
                if 0 < command < 65535:
                    def open_dialog():
                        check_window(target)
                        if gui.GetMenuItemID(submenu, i) != command:
                            raise SaveError("dialog", "File menu changed")
                        gui.PostMessage(hwnd, 0x111, command, 0)
                    return open_dialog
    from pywinauto import Desktop
    root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
    files = [w for w in root.descendants(control_type="MenuItem") if w.window_text().casefold() == "file"]
    if len(files) != 1:
        raise SaveError("unsupported_ui", "No unique File menu or Save As command")
    def invoke_menu():
        check_window(target)
        files[0].iface_expand_collapse.Expand()
        def find():
            if screenview._foreground()[2] != target[2]:
                raise SaveError("focus", "Editor lost focus while selecting Save As")
            items = [w for w in root.descendants(control_type="MenuItem")
                     if re.fullmatch(r"save as(?:\.{3}|…)?", w.window_text(), re.I) and w.is_enabled()]
            return items[0] if len(items) == 1 else None
        item = wait_until(find, 3, "Save As menu item unavailable")
        check_window(target)
        item.iface_invoke.Invoke()
    return invoke_menu


def _owned_dialog(owner):
    import win32gui as gui
    active = screenview._foreground()
    # Between deactivating the editor and showing the dialog, Win32 can
    # transiently report a null foreground HWND. Never interact in that gap.
    if not active[3] or not active[2] or active[3] == owner[3]:
        return None
    if active[2] != owner[2]:
        raise SaveError("focus", "Another application took focus while awaiting Save As")
    if not gui.IsWindowVisible(active[3]) or not gui.IsWindowEnabled(active[3]):
        return None
    if (gui.GetClassName(active[3]) != "#32770" or
            gui.GetWindow(active[3], 4) != owner[3]):
        raise SaveError("dialog", "Unexpected popup instead of the editor's Save As dialog")
    return active


def controls(dialog):
    from pywinauto import Desktop
    check_window(dialog)
    window = Desktop(backend="uia").window(handle=dialog[3]).wrapper_object()
    fields = [e for e in window.descendants(control_type="Edit")
              if e.element_info.automation_id == "1001" and e.is_visible()
              and e.parent().element_info.automation_id in {"FileNameControlHost","1148"}]
    buttons = [b for b in window.descendants(control_type="Button")
               if b.element_info.automation_id == "1" and b.is_visible()]
    if len(fields) != 1 or len(buttons) != 1:
        return None
    field, button = fields[0], buttons[0]
    if field.element_info.element.CurrentIsPassword or field.iface_value.CurrentIsReadOnly:
        raise SaveError("dialog", "Protected filename field")
    # ID 1 also means OK or Open in other dialogs. Require a save-specific label.
    if not re.fullmatch(r"save|save as|speichern|enregistrer|guardar|salva|حفظ|محفوظ کریں", button.window_text().replace("&","").strip(), re.I):
        raise SaveError("dialog", "Default button is not a recognized Save control")
    return field, button


def save_as(owner, path, open_dialog, verify, player=None):
    """An adapter supplies its verified editor, menu command and content check."""
    available(path)
    check_window(owner)
    open_dialog()
    dialog = wait_until(lambda: _owned_dialog(owner), 5, "No owned Save As dialog appeared")
    field, button = wait_until(lambda: controls(dialog), 4, "No unique filename field and Save button")
    check_window(dialog)
    field.iface_value.SetValue(str(path))
    def ready():
        check_window(dialog)
        return field.iface_value.CurrentValue == str(path) and button.is_enabled()
    wait_until(ready, 3, "The full destination was not accepted by the dialog")
    if callable(getattr(player, "highlight_target", None)):
        rect = button.rectangle()
        player.highlight_target((rect.left, rect.top, rect.width(), rect.height()))
    available(path)
    if not ready():
        raise SaveError("dialog", "The filename or button changed")
    button.iface_invoke.Invoke()
    def finished():
        import win32gui as gui
        active = screenview._foreground()
        if not active[3] or not active[2]:
            return False
        if active[3] not in (owner[3], dialog[3]):
            raise SaveError("dialog", "Unexpected dialog or focus change after Save. No overwrite authorized.")
        if active[3] != owner[3] or gui.IsWindowVisible(dialog[3]) or not path.is_file():
            return False
        return verify(path)
    wait_until(finished, 6, "Save did not close the dialog and produce verified content")
