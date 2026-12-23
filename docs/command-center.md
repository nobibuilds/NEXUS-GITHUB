# NEXUS command center

Launch **NEXUS.cmd**. First-run setup offers Gemini or a custom provider. When a provider connects, the command field becomes available. The microphone control mutes input. The camera control starts or stops the local preview. **Workspace** opens the file drop zone, routines, app controls and extended tools. Results and media share the same center display in both views.

![Native command center in a clean offline profile](nexus-command-center.png)

| Window control | Behavior |
| --- | --- |
| Drag title bar | Move the window |
| Double-click title bar or use the square button | Maximize or restore |
| Fullscreen button or F11 | Enter or exit fullscreen |
| Overlay / Expand | Toggle the compact always-on-top window and restore the previous geometry |
| Tray | Hide the window. Click its NEXUS notification icon or choose Restore NEXUS to bring it back. |
| Close or tray menu Quit | Exit the application |

Settings contains provider setup, audio devices, appearance, identity, plugins, theme presets, motion, tray preferences and independent sound cues. Activate a preset to apply and save it. Use Appearance for a custom accent. **About NEXUS** includes upstream attribution.

| Reactor state | Source and display |
| --- | --- |
| Offline | No connected provider. Dim geometry with a stationary display after startup. |
| Idle | Connected but sleeping or muted. Slow rotation. |
| Listening | Session listening state. Microphone amplitude controls the pulse. |
| Thinking | Request processing. Segmented rings rotate. |
| Speaking | Output state and timestamped speech amplitudes. The waveform and pulse follow the audio playback clock. |
| Executing | A dispatched tool is active. Moving segments indicate ongoing work without a fabricated percentage. |
| Error | Runtime error event. Red warning animation. |

The screenshot uses a clean offline profile. Telemetry comes from the host. The camera indicator reflects active streams and camera sensors. Open NEXUS Vision on the navigation rail to inspect a frame, screenshot or file.

## Voice controls

Use Customize Assistant for reply style and language. The Engine & Providers panel can list models and test connectivity while the dashboard stays interactive. The conversation panel displays typed commands and recognized speech. Microphone and playback animation follow the measured signal; silence during a provider check is normal. See the project README for first-run setup, wake activation and push-to-talk.

## Productivity

Choose Tasks and Automations on the navigation rail. The agenda combines planner items and saved routines. Select a row to see its schedule and most recent result. Today and This week provide progress reports. Use Agent activity to check jobs and AI Agents for full execution logs. Tray keeps scheduling active. Close exits the application.

## Phase 9 keyboard guide

| Shortcut | Destination or action |
| --- | --- |
| Ctrl+1 through Ctrl+3 | Command Center, Conversations, NEXUS Vision |
| Ctrl+4 through Ctrl+6 | AI Agents, Tasks and Automations, Personal Memory |
| Ctrl+7 through Ctrl+9 | System Monitor, Settings, Activity and Security Logs |
| Ctrl+Alt+F9 | Restore and focus the command field on Windows. Settings displays the available scope. |
| Ctrl+K | Return to the command field |
| Ctrl+F | Search the conversation in this session |
| F4 / F11 / Esc | Toggle microphone mute, toggle fullscreen, interrupt the assistant |
| Ctrl+Alt+Pause | Stop cooperative desktop actions and revoke session sharing |

The title bar controls open the extended workspace, float the assistant, send it to the tray and toggle fullscreen. In compact mode use the floating-window icon to expand. On narrow windows the transcript has its own destination under Ctrl+2. Select the paperclip to choose a file or a project folder. The attachment remains selected until removed. The connected assistant receives the existing upload notice on selection.

Copy uses the current selection or the last visible message. Regenerate asks for confirmation before sending the last request again. This may repeat an action. Tool rows expand to show timestamps and verification status. The conversation view holds the most recent 160 turns in memory. Search prior saved turns through Personal Memory if local history is enabled. The logs page shows up to 400 session events. It is not a permanent audit archive.

Sound cues are independently switchable in Settings. Repeated cues are rate-limited. Scheduled alarms retain the existing system beep. Reduced motion disables automatic reactor rotation and page fades. The level display still responds to audio.
