# Feature verification · NEXUS 1.0.2 · Windows x64

**Conditional classroom demonstration only. Full acceptance remains open.** This matrix supersedes the cumulative feature claims in earlier phase reports. It inventories the nine views, all 26 file actions, eight inline tools, integrations and major advertised workflows. A row covers only the behavior named. Historical upstream release notes are not a list of installed plugins.

[Observed results](EVIDENCE.md) contain the named test cases, native checks and packaged report. PASS means the described outcome was observed. PARTIAL means a narrower path or fixture passed. FAIL means a claim is contradicted by implementation or a check failed. BLOCKED means a prerequisite is missing. UNTESTED means no functional acceptance run. Provider loading alone earns no live-service credit. No live provider grade is inherited from an older revision.

**92 checks** · 44 PASS, 36 PARTIAL, 1 FAIL, 9 BLOCKED, 2 UNTESTED. These are scoped capabilities, not independent estimates of reliability. A local subtest can pass while its broader workflow remains open. All inline tests supplied calls directly unless noted.

## Application and pages

| Capability | Result | Evidence or boundary |
|---|---|---|
| Native startup and orderly quit | PASS | test_lifecycle observed exit 0 and both scheduler threads joined. Packaged report records the wizard and all pages. |
| Splash and entrance animation | PASS | test_command_center observed a visible splash, its dismissal, different rendered reactor frames and a stopped offline timer. Animation frame rate was not benchmarked. |
| Offline first run, device inventory and default privacy | PASS | Packaged self-test saved offline setup with mute, history off and camera startup refused. Nine input and six output names, two camera entries enumerated. |
| Provider settings schema | PASS | audit-final-102 built offline Gemini Live, OpenAI and Ollama settings and checked the mode or required fields using fixture values. |
| First-run cloud setup, device switching and login startup | PARTIAL | Configuration paths exist. No cloud sign-in, physical switch or actual Windows login cycle tested. |
| Command Center states, signal delivery and compact mode | PASS | test_command_center checked seven reactor states with controlled events, Qt-thread delivery, playback timing and window modes. Packaged report entered compact then returned to Settings. |
| Window sizes, fullscreen, tray and restore | PASS | test_command_center reports layouts, window modes and tray hide/restore. test_phase9 checked all routes at reduced width. |
| Keyboard navigation, appearance and settings dialogs | PASS | test_phase9 exercised Ctrl+7, Ctrl+K, Ctrl+F, themes and opened five settings panels. test_command_center checked theme persistence. |
| Physical global shortcuts, multiple displays and display scaling | PARTIAL | Hotkey callback and geometry checks ran. Other applications, OS registration conflicts and physical DPI changes need manual testing. |
| Demo menu | PASS | test_phase9 opened Ctrl+Shift+D. The installed report lists all 11 routes. Camera and microphone remained disabled during navigation. |
| Enabled button bindings | PASS | test_phase9 inspected 50 enabled visible push buttons across nine routes. Each had a connection or menu. Hidden states, menus and the outcomes of every possible click remain outside this check. |
| Conversations display | PASS | test_phase9 checked streamed UI events, Markdown, code highlighting, search, tool expansion and file/folder attachment state. |
| Clipboard, retry and Stop end to end | PARTIAL | test_phase9 used a clipboard mock, interruption callback and confirmed/cancelled resubmission. Live provider response remains unverified. |
| NEXUS Vision | PARTIAL | test_vision loaded a still, ran the local detector, rejected ungranted capture, cancelled a timer and stopped sharing. Answer was a test fixture. |
| AI Agents page | PASS | test_phase9 and test_pages exercised queue controls against isolated stores. Eight profiles discovered. |
| Tasks and Automations page | PASS | test_productivity_ui entered an assignment, paused, resumed, saved a project at 35% and checked the report. |
| Personal Memory page | PASS | test_pages, test_phase9 and test_persistence exercised UI operations, retrieval, edits, export and deletion using temporary data. |
| System Monitor live CPU, RAM, network and GPU | PASS | Installed report sampled CPU 27.5%, RAM 77.9%, network 0.28714 MiB/s and GPU 17%. test_missing_network, test_missing_telemetry and test_failed_gpu_probe covered failed probes. |
| Temperature | BLOCKED | Thermal probe returned -1. No supported reading on this run. |
| Activity and Security Logs | PASS | test_phase9 exercised the log view and filtering. test_redaction checked sensitive patterns. These are session events, not an immutable audit trail. |
| Sound cues, legacy workspace, avatar, quiz and review | PARTIAL | test_phase9 checked five generated WAV buffers and mocked playback dispatch. Workspace toggled in test_command_center. Audibility and individual legacy panels untested. |

