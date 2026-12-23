# Hyperdrive for everyday missions

Hyperdrive runs automatically for supported Operator and agent jobs. No prefix is needed. For example, try “Focus Calculator then list windows then check CPU” or “Visit about:blank then read page”. For background analysis, give an agent your files and ask it to compare them and prepare a report. Command Center shows current agent work. Operator shows active tools and the latest returned operation.

Independent input reads, searches and page fetches can run together. Output conversion starts after the source report is saved. Screen actions and steps that depend on previous results still wait their turn. Existing permissions, foreground checks, tool limits and remote restrictions remain in effect. Free-form commands still depend on a supported tool and a working planner. The dedicated briefing workflow retains its own scope.

The existing hyperdrive feature switch controls the shared scheduler. On Windows the active-worker timing adjustment is temporary and is released when the last worker exits. Timing changes can increase power usage during active jobs.

# NEXUS Operator

Run `NEXUS_RUN.bat` from the extracted project folder on Windows. The first launch needs internet for dependencies. Configure providers in NEXUS and enroll Voice Lock locally if needed. Open **NEXUS Operator** in the sidebar or press **Ctrl+0**. Try `metrics then create health.docx: {{result}}` and press **Run mission**. Check the two verified steps and open `Documents\NEXUS Operator\health.docx`.

## Smart Autonomous Mode

Smart Autonomous Mode is on by default. Try **Open Notepad, type Hello and save the document.** The Windows editor and file are verified together. With no filename supplied, look for a unique Note file in the Operator output folder. Use **Open Notepad and type Hello** for an unsaved document. For a specific new file, use **Open Notepad, type Hello and save as Greeting.txt**. A full local .txt path under Documents, Desktop or Downloads also works. Existing documents are preserved.

Local typed commands and the Operator page bind the request to its task. Voice requires a verified owner turn and an available transcript. Automatic typing has been tested on classic Windows Notepad. Other editors and apps with unfamiliar control layouts can still stop safely. See [command authorization](PERMISSIONS.md) for the full scope.

## Windows saving

Try **Open Notepad, type 'NEXUS Operator is working' and save it as NexusTest.txt on my desktop.** Windows supplies the current Desktop, Documents and Downloads locations, including registered local OneDrive redirects. A bare name goes to NEXUS Operator inside the registered Documents folder. Omit the extension for a plain .txt name. Quote a filename containing spaces if needed.

The default route creates a new UTF-8 file exclusively, checks the bytes, opens it in Notepad and checks editor text. An identical existing file can be reopened with no rewrite. If contents differ the named file is preserved. New files support undo. An already existing file is never added to undo as a creation.

Prefix the request with **GUI only:** to require actual Notepad entry and the Windows Save As dialog. Use an existing parent folder. The Operator checks the editor and dialog owner, filename field, full path and Save button. An unknown popup, changed focus or ambiguous save stops the operation. The suffix **using the Save As dialog** prefers that route and permits native fallback when the menu is unavailable before any input. A GUI-only request never falls back to a native write.

Other Operator formats also accept destinations, for example **create Summary.docx on my desktop: Project notes**. The save policy limits paths to supported local folders. Network shares, linked parent directories and custom nonstandard dialogs are outside this route. See [the repair tests](TEST_REPORT.md).

## What to ask

| Example | Expected result |
| --- | --- |
| `open Notepad then maximize it` | Check launch and window state. |
| `list windows` | Inspect matching windows. |
| `focus Notepad then read screen` | Read the active app via accessibility, with local OCR fallback. Enable screen sharing first. |
| `click Apply expecting Saved` | Click the exact control. Require a newly visible result. |
| `visit https://example.org then read page` | Use the managed browser. Reading requires screen sharing. |
| `research compare two public transit options in London with sources` | Queue a separate researcher task using the existing research budget and report panel. |
| `create agenda.xlsx: Topic,Owner` | Write CSV cells as text. |
| `download https://example.org/file.pdf` | Replace the example with a real public PDF or UTF-8 text URL. The shared reader enforces network and size restrictions. |
| `map C:\Projects\Demo` | Inspect a project you control with file sharing enabled. |
| `test C:\Projects\Demo` | Run supported project checks. |
| `rename C:\Projects\Demo\draft.txt to notes.txt` | Check file access and the result. |

