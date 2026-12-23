# CLAUDE.md — working on NEXUS

NEXUS (Neural Executive & Universal System) is a native Windows PyQt6 voice
assistant derived from Mark LVIII by FatihMakes (CC BY-NC 4.0). Start here:

1. `AGENTS.md`: the threading, tool, GUI and NEXUS-specific rules. They apply to you.
2. `ARCHITECTURE.md`: the module boundaries. `FEATURES.md` gives the status of every feature.
3. `UPSTREAM_TRACKING.md`: how NEXUS differs from Mark LVIII and how to import upstream changes.
4. `KNOWN_LIMITATIONS.md` and `BUGS.md`: what is known not to work.

Quick facts:

- Entry point: `main.py` (`JarvisLive`, an asyncio voice session on a worker thread). The GUI is
  `ui.py` plus `gui/`, with one `QApplication`. Launchers: `NEXUS_RUN.bat`, `NEXUS_REPAIR.bat`
  and `NEXUS_DEBUG.bat`, which call `tools/launcher/nexus_launcher.ps1` (venv `.venv-nexus`).
- Settings: `config/api_keys.json`, through `memory/config_manager.py` only. Feature flags are
  in `core/features.py`.
- Subsystems:
  - `core/voice/`: turn-based audio
  - `core/voicelock/`: owner-only voice
  - `remote/`: phone companion
  - `core/research/` plus `core/tasks/`: automatic and background research
  - `core/execution.py`: tool-call ledger
  - `actions/`: tools
- Tests: `python -X utf8 -m unittest tools.test_<suite>` with `QT_QPA_PLATFORM=offscreen`.
  The release list is in `RELEASE_CHECKLIST.md`. Benchmark: `tools/benchmark/run_benchmark.py`.
- Never commit or zip `config/api_keys.json`, `config/voicelock/`, `config/remote/`,
  `memory/*.json`, `memory/*.db` or tokens. `tools/make_release_zip.py` enforces this.
- Keep CRLF line endings. Never reintroduce gesture control. Never claim a result you did
  not verify. Mark every status PASS, FAIL, PARTIAL, UNTESTED or BLOCKED, with evidence.
