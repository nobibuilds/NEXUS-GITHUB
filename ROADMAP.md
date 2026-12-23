# NEXUS on Windows

## Launch and install

Double-click **NEXUS.cmd** to start the native PyQt6 application. It uses the project environment and sets the working directory itself. The native command center opens with NEXUS branding. Settings offers providers, audio devices, themes and attribution.

For a clean installation, open PowerShell in the project folder and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-NEXUS.ps1
.\NEXUS.cmd
```

The execution policy argument applies to this installer process. Python 3.12 x64 was verified. To select a specific installation, pass `-Python "C:\path\to\python.exe"`. The script creates or reuses `.venv-nexus`, installs the Windows requirements, and runs pip check. Add `-Browsers` to install the optional Chromium and Firefox automation binaries. Existing profiles are read from the project config directory. Close the older running application before opening the updated launcher for normal use.

## Phase boundaries

| Phase | Deliverable | State |
| --- | --- | --- |
| 1 | Source inventory, native launch, regression checks, security and stability fixes | Audited on Windows 10. Remaining acceptance gaps are in TEST_REPORT.md and BUGS.md. |
| 2 | NEXUS identity and native desktop UI | Implemented and verified on Windows 10 |
| 3 | Intelligence, providers and voice | Implemented on Windows 10. Gemini Live and native wake recognition exercised. Hosted OpenAI, local Ollama and room acoustics need live acceptance. |
| 4 | Desktop automation and vision | Implemented on Windows. See Phase 4 verification in TEST_REPORT.md. |
| 5 | Legacy camera input | Retired in 6.5 |
| 6 | Personal memory and agent roles | Implemented |
| 6.5 | NEXUS Vision | Native preview, screenshot review, local detection and visual questions implemented. See TEST_REPORT.md for device limits. |
| 7 | Proactive productivity | Implemented. Local scheduling, tray operation and reports tested on Windows. Live Google authorization remains account-dependent. |
| 8 | Desktop workflows, UI Automation, project inspection, approvals and agent dependencies | Implemented with local and Windows fixture tests. Live provider and third-party application coverage remains partial. |
| 9 | Native cinematic shell, nine destinations, audio cues, streaming transcript and reactor | Implemented and exercised with Windows and isolated fixtures |
| Future | Windows executable, installer and shortcuts | Planned |

The baseline is FatihMakes Mark LVIII, under the existing LICENSE and model-specific notices. The pre-audit Git branch is phase1-before-audit-5924ee1. Runtime data and credentials are outside the checkpoints.

## After 1.1.0 (December 2026)

| Priority | Item | Why |
|---|---|---|
| 1 | Run `RELEASE_CHECKLIST.md` section 3 on the PC, and the live benchmark | Every 1.1.0 feature still needs real-hardware evidence |
| 2 | Fix the held-out router gaps through **new dev cases**: weather and forecast cues, "GPU usage kitna hai", goodbye variants, "shortcut to open" | `BENCHMARK_REPORT.md` |
| 3 | Split `main.py`: move tool dispatch into `core/dispatch.py` and the remote hooks into `remote/bridge.py` | Maintainability |
| 4 | Retire the legacy `dashboard/` once NEXUS Remote is verified on a phone | Duplicate implementation |
| 5 | Optional WebRTC screen streaming for mobile data | Lower bandwidth than JPEG |
| 6 | Per-site research allow and deny lists in settings | Owner control |
