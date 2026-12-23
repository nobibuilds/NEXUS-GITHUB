# NEXUS Remote — test report (2026-12-15)

This report keeps two things apart:

* **A. Automated checks** that were actually run, in a Linux test environment
  (Python 3.13, headless Qt, Chrome for the phone simulation). They prove the
  logic, security rules and protocol.
* **B. Real-world checks** on Windows with a real phone. **None of these has
  been run yet.** They need your PC and phone; the list below is what to try.

Nothing in A touched real user files, the real clipboard, real input devices
or real power actions: files use a temporary folder, input goes to a recording
backend, power uses a fake runner, the screen is synthetic.

## A. Automated checks (run, passing)

### A1. Unit and integration tests — `tools/test_remote.py`: 62 tests, all pass

```
python -X utf8 -m unittest tools.test_remote -v
Ran 62 tests … OK
```

| Area | Tests | What they prove |
|---|---|---|
| Pairing | 5 | Desktop approval required; codes single-use and expire; denied requests never become devices; only P-256 keys; only the public key is stored |
| Authentication | 12 | Unauthenticated requests refused; challenge can't be replayed; wrong key can't sign in; replayed POST (nonce) refused; session idle/absolute expiry; failed-attempt lockout; LAN/Tailscale allow-list; revocation ends sessions and trust; single-session end; emergency disconnect; remote disabled ⇒ no capability; security headers |
| Conversation | 5 | Authenticated phone text, push-to-talk, streamed replies, manual stop and history |
| Apps | 5 | Launch reports the tool's verified outcome; window/close use NEXUS's existing tools; volume verified by reading back; injection in app names/URLs refused; permission off blocks |
| Monitor | 2 | Telemetry comes from real psutil readings (unavailable values reported as such); health alerts with cooldown |
| Power | 2 | Power off by default; disruptive actions need the second confirmation |
| Screen & input | 8 | Screen needs permission and stops on disconnect; flow control, adaptive quality and pause; unchanged screens send nothing; taps map to the right monitor pixel; mouse/keyboard messages; NEXUS input lock respected; held keys released when input permission is switched off; watchdog releases a stuck button |
| Files | 8 | Traversal and protected paths refused; symlink escape refused; sensitive files hidden; malicious uploads (executables, overwrite, oversize) refused; upload/download round trip; rename/mkdir/copy/move/delete with confirmation; transfer permission; cancelling a copy |
| Agents & notifications | 3 | Delegate, monitor and cancel a background task; completion notifies and the report downloads; notification preferences |
| Clipboard | 2 | Opt-in; passwords, OTPs, keys, tokens and card numbers withheld |
| Internet mode (Tailscale) | 9 | Tailscale ranges allowed and public addresses refused with 403 before any route; Tailscale Serve status parsed; Serve command is tailnet-only (never Funnel); a Serve consent prompt never hangs NEXUS (real subprocess); Serve errors reported; pairing link prefers private HTTPS; forwarded address only trusted from loopback and only for Tailscale addresses; WebSocket works through the `.ts.net` host name |
| Real transport | 1 | Real uvicorn HTTPS server + real WebSocket client: pairing, sign-in, bad Origin refused, bad token refused, messages flow |

### A2. Phone simulation in a real browser — `tools/remote/e2e_browser.py`: 19/19 pass

Headless Chrome with a Pixel-size touch screen against the real server
(`tools/remote/demo_server.py`: synthetic screen, recording input backend, echo
AI core, temporary agent engine).

```
python tools/remote/e2e_browser.py <path to chrome>
0 failure(s)
```

Checked: pairing with desktop approval and matching key fingerprint, device
stored; chat order and streamed reply; microphone frames streamed (76);
screen frames delivered; tap → click at the exact desktop centre; touchpad
move; keyboard text; Ctrl+C; nothing held after leaving the touchpad; apps
list; file list; agent task delegated; monitor gauges; automatic reconnect
after the sessions were ended; a revoked phone is sent back to pairing; no
page errors (the only console messages were the expected service-worker
refusal on a self-signed certificate and the 401 from the revoked phone).
Screenshots of all ten pages are in `tools/remote/screens/`.

### A3. Desktop page — `tools/remote/gui_smoke.py`: pass

Offscreen Qt: the NEXUS Remote dialog builds, the QR code is drawn, the
approval prompt approves a phone, the banner appears and turns to the screen
viewing state, STOP SCREEN VIEW and DISCONNECT ALL work.

### A4. Existing NEXUS tests — no regressions

See the current project test report for regression coverage.

## B. Real Windows + phone checks (not yet run)

Do these after installing. Tick them off and tell me what fails.

**Start-up and pairing**
- [ ] `NEXUS_RUN.bat` starts NEXUS; with remote access off, nothing listens on 8765 (`netstat -an | findstr 8765` empty).
- [ ] Enable remote access → status ONLINE; firewall prompt appears once.
- [ ] Pair an Android phone by QR on Wi-Fi; certificate fingerprint matches; approval prompt appears; Command Center opens.
- [ ] Pair an iPhone (if available).
- [ ] Close and restart NEXUS: the service comes back by itself; the phone reconnects without re-pairing.

**Conversation**
- [ ] Typed chat from the phone; reply streams; message also shows on the PC.
- [ ] Hold-to-talk; NEXUS understands and answers with *Phone voice*.
- [ ] Hold to talk and release. Use Stop during a reply.
- [ ] Ask for a research task and a reminder from the phone.

**Remote desktop and input**
- [ ] Live screen at Medium/8 fps on Wi-Fi: note latency and fps shown.
- [ ] Red banner on the PC while viewing; STOP SCREEN VIEW ends it.
- [ ] Taps click accurately on each monitor, including with display scaling (125%/150%).
- [ ] Touchpad: move, click, right click, scroll, drag; text in Notepad; Ctrl+C/V; Alt+Tab.
- [ ] Turn Wi-Fi off on the phone while holding a drag: the button is released on the PC.
- [ ] Lock the PC (Win+L): the lock screen is not controllable remotely (expected).

**Apps, files, agents, monitor, power**
- [ ] Launch/close Notepad, open a website, play/pause media, volume and brightness.
- [ ] Browse Documents; upload a photo; download a file; rename, move (confirm), delete (goes to Recycle Bin).
- [ ] An `.exe` upload is refused.
- [ ] Start an agent task, disconnect the phone, reconnect: the task kept running; download its report.
- [ ] Monitor values match Task Manager (CPU, RAM, GPU, disks, network).
- [ ] Lock works; Restart then *Cancel restart/shutdown* within 15 s.

**Internet mode**
- [ ] Install Tailscale on PC and phone; *Turn on private HTTPS*; `.ts.net` address appears.
- [ ] Pair on the `.ts.net` address over mobile data; install as an app.
- [ ] Screen view and voice over mobile data: note latency.
- [ ] A phone without Tailscale on mobile data cannot reach the PC.

**Security**
- [ ] Revoke the phone on the PC: it's disconnected and asked to pair again.
- [ ] DISCONNECT ALL ends every session immediately.
- [ ] Clipboard sync on: copying a password from a password manager is not sent.
- [ ] History tab shows pairing, sign-ins, screen viewing and power actions.

**Performance**
- [ ] With remote enabled and no phone connected, NEXUS CPU use is unchanged (Task Manager).
- [ ] While streaming the screen: NEXUS CPU and memory stay stable over 10 minutes.
