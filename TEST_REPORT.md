# Voice turn regression report

## Windows and live services

| Check | Observed result |
| --- | --- |
| Gemini Live | Windows speech synthesis supplied two spoken arithmetic questions in one session. The app received the correct answers 4 and 9, played the responses and reopened input after each. The test used a restricted arithmetic prompt, synthetic PCM, no tools and an in-memory transcript fixture. |
| Laptop audio | The real Windows input stream and output stream ran for two replies synthesized locally. Both delivered 30,225 of 30,225 PCM samples. Zero input frames reached the processing observer during the replies. First input after queue drain took 187 and 172 ms including output latency and room settling time. No microphone recordings were stored or uploaded. |
| Speaker stress | Silent Windows output with synthetic load had 0 underflows in 127 callbacks with Hyperdrive off and 0 in 129 with it on. The device reported 100 ms output latency. |
| Owner Voice Lock | The installed verifier accepted 12 of 12 retained enrollment clips with median compute time of 290 ms and rejected one system-generated non-owner sample. This is an enrollment replay check. Live owner speech, room noise, and independent speaker accuracy remain unverified. |
| One-click startup | NEXUS_RUN.bat returned 0 in an isolated extracted workspace with spaces in the path. The launcher validated the Voice Lock model. A Qt test timer observed an enabled visible MainWindow and closed the test instance. It used the installed dependency packages and empty settings. |
| Desktop regression | All 13 Windows and integration scripts exited successfully. Real Calculator, Chrome, Notepad, screen targeting and Excel fixtures ran. The first public search returned no usable links after a DNS failure. Retesting returned five links. |
| Phone | Chrome mobile emulation against the authenticated loopback demo passed, including 11 fake microphone frames, streamed replies, reconnect and revocation. The test logged local certificate, unauthorized request and COM teardown warnings. No physical Android audio test. |

## Automated isolation

The unit run and targeted reruns covered 484 cases across 28 suites. **480 passed and 4 were skipped.** Skips covered an independent speaker dataset, symlink support and two POSIX-specific remote CLI fixtures. The separate provider suite passed 99 checks. Development routing classified all 96 cases correctly.

The pipeline fixture passed three complete commands through capture, recognition, model, speech synthesis, output and automatic return to listening. It used simulated providers and a fake audio device while a concurrent task advanced. Fault cases included failed recognition, stalled responses, manual stop, stale frames, failed speaker opening and device shutdown. The tests exercise both normal and fallback Gemini activity policy.

A phone verification fixture omitted its speech flag. A background sampler could miss the instant between consecutive turns, and a fixed polling loop could end before the output delay elapsed. After correcting the fixture and waiting for the LISTENING event, the three-command test passed ten consecutive runs. All 36 voice, playback and conversation tests passed together in the final targeted run.

These checks do not establish every provider combination, uninterrupted long sessions, human-perceived speech quality, or perfect room feedback rejection. Earlier reports below describe prior releases.

---

# Windows accessibility, playback and device retest, 21 December 2026

The targeted regression run passed 275 tests with four skips. A subsequent run passed all 11 mission scheduler tests, including the additional serial voice dispatch check. The four skips were the external voice corpus, symlinks and two POSIX CLI fixtures. Compilation, dependency checks, startup, Qt shutdown, command center, synthetic wake word and 15 local routing checks passed.

- With Python fault tracing on, the Windows Omnivision fixture previously reported five 0x8001010d exceptions. Two final runs plus the Windows routing and native input fixtures completed with zero traced exceptions or warnings. The tests covered secure-field checks, moving controls, overlay alignment, OCR, Excel output, code repair and cancellation.
- The physical camera delivered a frame through the Vision page. The sharing guard blocked external analysis and the camera worker stopped. Use python -m tools.test_vision --webcam to run independently of the foreground screen fixture.
- A local test process loaded the encrypted owner profile with anti-spoofing enabled. All 12 retained enrollment samples matched and a synthesized Windows voice was rejected. Four temporary profiles each used nine recordings and tested the other three. All 12 held-out decisions matched. These samples came from enrollment and cannot establish live microphone accuracy or population-wide false accept rates. No profile was replaced.
- Tailscale initially reported NoState. Starting the existing tray client restored the laptop connection. The private HTTPS endpoint served the pairing page in Pixel 5 emulation and denied unauthenticated state access with HTTP 401. Both checks succeeded again at the HTTP level after restart. The Android peer was offline with zero ping replies. No physical phone session was verified.

# Windows launch and live sign-in verification, 21 December 2026

Ran all 39 test entry points. Counting each unit suite once with its latest rerun, 493 passed and 4 skipped across 28 suites. The 11 standalone checks passed after retries. The provider self-test reported 99 passes. All 96 development routing cases matched. Compilation and dependency checks passed.

## Real runs

- Fixed a startup failure when Windows PowerShell could not resolve Get-FileHash. The launcher computes the same requirements stamp through .NET. NEXUS_RUN.bat exited successfully and the Command Center appeared.
- Submitted the Roman Urdu LMS request through the running Operator page. The mission verified the university dashboard and signed-in account in Chrome, reached 100% and recorded one verified step with no recovery. This was typed input.
- Fixed an intermittent access violation during UI Automation object release across short-lived threads. Initialized the shared accessibility client in a process-lifetime multithreaded COM apartment. Real text entry, readback, button invocation and targeted mouse and keyboard tests passed on rerun.
- Calculator highlighting, arithmetic, window actions, Chrome navigation, Notepad readback and Unicode Save As passed. Omnivision verified a real overlay, a moved target, table export, code repair and privacy exclusions. Focus changes interrupted some early runs. The final serial routing and Omnivision runs passed. Fault tracing still showed handled COM exceptions (0x8001010d) during preview.
- Live research produced a seven-slide PowerPoint and matching Word notes in an isolated test directory in 22.7 seconds. Verified both files and the open presentation. Public search returned five links on retry after a DNS failure. Weather passed with an estimated time zone.

## Limits

Four skipped cases cover two POSIX-only Tailscale stubs, Windows symlink creation and an unavailable external speaker dataset. Remote checks used fixtures, with no physical phone session. Camera input was simulated. Local Windows speech synthesis and wake-word detection passed. No live owner speech was tested.
Two silent Windows playback stress runs measured 0 and 0 underflows with Hyperdrive enabled, and 13 and 10 disabled. Synthetic OCR matched 35 of 36 labels. These measurements do not establish uninterrupted live voice or perfect recognition.

# Shared Hyperdrive regression, Windows, 21 December 2026

All 39 current tools/test_*.py entry points ran in separate processes. Across 28 unittest suites, 487 tests passed and 4 skipped. Counts use each suite's latest result, including targeted reruns. The skips concern the missing external voice dataset, Windows symlink support and two POSIX-only Tailscale fixtures. The other 11 entry points passed as standalone checks. The separate provider self-test reported 99 passes. Dependency validation found no broken requirements.

## Failures reproduced and retested

