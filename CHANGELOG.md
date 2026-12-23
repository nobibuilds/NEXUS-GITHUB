# Repeated commands, stop and research speed, 23 December 2026

- An old command no longer runs again on a later message. Every function call is tied to the message, turn and session that caused it (`core/live_turns.py`). Calls that were withdrawn, stopped, already handled or left over from an earlier session do not run, and a repeat of an earlier action runs only when the new message refers to it.
- Announcements, alerts and finished-task messages wait until the conversation is idle. Before, they cancelled whatever tool Gemini was waiting for.
- A result the provider withdrew, or that finished during a reconnect, is kept and delivered afterwards. The tool is not run again.
- Stop silences the reply and keeps the session. NEXUS reconnects only if the stopped reply never ends. An idle session closed by the service reconnects quietly.
- Time, date and computer load are answered on this computer for typed and phone messages, and a web search for them is answered locally.
- Research runs its first searches and page reads together, waits 20, 45 and 90 seconds before longer waits when no model answers, and stops with a reason after six failures in a row. The default budget is 5 minutes. Progress appears in the activity log.
- Reconnecting no longer spends a model request on a conversation summary each time.
- Added `core/local_time.py` to the cloud package, which could not start without it.
- Added tools.test_live_lifecycle, tools.test_research_speed and the simulated service tools/live_sim.py.

# No popups, no WhatsApp or SMS, 23 December 2026

- With `action_confirmations` off (the default), every action runs at once: deleting and moving files, shutdown, restart, Wi-Fi, web page clicks, running code, undo and Operator steps. The dialogs for deleting planner and memory entries, repeating a request and revoking a phone are gone, and so are the phone app's confirmations for power, file changes and closing apps. Pairing a new phone still needs approval.
- Removed WhatsApp and SMS: reading, announcing, replying, sending, the phone webhook, the setup tool and the `winrt-*` packages. The old files are empty and can be deleted.

# Turn-based voice

- NEXUS now takes one voice turn at a time. Listening resumes automatically after output drains. Esc and phone Stop remain available.
- Removed simultaneous capture processing, automatic speech cancellation, speaker reference processing, volume lowering and their settings and dependency.
- Kept Gemini Live, the speech recognition and synthesis pipeline, owner verification, push-to-talk, wake-word activation and independent mission execution.
- Added capture timestamps, turn identifiers, stall recovery and device failure handling. The voice strip shows one phase plus separate activity counters.
- Remote voice uses hold-to-talk. Old audio frame types are ignored. The web app refreshes its cached interface.

# Windows accessibility and audio scheduling

- Keep Windows audio scheduling active during serial task execution and voice tool dispatch with Hyperdrive off. Restore timing when the last task leaves.
- Initialize COM on the Qt thread before worker use. Query focus within the target window first, with the password guard on both native lookup paths.
- Add isolated webcam testing, serial execution regressions and a Windows output benchmark that preserves unrelated feature flags.

# LMS navigation in Chrome

- Route LMS opening commands through the Operator, including Roman Urdu, Urdu and Hindi variants. For configured Bahria students, use the encrypted enrollment and password with the selected institute and Student role. Check the dashboard and enrollment after one submission. "Open LMS only" skips submission.
- Resolve the public HTTPS shortcut from local site_shortcuts.lms settings. The release excludes personal settings. Verify the requested address, successful response and visible sign-in field before reporting that the page opened.

# Shared Hyperdrive and voice fixes, 21 December 2026

- Applied the existing Hyperdrive switch to background agents, research rounds, live tool batches, Operator missions and report exports. Bounded workers overlap independent reads. Writes, approvals, focus changes and dependent steps retain their order. The existing presentation path shares the worker pools.
- Preserved citation numbering by committing fetched pages on the task thread in request order. Added in-memory activity to the Operator and Command Center. Added missing dependencies to the isolated cloud package.
- Fixed lost speech after a normal provider turn.
- Rechecked voice session identity before dispatch, handled Calculator windows whose accessibility trees load late, isolated timed-out search retries and fixed Windows weather certificate lookup using the existing verified Requests transport.
- Added tools.test_mission_drive and tools.benchmark.mission_latency. Prior versions of the source archive and test logs remain outside the distributable.

# NEXUS Hyperdrive, 21 December 2026