## Intelligence, personal data and background execution

| Capability | Result | Evidence or boundary |
|---|---|---|
| Gemini Live, voice and natural follow-up | BLOCKED | No live credentials used. A provider conversation and real interruption were not demonstrated on this build. |
| OpenAI and compatible HTTP provider | PARTIAL | test_loopback_provider exercised a controlled HTTP service, plus rate-limit parsing in test_nested_provider_error_retains_rate_limit. No real account call. |
| Ollama and optional Whisper, Piper and ElevenLabs | BLOCKED | No validated local model service, optional weights or paid voice account in the acceptance profile. |
| Audible TTS quality, personality, English and Urdu | UNTESTED | No intelligibility, translation or persona scoring on this release. |
| Local English wake recognizer with synthesized speech | PASS | test_voice_local-102 used the Windows recognizer. One Hey Nexus callback at 0.93506, unrelated speech scored 0.00000 and the worker stopped. This is a two-phrase check. |
| Wake word, push-to-talk and mute | PARTIAL | Synthetic Windows wake speech and controlled capture checks |
| Provider failure and audio recovery | PARTIAL | test_default_microphone_failure_retries_without_reconnecting, test_detector_start_failure_and_buffered_audio and HTTP fixtures covered errors. Live failover remains open. |
| Tool registry and schema guards | PASS | audit-final-102 enumerated 26 file declarations and eight inline tools. test_shipped_tools_and_profiles, test_schema_blocks_before_handler and test_empty_or_invalid_native_call_never_becomes_action checked rejection paths. |
| Conversation history and explicit facts | PASS | test_persistence checked opt-in, excluded turns, text search, JSON export, forget and delete. test_concurrent_memory_and_session exercised concurrent saves. |
| Personalized model recall and automatic learning | PARTIAL | test_personal_context and test_history_and_preferences covered bounded local context. No live model evaluation. |
| Agent scheduling and boundaries | PASS | test_routing_pause_restart, test_permissions, test_cancel_pending_reply, test_timeout_discards_response and test_handoff_after_restart checked lifecycle and dependency state. |
| General, research, coding, desktop, productivity, files, projects and system agent intelligence | PARTIAL | Eight profiles loaded. test_research_delegation used supplied model outputs. No live plan, research accuracy or generated deliverable certified. |
| Reminder parsing, recurrence and restart | PASS | test_examples, test_restart_catchup_once, test_recurring_completion_and_alarm, test_pause_edit_cancel_delete and test_invalid_date_leaves_original checked timestamps and state. |
| Deadlines, assignments, exams, projects, notes, goals and reports | PARTIAL | test_deadline_and_reports and native planner covered local reporting, assignment and project progress. Every category and weekly delivery not independently exercised. |
| Background scheduling while hidden | PASS | test_productivity_ui observed a real timer notice signal and task completion under the native tray with a fixture answer. OS banner visibility unverified. |
| Briefings, scheduled research, suggestions and health alerts | PARTIAL | test_recurring_research_and_brief verified scheduling and researcher handoff. test_health_cooldown_and_lock exercised suppression. Live research, news, personalization and prolonged monitoring untested. |
| Calendar and Gmail | PARTIAL | test_google_metadata_only checked read-only data handling using fixtures. Google OAuth and live data remain unverified. |
| Dashboard and remote access | PARTIAL | test_dashboard_files_and_transport, test_no_lan_listener_before_remote_requested and test_revoke_disconnects_remote_and_discards_buffered_input. No phone pairing or WAN acceptance. |
| Managed relay, Academy add-ons, Face Lock and third-party plugins | BLOCKED | Compatibility stubs and template only. Packaged plugin count zero. No licensed integrations or biometric access control demonstrated. |
| Cloud deployment and messaging bridge | BLOCKED | test_cloud_manifest_imports_in_isolation only checks an import boundary. No deployment or external bridge credentials. |
| Secrets and recovery | PASS | test_migrate_reopen_and_move_provider, test_failed_sealing_does_not_write, test_unreadable_setting_preserved and test_corrupt_history_is_reported verified isolated profiles and failure behavior. |
| Protection against damaged memory and sensitive files | PASS | test_memory_read_error_preserved retained the unreadable store. test_protected_inputs and test_backup_read_blocked rejected sensitive file examples and an unapproved listing. |
| Approval, emergency stop and concurrency | PASS | test_contention_and_stop, test_focus_change, test_approval_and_stop, test_capture_permissions and test_vision verified specific gates and stop paths. |
| Resistance to malicious content | PARTIAL | test_only_header_proves_success and test_read_boundaries covered specific trust boundaries. No general guarantee for model interpretation or external plugins. |

