# Feature inventory

## NEXUS 1.1.0 status (2026-12-15)

Status values:

- **PASS**: an automated test exercises the real code.
- **PASS (simulated)**: the test uses fakes for hardware, network or the AI.
- **PARTIAL**: part of it is verified.
- **UNTESTED**: needs your PC, phone, voice or API key.
- **BLOCKED**: cannot run in the build environment.

The evidence is listed in `TEST_REPORT.md`.

| Feature | Status | Evidence / what remains |
|---|---|---|
| Research levels QUICK / LIVE / DEEP (router) | PASS | `test_research.RouterTests`. Benchmark held-out 113/117 (96.6%) |
| Never asking "should I search?" | PARTIAL | Prompt policy plus routing note on typed and phone requests (PASS). The model's spoken behaviour is UNTESTED |
| LIVE research reading original pages, with verbatim evidence and citations | PASS (simulated) | `test_research.LiveResearchTests`. A real page fetch (pypi.org) worked. Real search engines are BLOCKED in the build sandbox |
| Multiple search providers, cache, retries, circuit breaker, budgets, cancellation | PASS (simulated) | `test_research.ProviderTests`. Brave, Tavily and SearXNG need your keys or instance: UNTESTED |
| Query reformulation, de-duplication, credibility, dates and freshness, contradiction detection | PASS | `test_research.QualityTests` |
| SSRF, DNS rebinding, redirect, credential and port guards, robots.txt | PASS (simulated) | `test_research.WebGuardTests` |
| Deep background research with checkpoints, steering, finish and cancel, recovery after restart | PASS (inherited suites) | `test_agents_memory`, `test_phase8`. Live runs need a provider: UNTESTED |
| Source assessment section in reports | PASS (unit) | Built into `core/tasks/research.py`. A live report is UNTESTED |
| Reports exported as DOCX and PDF, read back | PASS | `test_research.ExportTests` |
| Phone download of DOCX and PDF reports | PASS (code path) | `remote/agents.py`. Real phone UNTESTED |
| Polite close of one app without a dialog, never NEXUS | PASS (simulated) | `test_automation.CloseRestartTests`. Real Windows UNTESTED |
| Restart an app (close, then verified relaunch) | PASS (simulated) | same |
| Execution IDs, duplicate-call suppression, structured log | PASS | `test_automation.ExecutionLedgerTests`, `DispatchIntegrationTests` |
| Feature flags for the new behaviour | PASS | `DispatchIntegrationTests` (flag off returns the old behaviour) |
| Tool-selection accuracy of the AI model (98% target) | UNTESTED | Needs `run_benchmark.py --mode live` with your key |
| Windows app discovery, window management, per-app volume | PARTIAL (inherited) | See the 1.0.2 rows below and `tools/test_window_control.py` |
| Owner Voice Lock, anti-spoofing and takeover checks | Local and simulated checks | See TEST_REPORT.md |
| Turn-based voice | Automated coverage | tools.test_voice_turns and tools.test_voice_playback |
| NEXUS Remote 2.0 (pairing, sessions, revocation, files, missions, telemetry, power, PWA) | PASS (simulated) | `test_remote` 62. Real phone: UNTESTED |
| Windows CI workflow | UNTESTED | `.github/workflows/windows-ci.yml` runs only once the project is on GitHub |
| Hand gesture control | Removed (by design) | Release audit pattern finds no gesture code |

---

## Earlier inventory

For 1.0.2 use the [current verification matrix](docs/VERIFICATION.md). The following historical notes include checks from older builds and provider sessions.

Status applies to the capability named in each row. **Working** means exercised on this Windows installation. **Partially working** means a named subset passed. **Untested** means implementation or registration was found without a functional check. **Unavailable** means required code, runtime, or hardware was absent. **Broken** means a shipped path has a known failure. Registration alone earns no functional credit.

## All model-visible tools