- Added a local owner route for paired research presentations and Word notes with a new Desktop folder and explicit presentation opening. The default-on hyperdrive feature flag preserves the normal researcher for unmatched instructions. The initial grammar supports four to eight slides and closely related English phrasings. The publisher list is limited, with dedicated AI newsroom discovery. Other topics can fail if recent articles are insufficient.
- Added bounded network, Office and model workers, thread-local HTTP pools, fresh page and immutable template reuse, shared outline review and action declaration caching. Live authorization stays in memory. The existing desktop lease serializes presentation opening.
- Added Operator performance telemetry, readback of both Office formats and source links, and visible-window verification. The direct path requires Windows desktop PowerPoint and the existing Office Python dependencies.
- The original run still lacked exports after 120.312 seconds. Final cold run 28.927 seconds, four same-topic warm runs 0.586 to 0.715 seconds. Synthetic audio scheduling showed gaps. See the benchmark and test reports for scope and limitations.

# NEXUS 2.0 development update · 2026-12-21

- Added contextual window commands, new mission controls, verified routine reuse and deletion, and restricted read-only restart recovery.
- Fixed Calculator restoration after Store suspension and rapid window state reversals. Added bounded waiting for transient dialogs and OCR fallback for missing labels.
- Added priority scheduling and mandatory verified PowerPoint delivery for requested research presentations. Moved export I/O outside the scheduler lock.
- Added short audio startup buffering, generation-safe cancellation, asynchronous speaker startup, provider capability filtering and configurable attempt limits.
- Updated mobile progress, socket reconnection handling, desktop mission summaries and optional visual hints. Added regression and performance suites.

# Operator reliability update · 2026-12-20

- Added local arithmetic, Windows Calculator controls and physical overlay verification.
- Routed supported typed commands without waiting for a provider. Preserved verified voice scope at turn boundaries and added follow-up controls.
- Normalized provider arguments and enforced declared schemas at dispatch and registry entry.
- Fixed exact blank-page navigation, Chrome Settings verification, disposable Notepad filenames and foreground restoration.
- Added client-only capture recovery, OCR enlargement and aligned table extraction. Guarded visual retries against changed windows.
- Added tools/test_routing.py and tools/routing_windows.py. Extended the Windows visual fixture and launch dependency checks.

# Omnivision · 2026-12-20

* Added a native Omnivision page, foreground accessibility scenes, local Windows OCR, contour hints, cursor inspection, temporary context and an opt-in adaptive preview.
* Added Operator visual commands, guarded highlights, read-back from visible tables, public error research and a bounded Python syntax repair workflow.
* Fixed Explorer shell false positives and verified reused app windows. Added authenticated mobile observations and emergency release of held Remote inputs.
* Retained upstream credits, profiles, existing camera controls and the separate Vision page.

# NEXUS branding · 2026-12-20

* The animated Deck HUD now follows connection and error events. The arc, colors, type and animation are unchanged.
* Shared product identity now supplies the window title, splash, tray, About, assistant defaults, Windows wake phrase and generated names. Existing personal names and profiles stay in place.
* Refreshed icons and the Remote app cache. Only older NEXUS Remote caches are retired. The cloud deployment includes the shared identity module.
* Kept upstream credits in About and historical documentation. Storage keys, tool IDs, existing automation names and third-party model IDs remain compatible.

# Windows save repair · 2026-12-20

* Split destination phrases from filenames and resolve Desktop, Documents and Downloads with Windows Known Folder APIs.
* Added an owner-bound Save As adapter, GUI-only execution and exact editor and filesystem verification. Reuse identical text files without overwriting them.
* Added structured failure details, bounded retry and a Windows lock regression. Shared destination handling now covers other Operator document formats and several existing file actions.

# Scoped command authorization · 2026-12-20

Smart Autonomous Mode now defaults on. Owner commands can authorize routine input across provider callbacks, nested desktop actions and Operator workers. Added verified Notepad typing and new-file saves. Removed the forced Operator banner preference and stale screen-agent routing. Kept destructive, power, external and sensitive operations behind their safeguards. Added [permission inventory](PERMISSIONS.md) and regression checks.

# NEXUS Operator · 2026-12-20

* Integrated bounded desktop objectives with the task engine, registry, Voice Lock route, permissions and authenticated Remote. Added progress, evidence, focus recovery, duplicate protection, task controls and an emergency stop.
* Added the Operator page, optional target highlights and opt-in recording of verified routine app actions. Added six document formats, public text and PDF downloads, read-back checks and coding checkpoint safeguards.
* Hardened browser form handling, foreground checks, sensitive approvals, restart behavior and release filtering. Added Windows, browser, mission, privacy and benchmark fixtures. Updated the three Windows entry points and repair checks.
* Preserved upstream attribution, NEXUS providers and existing data. The release excludes personal settings, user databases, biometric profiles, backup trees and environments. See [Operator guide](OPERATOR_GUIDE.md) for scope and limitations.

