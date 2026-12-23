# NEXUS Remote — control NEXUS and your PC from your phone

NEXUS Remote turns your phone into a secure companion for the NEXUS desktop
app. It is part of NEXUS, not a separate program: the phone talks to the same
NEXUS session, memory, tools and agents you use on the PC.

**It is off by default.** Nothing listens on the network until you switch it
on in NEXUS (**Setup** drawer → **📱 NEXUS REMOTE** → *Enable remote access*).

| Guide | For |
|---|---|
| [REMOTE_SETUP_LOCAL.md](REMOTE_SETUP_LOCAL.md) | First connection on the same Wi-Fi |
| [REMOTE_SETUP_INTERNET.md](REMOTE_SETUP_INTERNET.md) | Using it away from home (Tailscale), Wake-on-LAN |
| [MOBILE_GUIDE.md](MOBILE_GUIDE.md) | What each page of the phone app does |
| [REMOTE_SECURITY.md](REMOTE_SECURITY.md) | How pairing, sessions and permissions protect you |
| [REMOTE_TROUBLESHOOTING.md](REMOTE_TROUBLESHOOTING.md) | When something does not work |
| [REMOTE_TEST_REPORT.md](REMOTE_TEST_REPORT.md) | What was tested automatically, and what still needs a real phone |

## What you can do from the phone

* **Talk to NEXUS** by text or voice, with streamed replies, spoken answers,
  push-to-talk and manual stop. Conversations appear on both the
  PC and the phone.
* **See and control the desktop** live: adjustable quality and frame rate,
  pinch-zoom, pan, multi-monitor, tap-to-click.
* **Use the phone as a touchpad and keyboard**: move, click, right-click,
  drag, two-finger scroll, shortcuts, function and media keys.
* **Launch and control apps**, open projects, run routines, control media,
  volume and brightness.
* **Browse your files** in the folders you allow; upload, download, rename,
  move, copy and delete (to the Recycle Bin) with confirmation.
* **Run AI agents** in the background, watch their progress, cancel them and
  download their output. They keep running if the phone disconnects.
* **Monitor the PC**: CPU, RAM, GPU, disks, network, battery, temperatures and
  processes — real values only; a reading the PC cannot provide is shown as
  unavailable, never invented.
* **Notifications** (task finished, reminders, errors, health alerts, downloads,
  research, connection changes), each category switchable.
* **Clipboard sync** (opt-in), with passwords, codes and keys filtered out.
* **Power**: lock, sign out, sleep, hibernate, restart, shut down — the
  disruptive ones need a second confirmation.

## What it deliberately does not do

* No general shell or command prompt is ever exposed to the phone.
* No hidden access: while a phone is connected a banner is shown on the PC, and
  it turns red while your screen is being viewed. It has **STOP SCREEN VIEW**
  and **DISCONNECT ALL** buttons.
* It cannot bypass the Windows login, the lock screen or UAC prompts.
* It never opens your PC to the public internet; no router port forwarding.
* Webcam hand-gesture control is not part of NEXUS and was not re-added.

## Architecture

```
 Phone (PWA: remote/static)                       PC (NEXUS process)
 ┌───────────────────────────┐   HTTPS + WSS    ┌──────────────────────────────────────┐
 │ index.html / app.js       │ ───────────────► │ remote/server.py  FastAPI app        │
 │  WebCrypto P-256 key      │  LAN (self-signed│   middleware: LAN/Tailscale allow-   │
 │  (non-extractable,        │   cert) or       │   list, security headers, auth,      │
 │   IndexedDB)              │  Tailscale       │   nonce/time, rate limits, confirm   │
 │  mic-worklet.js (16 kHz)  │                  │ remote/service.py RemoteService      │
 │  sw.js (offline shell)    │ ◄─────────────── │   own thread + asyncio loop (uvicorn)│
 └───────────────────────────┘  JSON + binary   │   hub.py: bounded per-client queues  │
                                 frames         │ remote/bridge.py ──► main.JarvisLive │
                                                │ screen.py (mss→JPEG, only on demand) │
                                                │ inputctl.py (SendInput, release-all) │
                                                │ apps / files / monitor / power /     │
                                                │ agents / clipboard modules           │
                                                │ gui/remote_page.py (desktop page,    │
                                                │  approval prompts, banner)           │
                                                └──────────────────────────────────────┘
```

* `remote/service.py` runs uvicorn on its **own thread and event loop**, so the
  Qt GUI and the voice session are never blocked. It starts with NEXUS when
  remote access is enabled and stops when NEXUS closes.
* `remote/bridge.py` connects to the running `JarvisLive` session. Phone text
  goes through the same path as typed desktop text; phone audio is fed into the
  same audio input queue as the PC microphone (PC mic yields while the phone is
  talking). Replies, partial text, speaking state and audio are published back.
* `remote/hub.py` gives each phone a bounded queue (64 messages). Screen,
  audio and telemetry frames are dropped first when a phone falls behind, so a
  slow network never builds up memory or latency.
* **Idle cost is near zero**: the screen capture thread exists only while a
  phone is viewing; telemetry is sampled only while the monitor page is open;
  the clipboard is polled only while sync is on and a phone is connected.

### Real-time protocol (WebSocket `/ws`)

* First message: `{"type":"auth","token":…}`. Every later JSON message has a
  strictly increasing `seq`; replays are ignored.
* Binary frames, first byte = kind: `0x01` reply audio (PCM16 24 kHz) and
  `0x02` screen frame (2-byte header length + JSON header + JPEG) from the PC;
  `0x11` push-to-talk and `0x12` hands-free microphone (PCM16 16 kHz) from the
  phone.
* Screen streaming uses flow control: at most two frames in flight; the phone
  acknowledges each, the PC adapts JPEG quality and scale to the round-trip time
  and skips frames when nothing changed.

The design chose JPEG-over-WebSocket rather than WebRTC: it needs no new heavy
native dependencies, works through Tailscale Serve unchanged, and flow
control keeps latency bounded. The default is 8 fps at up to 1280 px wide
(adjustable 1–30 fps); real frame rates on your network have not been measured
yet — see the test report.

### Files

| Path | What |
|---|---|
| `remote/` | Server, security, service and feature modules |
| `remote/static/` | Phone app (PWA): HTML, CSS, JS, service worker, icons |
| `gui/remote_page.py` | Desktop NEXUS Remote page, approval prompts, on-screen banner |
| `config/remote/` | Created at runtime: paired devices' **public** keys, history, TLS certificate. Private — never committed or packaged |
| `tools/test_remote.py` | Automated tests |
| `tools/remote/` | Demo server, browser end-to-end test, GUI smoke test, icon generator |

Settings live under `plugin_config["nexus_remote"]` in `config/api_keys.json`
and are changed from the desktop page (see
`config/nexus_remote.example.json` for the fields).
