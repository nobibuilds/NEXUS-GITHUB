# NEXUS 1.0.2 · Windows evidence · 13 December 2026

Filtered local test output from the [release procedure](RELEASE.md). The [matrix](VERIFICATION.md) defines the scope of each conclusion. The Windows host already had development tools. User paths and process IDs are omitted. Normal test diagnostics, intentional fault traces and unrelated output are omitted. The failed foreground assertion and two subsequent runs are preserved separately.

Package **NEXUS-1.0.2-x64.msi** · SHA-256 **0052B631414DADAD8301C4BFAB72B5A68255E231340508A2119CE4DA16D5F923**. The MSI is unsigned. Both self-tests below used disposable profiles. No live provider credentials, microphone recording or webcam capture were needed.

## Unit and integration cases

The media test used FFmpeg on the host and decoded real outputs. Provider and approval fixtures exercise the indicated code paths with controlled inputs.

~~~text
test_cancel_pending_reply (tools.test_agents_memory.WorkspaceTests.test_cancel_pending_reply) ... ok
test_denied_action_cannot_be_reported_as_success (tools.test_agents_memory.WorkspaceTests.test_denied_action_cannot_be_reported_as_success) ... ok
test_failed_publication (tools.test_agents_memory.WorkspaceTests.test_failed_publication) ... ok
test_pages (tools.test_agents_memory.WorkspaceTests.test_pages) ... ok
test_permissions (tools.test_agents_memory.WorkspaceTests.test_permissions) ... ok
test_persistence (tools.test_agents_memory.WorkspaceTests.test_persistence) ... ok
test_research_delegation (tools.test_agents_memory.WorkspaceTests.test_research_delegation) ... ok
test_routing_pause_restart (tools.test_agents_memory.WorkspaceTests.test_routing_pause_restart) ... ok
test_timeout_discards_response (tools.test_agents_memory.WorkspaceTests.test_timeout_discards_response) ... ok