Use **then** between actions. Put document creation last. Everything following the content delimiter is text. `{{result}}` inserts the preceding verified readout locally. Supported outputs are TXT, Markdown, Word, Excel, PowerPoint and PDF. Output files are created exclusively and reopened for verification. If a name is taken, inspect the numbered alternative in the steps. A failed read-back can leave a file to inspect or undo.

The local parser handles common requests. Other local objectives can use the configured AI provider to plan within a fixed set of capabilities. Only the objective and limited planning context go to that planner. Do not include passwords, financial details or secrets. Objectives and evidence can persist in local task history. Web research and the existing voice, vision and developer tools have their own provider settings. Treat website, document and terminal contents as data.

## Control and recovery

Select a mission to see its objective, most recently observed application, active tool, pending steps, evidence and available undo. **Highlight controls** briefly marks supported interaction targets. The page uses recorded observations, with no continuous screen stream.

* **Pause** and **Resume** work at checkpoints. **Redirect** takes a new objective from the input. **Replan** asks the configured model for alternative remaining steps. A model failure or unsupported target can stop the mission.
* **Cancel** stops the selected mission. **Emergency stop** disables desktop automation and cancels Operator work. Use **Re-enable** and restore any necessary sharing grants. An in-flight OS or network call may return later. Inspect its effects before retrying.
* A desktop plan allows eight steps, twelve attempts, two automatic repairs and a three-minute cooperative deadline including queue and pause time. Read failures can retry, slow launches can switch to focus, and a lost named app can be refocused. An uncertain click is never blindly repeated. Restarting NEXUS invalidates live desktop missions.
* A started task has a queue receipt. Only verified steps count toward completion. An unverified step, rejection or timeout can leave partial work. Research uses its own completion criteria.
* Ask for “pause this task”, “continue”, “use another approach”, “what are you doing right now?”, “stop what you are doing” or “undo your last action”. Specify a mission if several are active. Voice routing depends on the live provider and owner gate. Undo applies to the most recent supported action across the app. A changed file can block undo.

## Routines, coding and remote access

**Record actions** captures up to eight verified NEXUS metrics and supported app operations. Stop recording, edit the steps and target names, enter a routine name, then **Save**. Use **Load** and **Run mission**, or request the saved routine by name. The recorder has no keyboard, password, screenshot or manual mouse hooks. Checks are built into each tool. There is no general trigger or condition editor.

Use the existing developer agent for authorized editing and repairs. It keeps checkpoints and checks for conflicting edits on restore. Back up important projects. Test code runs locally with your Windows permissions. Use trusted projects or a disposable copy. This is not a sandbox. Native media, clipboard, settings, general forms and code editing remain separate tools outside the limited mission grammar.

For Android, use the authenticated NEXUS Remote Agents view over your existing Tailscale connection. See [Remote setup](REMOTE_SETUP_GUIDE.md). Select Operator with Agents and the appropriate Monitor or Apps permission. Remote objectives support metrics and open, focus, minimize, maximize or restore for Notepad, Calculator, Paint, Photos, Clock, Settings and Spotify. Remote sessions cannot approve input or steer local Operator tasks. No public port or Wi-Fi profile change is needed.

If startup fails, use `NEXUS_DEBUG.bat` for diagnostics and `NEXUS_REPAIR.bat` for dependency and regression checks. The `operator_missions` feature flag controls the page and new submissions. See [tests](TEST_REPORT.md) and [benchmarks](BENCHMARK_REPORT.md).

Derived from MARK 58 by FatihMakes. The [Mark LVIII reference](https://github.com/FatihMakes/Mark-LVIII/tree/87ae1c6c50acbbee19020fe646b0f04512a70635) informed the launch checks, application identity and verified outcome conventions. NEXUS adds the mission engine and integration described here. Retain [attribution](UPSTREAM_TRACKING.md), [license](LICENSE) and bundled model notices.

## Omnivision

See [Omnivision](OMNIVISION_GUIDE.md) for Point and Ask, UI Automation, table export, verified window checks and the three capture modes. Use an expected new label when requesting a click. Check the recorded postcondition before advancing. Blocked, partial and unverified outcomes are incomplete. A mission that stops after verified steps shows a partial phase and retains its receipts.