| Tool | Status | Evidence and boundary |
| --- | --- | --- |
| background_tasks | Partially working | Loaded general and researcher profiles, saved task checkpoints, reopened a store and wrote a task artifact. Live planning, research, steering, scheduling, cancellation and resumption need a provider. |
| browser_control | Untested | Browser/tab navigation and interaction registered. Playwright opened a local Chromium page. Upstream browser_control actions were registered only. Firefox binary absent on the test machine. |
| code_helper | Untested | Code generation, explanation, review and debugging require model responses. |
| computer_control | Partially working | Closed a disposable window by name. Keyboard, pointer, clipboard and media commands need interactive acceptance. |
| computer_settings | Untested | Volume, brightness, network, power and startup changes depend on Windows permissions and devices. |
| desktop_control | Untested | Wallpaper, desktop organization, cleanup, listing and statistics registered. |
| dev_agent | Untested | Source inspection, patches, verification and code-job display registered. No live model/edit session. |
| file_controller | Untested | Search, list, copy, move, rename, create and recoverable deletion registered. |
| file_processor | Partially working | XML validation and formatting, PNG metadata, TAR extraction, blank PDF fallback and the Python execution gate exercised. AI summaries, office formats, spreadsheet analysis, media conversion and generated code need separate tests. |
| flight_finder | Untested | Flight search registered. No live itinerary or fare verification. |
| game_updater | Untested | Game-client and updater automation registered. |
| open_app | Untested | Installed-application discovery, app matching, launch and raise-existing logic present. |
| reminder | Partially working | Local NEXUS reminders use the persistent planner. Explicit OS jobs and live speech still need acceptance. |
| productivity | Working | Native agenda, timing, editing, completion, reporting, local notifications and research handoff tested with isolated records. |
| routines | Untested | Add, list, edit, remove, run now, quiet hours and built-in briefing/check-in/news schedules present. |
| video_player | Untested | HUD/browser playback, stop, volume, seek, pause and resume registered. |
| weather_report | Untested | Place lookup, MET forecast and personalized summary require live services. |
| web_search | Untested | Search, news, research, price and comparison routes registered. |
| window_control | Partially working | Win32 discovery, focus, minimize, maximize, restore, snapping, close/cancel and monitor-coordinate logic passed. Actual second display and per-app audio adjustment unverified. |
| youtube_video | Untested | Search, playback, transcript and summary routes registered. |
| close_camera | Untested | UI stop path present. Live camera release unverified. |
| manage_monitor | Untested | Topic add/remove/list and background headline checking present. |
| recall_memory | Partially working | Local persisted entries reloaded. In-conversation recall unverified. |
| save_memory | Partially working | Concurrent local saves, forgetting and session summary consumption passed. Model-directed personal memory unverified. |
| screen_process | Untested | Screen/webcam capture, preview and visual requests need hardware and provider acceptance. |
| shutdown_jarvis | Untested | Assistant shutdown command registered. Native window close tested separately. |
| system_status | Partially working | Real process count and installed RAM verified. GPU load and temperatures depend on drivers. |
| undo | Untested | Undo stack and tool dispatch present. Real inverse operations unverified. |

## Desktop, intelligence and integrations

| Capability | Status | Evidence and boundary |
| --- | --- | --- |
| Windows launch, setup overlay, Qt event loop, shutdown before configuration | Working | Launcher opened a visible native window from another directory and exited cleanly. Setup completion and reset also exercised offscreen. |
| Appearance, deck, face and reactor HUD, audio waveform, motion, drawers, clipboard actions, panels, quiz and review | Partially working | Default window rendered. Individual controls, reduced motion, appearance changes, audio response, and media panels untested. |
| Provider settings and tool schemas | Working | Settings persisted in temporary storage. Vendor schema, tool loop, cancellation/error paths covered by provider suite as detailed in TEST_REPORT.md. |
| Gemini Live, typed commands and voice conversation | Working | Configured key answered text and synthesized English speech. Live interruption, follow-up and a measured tool result passed. Urdu script generation passed. |
| Provider recovery, history and voice configuration | Partially working | Rate-limit and availability ladders, bounded pipeline history, setup validation and stage failures covered in code or fixtures. Real outages across accounts and voice changes during disconnect remain unverified. |
| Custom STT/LLM/TTS pipeline and local model routes | Partially working | Mocked local HTTP and speech-pipeline contracts passed. No real Ollama, hosted model, ElevenLabs, Piper or Whisper session. |
| Voice controls | Tested in part | Windows wake grammar, speaker output and controlled input gates. Room acoustics vary. |
| Remote dashboard | Partially working | Authentication boundary, HTTPS preference, duplicate upload and byte-for-byte download passed in-process. Phone pairing, QR login, TLS trust, device revocation, remote commands, audio and WebSocket sessions unverified on a phone. |
| Background general and research agents | Partially working | Profiles parse and their task tools load. Research plans, quote checking and report delivery require live acceptance. |
| Memory panel, search, preference learning, summaries and opening briefing | Partially working | Storage and single-use session records passed. UI editing, learning, search relevance and briefing delivery untested. |
| Proactive news, system alerts and quiet-time check-ins | Untested | Background monitor and routine implementations present. |
| Privacy and approvals | Partially working | Refusal/cancel, competing requests and message gating tested. Sensor stop-all, input lock, plugin behavior and every action family need further review. |
| Tool discovery | Working | 20 file-backed actions plus 8 inline tools, no rejected or duplicate names. Empty plugin directory handled. Third-party plugin execution untested. |
| Bundled YuNet and SFace ONNX networks | Partially working | OpenCV parsed both face networks. Recognition accuracy remains untested. |
| Academy plugins including Face Lock, Holo Desk, screen agent, Planet Watch, account integrations and other Academy tools | Unavailable | This checkout includes the plugin interface and template only. Exact third-party feature lists belong to their distributions. |
| Cloud deployment and Telegram | Partially working | Isolated cloud bundle import checked. Academy Telegram files are optional and absent. Linux installation, service startup and pairing untested. |
| Managed relay, license and phone approval bridge | Unavailable | Edition/service/phonegate modules are compatibility stubs. Local dashboard is a separate feature. |
| Packaged executable and installer | Unavailable | Later phases of the brief. The PowerShell installer prepares a source checkout. |