test_default_microphone_failure_retries_without_reconnecting (tools.test_conversation.ConversationTests.test_default_microphone_failure_retries_without_reconnecting) ... ok
test_empty_or_invalid_native_call_never_becomes_action (tools.test_conversation.ConversationTests.test_empty_or_invalid_native_call_never_becomes_action) ... ok
test_history_and_preferences (tools.test_conversation.ConversationTests.test_history_and_preferences) ... ok
test_memory_refused_without_confirmation_ui (tools.test_conversation.ConversationTests.test_memory_refused_without_confirmation_ui) ... ok
test_memory_requires_explicit_approval (tools.test_conversation.ConversationTests.test_memory_requires_explicit_approval) ... ok
test_nested_provider_error_retains_rate_limit (tools.test_conversation.ConversationTests.test_nested_provider_error_retains_rate_limit) ... ok
test_push_to_talk_finishes_after_audio (tools.test_conversation.ConversationTests.test_push_to_talk_finishes_after_audio) ... ok
test_real_read_only_tool (tools.test_conversation.ConversationTests.test_real_read_only_tool) ... ok
test_schema_blocks_before_handler (tools.test_conversation.ConversationTests.test_schema_blocks_before_handler) ... ok
test_camera_release_on_codec_failure (tools.test_foundation.FoundationTests.test_camera_release_on_codec_failure) ... ok
test_cloud_manifest_imports_in_isolation (tools.test_foundation.FoundationTests.test_cloud_manifest_imports_in_isolation) ... ok
test_concurrent_memory_and_session (tools.test_foundation.FoundationTests.test_concurrent_memory_and_session) ... ok
test_dashboard_files_and_transport (tools.test_foundation.FoundationTests.test_dashboard_files_and_transport) ... ok
test_document_formats_and_confirmation (tools.test_foundation.FoundationTests.test_document_formats_and_confirmation) ... ok
test_message_gate_preserves_pending_action (tools.test_foundation.FoundationTests.test_message_gate_preserves_pending_action) ... ok
test_settings_recover_without_losing_original (tools.test_foundation.FoundationTests.test_settings_recover_without_losing_original) ... ok
test_shipped_tools_and_profiles (tools.test_foundation.FoundationTests.test_shipped_tools_and_profiles) ... ok
test_task_commit_and_reload (tools.test_foundation.FoundationTests.test_task_commit_and_reload) ... ok
test_browser (tools.test_desktop.DesktopTests.test_browser) ... ok
test_camera_frame (tools.test_desktop.DesktopTests.test_camera_frame) ... ok
test_capture_permissions (tools.test_desktop.DesktopTests.test_capture_permissions) ... ok
test_contention_and_stop (tools.test_desktop.DesktopTests.test_contention_and_stop) ... ok
test_files_detector_and_workflow (tools.test_desktop.DesktopTests.test_files_detector_and_workflow) ... ok
test_launch_requires_process_evidence (tools.test_desktop.DesktopTests.test_launch_requires_process_evidence) ... ok
test_mouse_keyboard_and_media_dispatch (tools.test_desktop.DesktopTests.test_mouse_keyboard_and_media_dispatch) ... ok
test_resource_monitor (tools.test_desktop.DesktopTests.test_resource_monitor) ... ok
test_volume_and_brightness_mismatch (tools.test_desktop.DesktopTests.test_volume_and_brightness_mismatch) ... ok
test_workflow_verification_gate (tools.test_desktop.DesktopTests.test_workflow_verification_gate) ... ok
test_deadline_and_reports (tools.test_productivity.ProductivityTests.test_deadline_and_reports) ... ok
test_examples (tools.test_productivity.ProductivityTests.test_examples) ... ok
test_google_metadata_only (tools.test_productivity.ProductivityTests.test_google_metadata_only) ... ok
test_health_cooldown_and_lock (tools.test_productivity.ProductivityTests.test_health_cooldown_and_lock) ... ok
test_invalid_date_leaves_original (tools.test_productivity.ProductivityTests.test_invalid_date_leaves_original) ... ok
test_pause_edit_cancel_delete (tools.test_productivity.ProductivityTests.test_pause_edit_cancel_delete) ... ok
test_recurring_completion_and_alarm (tools.test_productivity.ProductivityTests.test_recurring_completion_and_alarm) ... ok
test_recurring_research_and_brief (tools.test_productivity.ProductivityTests.test_recurring_research_and_brief) ... ok
test_restart_between_delivery_and_advance (tools.test_productivity.ProductivityTests.test_restart_between_delivery_and_advance) ... ok
test_restart_catchup_once (tools.test_productivity.ProductivityTests.test_restart_catchup_once) ... ok
test_voice_tool_and_rollback (tools.test_productivity.ProductivityTests.test_voice_tool_and_rollback) ... ok
test_approval_and_stop (tools.test_phase8.WorkflowTests.test_approval_and_stop) ... ok
test_approval_round_trip (tools.test_phase8.WorkflowTests.test_approval_round_trip) ... ok
test_dependency_permissions_and_cancellation (tools.test_phase8.WorkflowTests.test_dependency_permissions_and_cancellation) ... ok
test_focus_change (tools.test_phase8.WorkflowTests.test_focus_change) ... ok
test_handoff_after_restart (tools.test_phase8.WorkflowTests.test_handoff_after_restart) ... ok
test_only_header_proves_success (tools.test_phase8.WorkflowTests.test_only_header_proves_success) ... ok
test_organize_and_undo (tools.test_phase8.WorkflowTests.test_organize_and_undo) ... ok
test_personal_context (tools.test_phase8.WorkflowTests.test_personal_context) ... ok
test_plan_and_recovery (tools.test_phase8.WorkflowTests.test_plan_and_recovery) ... ok
test_privacy (tools.test_phase8.WorkflowTests.test_privacy) ... ok
test_projects (tools.test_phase8.WorkflowTests.test_projects) ... ok
test_read_boundaries (tools.test_phase8.WorkflowTests.test_read_boundaries) ... ok
test_real_dispatch (tools.test_phase8.WorkflowTests.test_real_dispatch) ... ok
test_corrupt_history_is_reported (tools.test_phase10.AudioAndStorage.test_corrupt_history_is_reported) ... ok
test_detector_start_failure_and_buffered_audio (tools.test_phase10.AudioAndStorage.test_detector_start_failure_and_buffered_audio) ... ok
test_muting_releases_stream_and_indicator (tools.test_phase10.AudioAndStorage.test_muting_releases_stream_and_indicator) ... ok
test_no_lan_listener_before_remote_requested (tools.test_phase10.AudioAndStorage.test_no_lan_listener_before_remote_requested) ... ok
test_revoke_disconnects_remote_and_discards_buffered_input (tools.test_phase10.AudioAndStorage.test_revoke_disconnects_remote_and_discards_buffered_input) ... ok
test_browser_start_failure (tools.test_phase10.FailureCases.test_browser_start_failure) ... ok
test_browser_worker_stops_and_timeout_cancels (tools.test_phase10.FailureCases.test_browser_worker_stops_and_timeout_cancels) ... ok
test_camera_absent_or_missing_dependency (tools.test_phase10.FailureCases.test_camera_absent_or_missing_dependency) ... ok
test_code_exit_status_overrides_output (tools.test_phase10.FailureCases.test_code_exit_status_overrides_output) ... ok
test_device_failure_releases_probe (tools.test_phase10.FailureCases.test_device_failure_releases_probe) ... ok
test_failed_code_save_preserves_source (tools.test_phase10.FailureCases.test_failed_code_save_preserves_source) ... ok
test_loopback_provider (tools.test_phase10.FailureCases.test_loopback_provider) ... ok
test_screen_analysis_cannot_replace_source (tools.test_phase10.FailureCases.test_screen_analysis_cannot_replace_source) ... ok
test_screenshot_no_overwrite_or_revoked_write (tools.test_phase10.FailureCases.test_screenshot_no_overwrite_or_revoked_write) ... ok
test_unsupported_messaging_no_typing (tools.test_phase10.FailureCases.test_unsupported_messaging_no_typing) ... ok
test_backup_read_blocked (tools.test_phase10.Storage.test_backup_read_blocked) ... ok
test_failed_sealing_does_not_write (tools.test_phase10.Storage.test_failed_sealing_does_not_write) ... ok
test_invalid_completed_task_does_not_poison_queue (tools.test_phase10.Storage.test_invalid_completed_task_does_not_poison_queue) ... ok
test_malformed_schedule (tools.test_phase10.Storage.test_malformed_schedule) ... ok
test_migrate_reopen_and_move_provider (tools.test_phase10.Storage.test_migrate_reopen_and_move_provider) ... ok
test_redaction (tools.test_phase10.Storage.test_redaction) ... ok
test_stop_joins_both_schedulers (tools.test_phase10.Storage.test_stop_joins_both_schedulers) ... ok
test_unreadable_setting_preserved (tools.test_phase10.Storage.test_unreadable_setting_preserved) ... ok
test_epic_no_game_launch (tools.test_release.Release.test_epic_no_game_launch) ... ok
test_failed_gpu_probe (tools.test_release.Release.test_failed_gpu_probe) ... ok
test_missing_network (tools.test_release.Release.test_missing_network) ... ok
test_no_false_summary (tools.test_release.Release.test_no_false_summary) ... ok
test_rejected_browser (tools.test_release.Release.test_rejected_browser) ... ok
test_shutdown_guard (tools.test_release.Release.test_shutdown_guard) ... ok
test_transcript_contract (tools.test_release.Release.test_transcript_contract) ... ok
test_memory_consent_and_recall (tools.test_acceptance.Inline.test_memory_consent_and_recall) ... ok
test_monitor_crud (tools.test_acceptance.Inline.test_monitor_crud) ... ok
test_operator_undo_confirmation (tools.test_acceptance.Inline.test_operator_undo_confirmation) ... ok
test_quit_confirmation (tools.test_acceptance.Inline.test_quit_confirmation) ... ok
test_coding_agent_inspection (tools.test_acceptance.Local.test_coding_agent_inspection) ... ok
test_copy_with_later_edits (tools.test_acceptance.Local.test_copy_with_later_edits) ... ok
test_desktop_folder_actions (tools.test_acceptance.Local.test_desktop_folder_actions) ... ok
test_flight_request (tools.test_acceptance.Local.test_flight_request) ... ok
test_inventory (tools.test_acceptance.Local.test_inventory) ... ok
test_media_roundtrip (tools.test_acceptance.Local.test_media_roundtrip) ... ok
test_memory_read_error_preserved (tools.test_acceptance.Local.test_memory_read_error_preserved) ... ok
test_missing_telemetry (tools.test_acceptance.Local.test_missing_telemetry) ... ok
test_other_topic_survives_refresh (tools.test_acceptance.Local.test_other_topic_survives_refresh) ... ok
test_protected_inputs (tools.test_acceptance.Local.test_protected_inputs) ... ok
test_safe_export (tools.test_acceptance.Local.test_safe_export) ... ok
test_safe_file_reversal (tools.test_acceptance.Local.test_safe_file_reversal) ... ok
test_tables (tools.test_acceptance.Local.test_tables) ... ok
test_weather_failure_is_not_a_forecast (tools.test_acceptance.Local.test_weather_failure_is_not_a_forecast) ... ok
Ran 110 tests in 20.932s
OK
~~~

