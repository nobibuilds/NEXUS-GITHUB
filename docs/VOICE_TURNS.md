# Voice turns

NEXUS uses one speaking turn at a time. Select **Voice settings** to choose the microphone, speaker, wake word, inactivity timeout and push-to-talk. Use **Stop speaking** or **Esc** to end a reply. On a phone, hold the microphone button to speak and release it to submit.

| Indicator | Behavior |
| --- | --- |
| IDLE | Waiting for a connection, microphone access or the wake word. |
| LISTENING | Ready for the next command, subject to mute, push-to-talk and Owner Voice Lock. |
| PROCESSING | Input is closed while NEXUS prepares a reply. |
| SPEAKING | A single playback queue owns the speaker. The microphone stays gated through the device output delay and a short settling interval. |

The desktop audio device stays open to avoid repeated device setup. During a reply its callback discards input before wake detection, voice activity detection, speaker verification or transmission. Capture timestamps and a per-turn counter reject delayed blocks. After playback, NEXUS clears partial speech and resumes listening automatically. Wake-word timeout, privacy mute and push-to-talk still apply.

Gemini Live keeps its streaming output and session resumption. Stopping a reply keeps the session. NEXUS discards the rest of that reply and reconnects only if it never ends. The local pipeline cancels its current generation on a manual stop. An unavailable speaker leaves text replies visible. Recognition errors and stalled replies release the capture gate. Owner verification failures still block voice commands.

Background missions run on the task engine. The agent count and tool indicators are independent of the voice phase. Stop speaking only affects the current answer. Use the mission controls to pause or cancel a task.

For tests see [the current test report](../TEST_REPORT.md).