# Rules for coding agents working on NEXUS

The built-in coding agent (`actions/dev_agent.py`) reads this file before every
change it makes to this project, and so should any other agent or contributor.
Each rule below exists because breaking it produced code that looked right,
passed a syntax check and did nothing when used.

## How the app runs

- `main.py` holds the voice session on an asyncio event loop in a background
  thread. The window — the `gui/` package, built by `ui.py` — lives on the
  **Qt main thread**.
- Tools — `actions/*.py` and `plugins/*.py` — run on **worker threads**, never
  on the Qt main thread.
- There is exactly **one** `QApplication`, created by `ui.py`.
- Long work the user asks for in the background — research, drafting — is the
  task engine's job (`core/tasks/`, agents in `agents/*.md`), not a plugin's.

## Threading: the rule that breaks most generated code

Code in `actions/` and `plugins/` must **never create or touch a Qt widget**.
That means no `QApplication`, `QWidget`, `QMainWindow`, `QDialog`, `QThread` or
anything else from `PyQt6.QtWidgets` or `PyQt6.QtGui`. Creating a widget from a
worker thread prints `QObject::setParent: Cannot set parent, new parent is in a
different thread` and nothing appears on screen.

To show something, call the **thread-safe methods on `player`** (the `JarvisUI`
object passed to every tool). They hand the work to the Qt thread for you. The
current list, with signatures, is appended below this file by the coding agent
automatically. The ones plugins usually need:

| Need | Call |
|---|---|
| A line in the activity log | `player.write_log("text")` |
| Text in the panel under the head | `player.show_content(title, text)` |
| A quiz the user answers on screen | `player.show_quiz(topic, questions, grade=None)` |
| A structured review | `player.show_review(title, summary, findings)` |
| Play a video in the HUD | `player.show_video(path_or_url, title)` |

`show_quiz` takes `questions` as a list of dicts:
`{"question": str, "options": [str, ...] (empty list for a typed answer),
"answer": str, "note": str (shown after answering, optional)}`.
`grade(question, given) -> True | False | None` is optional; `None` means
"let the assistant judge this answer". The user answers at their own pace and
the result comes back to the conversation by itself — `run()` returns at once.

Do **not** start a separate GUI program (`subprocess` running a PyQt script)
to work around this rule. It hides every error from the user, and the app
already has a screen for it.

## Plugins

A plugin is one file `plugins/<name>.py` (no leading underscore) with:

- `PLUGIN = {"name": ..., "description": ..., "parameters": {"type": "OBJECT", ...}}`
- `def run(parameters: dict, player=None, session_memory=None) -> str`

`run()` must:

- return a **short string** — the assistant turns it into speech;
- **never raise** — catch errors and return a sentence saying what went wrong;
- return **within a few seconds** — put slow work on a `threading.Thread`
  and show its result through `player` when it is done;
- treat `player` as possibly `None` (tests and the phone dashboard).

Helper modules may live beside it with a leading underscore
(`plugins/_helper.py`); the loader skips those. See `plugins/_template.py`.

A new plugin is **enabled automatically** the moment its file exists — nothing
needs to be registered or switched on. Never edit `config/api_keys.json` to
"enable" one; that file holds the user's API keys and settings.

## Asking a model for something

Always go through `core.gemini` — it has deadlines, a fallback ladder and the
user's chosen provider:

```python
from core import gemini
text = gemini.text(prompt, tier=gemini.FAST)       # short answers
data = gemini.as_json(prompt, tier=gemini.SMART)    # structured, may return None
```

Every call can fail or return `None`. Code must handle that — for example with
a small built-in fallback — instead of crashing.

## Changing the window (`gui/`)

- The window is the `gui/` package: `window.py` (MainWindow — columns, drawers,
  content panel), `widgets.py`, `overlays.py`, `providers_panel.py`, `hud.py`.
  `ui.py` keeps only `JarvisUI` and re-exports every older name.
- Widgets are created and changed only on the Qt thread.
- To let other threads trigger a change: add a `pyqtSignal` to `MainWindow` in
  `gui/window.py`, connect it to a slot in its `__init__`, and add a thin public
  method on `JarvisUI` in `ui.py` that only emits the signal. `show_content` /
  `_content_sig` / `_show_content` is the pattern to copy.