## Provider suite

These 99 assertions use test doubles and local components. Microphone, audio, tool, network and model labels here describe the test harness. They do not certify live service, microphone or speaker use.

~~~text
  PASS  send_realtime_input accepts types.Blob
  PASS  Blob bytes counted
  PASS  dict / bytes / None also accepted
  PASS  TaskGroup survived the turn
  PASS  microphone reached the recogniser
  PASS  the tool ran
  PASS  both halves of the reply arrived
  PASS  audio reached the speaker
  PASS  the acknowledgement was SPOKEN, not just logged
  PASS  turn completed end to end
  PASS  fragmented, interleaved tool calls reassembled
  PASS  both turns' text arrived
  PASS  a fresh model is measured without TEST being pressed
  PASS  the answer is stored with the model it was measured on
  PASS  a stored answer is not measured again
  PASS  changing the model re-measures it
  PASS  server vision=True -> detected True
  PASS  server vision=False -> detected False
  PASS  wrapped as OpenAI functions
  PASS  no upper-case types survive at any depth
  PASS  names and order preserved
  PASS  no budget returns the input unchanged
  PASS  a count budget bites
  PASS  a size budget bites
  PASS  prompt mode lists the tools
  PASS  an invented tool name is not a call
  PASS  16k -> 24k has the right length
  PASS  same rate is not copied
  PASS  a round trip preserves the signal
  PASS  WAV in, 24k PCM out
  PASS  an odd trailing byte does not raise
  PASS  a broken voice is reported as the VOICE
  PASS  the voice's address is named
  PASS  a broken voice does not stop the answer
  PASS  an unreachable model is reported as the MODEL
  PASS  the model's address is named
  PASS  what it says out loud names the part too
  PASS  localhost:11434  ->  http://127.0.0.1:11434/v1
  PASS  http://localhost:11434/v1  ->  http://127.0.0.1:11434/v1
  PASS  http://localhost:11434/v1/  ->  http://127.0.0.1:11434/v1
  PASS  192.168.1.40:1234  ->  http://192.168.1.40:1234/v1
  PASS  https://openrouter.ai/api/v1  ->  https://openrouter.ai/api/v1
  PASS  https://api.openai.com  ->  https://api.openai.com/v1
  PASS  providers is never imported
  PASS  the ladder decision costs 76 us
  PASS  it said something before the tool started
  PASS  it also spoke the result afterwards
  PASS  the app was launched ONCE, not 1 times
  PASS  the turn still ended
  PASS  two identical calls share a signature
  PASS  different arguments do not
  PASS  key order does not make a call look new
  PASS  only recognised speech becomes 'You:'
  PASS  the answer in progress was not cancelled
  PASS  the injection was answered afterwards, not instead
  PASS  sentences survive main.py's space-join
  PASS  an emoji is not sent to the voice
  PASS  several are removed cleanly
  PASS  Japanese survives the emoji filter
  PASS  Chinese survives the emoji filter
  PASS  Korean survives the emoji filter
  PASS  Russian survives the emoji filter
  PASS  Arabic survives the emoji filter
  PASS  Hindi survives the emoji filter
  PASS  Greek survives the emoji filter
  PASS  Hebrew survives the emoji filter
  PASS  Turkish survives the emoji filter
  PASS  a whole block is removed
  PASS  text on both sides survives
  PASS  other tag spellings too
  PASS  a reply with no thinking is untouched
  PASS  an unterminated block is dropped, not spoken
  PASS  a tag split across chunks is still caught
  PASS  character-by-character streaming
  PASS  200 random chunk splits (200/200)
  PASS  a config saved before the budget existed still gets it
  PASS  a hosted endpoint is not limited
  PASS  an explicit choice wins
  PASS  a machine on the home network counts as local
  PASS  an empty or zero field means 'decide for me'
  PASS  every local preset carries a budget
  PASS  no cloud preset is limited
  PASS  the budget shrinks the prompt (2,532 -> 1,632)
  PASS  piper installed (skipped)
  PASS  the voice folder can be written to ([local path])
  PASS  a read-only install falls back to a per-user folder
  PASS  piper installed (skipped)
  PASS  named services are offered for background requests
  PASS  choosing one shows its form
  PASS  its address is filled in from the preset
  PASS  a typed model survives a redraw
  PASS  APPLY writes the config once
  PASS  the mode was stored
  PASS  all three slots were stored
  PASS  reopening shows MY OWN SETUP
  PASS  the local card is the selected one
  PASS  Ollama is remembered
  PASS  no slot reads 'not set'
  PASS  all 10 boxes ignore the wheel unless focused