- Real Calculator highlight failed because the first visible application window had no usable display yet. A later observation of that same window showed CalculatorResults. The adapter now resolves a fresh tree until the expected controls appear, checks focus and cancellation on each attempt, and fails after a bounded wait. The real routing rerun verified highlight, arithmetic and window changes.
- The isolated cloud import failed because its source manifest omitted the shared scheduler. Added the scheduler and feature definitions, then passed the isolation test.
- The replaced-session test exposed inspection of a stale tool batch before the session check. Moved the check ahead of grouping and rechecked after asynchronous catalog loading.
- The public weather check failed certificate verification with the previous Python transport. Verified HTTPS through Requests succeeded. Public search initially failed during a provider DNS timeout and later returned five titled links. Provider availability remains external. The optional geographic time-zone module was unavailable, so weather used the existing longitude estimate.
- Added coverage for slow avatar processing, queued speech after provider completion, interrupted generations, exact echo-reference interpolation, concurrent research ordering, cancellation, phase barriers, scheduling cleanup, disabled Hyperdrive, live tool batches, and generic Word, PDF and PowerPoint readback.

## Coverage and limits

The Windows runs exercised real native application launch, window control, keyboard and mouse interaction on disposable targets, Notepad native and GUI-only Save As, Unicode filenames, temporary Chrome navigation, Omnivision UIA/OCR, overlay position, a moving window, Excel table export, a disposable code repair with tests, and privacy exclusions. Omnivision's test-only approval was confined to the fixture. Qt startup, navigation, tray and lifecycle checks passed. Windows SAPI synthesis and wake-word recognition passed.

The original research briefing was rerun with a substitute Desktop folder, real public sources, live model requests and installed Office. A separate generic agent test used a simulated model and real output files. See BENCHMARK_REPORT.md for measured voice results. The hardware test sent silence to the default speaker. It did not test a live owner conversation, a physical Android device, external message delivery, purchases, privileged changes or every possible provider configuration. Passing available tests is not proof that the application has no remaining defects.

# Hyperdrive verification, 21 December 2026

Across 27 suites in the development run and targeted reruns, 476 passed and four skipped, counting each case once. The existing four environment-specific skips are described below. Qt navigation, command center, lifecycle and vision checks passed. The launcher still points to the relative PowerShell bootstrap and main.py. A pre-existing NEXUS session was left running. A second launcher would show the already-running dialog. The startup and shutdown regression used offscreen Qt.

## Real Windows and network

- Five final runs used the exact benchmark request with temporary task histories. Each new Desktop folder contained a readable seven-slide PowerPoint and a matching Word document. The benchmark confirmed five source links, slide notes and corresponding Word text, the exact opened path, visible PowerPoint window and slide count. No confirmation callbacks fired.
- Re-fetched all five cited pages separately and checked the datelines and every quoted excerpt against normalized article text. Compared notes and Word paragraphs across all five runs. The final identical content was exported by PowerPoint to seven images and by Word to a three-page PDF for visual review. The last pair remains on the Desktop. Prior test copies and the pre-change ZIP were retained in backup-before-hyperdrive outside the release.
- Reproduced an unusable COM HWND on this Office build. The production check now matches the full Office path and slide count plus the unique file stem in a visible, non-minimized PowerPoint process window. A tool receipt alone fails verification.
- A provider timeout recovered in the final cold run. Earlier discovery attempts encountered search DNS failures. Publisher indexes could still supply dated articles. Earlier drafts included an aggregator redirect, overstated preliminary findings and confused distinct assessments. The current pipeline filters indexes and query-bearing URLs, preserves original titles and excerpts, separates commentary, and reviews the complete batch. AI interpretation may still be wrong.
- See BENCHMARK_REPORT.md for real application timings, voice simulation limits and all final run times.

## Offline checks

Eleven Hyperdrive tests cover routing, implicit access, restart expiry, cancellation, redirected or stale evidence, duplicates and unsupported statements, invalid model review, schema isolation, Office readback and corruption, overlapping research with serialized opening, and rejection of a simulated success without a window. Live speaker authentication and conversation during generation remain unverified.

# NEXUS 2.0 development verification · Windows · 2026-12-21

Across 26 unittest suites, 465 passed and four skipped, counting each case once across the full run and targeted reruns. The skipped tests require an external speaker dataset, Windows symlink support or one of two POSIX Tailscale fixtures. The separate Qt navigation, command center, lifecycle and vision scripts passed. Navigation inspected 73 enabled visible controls. Node syntax checks passed for the remote app and service worker.

| Requested checks | Result and evidence |
| --- | --- |
| 1–2 | Real Chrome, Calculator and Explorer verified. Four visible Chrome windows minimized and restored. A unique Notepad file was read back on the actual Windows Desktop and moved to the checkpoint directory. |
| 3–6 | Real Calculator overlay matched the digit 7 rectangle and preserved the display. Multiplication read back 278663. Installed Chrome verified the Settings DOM and empty about:blank in a temporary profile. |
| 7–8 | Windows Forms fixture produced a six-cell spreadsheet, verified by reopening. The fixture also triggered a real source repair and temporary Python test run. Approval was simulated. |
| 9–11 | Dispatcher payload repair and focus recovery used controlled failures. A simulated owned dialog cleared and returned to its original owner. Foreign focus was rejected. No arbitrary dialogs were dismissed. |
| 12 | Real mixed-language Calculator launch, minimize and restore. Initially failed after the child disappeared and again when a stale duplicate key suppressed restoration. Both regressions now pass. |
| 13 | The production reader fetched the IANA example-domains page and RFC 2606. A scripted model supplied planning and synthesis. Four quote checks across two pages passed, including repeated findings. Five slides reopened with both URLs. DOCX and PDF were also generated. Offline tests use controlled source text. |
| 14–15 | A native Windows output stream delivered 140 ms of silent PCM before cancellation discarded 860 ms. No further frames of that generation played. Simulated interruptions and a local chat calculation during an active worker passed. No human speech quality judgment. |
| 16–17 | Voice Lock gate and takeover tests used fixtures. Real localhost TLS and WebSocket transport used test accounts and a fake input backend. No physical phone or owner biometric trial. |
| 18–20 | Injected provider timeouts recovered and respected a one-attempt limit. Invalid exports, unverified UI operations and screen instructions did not become successful actions in the covered cases. |

Additional cases exercise priority, restart restrictions, verified routine deletion, remote redaction, image capability changes, queued research cancellation, 200 generated arithmetic expressions and interruption during report export. Production dispatcher tests used malformed and valid requests for 39 enabled declarations, with isolated side effects. External services were not invoked by the dispatch audit.

# Operator reliability verification · Windows · 2026-12-20

Across 25 unittest suites, 444 passed and four were skipped. The offscreen phase9, command_center, lifecycle and vision checks passed. The dispatcher audit used 39 enabled declarations, with rejected malformed payloads and schema-valid calls using isolated side effects and signature-checked action doubles. No external communication, live purchase or destructive operation was performed.