## Phase 2 command center

| Capability | Status | Verification |
| --- | --- | --- |
| Desktop, fullscreen and compact always-on-top overlay | Working | Switched modes and restored the desktop geometry. Tested responsive widths of 600, 1024 and 1280 logical pixels. |
| System tray | Working | Hid and restored the native window on Windows. The tray action explains its disabled state on a platform without a tray. |
| Reactor, startup and color themes | Working | Verified the seven state paths, queued audio, scheduled playback frames, saved accent, reduced motion and hidden-view timers. |
| Conversation, tasks and activity | Working | Exercised a typed command, worker log delivery, a task-store snapshot and agent status. Offline input explains the connection requirement. |
| Microphone and camera controls | Partially working | Mute state and camera start routing verified. Live microphone and camera need device acceptance. |

The main dashboard, native modes and settings are documented in [the command center guide](docs/command-center.md).

## Phase 4

The desktop now discovers 25 file-backed actions plus the inline tools. Ask for automation_status to inspect their schemas and execution state. New actions cover project inspection in VS Code, bounded multi-step workflows and local upright-person detection. Text and DOCX creation, real Chrome DOM control, native window management, live camera/screen capture and synthetic provider image analysis have independent checks recorded in TEST_REPORT.md.

## NEXUS Vision

Open **NEXUS Vision**. Start a local camera preview, open an image, or enable screen sharing and capture the primary display after a three-second delay. Local detection reports upright-person candidates. Analyze with Gemini sends one image and a question. The dashboard and Vision share session permissions. Camera and screen images require their respective sharing grants for provider analysis. Closing Vision clears its preview and stops a camera stream it started.

## Phase 6 · Personal Memory and AI Agents

Open **Personal Memory** to add, search, edit or delete records. Choose a category such as preferences, knowledge, projects or goals. Each value can contain up to 380 characters. Desktop assistant proposals require on-screen confirmation. A linked Telegram user approves a fact by sending the exact command shown, for example `/remember preferences/style = concise`.

Desktop transcript and session summary storage starts off. Enable the checkbox to retain future turns locally. The selected provider can receive conversation text for summarization. Turn storage and saved facts are separate. Deleting a transcript turn leaves any independently saved facts and existing summaries in place. Search shows the latest 500 matching turns. **Export JSON** includes all stored desktop turns, the memory store and retained task records, including logs and results, plus saved planner entries and routines.

Open **AI Agents** and choose automatic routing or a specialist. Attach copies of relevant files, enter a task and select **Queue task**. Select a row for execution events, budget use, results, errors and the report path. Pause and resume use the latest checkpoint. Calls already in flight may take time to return. Cancellation suppresses late report publication.

Try “Research a Python library, compare alternatives and prepare a report.” The project agent plans questions, the researcher gathers evidence and checks quotations, the productivity agent drafts the report, and the general assistant reviews it when the budget allows. Research with zero supported quotes appears as failed with a reviewable draft.

## Phase 7 · Productivity