99 passed, 0 failed
~~~

## test_voice_local-102

Windows speech synthesis supplied PCM to the local recognition path. No human voice sample.

~~~text
SAPI 'Open the window', 39942 samples at 24 kHz, 16 kHz recognition 0.00000
SAPI 'Hey Nexus', 38983 samples at 24 kHz, 16 kHz recognition 0.93506
PASS Windows detector emitted one callback and stopped
~~~

## test_command_center-102

~~~text
PASS splash visible then closed, reactor frames changed and offline timer stopped
Tray hide/restore passed
PASS: branding, commands, seven reactor states, audio delivery on Qt thread, playback timing, theme persistence, layouts, workspace and window modes
~~~

## test_phase9-102

Button inspection checked Qt bindings or menus. The test did not execute all button actions.

~~~text
Demo navigation passed
Page home OK
Page chat OK
Page vision OK
Page agents OK
Page tasks OK
Page memory OK
Page monitor OK
Page settings OK
Page logs OK
Inspected 50 enabled visible buttons. No signal or menu: []
PASS: navigation, signals, Markdown, tools, search, copy, retry, attachment, settings, agents, memory, logs, audio dispatch and scaling
~~~

## test_vision-102

~~~text
PASS: navigation, grants, local detection, fixture analysis, close and emergency stop
~~~