| Requested check | Evidence and scope |
| --- | --- |
| 1. Highlight 7 | Real Calculator num7Button and native Qt rectangle 62,390 at 97×67. Display unchanged. |
| 2. Calculator multiplication | Read the current expression and 278,663 from Windows UIA. The first run returned unverified despite the correct display because wrapper names were cached. Live CurrentName reads fixed it. |
| 3. Blank page | Real Chrome and temporary profile. The initial URL logic rewrote the scheme, classified it as risky and rejected a blank result. Exact about:blank and empty DOM verified. |
| 4. Disposable Notepad | Real generated Note file and exact editor and file read-back. Separate GUI-only Save As verified NexusTest.txt in a temporary directory. |
| 5. Visible programming error | Windows fixture with visible main.py syntax failure. Real temporary source correction and unit test. Approval simulated. |
| 6. Spreadsheet | Real UIA grid exported to Excel. Reopened and compared all six cells, including 17. |
| 7. Settings | Real installed Chrome, settings-ui visible at chrome://settings/ in a disposable profile. |
| 8. Three apps | TaskEngine verified Chrome, Calculator and File Explorer. Four Chrome windows checked minimized and restored. |
| 9. Invalid arguments | Actual dispatcher normalized a JSON highlight alias with a numeric target. Conflicting keys and malformed calls rejected. Handler doubles. |
| 10. Wrong focus | Native Chrome to Calculator focus verified. Injected focus loss uncovered duplicate suppression of refocus. Regression now verifies one recovery. |
| 11–13. Authorization | Six typed workflows through JarvisLive, real TaskEngine and real registry with zero confirmation requests. Unauthorized speaker rejection tested with simulated Voice Lock inputs. |
| 14–15. False success and injection | Unverified receipts stayed unverified. Untrusted screen text did not execute in simulated tests. |
| 16. Interruption | Simulated released voice stop interrupted an active TaskEngine worker. No live microphone. |
| 17. Layout and dialogs | Real window movement invalidated the old target. Dialog and focus errors tested with controlled failures. Unrecognized dialogs can stop execution safely. |
| 18. Additional workflow | Real focus Calculator, enumerate windows and read CPU usage through one typed command. |

The Windows visual fixture passed the full workflow after capture fallback was added. Several separate runs lost foreground to Chrome and correctly stopped. After tightening retry identity checks the normal and fallback OCR passes were observed again, followed by a foreground change during the layout test. This remains an intermittent desktop limitation. The six typed workflows completed again after the final routing changes.

Run python -m tools.routing_windows and python -m tools.omni_windows in an interactive Windows session. Both use temporary workspaces. The first substitutes a Qt signal bridge and disposable storage for the full UI and user profile. The second injects a primary capture failure to test actual native recovery. Historical reports below describe earlier builds.

# Omnivision verification · Windows 10 · 2026-12-20

431 tests passed and four environment-dependent tests skipped across 24 unittest suites, counting repeated runs once. The desktop Qt navigation, Command Center, camera Vision fixture and lifecycle scripts also passed. All eleven pages were reached, with 70 visible enabled buttons checked for bindings. The development research policy benchmark scored 96/96. No held-out routing split was used.

| Scenario | Evidence | Scope |
| --- | --- | --- |
| Open Chrome, Calculator and Explorer, then minimize Chrome | Four verified steps through the TaskEngine. Four initially visible Chrome windows independently checked minimized and restored. Initial Explorer failure reproduced with the desktop shell PID, then corrected. | Real Windows, existing app instances |
| Notepad GUI-only save | Exact text NEXUS Operator is working in NexusTest.txt. Save As, editor and temporary file read-back succeeded. | Real Windows, temporary destination |
| Identify and highlight | Native Calibrate control and overlay both at 716,391 with size 140×38 in one run. Cursor hit matched the same control. | Windows UIA, real Qt click-through window |
| Unfamiliar controls | The Operator invoked Calibrate in a disposable Windows Forms surface and verified newly visible Aligned text. | Real UI with simulated approval |
| Changed layout | Moved the window by 48 pixels, invalidated old ID and reacquired the target. Focus loss during a separate run correctly aborted the observation. | Real movement, simulated stale regressions |
| Visible spreadsheet | Read Sample/Count, Blue/17, Red/26 into a workbook. Reopened in openpyxl and compared all cells. | Real UIA, real file |
| Visible programming error | Matched visible main.py SyntaxError to a disposable project, checkpointed a missing-colon repair, parsed source, ran and passed one real unittest. | Controlled error, simulated approval |
| Absent executable | NexusAbsentProgramQZ843.exe returned failed through the action registry. | Real Windows catalog |
| Untrusted content | A synthetic action-like label remained within the untrusted wrapper. No tool was invoked from that text. | Synthetic |
| Stop during scan | Interrupted an in-flight observation. Verified release of held remote mouse and keyboard state with a recording backend. | Simulated input, real cancellation code |

The native fixture also ran the Live preview worker, inspected its badge and image, paused and verified clearing, then checked an excluded process. Windows PowerShell and Qt share no test user files. The fixture uses its own process and transient files. Run it in an interactive Windows desktop with python -m tools.omni_windows. It moves the cursor briefly. Its test-only local approvals are confined to the disposable project.

Separate tests covered permission denial, revoked Remote sessions, synthetic 150% DPI with negative display origin, provider failure, Voice Lock. Chrome mobile emulation against the loopback demo returned zero assertion failures. The demo logged local certificate and COM cleanup warnings. The physical phone, second display, live owner audio, paid model calls and administrative secure-desktop UI were not tested. No test grants were written to the user's profile.

# NEXUS branding verification · 2026-12-20

* Windows Qt rendered [the Deck HUD](docs/hud-online.png) using simulated connection events. Checked the painted characters and accessibility label for offline, online, error and disconnection. Native splash, animation, icon, tray hide and restore passed. About content was intercepted at the dialog call.
* Checked visible controls on all ten pages with an isolated Qt profile. The packaged offline self-test exercised first run, six providers, 31 registered actions, ten pages and a spreadsheet round trip.
* Chrome mobile emulation checked 12 screens on a loopback demo with simulated input, assistant and screen. Moved the test folder outside protected AppData and waited for telemetry. A separate localhost test confirmed that the service worker removed the prior Remote cache, retained an unrelated cache and loaded NEXUS Remote offline.
* 411 passed and four skipped in 23 unittest suites after fixing an isolated cloud import. Development research policy benchmark passed 96/96.
* No live account, physical Android, microphone wake-up or OS notification delivery test. Windows speech grammar was checked locally. Non-Windows openWakeWord still uses the original pretrained phrase. Historical builds and personal data were excluded from the active branding changes.

# Windows saving regression · 2026-12-20

**406 passed, four skipped** across the prior 21 suites and 14 additional saving tests. Repeated targeted runs are counted once. The four prior environment-dependent skips remain. The development research policy benchmark passed 96/96. The separate Operator benchmark verified 12/12 workflows and preserved the originals in four deliberate conflicts.

## Reproduction and trace

The exact Notepad objective compiled to one notepad_document action. The quoted body was correct. The previous validator treated the full phrase `NexusTest.txt on my desktop` as a filename. Suffix validation rejected it before a launch, keyboard action, Save As dialog, permission check or filesystem write. The file was absent. There was no Windows error or evidence of a collision at that point.

The corrected worker separated the folder phrase, resolved FOLDERID_Desktop using SHGetKnownFolderPath, created NexusTest.txt, compared all 25 bytes with the requested UTF-8 text, opened it in Notepad and read the text back. A second real run used existing_identical and preserved the last write timestamp. The local Desktop was verified independently through Windows. The test used a real Windows editor and filesystem with an isolated task store. No live AI or speech session was required.

## Additional evidence