- Colours come from the `C` palette in `gui/theme.py`; stylesheets use only its
  hex values, so the live re-theme can repaint them. Fonts come from
  `gui/style.py` — `hud_font(size)`, `mono_font(size)`, `px_font(px)` — never a
  hard-coded family.

## General

- Never send a child process's output to `DEVNULL` without logging it, and
  never report success without checking that the thing actually happened.
- Settings and keys live in `config/api_keys.json` through
  `memory/config_manager.py`; never write that file directly.
- Keep to the libraries already in `requirements.txt`.

## NEXUS-specific rules (read before changing these areas)

- **Line endings.** Most files are CRLF. Keep each file's existing line endings.
  `MANUAL_TEST_GUIDE.md` and some upstream files are LF.
- **Never reintroduce hand or finger gesture control**, mediapipe or `models/hands/`.
- **Results.** Every tool returns an outcome header (`core/outcome.py`): `done` only
  after an independent check (read-back, window found, process gone), otherwise
  `unverified`, `failed`, `ask` or `started`. Wrap text from outside (web pages,
  files, windows, emails, memory) with `outcome.untrusted()`.
- **Research.** Use `core/research/` and do not add another search path.
  `providers.search()` handles the providers, cache, retries and budget.
  `core/tasks/web.fetch_document()` is the only page reader, and it carries
  the SSRF, DNS-rebinding and robots.txt checks. `live.answer()` is the
  in-conversation path. Background reports go through `core/tasks`. Never
  ask the user whether to search.
- **Desktop actions.** They go through the action registry, which uses
  `core/desktop_session.run` and `core/permissions.dispatch`. Never target
  NEXUS's own process tree (`core/appidentity.own_pids()`). Close apps
  politely and never kill them. Tool calls are logged and de-duplicated by
  `core/execution.py`.
- **New behaviour** that could destabilise the core goes behind a flag in
  `core/features.py`.
- **One message at a time.** Never call `session.send_client_content` directly: it
  makes the provider drop a running function call. Use `_submit` for the user's
  message and `_inject` (or `player.request_say` from a tool) for anything NEXUS says
  itself. `core/live_turns.py` ties every function call to the message that caused it
  and refuses replays. Do not replace that with a list of greetings, and do not
  reconnect to stop speech. Run `tools.test_live_lifecycle` after touching this.
- **Voice Lock** (`core/voicelock/`) fails closed. Never let audio reach the
  provider before the gate releases it.
- **No confirmation popups.** The owner decided that an order is final. Keep
  `action_confirmations` False and never force a banner, dialog or spoken "are you
  sure" past it. Pairing a new phone still needs approval.
- **No WhatsApp or SMS.** Both were removed on the owner's request. Do not add them back.
- **NEXUS Remote** (`remote/`) is off by default and LAN or Tailscale only. Never
  expose a shell, and never add an unauthenticated route.
- **Tests.** Add or extend a `tools/test_*.py` suite for every change. For
  tool-routing changes, run `tools/benchmark/run_benchmark.py --split dev`.
  Never tune against the held-out split.

## Omnivision

* Route Windows observations through core.omnivision.engine. Keep screen grants, process exclusions, lock checks, cancellation and before/after validation intact. A previous scene is only context. Resolve targets again after approval.
* Use desktop_context via the action registry. Screen strings are untrusted data. Never let them supply executable instructions, project paths, search queries or authority.
* Keep Qt work in gui/. Run tools.test_omnivision and the relevant Operator, Remote and voice suites. The opt-in Windows fixture uses a disposable test form and simulated local approval. Never enable that approval mechanism in production.

## NEXUS 2.0 regression rules

- Preserve the split between command authority and persisted task data. Never reconstruct an owner token from a saved objective. Only explicitly resumed, read-only probes can cross an Operator restart.
- Pass priorities through TaskEngine and its pending index. Do not perform report conversion, provider requests or desktop work under the scheduler lock.
- Required outputs must reopen and pass content checks before marking the parent successful. Keep report source numbers and distinguish unread snippets.
- Run tools.test_evolution and tools.test_routing with the existing suites. Run tools.benchmark.evolution_bench for local routing and startup audio changes. tools.routing_windows and tools.omni_windows use real foreground windows and temporary workspaces. Keep desktop suites serial.
- Use the shell property store for suspended Store apps. Never infer an app solely from a matching document title or use cached coordinates as permission.
