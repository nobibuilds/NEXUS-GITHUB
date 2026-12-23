"""End-to-end: the real PWA in headless Chrome (phone viewport) against the demo server.

Pairs with a WebCrypto key, waits for desktop approval (approved here from
Python, as the owner would click Approve), then drives every page and checks
real effects: the chat reply streams back, screen frames render and a tap on
the desktop becomes a click at the right pixel, the touchpad moves the
pointer, files list from the sandbox folder, an agent task is queued.
Screenshots go to tools/remote/screens/.

Run:  python tools/remote/e2e_browser.py [path-to-chrome]
"""
from __future__ import annotations

import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.remote.demo_server import build  # noqa: E402

SHOTS = Path(__file__).resolve().parent / "screens"


def main(chrome: str | None) -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    from core import branding
    from tools.test_branding import OLD
    import tempfile
    # Windows TEMP lives inside AppData, deliberately protected by Remote.
    with tempfile.TemporaryDirectory(dir=SHOTS.parent) as sandbox:
        return run_browser(chrome, port, Path(sandbox).resolve(), branding, OLD)


def run_browser(chrome, port, sandbox, branding, legacy):
    from playwright.sync_api import sync_playwright
    svc, fake, core, base = build(port, sandbox)
    assert svc.start(), svc.error
    SHOTS.mkdir(exist_ok=True)
    failures = []

    def check(cond, what):
        print(("PASS " if cond else "FAIL ") + what)
        if not cond:
            failures.append(what)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome, args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(ignore_https_errors=True, bypass_csp=True, viewport={"width": 412, "height": 860},
                                  device_scale_factor=2, is_mobile=True, has_touch=True,
                                  user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Mobile Safari/537.36")
        page = ctx.new_page()
        logs = []
        page.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        def capture(filename, **options):
            check(page.title() == branding.REMOTE and not legacy.search(page.locator("body").inner_text()),
                  f"visible branding {filename}")
            page.screenshot(path=str(SHOTS / filename), **options)

        info = svc.create_pairing()
        page.goto(f"https://127.0.0.1:{port}/#pair={info['code']}")
        page.wait_for_selector("text=Waiting for approval", timeout=15000)
        fp_phone = page.locator(".fp").inner_text()
        pend = svc.pairing.pending()
        check(len(pend) == 1 and pend[0]["fingerprint"] == fp_phone, "phone and desktop show the same key fingerprint")
        capture("01-pairing.png")
        svc.decide_pairing(pend[0]["id"], True)
        page.wait_for_selector("#home-reactor", timeout=15000)
        page.wait_for_function("document.querySelector('#conn-text').textContent !== 'offline'", timeout=10000)
        time.sleep(1.5)
        capture("02-command-center.png")
        check(len(svc.devices.all()) == 1, "device stored after approval")

        # chat
        page.click("nav button[data-page=chat]")
        page.fill("textarea", "open my calendar")
        page.click("button:has-text('➤')")
        page.wait_for_selector(".msg.assistant:not(.stream):has-text('streams from the simulated NEXUS core')", timeout=10000)
        order = page.eval_on_selector_all(".msg", "els => els.map(e => e.className)")
        check([c for c in order if "user" in c or "assistant" in c][-2:] == ["msg user", "msg assistant"], f"chat order user→assistant {order[-2:]}")
        check(True, "chat reply streamed back from the NEXUS core")
        capture("03-chat.png")
        mic = page.locator("button.mic")
        mic.dispatch_event("pointerdown")
        page.wait_for_selector("button.mic.live", timeout=6000)
        deadline = time.monotonic() + 4
        while core.audio_frames <= 10 and time.monotonic() < deadline:
            page.wait_for_timeout(50)
        mic.dispatch_event("pointerup")
        page.wait_for_selector("button.mic.live", state="detached")
        check(core.audio_frames > 10, f"phone microphone streamed ({core.audio_frames} frames)")

        # remote desktop
        page.click("nav button[data-page=screen]")
        page.wait_for_function("document.querySelector('.desk .empty').classList.contains('hidden')", timeout=10000)
        time.sleep(1)
        check(svc.screen.frames_sent > 0, f"screen frames delivered ({svc.screen.frames_sent})")
        capture("04-desktop.png")
        page.click("button:has-text('VIEW')")
        box = page.locator(".desk canvas").bounding_box()
        page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
        time.sleep(0.5)
        abs_ev = [e for e in fake.events if e[0] == "abs"]
        check(bool(abs_ev) and abs(abs_ev[-1][1] - 960) < 30 and abs(abs_ev[-1][2] - 540) < 30,
              f"tap on stream -> click at desktop centre {abs_ev[-1:] }")
        check(("btn", "left", True) in fake.events, "tap produced a left click")

        # touchpad
        page.click("nav button[data-page=pad]")
        pad = page.locator(".pad").bounding_box()
        n0 = len(fake.events)
        page.mouse.move(pad["x"] + 50, pad["y"] + 50)
        page.mouse.down()
        for i in range(10):
            page.mouse.move(pad["x"] + 50 + i * 8, pad["y"] + 50 + i * 4)
            time.sleep(0.02)
        page.mouse.up()
        time.sleep(0.4)
        check(any(e[0] == "move" for e in fake.events[n0:]), "touchpad drag moved the pointer")
        page.fill(".card input, input[placeholder^='Type here']", "hello")
        time.sleep(0.4)
        check([e[1] for e in fake.events if e[0] == "char"][-5:] == list("hello"), "keyboard text typed on the PC")
        page.click("button.tile:has-text('Copy')")
        time.sleep(0.3)
        check(("key", 0x43, True) in fake.events, "Ctrl+C shortcut sent")
        page.screenshot(path=str(SHOTS / "05-touchpad.png"), full_page=True)

        # leaving the touchpad releases everything
        page.click("nav button[data-page=home]")
        time.sleep(0.3)
        check(not svc.input.held_keys and not svc.input.held_buttons, "nothing held after leaving the touchpad")

        for name in ("apps", "files", "agents", "monitor", "notifications", "settings"):
            page.evaluate(f"go('{name}')")
            if name == "monitor":
                page.wait_for_selector(".gauge", timeout=20000)
            else:
                page.wait_for_timeout(1500)
            capture(f"06-{name}.png", full_page=True)
            if name == "files":
                check(page.locator("text=notes.txt").count() > 0, "file manager lists the sandbox folder")
            if name == "apps":
                check(page.locator("text=Visual Studio Code").count() > 0, "apps page lists installed apps")
            if name == "monitor":
                check(page.locator(".gauge").count() >= 3, "monitor shows live gauges")
            if name == "agents":
                page.fill("textarea", "Research solid-state batteries and prepare a report")
                page.click("button:has-text('START')")
                page.wait_for_selector(".list .item:has-text('Research solid-state batteries') .pill", timeout=8000)
                check(True, "agent task delegated from the phone")

        # connection recovery: kill every session, the phone signs in again by itself
        svc.emergency_disconnect("e2e test")
        page.wait_for_selector("#reconnect:not(.hidden)", timeout=5000)
        page.wait_for_function("document.querySelector('#conn-text').textContent !== 'offline'", timeout=20000)
        check(True, "phone reconnected automatically after the sessions were ended")
        # revocation: the phone falls back to the pairing screen
        svc.revoke_device(svc.devices.all()[0]["id"])
        page.wait_for_selector("text=Pair this phone", timeout=20000)
        check(True, "revoked phone is sent back to pairing")
        capture("07-revoked.png")
        errs = [l for l in logs if l.startswith(("pageerror", "error"))]
        check(not [e for e in errs if not any(x in e for x in ("favicon", "401", "WebSocket", "when fetching the script"))], f"no page errors ({errs[:3]})")
        browser.close()
    svc.stop()
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