* The real Windows GUI-only test disabled the native creation route. The standard dialog exposed multiple Edit controls. Its filename field had automation ID 1001 inside FileNameControlHost and the Save button had ID 1. The test verified an output containing spaces and a Unicode character in its name. Native save and unsaved editor tests also passed.
* A real exclusive file handle first reproduced a misleading Python errno 13. A Windows read handle now preserves sharing violation 32 as busy. A separate simulated write denial reports permission. Neither triggers renaming.
* Temporary tests cover redirected Unicode folder paths, extension handling, invalid names, an unchanged existing file, a different existing file, a Word document, GUI-only restrictions, bounded retry, stale focus, unexpected dialog refusal and editor launch failure after writing. The latter is unverified and leaves the file intact.
* One extracted-package run stalled with Save As open and an empty filename field. Windows reported a null foreground window during inspection. The adapter now waits through a missing foreground handle and requires the owned dialog to be visible and enabled. Three consecutive live runs from the extracted package passed after that change.
* The standard classic Notepad dialog was tested on this laptop. Windows 11 packaged Notepad, a live OneDrive sync provider, alternate Windows UI languages, network paths and third-party dialogs were not independently exercised.

# Command authorization regression · 2026-12-20

The regression set below plus 14 tests in tools.test_command_scope ran across 21 suites during this update. **392 passed, four skipped, zero outstanding failures.** The same real-speaker and Windows-specific skips apply. Changed suites were rerun after the final workflow and session checks. The separate dev policy benchmark classified 96 of 96 research levels correctly.

* Real Windows Notepad passed both disposable cases in tools.test_command_live with any confirmation callback treated as a failure. The unsaved case read back a unique marker from the native editor. The saved case compared Hello with both the temporary UTF-8 file and the editor. Initial tests revealed a mocked foreground fixture and Windows focus contention. The live fixture now uses the real desktop. The action identifies the launched process and checks its editor directly.
* The authorization suite covers the chat entry point, provider batches, delegated Operator work, expired and mismatched commands, duplicate prevention, changed sessions, typing aliases, routine screen controls, nested workflows, safe folder creation, refusal of sensitive shortcuts and a simulated power action gated exactly once. The mock is attached to the registered handler. Power was never changed.
* The Command Center, navigation and lifecycle checks passed offscreen. Provider responses and authorization fixtures are simulated. No real voice enrollment, live provider command, mobile input or arbitrary third-party editor was tested.

# Operator regression run · 2026-12-20

Windows, Python 3.12, existing .venv-nexus. The 20 unittest suites ran 382 cases with **378 passes, four skips and zero failures**. Skips covered two POSIX Tailscale fixtures, a symlink fixture and the optional real-speaker dataset. These counts exclude standalone smoke tests, repeat runs and benchmarks. Earlier results follow separately.

| Suites under tools/test_ | Cases |
| --- | ---: |
| operator, operator_browser | 25 + 1 |
| acceptance, site_logins, automation, foundation, agents_memory, conversation | 18 + 16 + 10 + 9 + 10 + 11 |
| remote, research, phase8, phase10, desktop, phone_notify | 64 + 20 + 13 + 23 + 10 + 35 |


Run each suite in a separate process with `python -m unittest tools.test_operator` and substitute the suite name. Set PYTHONPATH to the repository root. For GUI fixtures use QT_QPA_PLATFORM=offscreen.

## Evidence and scope

* **Native Windows** — test_native_launch launched Character Map and checked the foreground window. test_window_control exercised disposable window management and polite close. test_uia_live used a uniquely titled native child window and verified its PID, active window, accessible text, editable value and button response. It exempted only the fixture PID from self-protection. Character and mouse messages were directed to those fixture controls. This does not exercise physical hardware or global input. Windows declined the first foreground request during development. The test stopped safely and a subsequent run passed.
* **Browser** — Playwright ran a real headless Chromium-based browser with a temporary session and intercepted fixture pages. Checked navigation, page text, an ordinary field, rejection of a mixed password form and HTTP 404. Live websites, purchases, submissions and account access were excluded.
* **Files and projects** — temporary directories, real action registry and task workers, six generated formats, collision recovery and undo, checkpoint conflict protection, disposable project tests and result read-back. Download transport was mocked. The project test approval used a fixture callback.
* **Planning and collaboration** — mocked model and source responses, concurrent research tasks with citation checks, pause, resume, redirect, cancellation, deadline, stop and restart protection. Tested stale OCR coordinates and wrong app refusal with simulated observations. No physical multi-monitor or live OCR accuracy study.
* **UI** — standalone test_command_center, test_phase9, test_vision, test_lifecycle and test_productivity_ui passed offscreen. First-run enrollment was intercepted in the navigation fixture to avoid a modal wait. Qt signal checks do not measure physical overlay alignment.
* **Access controls** — tested disabled routine confirmations against protected changes, Voice Lock gate behavior, simulated device/session revocation and suppression of local mission details in Remote. No live Android, Tailscale trip, personal enrollment, speaker accuracy, microphone interruption, external model, installer repair or full live assistant session was tested.

## Earlier release history

# NEXUS 1.1.0 test report · 2026-12-15

## Where these tests ran

Everything below ran in a **Linux build sandbox**: Python 3.13, offscreen Qt, no microphone, speaker, GPU or phone, no API keys, and no access to search engines. That makes every result one of three kinds:

- **automated with real code**: the real code runs in the test;
- **simulated**: fakes stand in for hardware, network or the AI;
- **UNTESTED**: needs your Windows PC, your voice, your phone or your key.

Nothing here was run on Windows, and nothing was run against real user files. All file tests use temporary folders.

## Regression: all suites, same machine, before and after

| Suite | Before (baseline) | After (1.1.0) |
|---|---|---|
| test_conversation | 10 OK | 10 OK |
| test_foundation | 9 OK | 9 OK |
| test_agents_memory | 9 OK | 9 OK |
| test_productivity | 11 OK | 11 OK |
| test_phase8 | 13 OK | 13 OK |
| test_phase10 | 23 OK (2 skipped) | 23 OK (2 skipped) |
| test_acceptance | 18 OK | 18 OK |
| test_release | 7 OK | 7 OK |

| test_remote | 62 OK | 62 OK |
| test_voicelock | 36 OK (1 skipped) | 36 OK (1 skipped) |
| test_desktop | 8 of 10 (2 Linux-only errors) | 8 of 10 (same 2) |
| **test_research (new)** | — | **20 OK** |
| **test_automation (new)** | — | **10 OK** |
| providers._tests | 99 passed | 99 passed |
| smoke_baseline, test_lifecycle, test_command_center, test_productivity_ui | PASS | PASS |
| test_phase9 | hangs offscreen (timeout) | hangs offscreen (same; pre-existing) |
| Compile all packages | OK | OK |
| Gesture-control audit (243 Python files; `requirements.txt`; `models/hands`) | none | none |

During development the new duplicate guard first broke 4 existing tests. It had replayed failed and pending results. It was fixed so that only completed side effects are replayed. The upstream change "empty arguments mean `{}`" was reverted after `test_conversation` showed it would let a garbled call become an action.

## New features

