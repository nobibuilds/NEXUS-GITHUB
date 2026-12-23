"""Offscreen smoke test of the desktop NEXUS Remote page, approval prompt and banner."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox  # noqa: E402
from tools.remote.demo_server import build  # noqa: E402
from tools.test_remote import Phone  # noqa: E402


class Log:
    def __init__(self):
        self.lines = []

    def append_log(self, t):
        self.lines.append(t)


def main():
    import socket
    import httpx
    app = QApplication(sys.argv)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    svc, fake, core, base = build(port)
    win = QMainWindow()
    win._log = Log()
    from gui.remote_page import RemoteController
    ctl = RemoteController(win, svc)
    ctl.open()
    dlg = ctl.dialog
    assert dlg.enabled.isChecked()
    assert svc.start(), svc.error
    dlg._pair()
    assert dlg.qr.pixmap() is not None and not dlg.qr.pixmap().isNull(), "QR drawn"
    code = dlg.code.text().replace("-", "")
    with httpx.Client(base_url=f"https://127.0.0.1:{port}", verify=False) as c:
        phone = Phone(c, "Galaxy S24")
        rid = phone.pair_request(code).json()["request_id"]
        deadline = time.time() + 5
        while time.time() < deadline and rid not in ctl._prompts:
            app.processEvents(); time.sleep(0.05)
        box = ctl._prompts[rid]
        assert box.isVisible(), "approval prompt shown"
        box.grab().save(str(Path(__file__).parent / "screens" / "desktop-approve.png"))
        box.button(QMessageBox.StandardButton.Yes).click()
        app.processEvents()
        phone.device_id = c.get(f"/api/pair/status?id={rid}").json()["device_id"]
        assert phone.device_id, "approved from the dialog"
        assert phone.login().status_code == 200
    # a connected phone with screen viewing -> banner
    svc.sessions.all()[0]["ws"] = 1
    svc.screen.add_viewer()
    ctl.refresh()
    deadline = time.time() + 5
    while time.time() < deadline and not ctl.banner.isVisible():
        app.processEvents(); time.sleep(0.05)
    assert ctl.banner.isVisible() and "SCREEN" in ctl.banner.text.text(), "screen-view banner shown"
    ctl.banner.grab().save(str(Path(__file__).parent / "screens" / "desktop-banner.png"))
    for _ in range(20):
        app.processEvents(); time.sleep(0.05)
    dlg.resize(820, 640)
    dlg.grab().save(str(Path(__file__).parent / "screens" / "desktop-page.png"))
    assert dlg.devices.rowCount() == 1, "device listed"
    ctl.banner.stop_screen.click()
    assert svc.screen.viewers == 0, "STOP SCREEN VIEW works"
    ctl.emergency()
    assert svc.sessions.all() == [], "DISCONNECT ALL ended sessions"
    svc.stop()
    print("GUI smoke test: OK")


if __name__ == "__main__":
    main()
