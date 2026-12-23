# 1.1.0 issue register · 2026-12-15

| Finding | Status |
|---|---|
| A live model that repeated the same tool call could act twice (two windows, a failed second move reported as the outcome) | Fixed: execution ledger (`core/execution.py`), test `DispatchIntegrationTests` |
| Page reader could be steered to a private address by DNS rebinding; URLs with credentials and arbitrary ports were accepted | Fixed in `core/tasks/web.py`, tests `WebGuardTests` |
| Closing one named app needed an extra confirmation dialog for a routine, explicitly requested action | Changed: polite close without a dialog. `close_others` still confirms |
| `web_search` default answered from search-engine summaries, never from the pages themselves | Changed: `live` mode reads the original pages, with a fallback that is reported as unverified |
| Router held-out misses (weather cue, "GPU usage kitna hai", two goodbye phrasings, "shortcut to open", "my birthday is") | Open. See `BENCHMARK_REPORT.md` |
| `tools/test_phase9.py` hangs under offscreen Qt on Linux | Open, pre-existing (not a 1.1.0 regression; same on the untouched baseline) |
| `tools/test_desktop.py`: 2 errors on Linux (no `pyautogui`, OpenCV without HOG) | Open, pre-existing, Linux-only |

# 1.0.2 Windows evaluation · 2026-12-13

[Current issues and release checklist](docs/RELEASE.md) · [Observed checks](docs/EVIDENCE.md)

- Automatic Epic updates remain unsupported. Launcher handoff requires a person to complete the update.
- Windows declined one of three attempts to bring the test window to the foreground. The tool reported the refusal. Verify the active target before input.
- Weather failed certificate verification and search timed out. No online results were substituted. Temperature was unavailable. External FFmpeg was available on this host only.
- This revision fixed common spreadsheet processing without pandas, invalid media success reports, undo conflicts, concurrent topic changes, damaged-store writes and stale flight requests. The release register lists unverified integrations and host limitations.

# 1.0.1 Windows evaluation · 2026-12-13

The [release register](docs/RELEASE.md) records resolved issues and open acceptance gates. Automatic Epic updates remain unsupported. Temperature reporting was unavailable on this host. The [feature matrix](docs/VERIFICATION.md) records 30 PASS, 35 PARTIAL, 9 UNTESTED, 7 BLOCKED and 1 FAIL. Full release acceptance remains open.

# Phase 10 issue register · 2026-12-13

| Finding | Resolution and evidence |
| --- | --- |
| Provider keys persisted as readable strings on Windows | Config manager protects recognized credential fields with user-scoped DPAPI and verifies new ciphertext. Legacy settings migrate on normal startup. Failed encryption or an unreadable value blocks saving. Tested with disposable keys including a provider ID change. |
| Wake detector failure could enable normal listening | Wake mode stays asleep. Manual wake remains available. Mic input is gated at queue and send, and mute closes the local stream. |
| Paired sessions could outlive revocation | The dashboard checks current session validity for commands, audio and broadcasts, closes revoked sockets and rechecks buffered input before sending. LAN service waits for Remote Control. |
| Blind messaging could type into an unrelated window | Removed blind keystroke delivery. The send tool requires a verified WhatsApp driver and confirmation. No compatible driver is bundled here. Other messaging platforms require manual sending. |
| Screen debug could persist a screenshot and replace code with a partial example | Uses memory only and checks screen sharing again before calling a provider. Analysis cannot edit code. Explicit edits use a verified temporary write and atomic replacement. Process exit codes determine execution results. |
| Browser sessions leaked event loops and could continue after timeout | Startup errors propagate. Timeouts cancel pending work. Close stops and joins the worker. Screenshot saving requires a new PNG under the allowed root and a live screen grant. |
| Camera and scheduler cleanup could fail | Probes release hardware on exceptions, missing cameras are not cached, preview queueing is bounded and both scheduler loops have bounded joins. The first-run exit race was reproduced and retested. |
| Corrupt persistence could crash polling or be replaced | Invalid task records remain on disk and are skipped with diagnostics. A damaged routines file prevents scheduler startup and is preserved. Restore from a valid copy before restarting. SQLite history errors are reported to the user. |
| Foreground detection had two implementations | Removed the overriding duplicate. Native Windows accessibility and window tests passed. |

## Open limitations

- A standard Windows launch migrates the active settings. QA used disposable profiles. Old copies, recovery files, other operating systems, arbitrary plugin fields, remote service secrets and exported history fall outside this migration. DPAPI depends on the Windows account. Diagnostic redaction is best effort. Never publish settings or assume all logs are anonymous.
- Third-party plugins and approved project tests run with the user's privileges. Prompt boundaries and permission checks reduce risk. They cannot guarantee that every model ignores hostile content. Stopping an operation cannot reverse completed external effects or reliably terminate all descendants of third-party programs.
- Scheduler shutdown is bounded. A blocked third-party call can outlive that wait. The existing final process exit remains a fallback. Short measurements do not establish leak freedom or a startup speedup.
- The optional remote dashboard starts on request. Real phone pairing, firewall prompts, network loss during a live session, physical sensor failures, real cloud quota recovery and long-duration operation still require field validation. Missing mandatory dependencies require repairing the environment with Install-NEXUS.ps1.