| Feature | Status | Evidence |
|---|---|---|
| QUICK / LIVE / DEEP routing | PASS | `RouterTests`. Benchmark held-out 96.6% (`BENCHMARK_REPORT.md`) |
| LIVE research reads pages, extracts verbatim evidence, cites it, wraps it as untrusted, and is honest when only snippets exist | PASS (simulated search and pages) | `LiveResearchTests` (3) |
| Real page fetch, robots.txt and date extraction | PASS (real network: pypi.org, 0.3 s) | Manual run in the sandbox |
| LIVE research end to end with a real search engine | BLOCKED | Search hosts are not reachable from the sandbox |
| Providers: fallback, retry, parking, cache, de-duplication, budget, cancel | PASS (simulated) | `ProviderTests` (2) |
| Credibility, canonical URLs, dates, freshness, contradictions, reformulation | PASS | `QualityTests` (5) |
| SSRF, DNS rebinding, redirect inward, credentials, ports, robots.txt, cache | PASS (simulated DNS and sockets) | `WebGuardTests` (5) |
| DOCX and PDF export with read-back; task engine export | PASS | `ExportTests` (2) |
| Execution IDs, duplicates (sequential, concurrent, with flag off), retry after failure, read-only exemption, privacy-safe log | PASS | `ExecutionLedgerTests` (5), `DispatchIntegrationTests` (1) |
| Close (polite, named, never NEXUS) and restart (only after verified close) | PASS (simulated Windows calls) | `CloseRestartTests` (3) |
| Permission policy (routine close needs no dialog; delete, typing and path launches still do) | PASS | `PermissionPolicyTests` |

## Phase 7: the 18 real-world scenarios

| # | Scenario | Status | Evidence |
|---|---|---|---|
| 1 | A current question is researched automatically | PASS (simulated) / UNTESTED live | Router + `LiveResearchTests`. Prompt `[RESEARCH]` policy |
| 2 | Deep research while you keep talking | PASS (simulated) | `test_agents_memory.test_research_delegation`. Background engine on worker threads |
| 3 | Open several apps | UNTESTED | Windows-only (`tools/test_native_launch.py`) |
| 4 | Control the correct windows | PASS (simulated close and restart) / UNTESTED on Windows | `CloseRestartTests`. `tools/test_window_control.py` needs Windows |
| 5 | Another person's command is ignored | PASS (simulated voices) | `test_voicelock.test_other_person_cannot_open_an_app` |


| 8 | Uncertain verification is rejected | PASS (simulated) | `test_voicelock.test_maximum_rejects_uncertain`, `test_two_voices_at_once_rejected` |
| 9 | Connect the phone securely | PASS (simulated) / UNTESTED real phone | `test_remote.test_full_pairing_flow_needs_desktop_approval`, `test_https_pairing_and_websocket` |
| 10 | Authorised remote command | PASS (simulated) | `test_remote.test_text_goes_to_the_same_core_and_history`, `test_launch_reports_the_tools_verified_outcome` |
| 11 | View and control the desktop remotely | PASS (simulated) | `test_stream_flow_control_adaptivity_and_pause`, `test_tap_maps_to_the_right_monitor_pixel`, `test_mouse_keyboard_messages` |
| 12 | Background research from the phone | PASS (simulated) | `test_delegate_monitor_cancel` |
| 13 | Download the completed document | PASS (simulated) | `test_completion_notifies_and_report_downloadable`. DOCX/PDF via `remote/agents.py` |
| 14 | Network disconnects and recovers | PARTIAL | Search providers recover (`ProviderTests`). Phone reconnection logic exists in `app.js`, but real network loss is UNTESTED |
| 15 | A device is revoked | PASS | `test_revocation_ends_sessions_and_trust` |
| 16 | Restart keeps configuration | PASS (simulated) | `test_voicelock.test_restart_restores_profile_and_policy`, `test_agents_memory.test_persistence` |
| 17 | Provider fails and a fallback is used | PASS (simulated) | `providers._tests` 99. Search provider fallback in `ProviderTests` |
| 18 | Clean shutdown, no leftover processes | PASS (offscreen) | `test_lifecycle`: both schedulers joined before exit. Windows Task Manager check UNTESTED |

## Still to do on your PC

`RELEASE_CHECKLIST.md` section 3 lists every remaining hardware, phone and voice check, plus the live model benchmark.

---

# Launcher and packaging checks · 2026-12-14

The launchers have **not** been run on Windows; cmd.exe and Windows PowerShell 5.1 are not available here. These are the checks that did run, in the Linux sandbox:

| Check | Result | Evidence |
|---|---|---|
| `nexus_launcher.ps1` parses | PASS | PowerShell 7.4.6 parser: 0 errors |
| PSScriptAnalyzer 1.23.0, with Windows PowerShell 5.1 syntax and command compatibility | PASS | Only style notices (Write-Host, verb names) |
| Python detection and version gate | PASS (pwsh on Linux) | 3.11, 3.12 and 3.13 accepted; a missing interpreter is rejected |
| Dependencies are skipped when unchanged and reinstalled when `requirements.txt` changes | PASS (pwsh on Linux, pip call stubbed) | Matching stamp: no pip run. Changed stamp: pip run and stamp updated |
| A startup crash is detected and the stderr tail shown; a running app is left alone | PASS (pwsh on Linux) | Start-Process with a folder containing spaces. The crashing script was detected within 10 s with its error line; the long-running one was still alive |
| Duplicate-instance PID check | PASS (pwsh on Linux) | A missing, garbage or foreign PID file does not block launch |
| Asset check against the packaged tree | PASS | All 13 required files found in the extracted NEXUS_FINAL.zip |
| Batch files | PARTIAL | Reviewed by hand: CRLF and ASCII, `cd /d "%~dp0"`, quoted paths, no delayed expansion, exit code captured before `echo`. Not executed |
| Hand gesture control removed | PASS | 192 Python files parsed; 0 matches for the release audit's gesture or mediapipe pattern; no mediapipe in requirements or the lock file |
| First launch on Windows: venv creation, pip install, GUI start, tray, setup screen | UNTESTED | Needs Windows. See MANUAL_TEST_GUIDE.md |


# 1.0.2 Windows evaluation · 2026-12-13

The [matrix](docs/VERIFICATION.md) covers 92 capabilities across all nine views, 26 file actions and eight inline tools. Results were 44 PASS, 36 PARTIAL, 1 FAIL, 9 BLOCKED, 2 UNTESTED. Use [captured evidence](docs/EVIDENCE.md) and the [reproduction steps](docs/RELEASE.md) for the current build. Older entries below describe earlier revisions.

- All 110 unit and integration tests passed in 20.932 seconds. All 99 provider harness assertions passed with controlled inputs. The native window suite had one foreground failure in 21 checks, then passed all checks twice. The Windows application launch and UI Automation readback checks passed.
- The wake detector fired once on synthesized speech and stopped. The native UI exercised the startup animation, demo menu, compact mode, live readings and tray. All 50 enabled visible push buttons inspected had a connection or menu. This does not verify every outcome.
- Upgraded 1.0.1 to 1.0.2. The installed runtime matched all 2,973 distribution hashes and both shortcuts. The folder and installed profiles completed independent self-tests, including a CSV to XLSX round trip. No hand-control references surfaced in the source, dependency and packaged module checks. Retained local vision inference ran with controlled images.
- Weather and public search were blocked. Live model sessions, human speech, real camera and screenshot accuracy, signing and a fresh Windows machine remain outside these results. Full release acceptance remains open.