## test_productivity_ui-102

~~~text
Native system tray active
PASS: native planner, edits, background alert and agent while hidden, restore
~~~

## test_lifecycle-102

~~~text
PASS main entry and Qt quit: both schedulers joined before process exit
~~~

## test_uia_live-102

~~~text
status=done action=desktop_context verified=true source=foreground
status=done action=desktop_context verified=true source=uia
status=done action=desktop_context verified=true operation=set_value evidence="UIA readback"
status=done action=desktop_context verified=true operation=invoke evidence="UIA readback"
~~~

## test_window_control-102

First run. Windows declined focus.

~~~text
  PASS  found by its title alone, and nothing else matches it
  PASS  minimize: done, and the window really is minimized
  PASS  restore: done, neither minimized nor maximized
  PASS  maximize: done, and maximized
  PASS  snap_left from maximized: the visible frame is the left half of the work area
  PASS  snap_right: the right half
  FAIL  focus: it is the foreground window  (status=failed action=window_control app=Python reason="Python is not brought to the front - the window did not change" -- This did NOT happe)
  PASS  one monitor here: said plainly, nothing pretended
  PASS  moved to the (pretended) second monitor, and read back there
  PASS  ...the same size, inside that monitor
  PASS  and back to monitor 1 by its number
  PASS  asked for the monitor it is already on: says so, no harm
  PASS  a monitor that does not exist: refused, says how many there are
  PASS  an app with no window: failed, says so
  PASS  an unknown action: failed, lists the real ones
  PASS  one app's volume, for an app making no sound: says it has none to set
  PASS  no window of this process or what it runs in is offered
  PASS  a confirmation is put on screen instead of closing anything
  PASS  ...it lists what it would close, and keeps what was named
  PASS  cancelled: nothing closed (the test window is still there)
  PASS  closed politely, and the window is really gone
