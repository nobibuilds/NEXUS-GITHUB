# NEXUS command authorization

**Current behaviour, 23 December 2026:** `features.action_confirmations` is off, and every order runs
without a banner, dialog or question. Where this document says an action retains review or needs
approval, that applies only when the flag is switched on. Checks on the target window, credential
files, expired commands, sharing switches and the emergency stop still apply. Pairing a new phone
still needs approval on the computer.

## Why the prompts persisted

The old dispatcher assigned an approval title to every computer typing alias and every UI Automation input. Even with action_confirmations disabled, the dispatcher treated those categories as mandatory. The Operator worker then asked through its own waiting callback, and core/confirm.py forced its preference on for every Operator worker. The ordinary workflow preflight also assumed control actions had to be last. The parser had no literal Notepad typing step. Some action descriptions referred to an absent screen_agent.

## Policy and scope

Smart Autonomous Mode defaults on through features.smart_autonomous. The central decision in core/permissions.py returns ALLOW, DENY or REQUIRE_CONFIRMATION. The desktop action registry uses this decision under the foreground lock. A tool's confirmed parameter, a saved task, provider output, website or agent note cannot create the owner command.

* The unlocked local desktop is trusted for manually submitted commands. gui/window.py distinguishes the input line from quiz responses, clipboard actions and uploaded-file messages. gui/operator_page.py supplies local commands and explicit redirects. The live voice path requires an active owner verification event and the matching turn transcript. Phone traffic does not receive local desktop typing authority.
* core/command_scope.py carries a short-lived in-memory command. asyncio.to_thread carries it into provider workers. The Operator retains it across checkpoints and binds it only while dispatching a step. Nested registry calls inherit the same scope. The worker drops it on an unmatched redirect, expiry or emergency stop. Replacing a provider session discards its queued batches. The scope is never saved to disk. Ordinary task history can contain the command text.
* A matching Notepad command has one editor operation. For unsaved text, a verified empty native editor receives an undoable text insertion. For saved text, an exclusive UTF-8 file is opened in Notepad and checked against the editor and file contents. This avoids global key injection and Save As prompts. A different existing file fails without replacement. Identical text can be reopened without modifying the file. GUI-only requests are restricted to an owned, recognized Save As dialog and cannot switch to a native write.
* For screen workflows the named app, process, foreground, exact accessible control, role and requested effect matter. Supported navigation labels include View, Edit, Find, History and zoom controls in selected Windows apps. Find and Search fields must be empty and editable. UI Automation handles these steps with existing sharing grants. Coordinates, unknown effects, browser form submission and destructive changes retain review. Unverified targets stop.
* Background research profiles have no general desktop mutation capability. core/tasks/tools.py retains its tool restrictions. The Operator is the delegated desktop worker. Remote still enforces its authenticated monitor and routine apps scope. There is no separate installed Omnivision dispatcher in this project. The screen routes are actions/desktop_context.py, core/screenview.py, core/screenact.py and the vision and computer tools.

## Approval inventory

| Source | Responsible operation |
| --- | --- |
| core/permissions.py, core/action_loader.py, core/desktop_session.py | Action decision, sharing grants, input serialization, stopped session and approved target recheck |
| core/confirm.py, gui/window.py, gui/overlays.py, gui/command_center.py, gui/experience.py | One pending desktop decision, display, timeout, cancellation and delivery |
| core/operator_missions.py, actions/desktop_workflow.py | Await a required decision while keeping the input lock, or continue verified routine steps |
| main.py, core/undo.py | Memory and quit preferences, undo of consequential changes, provider session controls |
| actions/computer_settings.py, actions/window_control.py, actions/game_updater.py | Power, connectivity, closing other windows and scheduled shutdown |
| actions/background_tasks.py, actions/file_processor.py, actions/productivity.py | Attachment transfer, Python execution and planner deletion |
| core/phonegate.py | Compatibility stub for phone approvals |
| actions/browser_control.py, actions/dev_agent.py, actions/project_workspace.py | Browser credentials, form and navigation risks, coding and execution checks |
| remote/server.py, remote/permissions.py, remote/security.py, gui/remote_page.py | Device pairing, session validation and device capabilities |
| core/inputlock.py, core/voicelock, core/organizer_accounts.py | Local lock, owner gate and account consent |
| core/prompt.txt, providers, action descriptions, core/features.py | Routing, provider adapters, status reporting and defaults. They cannot supply approval. |

Run the regression suite with `python -m unittest tools.test_command_scope tools.test_operator`. The optional `python -m tools.test_command_live` opens real test windows and requires an idle Notepad session. It fails on any confirmation request. Never use a personal document as the fixture.