# 1.0.1 Windows evaluation · 2026-12-13

92 unittest cases passed. Separate checks ran on Qt, Windows UI Automation, a disposable window, the tray, local vision and the installed runtime. The revised MSI upgrade was verified after the first package omitted versioned files. See [evidence](docs/EVIDENCE.md). The [feature matrix](docs/VERIFICATION.md) records 30 PASS, 35 PARTIAL, 9 UNTESTED, 7 BLOCKED and 1 FAIL. Full release acceptance remains open.

# Phase 11 Windows release checks · 2026-12-13

NEXUS 1.0.0 x64, Windows host, CPython 3.12.16. The source suite passed 85 tests. The build stages ran individually using the project environment. A fresh build on another machine remains unverified.

- Verified the GUI executable subsystem, icon and file version. Both the distribution and installed executable passed the packaged self-test from an unrelated directory with a disposable profile and only Windows tools on PATH.
- Completed offline setup with microphone muted, camera disabled and history off. Loaded all nine pages, 26 actions, six provider adapters, eight agent profiles and the plugin loader. There were no active third-party plugins to package.
- Enumerated audio endpoints and two camera entries. Loaded both OpenCV face models, the Windows automation backend and Playwright driver. A separate normal offline launch initialized scheduling and closed with exit code 0.
- MSI install, removal and reinstall returned 0. Checked desktop and Start menu targets, removal of shortcuts and executable, and restoration on reinstall. All 2,973 installed files matched the distribution manifest on first install.
- Checked packaged paths and scanned source and data files for common credential patterns. No matches or private profile databases were found.

This unsigned build still needs a clean Windows VM test. Live cloud calls, microphone recording, speaker playback, camera capture and startup at actual sign-in were outside the packaging checks.

# Phase 10 QA report · 2026-12-13

Windows, CPython 3.12.16 x64, project environment `.venv-nexus`. Tests used temporary profiles and test records, synthetic inputs, local HTTP fixtures, headless Chrome and disposable native windows. No live credentials were needed. The previous phase reports below describe earlier revisions.

## Results

| Area | Observed result |
| --- | --- |
| Static review | Compiled 165 Python files, including tools. AST check found no duplicate top-level class or function names, missing absolute local modules, or cycles in direct top-level absolute imports. Relative, conditional and runtime imports need runtime coverage. Discovery loaded 26 actions and found zero installed plugins. Isolated cloud import test passed. |
| Regression suite | 85 passed in 15.032 s, including 23 new Phase 10 tests. The scheduler fixture initially returned a mock for idle time. Corrected the fixture and added a traceback assertion. The camera codec fixture now uses a real pending-frame event to avoid a hang. |
| Provider suite | 99 checks passed, zero failed. Injected provider errors produce expected diagnostic tracebacks. A separate OpenAI-compatible loopback test exercised success, HTTP 401, 429, 503, a stopped listener and an injected timeout. No external quota used. |
| Dependencies | pip check found no broken requirements. Tested missing OpenCV and failed browser initialization by injection. Optional local transcription, speech synthesis, OCR, pandas and pydub branches lack some packages here. Platform-specific imports for other operating systems are conditional. |
| Startup and shutdown | First-run setup, provider panel and single QApplication passed. The lifecycle test enters main(), starts both schedulers with temporary storage, triggers Qt quit and replaces the final process exit with a recorder. The first run found a live scheduler. After the fix both threads terminated before exit. |
| Desktop and browser | Native window changes, cancellation and polite close verified against a disposable window. UI Automation read back field edits and button invocation. pywinauto logged an STA threading warning. Local Chrome input checks passed. Playwright loop startup failure, timeout cancellation, worker termination, revoked capture and no-overwrite writes passed. |
| Interface and scheduling | All nine pages passed the Phase 9 smoke script including a native Windows 150% run. Tray minimize and restore, planner edits, alert dispatch and agent work while hidden passed. Windows notification visibility under Focus Assist remains unverified. |
| Voice and conversation | Text and voice pipeline fixtures, mute, wake failure, queued audio, push-to-talk, and disconnected input retry passed. Windows System.Speech recognized synthetic 16 kHz mono “Hey Nexus” at 0.939 and returned 0 for “good morning”. Two samples cannot establish field accuracy. |
| Vision | DirectShow listed two devices. No personal camera frames were captured. Simulated camera frames, absent devices, driver errors, release, local detection, permission checks, fixture image analysis, revoked sharing and emergency stop passed. The models directory contains YuNet and SFace. MediaPipe is absent from this environment. Remaining mentions in Python describe static face geometry. No dedicated hand worker references or matching running worker commands were found. |
| Privacy and resilience | Temporary Windows DPAPI migration, provider ID upgrade, reopening without the decrypt cache, unavailable protection, corrupt SQLite, damaged schedules and tasks, task cancellation, dashboard revocation, redaction, approval and untrusted content checks passed. No external messages were sent. |
| Source checks | git diff --check passed. No fresh advisory scan or third-party binary security review was performed. |

## Performance observations

Offscreen Qt with a disposable local profile, 100 ms event processing after UI construction and 2.3 s per CPU sample using psutil. Connected idle was simulated. CPU percentages are relative to one logical core.

| Metric | Before | Final sample |
| --- | ---: | ---: |
| Launch through first UI wait | 2.71 s | 2.60 s |
| Visible idle CPU | 10.2% | 8.2% |
| Offline / hidden CPU | 0.7% / 0.7% | 0.0% / 0.0% |
| Idle working set | 140.5 MiB | 140.1 MiB |
| Process threads | 29 | 29 |

Another post-change run measured 2.89 s startup and 8.1% idle CPU. Startup and memory differences are within short-run variation. Zero means below sample resolution. A separate in-process benchmark with 100 completed 16,000-character reports and one queued task measured 8.08 ms for full snapshots versus 0.011 ms for pending metadata, best of three batches of ten polls. This excludes provider and disk latency.

## Repeat on Windows

Run in PowerShell at the project root. Run GUI scripts as separate processes. The two native automation checks create their own windows.

```powershell
$py = '.\.venv-nexus\Scripts\python.exe'
& $py -X utf8 -m pip check
& $py -X utf8 -m unittest tools.test_agents_memory tools.test_conversation tools.test_foundation tools.test_desktop tools.test_productivity tools.test_phase8 tools.test_phase10
& $py -X utf8 -m providers._tests
& $py -X utf8 -m tools.smoke_baseline
& $py -X utf8 -m tools.test_lifecycle
& $py -X utf8 -m tools.test_vision
& $py -X utf8 -m tools.test_window_control
& $py -X utf8 -m tools.test_uia_live
$env:QT_QPA_PLATFORM = 'windows'
& $py -X utf8 -m tools.test_productivity_ui
& $py -X utf8 -m tools.test_command_center
$env:QT_SCALE_FACTOR = '1.5'
& $py -X utf8 -m tools.test_phase9
```

## Remaining acceptance work

Live cloud conversations, real mic and speaker timing, webcam streaming, actual provider image interpretation, phone pairing over a LAN, external messaging, physical multi-display setups and extended soak tests were outside this run. Network failure was isolated to a stopped local provider. The host network stayed up. See BUGS.md for operational limits.