1 FAILED
~~~

## window-102-1

Unchanged test, first isolated retry.

~~~text
  PASS  found by its title alone, and nothing else matches it
  PASS  minimize: done, and the window really is minimized
  PASS  restore: done, neither minimized nor maximized
  PASS  maximize: done, and maximized
  PASS  snap_left from maximized: the visible frame is the left half of the work area
  PASS  snap_right: the right half
  PASS  focus: it is the foreground window
  PASS  one monitor here: said plainly, nothing pretended
  PASS  moved to the (pretended) second monitor, and read back there
  PASS  ...the same size, inside that monitor
  PASS  and back to monitor 1 by its number
  PASS  asked for the monitor it is already on: says so, no harm
  PASS  a monitor that does not exist: refused, says how many there are
  PASS  an app with no window: failed, says so
  PASS  an unknown action: failed, lists the real ones
  PASS  one app's volume, for an app making no sound: says it has none to set
  PASS  no window of this process or what it runs in is offered
  PASS  a confirmation is put on screen instead of closing anything
  PASS  ...it lists what it would close, and keeps what was named
  PASS  cancelled: nothing closed (the test window is still there)
  PASS  closed politely, and the window is really gone
ALL PASSED
~~~

## window-102-2

Unchanged test, second isolated retry.

~~~text
  PASS  found by its title alone, and nothing else matches it
  PASS  minimize: done, and the window really is minimized
  PASS  restore: done, neither minimized nor maximized
  PASS  maximize: done, and maximized
  PASS  snap_left from maximized: the visible frame is the left half of the work area
  PASS  snap_right: the right half
  PASS  focus: it is the foreground window
  PASS  one monitor here: said plainly, nothing pretended
  PASS  moved to the (pretended) second monitor, and read back there
  PASS  ...the same size, inside that monitor
  PASS  and back to monitor 1 by its number
  PASS  asked for the monitor it is already on: says so, no harm
  PASS  a monitor that does not exist: refused, says how many there are
  PASS  an app with no window: failed, says so
  PASS  an unknown action: failed, lists the real ones
  PASS  one app's volume, for an app making no sound: says it has none to set
  PASS  no window of this process or what it runs in is offered
  PASS  a confirmation is put on screen instead of closing anything
  PASS  ...it lists what it would close, and keeps what was named
  PASS  cancelled: nothing closed (the test window is still there)
  PASS  closed politely, and the window is really gone
ALL PASSED
~~~

## native-launch

~~~text
PASS open_app verified a new Character Map process and Win32 confirmed a visible child window
~~~

## audit-final-102

~~~text
Checked 4031 embedded Python module names including retained Vision code.
Validated setup configuration shapes for Gemini, OpenAI and Ollama without live requests.
154 Python files parsed. 2973 distribution hashes matched.
No hand-control matches in scanned source, dependencies or packaged paths.
File actions: automation_status, background_tasks, browser_control, code_helper, computer_control, computer_settings, desktop_context, desktop_control, desktop_workflow, dev_agent, file_controller, file_processor, flight_finder, game_updater, image_objects, open_app, productivity, project_workspace, reminder, routines, send_message, video_player, weather_report, web_search, window_control, youtube_video
Inline: close_camera, manage_monitor, recall_memory, save_memory, screen_process, shutdown_jarvis, system_status, undo
Blank image: YuNet no faces, SFace finite vector length 128
Temporary file create, read, rename and copy verified on disk.
~~~

## public-adapters

Public queries used Oslo and the Python standard library documentation. Neither returned usable live results.