# Changes

## Unreleased · 2026-12-16 · Screen reading, Urdu replies, phone messages

Untested on Windows, a phone, WhatsApp Desktop or Phone Link. See `docs/PHONE_NOTIFICATIONS.md`.

- **Screen understanding.** "What's this error?", "summarize this page" and "yeh error kya hai" go to `screen_process` before any web search. The router has a new `screen` action note, and the prompt has a `[SCREEN]` section. The capture shows the window you are working in (or the one behind NEXUS when NEXUS is in front), at up to 1920×1200. It comes with that window's exact text from the accessibility tree, or from OCR, wrapped as untrusted content (`core/screen_read.py`). If reading the window fails, NEXUS falls back to the old whole-monitor capture.
- **Urdu voice replies.** New `core/urdu.py` detects Urdu script, Roman Urdu, and Urdu speech transcribed as Hindi. Gemini Live gets a `[URDU]` prompt section. Typed, phone and local-pipeline turns get a `[LANGUAGE: URDU]` note. In the local pipeline, replies in Urdu script are spoken by `providers/tts_urdu.py`: ElevenLabs `eleven_v3` if ElevenLabs is the voice, otherwise Microsoft's `ur-PK` neural voice through `edge-tts`, which is online. Settings are in `plugin_config.urdu_voice`.
- **Phone messages.** New `core/phone_notify/`:
  - WhatsApp and SMS notifications from WhatsApp Desktop and Phone Link are read from Windows (`UserNotificationListener`, polled).
  - Messages are de-duplicated and announced when NEXUS may speak. Quiet hours, muted chats and announce modes full, sender or off are supported.
  - New tool `phone_notifications`: list, read, reply, send, cancel and settings. A reply is sent only after the person's own spoken or typed "yes", heard after the read-back (`core/human_turns.py`), or after the on-screen CONFIRM. Replies go only to chats that wrote in the last 24 hours.
  - The UI Automation drivers for WhatsApp Desktop and Phone Link check the chat header before typing and look for the sent bubble afterwards.
  - Optional Android forwarding through NEXUS Remote: `POST /api/phone/notify` with a hashed token (`tools/phone_notify_setup.py`, `NEXUS_PHONE_SETUP.bat`).
- **send_message works.** `plugins/_whatsapp_core.py` now exists and gives `send_message` the WhatsApp Desktop driver. Before this, every request answered "driver unavailable".
- **Dependencies:** `edge-tts`, and on Windows the `winrt-*` 3.2 notification packages. `NEXUS_RUN.bat` installs them because `requirements.txt` changed.
- **Tests:** `tools/test_phone_notify.py` (31), `tools/test_screen_urdu.py` (21). `tools/test_acceptance.py` now expects 35 registered tools.

## 1.1.0 · 2026-12-15 · Mark LVIII engineering strengths

The release adopts staged research, verified outcomes and tool-selection benchmarks from Mark LVIII.

- **Upstream audit.** Mark LVIII was compared at commit `87ae1c6`. NEXUS already contained its latest release. The safe part of its tolerant tool-call parsing was adopted: code-fenced JSON. Its argument guessing was not. See `UPSTREAM_TRACKING.md`.
- **Automatic research** (`core/research/`):
  - QUICK, LIVE and DEEP levels. NEXUS never asks whether it may search.
  - `web_search` mode `live` (new default) opens the original pages and returns verbatim, verified evidence with numbered sources.
  - Multiple search providers (DuckDuckGo; optional Brave, Tavily, SearXNG), with a cache, retries, a circuit breaker, budgets and cancellation.
  - Query reformulation and canonical-URL de-duplication.
  - Credibility scores, publication dates and freshness, and detection of sources that disagree.
  - Background reports gain a "Source assessment" section and are also saved as DOCX and PDF, each read back. The phone can download all three.
- **Safer page reading** (`core/tasks/web.py`):
  - The DNS-rebinding peer check, plus refusal of URLs with credentials, non-web ports and the CGNAT/Tailscale range.
  - robots.txt is honoured.
  - A 10-minute page cache.
