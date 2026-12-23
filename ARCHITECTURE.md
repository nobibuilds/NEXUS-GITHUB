# NEXUS 2.0 development update

The desktop composer and verified transcript handler share command_scope, operator_plan and operator_missions. Explicit local operations use the existing registry. A short reference such as “minimize it” resolves against a recent completed application step from the current local session. Corrections and common Urdu and Roman Urdu phrases normalize to a small set of window actions. Ambiguous references stop before input. Saved routines are validated against the same restricted semantic steps each time.

TaskEngine retains dependency checks and schedules ready tasks by priority, then creation time. Operator snapshots store the original request, current objective, operation sequence, remaining targets, attempts, evidence and recovery counts. Budget and progress are committed in one store update. The Qt panels read a projection of mission records without copying full research reports. The remote view reports verified counts for remote Operator tasks and labels agent round budgets separately. Socket handlers ignore superseded connections. Sign-out clears pending reconnects.

An interrupted foreground mission never reloads privileges. A fresh local continuation can run remaining metrics or window-list probes and records the prior ID. Interactive operations require a new objective. Research continues through the original checkpointed runner. Export work releases the scheduler lock and checks the cancellation flag before publishing. A requested research presentation is mandatory. The exporter paginates source text and compares all slide text after serialization and again after saving.

Windows Store identity comes from the shell AppUserModelID even when a minimized host loses its child process. A temporary owned dialog may clear within 1.5 seconds. Only the same enabled owner can resume. Missing visual labels get a local OCR pass, ambiguous labels stay blocked and an empty OCR result cannot earn a verified receipt. Diagnostic categories distinguish provider, connection, app, focus, argument and capture problems.

The playback device opens outside the receive loop. A generation starts when 60 ms of PCM is queued or its initial deadline passes. Cancellation of a stale generation no longer clears a newer reply. The existing provider ladder checks inline image MIME types and configured image capability, including the model associated with the capability check. The optional providers.max_attempts plugin setting bounds one-shot attempts. It does not enforce a billing limit.

# Owner routing and visual verification

The desktop composer issues a transient command through core.command_scope. A complete local plan can run without a connected model. Verified microphone transcripts share the same routing path when Voice Lock releases them. The receive loop preserves the command for a tool batch in the final packet and schedules a worker for a complete supported transcript with no provider tool call. Phone audio does not acquire a desktop owner token. An owner's request and a worker's action have separate execution keys so routing cannot suppress its own work.

The dispatcher normalizes JSON and known view-only aliases. The action and plugin registries check the declared schema again before calling handlers. Only core.permissions decides whether the action is allowed, denied or requires approval. A local visual mission can inspect its exact requested step without changing the global sharing flag. Remote access, preview and provider image transfer retain their independent restrictions. Screen strings remain untrusted data.

The local arithmetic parser accepts bounded number expressions and uses exact rational operations. The Windows adapter binds a Standard Calculator window, resolves UIA automation IDs, checks focus and reads current accessibility values for both the expression and display. For a busy display it tries a fresh instance once. Highlighting verifies the native overlay rectangle, target and unchanged display. An ordinary calculation does not require a browser.

An insufficient accessibility tree triggers local OCR. A failed window grab or a black or white OCR frame can trigger a client-only PrintWindow read after focus, protection and responsiveness checks. The scene cache keys include window geometry and image content. A changed target invalidates a visual retry. A measured focus failure permits a bounded refocus even if a previous focus action was successful. Click replay remains disabled.

The latest authorized local mission is available for short follow-ups during its deadline. Failed single observations can be retried once from the original context. Writes and uncertain clicks are excluded. The existing task engine stores the operation, method, target, status, evidence, elapsed time and recovery count.

# Phase 1 architecture and audit scope