- **Agenda** combines notes, to-dos, assignments, exams, projects, local events, reminders, alarms, recurring reports and saved routines. Select a record to edit, pause, resume, cancel or delete it. Cancel keeps the record. Built-in routines can be paused. An alarm requests a system beep. Completion of a recurring task advances to the next occurrence.
- **Today** and **This week** summarize due and overdue work, completions, project percentages and agent results. Weeks start Monday. Personalized suggestions consider upcoming exams, outstanding work, projects and approved goals.
- **Research** queues a background research task on the selected schedule. Inspect its output under AI Agents. The scheduler works with the main window hidden. Notifications follow Windows notification and sound settings.
- **Calendar and email** offers optional Google authorization. Calendar displays up to 50 upcoming events over seven days. Gmail displays senders and subjects for up to ten unread inbox messages. The view has no send or calendar-write action. Live account acceptance remains pending.

## Phase 8 · Computer operation

| Capability | Coverage |
|---|---|
| Active window, accessible text, exact field edit and button invocation | Verified on a disposable native Windows application. Visibility and available UIA patterns vary by application. |
| Screen summaries and source explanations | Local context gathering tested. Natural language generation requires a configured provider. |
| Workflow execution | One to eight declared steps. Verified progress, stop on incomplete evidence, one safe observation retry. |
| Python projects | Bounded directory inventory, syntax and definition inspection up to 16,000 characters, approved unittest discovery. Existing coding tools handle larger edits. VS Code launch confirmation depends on title evidence. |
| Files | Unique supported document lookup in Documents and Downloads or a specified folder. Approved Downloads grouping skips conflicts and partial downloads. In-session undo. |
| Agent cooperation | Persistent dependencies, approval for sharing, task detail and event log. Reports predating the digest fields must be regenerated for handoff. |
| Browser and input | Local Chrome fixture tested. Native browser launches can remain unverified. Input delivery alone does not prove an application accepted an action. |

## Phase 9 · Desktop experience

All nine destinations share the PyQt6 shell. The extended workspace remains available through the title bar. The reactor uses measured input amplitude, scheduled playback frames, real connection status and tool events. Streaming granularity depends on the provider. Pipeline engines can send complete sentences. The conversation view supports Markdown, fenced code coloring for common tokens, copy, search, attachments, interruption and confirmed resubmission. The Windows global activation shortcut restores the assistant without opening the microphone. System Monitor plots available host samples and marks unavailable sources. Session events can be filtered from Activity and Security Logs. See [the desktop guide](docs/command-center.md).

## NEXUS Remote · Phone companion

A paired phone controls NEXUS and the PC through a PWA served by NEXUS over HTTPS on the LAN or Tailscale. Off by default. Conversations (text, push-to-talk) use the same session and memory. Live desktop with zoom, pan, monitor choice and adaptive quality; touchpad and keyboard with shortcut, function and media keys; app launch with verified outcome, windows, media, volume and brightness; projects and routines; file manager limited to chosen folders, with upload, download and confirmed move and delete; background agents with progress, control and downloadable output; real telemetry; notifications by category; opt-in clipboard sync with sensitive text filtered; lock, sign out, sleep, hibernate, restart and shutdown with confirmation. Pairing by QR with desktop approval, per-phone keys, session expiry, revocation, history, ten permissions and an emergency disconnect. See [NEXUS Remote](docs/REMOTE.md).

## NEXUS Voice Lock · Owner-only voice

| Capability | Coverage |
|---|---|
| Speaker verification before speech recognition (per utterance, held locally) | Automated: simulated speakers through the real gate, runtime and `main.py` paths, plus real public recordings through the real model ([report](docs/VOICE_LOCK_TEST_REPORT.md)). Not yet run on the owner's own voice or on the Windows PC. |
| Owner-only wake word and takeover protection | See the Voice Lock regression results. |
| Enrollment wizard, quality checks, calibration, encrypted profile, restart restore | Logic tested offscreen with temporary storage. Microphone recording and DPAPI need the Windows check. |
| Anti-spoofing | Exact and partial replays of an accepted command are mostly rejected (27.5% still got through at BALANCED in tests). Loudspeaker playback is rejected only at MAXIMUM. Cloned speech was **not** rejected in tests. Sensitive actions keep their on-screen confirmation. |
| NEXUS Remote voice | Phone audio is gated. Integration tested with simulated voices. |
| Local authentication (Windows Hello / recovery PIN) | PIN, lockout and tickets tested. The Windows Hello prompt is untested (needs the PC). |