## Action-level verification

| Action | Result | Evidence or boundary |
|---|---|---|
| automation_status | PASS | test_inventory called the real registry, checked 34 declarations, read the flight permission and origin schema and rejected an unknown entry. |
| background_tasks | PARTIAL | Task engine tested, live voice-to-report workflow unverified. |
| browser_control | PARTIAL | test_browser ran real local Chrome typing, rejection of truncated input, click and readback. Public site workflows untested. |
| code_helper | PARTIAL | test_failed_code_save_preserves_source and test_code_exit_status_overrides_output checked failed writes and process results. No live generation. |
| computer_control | PARTIAL | test_window_control verified close by name on all three runs. test_mouse_keyboard_and_media_dispatch used controlled input APIs. |
| computer_settings | PARTIAL | test_volume_and_brightness_mismatch rejected failed changes. No power, network or physical adjustments made. |
| desktop_context · accessible Windows controls | PASS | test_uia_live-102 verified foreground and UI Automation queries, field readback and button invocation on a disposable Windows application. |
| desktop_control | PARTIAL | test_desktop_folder_actions verified list, counts, organization, collision protection and archiving in a temporary folder. Actual desktop and wallpaper were left alone. |
| desktop_workflow · ordered dispatch | PASS | test_real_dispatch completed two real project steps. test_workflow_verification_gate stopped after an unverified second step. |
| dev_agent | PARTIAL | test_coding_agent_inspection read a disposable project, excluded protected text, rejected invalid paths, checked Python and JSON syntax and verified idle status. No autonomous edits or live planning. |
| file_controller · create, read, rename, copy, group and undo | PASS | audit-final-102 read the temporary files back. test_organize_and_undo preserved a conflict and reversed the move. No general delete certification. |
| file_controller · collisions and undo conflicts | PASS | test_safe_file_reversal restored binary bytes and preserved newer files. test_copy_with_later_edits refused to erase a copied folder after new content appeared. |
| file_processor · CSV, TSV, XLSX and JSON | PASS | test_tables covered stats, sort, filter and export. test_safe_export checked formula-like text, duplicate headers and collisions. Installed report verified CSV to XLSX with two rows. |
| file_processor · local media operations with external FFmpeg | PASS | test_media_roundtrip used a generated video and tone, extracted a frame and audio, compressed, converted, trimmed, decoded outputs and rejected invalid inputs. Host FFmpeg was on PATH. |
| file_processor · other formats and analysis | PARTIAL | test_document_formats_and_confirmation and test_files_detector_and_workflow covered document subsets. Legacy XLS/ODS readers are optional. No live AI analysis or transcription verified. |
| flight_finder | PARTIAL | test_flight_request checked URL construction, date rejection, route mismatch and capture permission. Google Flights availability and pricing were not verified. No booking. |
| game_updater · automatic Epic update | FAIL | Epic launcher calls cannot verify or perform automated updates. Misleading game launch removed. test_epic_no_game_launch confirms manual handoff only. |
| game_updater · Steam | PARTIAL | test_shutdown_guard checked missing and installed manifests with no real shutdown. Download, install and OS schedules untested. |
| image_objects | PARTIAL | Actual HOG detector ran on blank images and found zero candidates. No labeled positive evaluation or generic object classification. |
| open_app · launch by executable | PASS | native-launch observed a new Character Map process and an independently verified visible window. test_launch_requires_process_evidence covered refusal. |
| open_app · natural-language discovery | PARTIAL | A launch by executable name worked. No model-mediated request or general app name discovery certified. |
| productivity | PASS | test_examples and test_voice_tool_and_rollback exercised local requests and rollback. |
| project_workspace | PASS | test_projects identified a syntax error, surveyed the folder and distinguished passing and failing test projects. VS Code integration untested. |
| reminder | PARTIAL | In-app scheduler verified. External scripts require separate Python and OS acceptance. |
| routines | PARTIAL | Local engine and scenario tests passed. Every model-routed edit and quiet-hours path remains unverified. |
| send_message | PARTIAL | test_message_gate_preserves_pending_action and test_unsupported_messaging_no_typing. No message sent. |
| video_player | PARTIAL | test_rejected_browser verified launch refusal. Real HUD decoding, seek and playback unverified. |
| weather_report | BLOCKED | public-adapters failed TLS issuer verification on an Oslo request. test_weather_failure_is_not_a_forecast checked timeout handling. test_missing_telemetry distinguishes unknown precipitation from zero. No live forecast verified. |
| web_search | BLOCKED | public-adapters logged a timeout for the fixed Python documentation query and returned no usable links. No price or public research acceptance. |
| window_control · single display operations | PASS | test_window_control-102 and both retries verified minimize, maximize, restore, snap, refusal and close on an isolated window. The second display was simulated. |
| window_control · foreground focus | PARTIAL | First run failed the foreground assertion and the action correctly reported failure. Both isolated repeats passed 21 checks. Windows may decline activation. |
| youtube_video | PARTIAL | test_transcript_contract used installed API types with fixture captions. test_no_false_summary and test_rejected_browser verified failure paths. Live service untested. |
| system_status | PASS | test_real_read_only_tool returned CPU data through the native call handler. test_resource_monitor checked the system snapshot. |
| screen_process | PARTIAL | test_capture_permissions denied unapproved capture. test_camera_frame encoded a controlled frame. No real screenshot sent for analysis. |
| close_camera | PARTIAL | test_camera_release_on_codec_failure and test_vision verified release/error paths. Physical device and voice route unverified. |
| manage_monitor · topic management | PASS | test_monitor_crud exercised inline add, list and removal, including Urdu and ambiguous deletion. test_other_topic_survives_refresh preserved simultaneous edits during a controlled refresh. |
| manage_monitor · live news alerts | BLOCKED | No live refresh or delivery confirmed. The public search probe returned no usable results. |
| shutdown_jarvis | PARTIAL | test_quit_confirmation verified refusal and one approved request to a test UI. test_lifecycle covered real shutdown separately. No live model-initiated exit. |
| save_memory · inline confirmation and storage | PASS | test_memory_consent_and_recall drove the handler and confirmation callback. Refusal created no file. Approval saved a real record in a temporary profile. |
| recall_memory · inline query | PASS | test_memory_consent_and_recall verified the inline result contained the previously approved fact. The test supplied tool arguments directly. |
| undo · inline confirmation and reversal | PASS | test_operator_undo_confirmation listed a created file, preserved it on refusal and verified removal on approval. Test UI callbacks supplied the decisions. |

## Distribution and removed capability

| Capability | Result | Evidence or boundary |
|---|---|---|
| MSI upgrade 1.0.1 to 1.0.2 | PASS | installation-102 recorded exit 0, executable version, 2,973 verified files, both shortcuts and the installed self-test. |
| Standalone folder runtime | PASS | Packaged self-test ran with Python excluded from PATH, loaded Qt, PortAudio, automation, Playwright and both models. audit-final-102 checked 2,973 hashes. |
| Gesture mouse removal | PASS | audit-final-102 parsed 154 application Python files and checked dependencies, 2,973 packaged paths and 4,031 embedded Python module names. No matching hand-control imports, registrations or packaged components. |
| Retained vision inference | PASS | audit-final-102 ran bundled YuNet on a blank image with no face and SFace produced 128 finite features. test_vision ran person detection. This does not establish accuracy. |
| Real webcam, positive recognition, live screenshot semantics | UNTESTED | Device enumeration, synthetic frames and provider fixtures cannot substitute for these checks. |
| Clean Windows VM, signing and distribution readiness | BLOCKED | No fresh VM or signing identity. See [release record](RELEASE.md) for MSI results. |