The source baseline is FatihMakes Mark LVIII. The upstream license and the separate model notices remain in the repository. The second reference was accessible as a public video page only. No design or implementation claim here relies on its unseen contents. [Reference video](https://www.youtube.com/watch?v=xvquJW5zgmQ)

| Boundary | Implementation and ownership |
| --- | --- |
| Native startup | NEXUS.cmd selects the project interpreter and working directory. main.py constructs JarvisUI on the main thread. ui.py owns the QApplication facade. gui/window.py owns setup, HUD and controls. A threading event releases the background runner after setup. |
| UI updates | gui/ contains theme, style, overlays, provider settings, HUD, lock screen, widgets and metrics. Workers emit Qt signals for microphone mute, dashboard connection, camera frames and content. Camera capture has a per-session stop event and serialized device access. |
| Conversation | JarvisLive runs asyncio on a worker thread. It owns connection, audio queues, command dispatch, session resumption and bounded summary history. core/gemini.py handles background requests and fallbacks. providers/ contains the model adapters, schema conversion, STT and TTS pipeline. |
| Tools | Eight declarations in main.py dispatch inline. core/action_loader.py discovers actions with TOOL declarations and injects their declared context. Four other action modules supply monitoring, proactive behavior, system metrics and screen processing. core/plugin_loader.py validates optional plugins. plugins/_template.py is excluded from discovery. |
| Long-running work | core/tasks/ loads Markdown role profiles, constrains their tools, persists checkpoints and manages workers. General and researcher are the shipped profiles. core/routines/ owns time/idle/startup scheduling. The package initializers re-export their engines. Imports succeeded despite the apparent cycles through package initializers. |
| Device and platform helpers | core/ includes input lock, cameras, screen accessibility, OS hotkeys, audio devices, wake word, speech, app identity, installed-app discovery, sensor status, path selection, TLS, undo and approval callbacks. Some are extension interfaces whose consumers are optional Academy plugins. |
| Settings and data | memory/config_manager.py serializes in-process configuration updates and handles malformed settings. memory/memory_manager.py serializes related reads and writes and replaces completed JSON files. Task state lives under memory/tasks. Settings, recovery copies, certificates, reports and user memory are excluded from Git. |
| Remote services | dashboard/server.py hosts the optional local FastAPI dashboard and its bundled static client. HTTPS defaults on. core/cloud.py packages a separate headless service from a curated manifest. The desktop requires neither remote deployment nor a phone. |
| Installation and assets | Install-NEXUS.ps1 prepares the isolated Windows runtime. requirements.txt declares Python packages. setup.py is the upstream cross-platform setup entry. models/ contains two OpenCV-readable face networks and notices. core/face_model.obj supplies the avatar mesh. locales/ supplies English UI strings and language names. |

The audit covered the tracked file inventory, all Python sources, runtime module imports, loader declarations, setup and configuration paths, documentation, agent definitions, dashboard routes and bundled model readability. Reviewed worker boundaries included voice startup, approval dispatch, camera ownership, task persistence and session retention. The test report specifies the execution coverage. Dynamic plugin code runs with the current user's privileges.


## Phase 2 native UI

MainWindow owns a title bar, command center and scrollable extended workspace inside the existing HudRoot. One center splitter moves between the two layouts, preserving file results, quizzes, camera preview and video playback. The workspace retains the alternate face and deck renderers. The NEXUS dashboard uses its own faceted reactor. Settings and confirmation dialogs use the existing parent window.

The voice worker signals connection state on entering and leaving a provider session. Tool dispatch brackets execution with entry/exit signals, including cancellation and exception paths. JarvisUI publishes queued amplitude, scheduled output frames and gaze to the Qt event loop. The reactor consumes output frames according to the playback timestamps. It uses a capped raster timer and stops it when hidden, when offline startup completes, or when motion is disabled.

The telemetry strip reads the existing metrics collector. TaskStore.dashboard returns small display records and running agent names under its lock. The camera indicator reads stream state and registered camera sensors. Rendering a dashboard never opens the microphone, camera, provider or task engine.

## Phase 3 conversation path

Gemini Live streams 16 kHz mono microphone PCM and returns 24 kHz audio plus transcripts and tool calls. The alternative engine uses the selected speech recognizer, OpenAI-compatible chat endpoint and voice. A language model alone supports typed conversation. The OpenAI-compatible route sends a short connectivity prompt before declaring readiness. Settings probes run on worker threads and deliver results using Qt signals.

The capture callback checks mute and input lock before local wake recognition or echo analysis. On Windows, a worker segments speech and runs a bounded System.Speech grammar against the in-memory audio. The phrase is “Hey Nexus”. Other platforms retain the optional openWakeWord model. During playback, consecutive blocks classified as another voice interrupt the response and carry the start of the utterance into the send queue. That queue preserves microphone audio and push-to-talk release order. Input levels and playback envelopes come from PCM.

Both engines use the same identity, language and personality preferences. Pipeline history is trimmed in memory at the context budget. The dashboard keeps the current conversation, and the existing summary mechanism handles continuity between sessions. The tool dispatcher checks the offered names, required fields, nested types and declared choices before invoking a handler. Empty outcomes are unverified. The native Windows controls retain their read-back and confirmation paths.

## Phase 4 desktop execution

The action and plugin registries invoke core/desktop_session.py on worker threads. A reentrant foreground lock allows a workflow to dispatch its own steps and rejects competing foreground calls. Stopping invalidates the session token; resuming creates a fresh token. Confirmation callbacks retain the token that requested approval. Tool metadata is attached to the internal catalog, outside the vendor function schema. The Qt dashboard owns capture grants, stop/resume controls and the Windows hotkey listener.

## Phase 6 · Memory and orchestration

`memory/history.py` uses per-operation SQLite connections in `memory/history.db`. Recording is opt-in. The conversation keeps up to 40 turns in RAM. Only opted-in, still-present turns qualify for the session summary. Approved records stay in the existing lock-protected `memory/long_term.json` store. Task state and checkpoints remain under `memory/tasks/`.

`core/tasks/engine.py` owns routing, scheduling, time budgets, pause, cancellation and report read-back. Profiles in `agents/` declare roles and requested capabilities. `core/tasks/tools.py` enforces grants at execution. Web-enabled workers cannot recall private memory or inspect processes or system telemetry. Coding and file agents receive copies. Generated files stay under the task directory. Desktop agents inspect process names and propose workflows for review. The interactive desktop action system handles computer changes. The system agent reads live metrics.

Research stage handoffs share the parent task budget and execution log. Only investigation receives callable tools. The engine checks quotes against retrieved text and verifies report bytes after writing. These checks establish quotation matching and file integrity. They cannot guarantee every model conclusion. The Qt dialogs in `gui/agent_workspace.py` inspect task snapshots on the main thread.

## NEXUS Vision

`gui/vision_page.py` subscribes to the existing MainWindow camera signals. Preview frames stay in memory. A session token identifies a page-owned stream so closing the dialog preserves a dashboard-owned stream. A Qt timer delays a requested capture, then `actions/screen_processor.py` reads the primary display with the dashboard grant. Closing the dialog cancels that timer and discards late results.

Image loading, local detection and explicit Gemini analysis run off the Qt thread. Results return by signal. `actions/image_objects.py` accepts both file paths and in-memory images. Desktop action locking, the global emergency stop, avatar geometry, face networks and voice vision tools remain shared services.

## Phase 7 · Productivity

The existing RoutineEngine persists planner records in memory/routines.json alongside earlier routines. Manual entries have no trigger time. Timed entries use existing one-off or weekly rules. The desktop initializes local scheduling before provider readiness and attaches voice callbacks on connection. The scheduler runs on a daemon thread independently of Qt visibility. It defers private deliveries while the input lock is held. A missed recurring entry runs once on return and advances to the next future occurrence.

core/productivity.py handles commands, record changes and reports. Reports read approved memory and agent outcomes. Scheduled research carries a routine ID and occurrence timestamp for deduplication on retry. A delivery checkpoint handles interruption before advancing the trigger. Power loss between notification dispatch and checkpoint persistence can replay a local notification. Health checks reuse SystemMonitor thresholds and cooldowns. JarvisUI.notify_local emits a signal for the main thread to call QSystemTrayIcon and update the activity log.

The Google account view uses separate installed-app OAuth flows with calendar.events.readonly and gmail.metadata scopes. The dashboard holds access in memory. Background reads return plain text via Qt signals. Closing the dashboard invalidates pending results. These account views are excluded from memory, exports and provider prompts.

## Phase 8 · Desktop intelligence

The active tool-capable model plans typed steps through desktop_workflow. The existing action registry validates schemas and routes worker calls through desktop_session and permissions. A reentrant foreground lock allows nested same-thread dispatch and rejects competing desktop operations. Confirmation callbacks are bound to the requesting stop token, recheck the window identity where applicable, and run off the Qt thread. The banner displays literal scrollable arguments. Session grants begin empty.

desktop_context uses screenview for foreground identity and bounded accessibility or OCR observations. Windows writes use pywinauto UI Automation on COM-initialized workers. Exact labels and optional roles disambiguate controls. Password-marked nodes are omitted. OCR cannot guarantee redaction. No periodic screen uploader was added. Model-facing data is delimited as untrusted. These delimiters are advisory. Authorization comes from local state and native confirmation, never a model-supplied flag.

Workflows preflight an allowlist, arguments and sharing grants. Only a done header with verified=true advances. A changed-window read can retry once. Approval, cancellation, asynchronous work and inconclusive actions stop the sequence. Tool responses expose status, verified and result. Legacy text lacks proof and defaults to unverified.

TaskEngine stores at most four existing desk dependencies per new task. Active dependencies survive pruning. Dispatch waits for all parents, propagates failure or cancellation, then checks report and result digests before providing bounded findings to an eligible non-web agent. Digests detect changes, not factual accuracy. Task execution retains pause, resume, retry on temporary provider failure and time budgets.

## Phase 9 · Native presentation

The single QApplication in ui.py owns startup presentation and MainWindow. gui/identity.py supplies vector shapes, a splash and ICO export. gui/experience.py manages navigation, preferences, task and error cues, session logs and metric traces. Its scroll areas reuse existing Vision, agent, planner and memory views. The command center preserves the shared camera, media, quiz and content splitter. Hidden agent and reactor timers stop.

Provider output passes through stream_reply and execution_detail on JarvisUI to Qt signals. gui/transcript.py coalesces partial updates and incrementally appends completed turns. Markdown disables embedded HTML, automatic link opening and external resource loading. Private tool arguments stay out of execution details. The UI keeps only bounded recent messages, tool rows and log entries. Persistent history remains separately opt-in.

gui/nexus_reactor.py projects a connected spherical mesh and draws rings with QPainter. Elapsed-time integration smooths state transitions and adapts the timer to measured paint cost. Static offline rendering stops after the startup transition. The existing Windows hotkey watcher emits a Qt activation signal. Cue files are synthesized locally into a temporary directory on first use. No dependency additions.

## 1.1.0 · Research, execution ledger and module boundaries

The modules are arranged in layers. Each layer may import only from the layers below it.

| Layer | Modules | Owns |
|---|---|---|
| AI providers | `providers/`, `core/gemini.py`, `core/llm_client.py` | Model sessions, fallbacks, schema conversion |
| Voice in and out | main.py, core/voice/, core/voicelock/, providers/engine_pipeline.py | [Speech turns](docs/VOICE_TURNS.md), gated capture and one playback queue |
| Speaker verification | `core/voicelock/` | The gate between the front end and the provider. Fails closed |
| Intelligence orchestration | `main.py` (`JarvisLive`), `core/prompt.txt` | Session, turn handling, tool dispatch |
| Tool registration | `core/action_loader.py`, `core/plugin_loader.py`, `core/tool_validation.py` | Discovery and argument validation |
| Desktop automation | `actions/`, `core/appidentity.py`, `core/installed_apps.py`, `core/screenview.py`, `core/desktop_session.py`, `core/permissions.py` | Native control, the foreground lock, approvals |
| Execution ledger | `core/execution.py` | Execution IDs, duplicate suppression, structured log |
| Web research | `core/research/` (router, providers, quality, live, export), `core/tasks/web.py`, `core/tasks/research.py` | Research levels, search, safe page reading, evidence, reports |
| Memory | `memory/` | Settings (`config_manager`), long-term facts, history |
| Background tasks | `core/tasks/`, `agents/*.md`, `core/routines/` | Agents, budgets, checkpoints, recovery after restart |
| Remote networking | `remote/` (`dashboard/` is legacy and frozen) | Phone companion |
| Security helpers | `core/outcome.py` (untrusted wrapping), `core/secretstore.py`, `core/confirm.py`, `core/features.py` | Trust boundaries, approvals, flags |
| GUI | `ui.py`, `gui/` | The only `QApplication`. Qt thread only |

**Research flow (LIVE):**

1. `web_search(mode=live)` calls `core/research/live.answer`.
2. `router.research_level` decides the level, and `quality.reformulate` writes the queries.
3. `providers.search` searches, with a cache, retries, a circuit breaker and de-duplication.
4. Results are ranked by credibility and relevance.
5. `tasks/web.fetch_document` reads the pages in parallel. It checks SSRF and the peer IP, honours robots.txt and caches pages.
6. Verbatim passages are taken and checked with `quote_support`. Dates come from `quality.published_date`, and `quality.contradictions` flags disagreements.
7. The result is the outcome header plus untrusted evidence.

DEEP research is the existing staged runner. It now adds a code-computed "Source assessment", and the engine exports DOCX and PDF.

**Tool call flow:**

1. `JarvisLive._execute_tool` calls `execution.begin`. A duplicate returns the first execution's result.
2. Otherwise `_dispatch_tool` runs: validation, then the action registry, `desktop_session.run` and `permissions.dispatch`.
3. `outcome.structured` normalises the result.
4. `execution.finish` writes the JSON log line.

**Typed and phone requests** pass through `main._user_parts`, which adds a `[RESEARCH POLICY]` note for LIVE and DEEP requests. The note is a separate, labelled part, and it only ever adds research.

Long work never runs on the Qt thread. Live research runs in the action executor, and deep research in task-engine workers. Neither creates Qt objects.

## Omnivision integration

The upstream checkout at 87ae1c6c50acbbee19020fe646b0f04512a70635 was compared with core/screenview.py. NEXUS retains its UIA traversal, physical DPI handling, self checks and screenact actuator. Folder windows are separated from the Windows shell even when they share a PID. Application verification uses visible foreground HWNDs, including explicit Store Calculator frame-child identity.

Voice, local Operator and authenticated Remote use the registered desktop_context action. The dispatcher resolves a pointer to a control before permission evaluation, strips private parameters and revalidates the target after approvals. The mission worker retains the owner context and checks deadlines and revocation. Visual data never enters the plan compiler. Native file read-back, browser checks and UIA invocation keep their domain-specific postconditions.

core/omnivision.py owns immutable foreground scenes, a bounded observation lock, generation invalidation and two transient observations. The image cache keys include frame bytes, app, geometry and region. core/omni_pixels.py uses OpenCV and local Windows OCR. core/omni_tools.py supplies read-only queries, grid extraction, public error topics and explicit image analysis. core/visual_repair.py joins the coding agent checkpoint convention to the existing test runner. gui/omnivision_page.py handles the Qt preview and badge independently from audio. Remote POST /api/screen/observe uses the existing session, capability, nonce, rate and revocation checks. No additional listener is opened.
