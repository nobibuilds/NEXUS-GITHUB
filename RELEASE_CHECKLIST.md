# Release checklist

Follow this for every NEXUS release. Versions use semantic versioning (`VERSION` file): MAJOR for breaking changes to settings or data, MINOR for new features, PATCH for fixes.

## 1. Before changing anything

- [ ] `git status` is clean. Create a checkpoint: `git tag pre-<version>`. If git is not used, zip the files you will change into `backup-before-<topic>-<date>\`.
- [ ] Read `UPSTREAM_TRACKING.md` if the release imports anything from Mark LVIII.

## 2. Automated checks (sandbox or PC)

Run each with `.venv-nexus\Scripts\python.exe -X utf8 -m unittest <name>`:

- [ ] `tools.test_conversation tools.test_foundation tools.test_agents_memory tools.test_productivity tools.test_phase8 tools.test_phase10 tools.test_acceptance tools.test_release`
- [ ] `tools.test_voice_turns tools.test_voice_playback tools.test_remote tools.test_voicelock`
- [ ] `tools.test_research tools.test_automation`
- [ ] `tools.test_desktop` (Windows: all should pass)
- [ ] `python -m providers._tests`: 99 passed
- [ ] GUI scripts: `python tools\smoke_baseline.py`, `tools\test_lifecycle.py`, `tools\test_command_center.py`, `tools\test_productivity_ui.py`, `tools\test_phase9.py`
- [ ] Benchmark, policy mode: `python tools\benchmark\run_benchmark.py --mode policy --split heldout`. The research level must not be lower than the previous release, and all 6 safeguards must pass.
- [ ] The GitHub Actions Windows CI (`.github/workflows/windows-ci.yml`) is green when the project is on GitHub.

## 3. On the Windows PC

- [ ] `NEXUS_REPAIR.bat`: dependencies OK and every self-test passes.
- [ ] `NEXUS_RUN.bat` from a folder whose path contains spaces. The window opens, and `logs\launcher.log` has no errors.
- [ ] Ask "what is the latest version of Python?". NEXUS searches without asking and names its sources.
- [ ] Ask "what is the capital of France?". It answers without searching.
- [ ] Say "research X for 5 minutes and make a report", then keep talking. The report appears as MD, DOCX and PDF.
- [ ] Open three apps by voice. Then say "minimise Spotify", "put Chrome on the second monitor", and "close Notepad" with unsaved text. Notepad's save prompt must appear, and NEXUS must report the close as unverified.
- [ ] Voice Lock Test tab: you are accepted and another person is rejected. Another person cannot interrupt a reply.
- [ ] Phone: pair it, send a command, view the screen, download a task report. Turn off Wi-Fi and back on, and check that the phone reconnects. Revoke the phone and check that it is refused.
- [ ] Restart NEXUS. Settings, memory, the Voice Lock profile and paired phones are kept.
- [ ] Quit NEXUS. Check Task Manager: no `python`/`pythonw` NEXUS process is left.
- [ ] Optional, uses quota: `run_benchmark.py --mode live --split heldout`. Record the results in `BENCHMARK_REPORT.md`.

## 4. Package

- [ ] Update `VERSION`, `packaging/windows/version.txt`, `packaging/windows/make_msi.py`, `CHANGELOG.md` and the status tables in `FEATURES.md` and `TEST_REPORT.md`.
- [ ] Restore CRLF line endings on files that had them. `MANUAL_TEST_GUIDE.md` stays LF.
- [ ] `python tools\make_release_zip.py NEXUS_FINAL.zip`. It refuses to pack keys, voice profiles, memory, tokens and certificates. Then check the listing: `NEXUS_RUN.bat` at the root, with no `.venv*`, `config\api_keys.json`, `memory\*.json`, `config\voicelock\`, `config\remote\` or `logs\`.

## 5. Rollback

- Git: `git checkout pre-<version> -- .`, then run `NEXUS_REPAIR.bat`.
- Without git: copy the files from `backup-before-<topic>-<date>\` back over the originals, then delete the new files listed in that release's `CHANGELOG.md` entry.
- Settings, memory, the Voice Lock profile and remote pairings live in `config\` and `memory\` and are never touched by an update. A rollback keeps them.
- Settings migrations: new settings are only added under `plugin_config.*`, with defaults in code (`core/features.py`, `core/research/providers.py`). An older version ignores keys it does not know.

Never replace a working installation with an untested build. Unzip the new version to a new folder, check it there, and only then copy it over.