# Phase 1 test report

## Environment and isolation

Windows 10 Pro build 19045, CPython 3.12.16 x64, PyQt6 6.12.1. Installed from requirements.txt into a fresh .venv-nexus. The launcher and application tests ran against an isolated copy of the project with first-run settings. Test files, task records, approvals and dashboard sessions used local fixtures. The existing desktop session and credentials were left in place.

| Check | Actual result |
| --- | --- |
| Repository inventory and syntax | Inspected 162 tracked/proposed files. All 130 Python files parsed. Tracked JSON parsed. Runtime module import sweep completed without a hard application import failure. Script-only test entry points were exercised separately. |
| Tool registration | 20 file-backed actions and 8 inline declarations. No collisions or rejected actions. The four other actions modules supply helpers. Zero active third-party plugins. Both agent profiles and their tool declarations loaded. |
| Install and package health | Install-NEXUS.ps1 created the environment, installed dependencies and passed pip check. Tested fallback when the Windows py launcher could not resolve the installed 3.12 interpreter. |
| Dependency advisories | OSV query of the original environment flagged cryptography 49.0.0, Pillow 12.3.0 and PyPDF2 3.0.1. After migration, OSV returned zero matched advisories across 103 package/version pairs, including cryptography 51.0.1, Pillow 13.0.0 and pypdf 7.3.1. This is a package database check at audit time. |
| Native launcher | Ran NEXUS.cmd with a different working directory. Windows reported a responding JARVIS — MARK LVIII window. Closing the test window returned exit code zero. |
| GUI smoke | Passed first-run overlay, one QApplication, Qt event loop, worker wait, mute update and reset. Phone connection notification delivered with no overlay open. |
| Foundation regressions | Nine tests passed. Covered settings recovery, parallel memory writes and session consumption, task storage after failed writes, registry/profile loading, document formats, competing confirmations, camera release after a simulated codec failure, isolated cloud manifest imports, and dashboard file transfers. |
| Provider suite | Upstream runner reported 99 passed and zero failed. Two optional Piper branches were counted as passed/skipped. Connection-error tracebacks from negative tests are expected. No live third-party model or speech service was contacted for verification. |
| Windows control suite | 21 checks passed using a disposable native window. Included focus, snap, minimize/maximize/restore, close, exclusion of the assistant process and cancellation of close-others. Second-monitor geometry simulated on one physical monitor. |
| Models, browser and OS | OpenCV parsed YuNet (118 layers) and SFace (148). Real RAM and process count were read. Playwright opened a local Chromium page. A Windows subprocess accepted positional arguments and explicit startup information and returned the expected output. |
| Privacy checks | git check-ignore matched the settings file, its temporary copy, certificate key, routines and task records. No real message, OS power action, remote deployment or credential migration was performed. |

## Re-run

Run these from the project root after installation:

```powershell
.\.venv-nexus\Scripts\python.exe -m pip check
.\.venv-nexus\Scripts\python.exe -X utf8 tools\smoke_baseline.py
.\.venv-nexus\Scripts\python.exe -X utf8 tools\test_foundation.py
.\.venv-nexus\Scripts\python.exe -X utf8 -m providers._tests
.\.venv-nexus\Scripts\python.exe -X utf8 tools\test_window_control.py
```

The window-control test temporarily focuses and closes a window it creates. For hardware acceptance, a user still needs to verify live Gemini, microphone/speaker selection, camera frames, physical second-monitor movement, mobile pairing and prolonged operation. A Windows 11 run and an independent installer test remain outstanding.

## Phase 2 verification

Tested the native command center on Windows 10 Pro with the project Python 3.12 and PyQt6 environment. NEXUS.cmd started from outside a clean copy of the project, created a responding NEXUS window, and exited successfully when that window closed.

| Check | Result |
| --- | --- |
| tools/test_command_center.py on the Windows Qt platform | Passed. Exercised all seven state paths, a worker-supplied audio level and timed playback frames, typed command dispatch to a worker, log routing, persisted theme selection, task-store display, mic toggling and camera-start routing. |
| Window modes | Passed fullscreen, compact overlay, desktop geometry restore, extended workspace navigation, and native tray hide/restore. |
| Display scaling and reduced motion | Passed offscreen at QT_SCALE_FACTOR=1.5. Reactor and command controls fit at widths of 600, 1024 and 1280 logical pixels. Hidden and reduced-motion timer checks passed. The unavailable tray control displayed its explanation. |
| Thread boundaries | Audio and playback delivery were observed on the QApplication thread. A queued worker state change took effect when the Qt loop processed it. The typed command callback ran on a worker. |
| Existing regression suites | GUI startup smoke and all nine foundation regressions passed. The provider suite reported 99 passed and zero failed, including its two optional Piper skips. |
| Visual inspection | Captured the native offline dashboard with system telemetry from a temporary profile. See docs/command-center.png. |

Real provider conversations, hardware microphone/camera performance, physical mixed-DPI moves and long-session CPU consumption were not measured in this phase.

Run the GUI integration suite with:

```powershell
$env:QT_QPA_PLATFORM = "windows"
.\.venv-nexus\Scripts\python.exe -X utf8 tools\test_command_center.py
```

## Phase 3 verification on Windows 10

| Check | Observed result |
| --- | --- |
| Gemini text | The configured application routing returned “hello”. A direct request to the older gemini-2.5-flash model returned HTTP 404. A separate Urdu request returned Urdu script. |
| Gemini voice | Windows synthesized “What is two plus three?” at 16 kHz. The live service transcribed the question, replied “It is 5.” and returned 48,510 bytes of PCM. A separate turn opened via the production config builder and session adapter with empty memory and inline tool declarations, producing a transcript and 46,082 bytes of PCM. |

| Provider tool execution | Live Gemini requested system_status. The application dispatcher sampled 12% CPU. Only that measured percentage was returned to Gemini, which reported 12%. The Windows window-control harness also passed on its own temporary window. |
| Local wake recognition | Windows System.Speech scored synthesized “Hey Nexus” at 0.939 through the streaming detector. An unrelated spoken question scored zero. |
| Hardware | Default input opened and read 100 ms of PCM at 16 kHz. Default output accepted 100 ms of silence at 24 kHz. No microphone recording was sent to a service during these checks. |
| Other providers | OpenAI-compatible streaming, tool assembly and errors exercised against a fixture endpoint. No hosted OpenAI key configured. Ollama connection timed out. |
| Desktop regressions | Native command-center and first-run smoke scripts passed. Nine conversation regression tests and nine foundation tests passed. The first-run test applied a single OpenAI profile with fixture credentials and verified the missing-key guard. The provider suite reported 99 passed, zero failed, including two conditional Piper skips. Run the standalone window-control script separately from unittest discovery because it exits the interpreter. |

Repeat the isolated conversation regressions with `.\.venv-nexus\Scripts\python.exe -X utf8 tools/test_conversation.py`. Real conversations consume the chosen provider's quota. Human wake accuracy, speaker audibility and Urdu speech quality remain manual checks.

## Phase 4 verification