~~~text
BLOCKED weather URLError <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1011)>
[WebSearch] ⚠️ DDG text() failed: error sending request for url (https://search.brave.com/search?q=Python+standard+library+documentation&source=web) > operation timed out
BLOCKED public search returned no usable links
~~~

## installation-102

In-place upgrade from 1.0.1 on this host. The installer returned exit code 0.

~~~text
Upgrade 0
NEXUS 1.0.2 verified 2973 installed files and both shortcuts.
Packaged smoke passed. 26 actions, 8 agents, 9 pages.
PortAudio   /   9 input and 6 output names
OpenCV 4.14.0   /   2 camera devices
English wake recognition   /   Available
~~~

## Folder runtime report

~~~text
{
  "devices": "PortAudio   /   9 input and 6 output names\nOpenCV 4.14.0   /   2 camera devices\nEnglish wake recognition   /   Available",
  "setup": "Offline profile saved, camera and mic disabled",
  "agents": [
    "coding",
    "desktop",
    "files",
    "general",
    "productivity",
    "projects",
    "researcher",
    "system"
  ],
  "providers": [
    "elevenlabs",
    "openai_compat",
    "pipeline",
    "piper",
    "system_tts",
    "whisper"
  ],
  "actions": [
    "automation_status",
    "background_tasks",
    "browser_control",
    "code_helper",
    "computer_control",
    "computer_settings",
    "desktop_context",
    "desktop_control",
    "desktop_workflow",
    "dev_agent",
    "file_controller",
    "file_processor",
    "flight_finder",
    "game_updater",
    "image_objects",
    "open_app",
    "productivity",
    "project_workspace",
    "reminder",
    "routines",
    "send_message",
    "video_player",
    "weather_report",
    "web_search",
    "window_control",
    "youtube_video"
  ],
  "plugins": 0,
  "native": "PortAudio, both ONNX models, Qt, Windows automation and Playwright driver loaded",
  "table": "CSV to XLSX round trip, 2 rows",
  "pages": [
    "home",
    "chat",
    "vision",
    "agents",
    "tasks",
    "memory",
    "monitor",
    "settings",
    "logs"
  ],
  "demo": [
    "home",
    "vision",
    "memory",
    "tasks",
    "monitor",
    "logs",
    "compact",
    "settings",
    "chat",
    "vision",
    "agents"
  ],
  "metrics": {
    "cpu": 22.4,
    "mem": 78.6,
    "net": 0.023481071214023465,
    "gpu": 18.0,
    "tmp": -1.0
  },
  "passed": true
}
~~~

## Installed runtime report

~~~text
{
  "devices": "PortAudio   /   9 input and 6 output names\nOpenCV 4.14.0   /   2 camera devices\nEnglish wake recognition   /   Available",
  "setup": "Offline profile saved, camera and mic disabled",
  "agents": [
    "coding",
    "desktop",
    "files",
    "general",
    "productivity",
    "projects",
    "researcher",
    "system"
  ],
  "providers": [
    "elevenlabs",
    "openai_compat",
    "pipeline",
    "piper",
    "system_tts",
    "whisper"
  ],
  "actions": [
    "automation_status",
    "background_tasks",
    "browser_control",
    "code_helper",
    "computer_control",
    "computer_settings",
    "desktop_context",
    "desktop_control",
    "desktop_workflow",
    "dev_agent",
    "file_controller",
    "file_processor",
    "flight_finder",
    "game_updater",
    "image_objects",
    "open_app",
    "productivity",
    "project_workspace",
    "reminder",
    "routines",
    "send_message",
    "video_player",
    "weather_report",
    "web_search",
    "window_control",
    "youtube_video"
  ],
  "plugins": 0,
  "native": "PortAudio, both ONNX models, Qt, Windows automation and Playwright driver loaded",
  "table": "CSV to XLSX round trip, 2 rows",
  "pages": [
    "home",
    "chat",
    "vision",
    "agents",
    "tasks",
    "memory",
    "monitor",
    "settings",
    "logs"
  ],
  "demo": [
    "home",
    "vision",
    "memory",
    "tasks",
    "monitor",
    "logs",
    "compact",
    "settings",
    "chat",
    "vision",
    "agents"
  ],
  "metrics": {
    "cpu": 27.5,
    "mem": 77.9,
    "net": 0.2871432424217817,
    "gpu": 17.0,
    "tmp": -1.0
  },
  "passed": true
}
~~~