- **Desktop control:**
  - `window_control` gains `close` (polite, never NEXUS, no extra dialog) and `restart` (relaunches only after a verified close).
  - New execution ledger (`core/execution.py`): IDs for every tool call, suppression of repeated identical calls, and `logs/executions.jsonl` (names and sizes only, never values).
- **Feature flags** in `core/features.py` for every new behaviour.
- **Quality:**
  - `tools/test_research.py` (20 tests), `tools/test_automation.py` (10 tests).
  - Tool-selection benchmark, `tools/benchmark/`: 213 requests in English, Urdu and Roman Urdu, split into dev and held-out, with policy and live modes.
  - Windows CI workflow.
  - New and updated docs: `UPSTREAM_TRACKING.md`, `BENCHMARK_REPORT.md`, `SECURITY_REPORT.md`, `PERFORMANCE_REPORT.md`, `KNOWN_LIMITATIONS.md`, `RELEASE_CHECKLIST.md`, `VOICE_LOCK_GUIDE.md`, `REMOTE_SETUP_GUIDE.md`, `CLAUDE.md`, `VERSION`.
- **Launchers.** `NEXUS_REPAIR.bat` also runs the research and automation self-tests. Diagnostics list the search providers and export libraries. The asset check includes the new packages.
- **Dependency.** `reportlab` (PDF export). It is optional: without it, PDF export is skipped and reported.
- **Modified files:**
  - `main.py`
  - `core/prompt.txt`
  - `core/permissions.py`
  - `core/tasks/web.py`, `core/tasks/research.py`, `core/tasks/tools.py`, `core/tasks/engine.py`
  - `actions/web_search.py`, `actions/window_control.py`
  - `providers/llm_openai.py`
  - `remote/agents.py`
  - `requirements.txt`
  - `tools/launcher/*`, `tools/make_release_zip.py`
  - `packaging/windows/*`
  - `AGENTS.md`, `README.md`, `ARCHITECTURE.md`, `FEATURES.md`, `ROADMAP.md`, `BUGS.md`, `TEST_REPORT.md`, `CHANGELOG.md`