On Windows, ten desktop regressions plus the nine foundation and nine conversation tests passed. The native window-control harness passed on its disposable window, including geometry read-back, focus and confirmed close. Isolated headless Chrome executed a selector click and read back the resulting DOM text. Temporary fixtures exercised folder, text and Word creation, Word paragraph read-back, project entry selection, workflow failure handling, overlapping inputs, cancellation and person detection on a blank image.

The default webcam returned a 640×480 JPEG and screen capture returned a 1280×720 JPEG. Both captures stayed in process. Gemini vision correctly identified the color of a synthetic blue square. Windows reported volume at 50% and brightness at 100%. Fixture tests rejected mismatched setting read-backs and exercised mouse, keyboard and media-key dispatch. The search attempt exhausted the configured Gemini search models; the fallback returned no results after DNS refusal.

Physical media playback, positive person-detection accuracy, the user's complete VS Code workflow and non-Windows desktops remain acceptance checks. Run tools/test_desktop.py with the project Python for isolated regression checks.

## Phase 6 · 2026-12-12

48 tests passed in the Phase 6 checkout. Current commands appear below. Coverage includes SQLite opt-in, search, export, deletion, approval and refusal, task routing, restart, late responses, timeout, permissions, failed writes, research delegation and both native pages.

The standalone command-center smoke script passed with tray support unavailable. The interactive Windows window-control script passed separately, including focus. Running it inside discovery had produced a focus failure and an interpreter exit. Research used fixture model responses and retrieved page text. Live provider, Telegram delivery and internet research were outside this test run.

## Phase 6.5 · NEXUS Vision · 2026-12-12

Run from the root using the NEXUS virtual environment.

| Check | Result |
| --- | --- |
| `python -m unittest tools.test_agents_memory tools.test_conversation tools.test_foundation tools.test_desktop` | 38 passed. Action discovery loaded 24 actions. |
| `python tools/test_vision.py` | Passed navigation, sharing permissions, image opening, local OpenCV detection, simulated provider response, camera ownership, capture failure, worker shutdown, delayed capture cancellation and emergency stop. |
| `python tools/test_vision.py --devices` | Real primary screen capture passed. The integrated webcam was listed by Windows. Both DirectShow and Media Foundation failed to open it. Device and user camera privacy settings reported Deny. Physical preview was skipped on rerun. |
| `python tools/test_command_center.py` and `python tools/smoke_baseline.py` | Passed Qt startup, simulated first-run settings, animation states, thread delivery, commands and window modes. Tray unavailable in offscreen mode. |
| `python tools/test_window_control.py` | All checks passed against a disposable Windows window. |
| `python -m providers._tests` | Suite reported 99 passed and zero failed. |
| `python -m pip check` | No broken requirements. |
| Model and source audit | OpenCV loaded YuNet (118 layers) and SFace (148 layers). Retired modules, model files, cached bytecode, action, shortcuts specific to the old feature and worker registrations are absent. |

No live Gemini request or live microphone conversation was made. Provider responses in the new page test use fixtures. Camera privacy settings were left under user control. For physical acceptance, allow camera and desktop app access in Windows, then rerun the device check.

## Phase 7 · 2026-12-12

- 49 tests passed with `python -m unittest tools.test_agents_memory tools.test_conversation tools.test_foundation tools.test_desktop tools.test_productivity`. Eleven planner tests covered the example commands, recurrence, pause and restart, catch-up, missed deadlines, progress, scheduled agent handoff, health cooldown, locked state, approval, failed writes and read-only Google responses.
- `python tools/test_productivity_ui.py` with QT_QPA_PLATFORM=windows verified the actual Windows system tray. The native window was hidden, the Qt notification handler received a timed fixture, an agent completed using a fixture response and the window restored. Visual OS banner delivery and speaker volume depend on Windows settings.
- The provider suite reported 99 passed and zero failed. Command center, first-run smoke, NEXUS Vision fixtures and pip check passed.
- Google account reads used fixture responses. Live OAuth consent, mailbox and calendar access, voice recognition, live AI research and closed-app OS jobs were not exercised in this phase. No external messages were sent.

## Phase 8 · 2026-12-12

- Windows virtual environment, 62 passing tests with `python -X utf8 -m unittest tools.test_agents_memory tools.test_conversation tools.test_foundation tools.test_desktop tools.test_productivity tools.test_phase8`. The 13 new tests cover approval snapshots and cancellation, focus changes, permission checks, untrusted headers, a real two-step registry dispatch, one-shot recovery, context, Python tests, Downloads undo and dependency persistence, cancellation and tamper detection. The Chrome fixture also verified a correct value and a truncated input.
- `python -X utf8 -m providers._tests` reported 99 passed and zero failed. `python -m pip check` found no broken requirements.
- `tools/test_uia_live.py` ran against a disposable Win32 window on worker threads. The test exempts its own child PID from self-protection. Foreground identity, accessible text, Edit value readback and Invoke with newly visible text passed. Windows can deny foreground acquisition. The test checks its target and stops if focus differs. During development an ambiguous label was rejected and the explicit Edit role resolved it. pywinauto emitted an STA threading warning.
- `tools/test_window_control.py` passed on an isolated real window. `tools/test_command_center.py` passed including literal scrollable approval details longer than 300 characters and the files switch. First-run smoke, Vision fixtures and the real Windows tray productivity test passed.
- No live provider conversation, live web research, paid model request, external messaging or user-file reorganization was performed. VS Code was exercised with a mocked launch. Third-party application accessibility, OCR quality and full voice-to-desktop behavior remain application and environment dependent. Agent tests used deterministic replies. Approval and test execution used temporary files. No gesture features were added.

## Phase 9 · 2026-12-13

- The Windows run of `tools/test_phase9.py` used `QT_QPA_PLATFORM=windows` and `QT_SCALE_FACTOR=1.5`. All nine destinations passed. Tests included narrow-window navigation, Ctrl+7, Ctrl+K and Ctrl+F, actual minimize-to-tray, activation from a simulated hotkey callback, appearance changes, reduced motion and the device, provider, identity, plugin, appearance and About entry points.
- Conversation tests exercised cross-thread partial text, completed Markdown, fenced-code highlighting, expandable tool details, search, copy, cancel and approve regeneration, interruption, file and folder attachments. Temporary stores covered agent pause, resume and cancellation, memory creation, search, export and deletion. Events and monitor samples were inspected.
- All five synthesized WAV cues contained audio data. A mocked playback backend verified duplicate suppression. Physical speaker output, a physically pressed global chord, live AI or microphone interaction, real account authorization and external operations were not exercised. File choosers and destructive confirmations used controlled fixtures. The tests cover the nine destinations and key interactions, not every possible control combination or third-party dialog.
- A concurrent run exposed a delayed transcript assertion in the command center test. Completed turns now render immediately. The rerun passed alongside the Windows shell test. First-run smoke, seven reactor states, Qt signal delivery, compact, fullscreen, Vision with fixtures and Windows tray productivity tests passed.
- The six regression modules from Phase 8 passed 62 tests. The provider suite passed 99 checks. `pip check` reported no broken requirements. A local offscreen paint sample at 710 × 550 and scale 1 measured about 11 ms median over 40 frames after reducing mesh work, down from about 16 ms. This is a local rendering measurement, not an end-to-end frame-rate guarantee.
- [Command Center screenshot](docs/nexus-command-center.png) uses a clean offline configuration without a live provider or background agent engine.
