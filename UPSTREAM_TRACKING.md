# Upstream tracking: Mark LVIII

NEXUS was built on **Mark LVIII** by FatihMakes. This file records what was taken
from upstream, what NEXUS changed, and how to review future upstream releases.

| Item | Value |
|---|---|
| Repository | https://github.com/FatihMakes/Mark-LVIII.git |
| Commit inspected | `87ae1c6c50acbbee19020fe646b0f04512a70635` (2026-12-05, "Update LICENSE") |
| Last code upload upstream | `b263913` and `ebbe4cc` (2026-12-05) |
| Inspected on | 2026-12-15, for NEXUS 1.1.0 |
| Licence | CC BY-NC 4.0 (see `LICENSE`). Non-commercial use only. Attribution: "Derived from MARK 58 by FatihMakes". Keep `LICENSE` and the model `NOTICE.md` files. |
| Academy plugins | Paid and not public. Not obtained and not used. NEXUS loads plugins in the same format, but ships none. |

## How NEXUS relates to upstream (measured, not assumed)

We cloned the commit above and compared all 152 upstream files with NEXUS. Line endings were ignored (NEXUS uses CRLF).

- NEXUS is closest to upstream's **latest** release. 66 of the 138 shared source files are byte-identical to `b263913`. No older upstream commit matches more files.
- The other 72 shared files differ. For each of them we took the lines that upstream's most recent change to that file added, and looked for them in NEXUS. Most files contain all of them. The remaining differences are NEXUS's own edits: rebranding, hardening, and removed features.
- Missing files: upstream `models/hands/` (hand and palm models). These were removed on purpose, because hand gesture control stays out of NEXUS.

### Functionality NEXUS inherited from upstream (kept)

- Staged research runner. `core/tasks/research.py` runs plan, investigate, review, write and verify. Quotes are checked in code, and the runner numbers the citations.
- Page reader: `core/tasks/web.py`, with SSRF refusal of private addresses and redirect re-checks.
- Background task engine and agent profiles (`core/tasks/`, `agents/*.md`).
- The outcome contract: `core/outcome.py`, with done, unverified, failed, ask and started.
- App identity and installed-app discovery: `core/appidentity.py`, `core/installed_apps.py`. These cover the Start Menu, registry, Store apps, PATH and running processes, plus spelling and language variants.
- Window control by app name, with read-back: `actions/window_control.py`.
- Tool-selection fixes from upstream's bench. "Thanks, that's all" no longer quits. Greetings are not saved as memories. "Close Steam" is no longer sent to the game updater.
- Platform helpers: `core/platform_support.py`, `core/paths.py`, `core/secretstore.py`, `core/lazyimport.py`.

### Functionality NEXUS improved (before this release)

- Turn-based voice with manual stop (core/voice/).
- Voice Lock, owner-only speaker verification (`core/voicelock/`).
- NEXUS Remote, a paired PWA phone companion (`remote/`). Upstream's `dashboard/` is kept beside it.
- Hardening:
  - `send_message` no longer types blindly into windows.
  - DPAPI-protected keys.
  - Stricter task store validation (`core/tasks/store.py`).
  - Task dependencies, pause and resume (`core/tasks/engine.py`).
  - Untrusted-content wrapping in more places.
  - `outcome.structured()` for legacy tools.
  - Read-only file tools for agents.
- More agent roles: coding, desktop, files, productivity, projects, system.
- Native command-center GUI, productivity planner, launcher and packaging.

### Functionality NEXUS deliberately removed or changed

| Upstream | NEXUS | Reason |
|---|---|---|
| Hand and finger gesture control, `models/hands/` | Removed | Owner decision. Do not reintroduce. |
| `send_message` pasting into chat windows | Needs a verified driver and confirmation | Blind keystrokes could type into the wrong window |
| Reminder mirroring to the upstream cloud agent | Not used | NEXUS has no upstream cloud account |
| `llm_openai` salvages arguments from malformed tool-call JSON, and treats an empty string as `{}` | NEXUS rejects both, and only unwraps a code-fenced JSON object | NEXUS guarantees that a garbled call never becomes an action (`tools/test_conversation.py`) |
| `JARVIS` branding | `NEXUS` | Product identity |

### Functionality NEXUS accidentally broke

None was found in this audit. The comparison found no upstream fix from the latest release that is missing from NEXUS by mistake. Pre-existing local failures, such as the `test_phase9` offscreen hang, are listed in `BUGS.md`.

### Duplicate implementations

- `dashboard/server.py` (upstream phone dashboard) and `remote/` (NEXUS Remote). Both are kept, because users rely on the old REMOTE CONTROL button. NEXUS Remote is the one being developed. The dashboard is frozen. See `ROADMAP.md` for its retirement.
- Closing one app: `computer_control close_app` and `window_control close`. Both call the same function (`computer_control._close_app`), so there is one implementation with two entry points.

### Architectural weaknesses (open)

- `main.py` is about 4,100 lines. Tool dispatch, the session, audio and remote hooks all live in one class.
- `gui/window.py` is about 3,400 lines.
- `core/tasks` imports through package initialisers. This creates cycles that work but are fragile.

### Security and performance differences

See `SECURITY_REPORT.md` and `PERFORMANCE_REPORT.md`.

## Changes in NEXUS 1.1.0 that touch upstream-derived files

| File | Change |
|---|---|
| `core/tasks/web.py` | Checks the peer IP after connecting (DNS rebinding), refuses URLs with credentials, allows only web ports, blocks the CGNAT/Tailscale range, honours robots.txt, adds a page cache and records the publication date |
| `core/tasks/research.py` | Saves source dates and adds a "Source assessment" section (credibility, freshness, disagreements computed in code) |
| `core/tasks/tools.py` | `search_web` uses the multi-provider search with a cache and annotates credibility |
| `core/tasks/engine.py` | Exports reports to DOCX and PDF, each read back |
| `actions/web_search.py` | New default mode `live` reads the original pages. Behind a feature flag |
| `actions/window_control.py` | Adds `close` and `restart` actions |
| `providers/llm_openai.py` | Adopts upstream's tolerant parsing for code-fenced JSON only |
| `core/prompt.txt` | Adds a `[RESEARCH]` policy: QUICK, LIVE or DEEP, and never ask permission to search |

New NEXUS-only modules:

- `core/research/`: router, providers, quality, live, export
- `core/execution.py`
- `core/features.py`
- `tools/benchmark/`
- `tools/test_research.py`, `tools/test_automation.py`

## Process for reviewing a future upstream release

1. `git clone https://github.com/FatihMakes/Mark-LVIII.git upstream && cd upstream && git log --oneline | head`
2. Record the new commit hash in this file.
3. For each upstream commit since the one recorded here, run `git show --stat <commit>` and read the files it touched.
4. For each touched file that NEXUS also has, compare upstream's change with the NEXUS file, ignoring CR at line ends. Take an improvement only if:
   - it does not undo a NEXUS hardening listed above;
   - it does not reintroduce gesture control;
   - it needs no Academy-only plugin;
   - its licence is compatible.
5. Port the improvement by hand, keep CRLF line endings, and add a row to the 1.1.0-style table above.
6. Run `NEXUS_REPAIR.bat`, which runs the self-tests, then `python -X utf8 tools/benchmark/run_benchmark.py --mode policy --split dev`. Never tune against `--split heldout`.
7. Release as described in `RELEASE_CHECKLIST.md`.

Never merge upstream wholesale. Its files carry JARVIS branding, its own cloud hooks, and gesture code that NEXUS removed.