- **New files:**
  - `core/research/` (6 files)
  - `core/execution.py`, `core/features.py`
  - `tools/benchmark/` (3 files)
  - `tools/test_research.py`, `tools/test_automation.py`
  - `.github/workflows/windows-ci.yml`
  - the documents listed above

  Originals of every modified file are in `backup-before-mark58-upgrade-20261215\`.

## 2026-12-15 — NEXUS Voice Lock (owner-only voice)

- NEXUS now verifies *who* is speaking before anything reaches speech recognition, the AI, tools or memory. Each utterance is held locally until the owner's voice is verified. Other voices are replaced with silence and never sent to a provider. Verification uses the WeSpeaker ResNet34-LM speaker-embedding model on onnxruntime, runs locally on GPU or CPU, and was chosen after benchmarking three ONNX models on real speech.

- Owner-only wake word: "Hey Nexus" must be said in the owner's voice. Every utterance is verified, so the owner never repeats the wake word during a conversation. A rolling re-check stops a different voice from taking over.
- Two voices taking turns in one instruction are rejected as ambiguous. Exact or partial replays of commands NEXUS already accepted are rejected. A channel check rejects loudspeaker playback at MAXIMUM. Honest limits apply: cloned voices and good recordings played through a speaker can pass, so sensitive actions keep their on-screen confirmations.
- Enrollment wizard with 12 English, Urdu and mixed prompts. Each recording is checked for quality, SNR, clipping, single voice and consistency. Thresholds are calibrated on the owner's own recordings and a 200-voice impostor cohort. Profile, policy and PIN hash are encrypted with DPAPI in `config/voicelock/`. Raw recordings are deleted after enrollment unless the owner chooses to keep them.
- Voice Lock page (Setup drawer → 🛡 VOICE LOCK) with these controls:
  - Owner-Only Mode switch
  - profile status, enroll, re-enroll, improve and delete
  - BALANCED / STRICT / MAXIMUM levels with the trade-off explained
  - anti-spoofing and background-speaker switches
  - microphone choice
  - live match score
  - "test my voice" / "test someone else"
  - recovery (30-minute pause, PIN change)
  - diagnostics

  Weakening any setting needs Windows Hello or the recovery PIN, never voice. If the model or profile cannot be loaded, the lock fails closed.
- NEXUS Remote: phone voice is gated too. A paired phone is not enough; the voice must be the owner's. Text commands are unchanged.
- First launch offers enrollment. `NEXUS_RUN.bat` installs `onnxruntime` and verifies the bundled model, downloading it once with a SHA-256 check if it is missing. `NEXUS_REPAIR.bat` runs the Voice Lock self-tests.
- New files:
  - `core/voicelock/` (11 modules)
  - `gui/voicelock_page.py`
  - `models/voicelock/` (model, cohort, NOTICE)
  - `tools/test_voicelock.py` (36 tests)
  - `tools/voicelock_eval.py`
  - `tools/make_release_zip.py`
  - `docs/VOICE_LOCK.md`, `docs/VOICE_LOCK_TEST_REPORT.md`
- Modified files:
  - `main.py`

  - `gui/window.py` (VOICE LOCK button, first-run guide)
  - `remote/files.py`, `core/permissions.py` (refuse profile files)
  - `requirements.txt` (adds `onnxruntime`)
  - `tools/launcher/nexus_launcher.ps1`, `tools/launcher/diagnostics.py`, `NEXUS_RUN.bat`
  - `packaging/windows/NEXUS.spec`
  - `.gitignore`
  - `README.md`, `FEATURES.md`, `MANUAL_TEST_GUIDE.md`, `CHANGELOG.md`

  Originals are in `backup-before-voicelock-20261215/`. Hand gesture control remains removed.

## 2026-12-15 — NEXUS Remote (phone companion)

- Added NEXUS Remote with authenticated mobile text, push-to-talk, desktop control and agent management.
- Security: off by default; LAN and Tailscale addresses only; TLS; single-use 5-minute pairing codes by QR; a WebCrypto P-256 key per phone with approval on the PC; signed-challenge sign-in; in-memory session tokens with expiry; replay protection; rate limits and lockout; device revocation and history; ten-capability permission manager (screen, input, files, transfers, power and clipboard start off); confirmations for disruptive actions; no shell. A visible banner shows connected phones and turns red while the screen is viewed, with STOP SCREEN VIEW and DISCONNECT ALL.
- Away from home via Tailscale; one-click Tailscale Serve gives a browser-trusted private `https://….ts.net` address. No port forwarding; Funnel is never used.
- Screen streaming (JPEG over WebSocket with flow control and adaptive quality) runs only while a phone is viewing. Held keys and buttons are released on disconnect.
- New: `remote/` package, `gui/remote_page.py`, `tools/test_remote.py` (62 tests), `tools/remote/` (demo server, browser end-to-end test, GUI smoke test), `config/nexus_remote.example.json`, `docs/REMOTE*.md`, `docs/MOBILE_GUIDE.md`. Modified: `main.py`, `ui.py`, `gui/window.py` (NEXUS REMOTE button), `core/tasks/desktop.py` (task event listeners), `tools/launcher/nexus_launcher.ps1`, `NEXUS_RUN.bat`, `packaging/windows/NEXUS.spec`, `.gitignore`, `README.md`, `FEATURES.md`. No new dependencies. Settings are stored under `plugin_config.nexus_remote`; runtime data in `config/remote/`. See [docs/REMOTE.md](docs/REMOTE.md) and [docs/REMOTE_TEST_REPORT.md](docs/REMOTE_TEST_REPORT.md).

## 2026-12-14 — One-click launcher and final packaging