# Phase 1 issue register

| Finding | Resolution or current limitation |
| --- | --- |
| Git considered credentials, certificate keys and OAuth tokens eligible for commit | Fixed invalid inline comments in ignore patterns and added settings recovery files, task data and reports. Verified representative paths with git check-ignore. |
| Non-object settings crashed GUI readers and could be overwritten during recovery | The GUI uses the config reader. Invalid data is preserved before a successful replacement. Read/backup failures propagate to the writer. |
| Worker threads accessed GUI state directly | Setup readiness uses an event. Mute requests and phone connection notifications use Qt signals. |
| Repeated camera starts could open competing capture workers or retain the device after an exception | Serialized capture ownership, per-stream cancellation, release in finally, and stop on Qt shutdown. Hardware timing remains unverified. |
| Voice transcript accumulated indefinitely | Retained the latest 40 turns, matching the existing summary input limit. |
| Concurrent memory updates could overwrite one another or leave partial JSON | Serialized the full read/modify/write transaction and atomically replaced the file. Session contents are omitted from the summary success log. Locks are per process. |
| Task IDs and checkpoint keys could influence filesystem paths. Failed writes could leave phantom task state | Validated path components and stored IDs, constrained task output destinations, and committed state in memory after the disk write succeeds. |
| Lock overlay tried to import an absent phrase learner and could raise again while formatting missing fields | Used the shipped English phrase behavior and returned the source text on a formatting error. |
| Sensitive actions could run immediately or displace another confirmation | Script execution and outgoing text messages now require the on-screen gate. An active confirmation keeps its place. Headless requests fail closed. |
| Insecure dashboard default, silent downgrade, upload filename collisions and incomplete cleanup | Defaulted to HTTPS and stop on certificate setup failure. Explicit legacy HTTP remains available. Uploads claim unique filenames exclusively. Downloads validate their containing directory. Redirector lifetime follows the dashboard. |
| XML dispatched to the JSON parser, TAR extraction relied on interpreter defaults, and the PDF fallback used an obsolete library | Added XML dispatch, filtered TAR extraction, checked archive destinations and used maintained pypdf. |
| Known advisories in the installed imaging, crypto and legacy PDF packages | Updated requirements and rebuilt the environment. The repeat OSV check returned no matches for its 103 installed package/version pairs. |
| Windows subprocess wrapper discarded startup information and rejected positional arguments | Preserved the standard Popen signature and caller options while applying the Windows no-console flag. |
| Windows launcher could select the wrong interpreter and upstream setup depended on its invocation directory | Added a checked, project-local PowerShell install path. setup.py locates requirements beside itself. |
| Standalone cloud manifest omitted weather dependencies and required two unshipped Telegram files | Included weather dependencies and made Telegram optional as a pair. Verified the packaged import check in an isolated directory. |
| Provider panel self-test previously wrote to live configuration | Temporary settings isolate the test. |

## Remaining limitations

- Superseded by Phase 10 for recognized Windows settings credentials. See current limitations above.
- The task web reader checks resolved addresses and redirects. Its own source documents a DNS resolution race. Remote-content isolation and a uniform permission policy across all automation paths still require review.
- Third-party plugins execute trusted Python code with desktop privileges. Dependencies for Academy features do not supply the missing plugin implementations.
- Superseded by Phase 10. Blind message delivery was removed.
- Long-running hardware, physical multi-monitor behavior, remote phone pairing, live providers, real game clients and Windows 11 remain acceptance gaps. No long-duration leak or load certification was performed.


## Phase 2 acceptance boundaries

Native Qt layout, window modes, input routing and renderer states passed on Windows 10. Live acoustic synchronization, a paired phone, physical cameras, mixed-DPI monitor moves, screen-reader navigation and Windows 11 require separate acceptance. The optional legacy wake-word detector still recognizes its trained phrase, “Hey Jarvis”. Its phrase is retained in the associated instructions. Personal assistant names and existing profile data remain compatible.

## Phase 3 fixes and acceptance gaps

Fixed mute bypass during wake detection, disabled acoustic interruption, lost push-to-talk endings, silent tool argument repair, empty handler success replies, unbounded retained pipeline history and provider probes blocking Qt. The Windows recognizer now listens for “Hey Nexus”. A missing default audio device can be retried independently of the text session.

The current profile has no OpenAI credential. The default Ollama server was unreachable. Windows recognition was exercised with synthetic speech. False wakes in a noisy room, Urdu speech accuracy, hot-unplug handling on varied hardware and prolonged sessions still need field testing. Legacy handlers vary in the evidence they return. Each external action still needs its own independent read-back to establish completion.