- Added `NEXUS_RUN.bat` (main launcher), `NEXUS_REPAIR.bat` and `NEXUS_DEBUG.bat`. They find Python 3.11 to 3.13, create `.venv-nexus` when it is missing, and reinstall dependencies only when `requirements.txt` changes or a core import fails. They check the bundled assets, start the NEXUS window with output in `logs\`, report startup crashes, and block a second copy from starting. The logic lives in `tools/launcher/nexus_launcher.ps1` and `tools/launcher/diagnostics.py`. No administrator rights are needed.
- `readme.md` is now `README.md`, with a quick start, troubleshooting, and instructions for restoring settings and memory. Added `config/api_keys.example.json` as a settings template.



## 2026-12-13 — NEXUS 1.0.2 evaluation build

- Restored common spreadsheet and media operations. Added decoded-output checks, safer file inverses, collision protection and permission checks.
- Fixed flight requests, missing telemetry, topic refresh races, unreadable memory handling and a dashboard port reference.
- Added regression cases, local speech and application launch checks, UI binding inspection, packaged spreadsheet validation and embedded module inspection. Verified the Windows upgrade and both shortcuts. See the [matrix](docs/VERIFICATION.md) and [release record](docs/RELEASE.md).

## 2026-12-13 — NEXUS 1.0.1 evaluation build

- Added live demo navigation and course documentation. Corrected telemetry, browser and transcript results, game-update handling and shutdown confirmation.
- Fixed MSI upgrade omissions and added post-install verification. See [release notes](docs/RELEASE.md).

## 2026-12-13 — Phase 11, Windows 1.0.0

- Packaged the windowless desktop app with PyInstaller in folder mode. This keeps runtime-discovered files accessible and avoids the extra C compiler toolchain required by Nuitka. Nuitka was evaluated by architecture only.
- Added a per-user MSI with desktop and Start menu shortcuts, uninstall support, version metadata, checksums and a packaged smoke test.
- Separated read-only resources from the Windows user profile. Added first-run provider, device and privacy setup, hardware diagnostics and optional sign-in launch.

## 2026-12-13 — Phase 10

- Protected recognized Windows settings credentials with DPAPI, centralized settings access, added diagnostic redaction and removed sensitive browser and search output.
- Kept wake mode gated on detector failure, released muted microphone streams, bounded camera preview work and improved device cleanup.
- Delayed the phone listener until requested and tied queued remote commands and audio to valid sessions. Removed blind message delivery. Assistant-requested shutdown now requires confirmation and uses Qt cleanup.
- Fixed Playwright cancellation and worker shutdown, duplicate foreground detection, unsafe screenshot writes and screen analysis editing source files. Verified code writes and process outcomes.
- Reduced idle animation frequency, deferred idle telemetry collection, limited task copying and improved history queries. Preserved damaged task and routine data and joined schedulers during shutdown.
- Removed stale imports and three unused plugin dependency requirements. Added 23 regression tests and an isolated startup and shutdown script. TEST_REPORT.md records 85 passing regression tests and 99 provider checks.

## 2026-12-13 — Phase 9

Introduced a unified native navigation rail, new vector identity and splash, an adaptive particle reactor, streaming Markdown transcript, tool history, session logs and system traces. Added tray minimization preferences, global activation, reduced motion and configurable audio cues. Existing agent, memory, planner and camera functions share the same PyQt6 window.

## 2026-12-12 — Phase 8

Extended desktop workflows with one-shot Windows accessibility reads, approved control actions, project diagnostics and tests, assignment lookup, Downloads organization and research dispatch. Added session file sharing, scrollable consent details, structured tool responses and dependency checks for saved agent reports.

## 2026-12-12 — Phase 7

Added a native Productivity dashboard with personal planning, recurring alerts, progress reports, research scheduling and optional read-only Gmail and Google Calendar connections. The routine engine now starts before provider setup. Local alerts and system health checks continue in the tray. New reminders default to local delivery. The OS scheduler remains available on explicit request. Personal Memory exports include schedules.

## 2026-12-12 — Phase 6.5

Replaced the dedicated hand gesture mouse with NEXUS Vision. Removed its voice action, camera processing, pointer dispatch, calibration, settings, workers, tests and two hand models. Added on-demand image and screenshot analysis, local person detection and a shared webcam preview. Ctrl+Alt+Pause continues to stop desktop automation and revoke capture permissions.

## 2026-12-09 — Phase 1

Reset the active workspace to the supplied Mark LVIII source. Retained its upstream license, attribution, models, actions, plugins and configuration interfaces. Established a local import checkpoint, added the NEXUS.cmd development launcher, isolated the provider settings self-test, and replaced setup polling with a readiness event. Added an offline native-window smoke test and milestone documentation.

## Phase 1 comprehensive audit

Added an isolated Windows installer, upgraded flagged dependencies, repaired task and memory persistence, secured dashboard transport and shared-file handling, enforced approval for messages and Python execution, fixed XML processing and cloud bundle composition, and stabilized thread and camera ownership. FEATURES.md records per-tool verification. BUGS.md and TEST_REPORT.md describe the remaining limitations.


## Phase 2 — Native command center

Added the NEXUS icon and geometric reactor, dashboard, extended workspace navigation, theme presets, compact overlay, fullscreen controls, and system tray. Wired telemetry, activity, agent tasks, connection changes and audio to existing runtime sources. Added a native GUI integration test and a screenshot of the offline home view.

## 2026-12-09 — Phase 3

Added Windows wake-word recognition, conversation language controls, push-to-talk release, device recovery and provider validation.
