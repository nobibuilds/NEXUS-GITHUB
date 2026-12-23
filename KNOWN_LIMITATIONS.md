# Live session and repeated commands

- The fixes of 23 December 2026 were tested against a simulation of Gemini Live, not the real service, a microphone or a phone.
- NEXUS decides whether a new message refers to an earlier action by comparing words. If you ask for the same action again in words that share nothing with it, NEXUS asks what you mean. Naming the app or saying "again" always works.
- Gemini Live has no command to stop generating. After Stop, the rest of the reply still arrives and is discarded, so the next answer can start a few seconds later.
- A message sent while a tool is running waits for that tool, for up to 6 seconds. After that the tool continues and its result follows.
- Research still depends on Gemini and the search service answering. When every model fails, it ends with a reason after about 12 minutes of waiting.

# NEXUS 2.0 development boundaries

- This is an incremental source update. Existing installed executables, packaging version and active sessions are unchanged. No migration of personal settings is needed for the workspace launcher.
- Mission reuse is opt-in and limited to verified routine windows and metrics. Arbitrary cross-session desktop replay, unrestricted learned workflows and automatic production self-modification are disabled. Language and correction handling are bounded by supported forms and configured models.
- A transient dialog can clear and return focus. Persistent or uncertain dialogs block input. OCR, custom accelerated surfaces, mixed physical monitor configurations and localized Store apps remain environment-dependent.
- The PowerPoint exporter paginates a cited report. Read-back verifies text, not visual fit for every font, factual truth or substantive agreement of sources. Model responses were simulated for research verification.
- Application audio was tested with synthetic callbacks and an actual silent output stream. Live owner matching, real-world speech quality, remote phone reconnection and provider performance across paid services remain unverified. Attempt budgets are per call. No new provider was activated.
- Public and private API integrations beyond the tested workflows were not exhaustively exercised. No claim of universal autonomy or zero failure outside the sampled tests is made.

# Current execution boundaries

- Windows Standard Calculator was tested in English. UI automation supports single binary integer expressions with integer results up to the adapter's size limit. Other modes, localized display strings and unsupported number formats can yield blocked or unverified results. Existing calculations are preserved by requesting another window, which Windows may refuse. Calculator windows used for testing can remain open.
- Exact rational arithmetic supports basic infix operations and selected verbal forms. General mathematical prose and unrestricted multilingual conversation still depend on providers. English, Roman Urdu and Urdu continuation commands use a limited phrase set.
- A foreground change during OCR can still interrupt a workflow. No background capture of a different window is used to force completion. Client capture requires an accessible, responsive window. Accelerated surfaces, incomplete trees and protected desktops can remain unreadable. Grid extraction requires aligned rows. OCR can miss or misread values. Spreadsheet read-back checks the extracted data.
- Settings opens the verified Chrome settings root in the controlled profile. Chrome may require a separate profile when the main profile is busy. No profile settings were changed. Other apps do not have a universal Settings navigator.
- The coding fixture exercises one reproducible Python syntax repair with source access, checkpoint and tests. Project changes and other consequential actions retain safeguards. A spoken stop requires a released transcript. Live microphone, speaker matching with the owner's profile, cloud audio playback and physical phone operation were not tested in this update.
- Existing packaged executables and running sessions are separate from the updated source. The release ZIP uses the source launcher. No settings, voice profiles or private databases are shipped.

# Known limitations · NEXUS 1.1.0

These are true today and are not planned to be hidden. Each item says what you would notice.

## Not yet verified on your hardware

- **No part of 1.1.0 has run on your Windows PC yet.** It was built and tested in a Linux sandbox: offscreen Qt, no microphone, no speaker, no phone, and no search-engine access. Every "PASS" in `TEST_REPORT.md` says whether it was simulated.
- The model tool-selection benchmark (`--mode live`) has not been run, because it needs your Gemini key. The 98% target is unmeasured.
- Voice Lock accuracy numbers come from public speech recordings, not your voice.

## Research

- Search engines can rate-limit or block automated queries. DuckDuckGo is the default, free and keyless, but it sometimes returns nothing. Add a Brave, Tavily or SearXNG provider in `plugin_config.research` for reliability.
- Pages that need JavaScript, a login or a paywall cannot be read. They are listed as "search snippet only" and marked unverified.
- Credibility scores are a transparent prior, based on domain type and a built-in list. They are not a fact check.
- Disagreement detection catches explicit "contradicts" findings and different numbers for the same quantity. It does not catch contradictions in wording.
- Publication dates are taken only from what a page states. Many pages state none, and these are shown as "date not stated".
- The research-level router (QUICK / LIVE / DEEP) adds guidance to **typed and phone** requests. For spoken requests on Gemini Live, the model applies the same policy from its instructions, because the transcript arrives after it has already started answering.
- The router's held-out accuracy is 96.6%. The misses are listed in `BENCHMARK_REPORT.md`.

## Desktop automation

- Closing an app asks the app to close. If it shows "Save changes?", the close is reported as **unverified**, NEXUS waits for you, and **restart** does not relaunch it.
- Window placement depends on Windows accepting the change. Windows sometimes refuses to bring a window to the front, and NEXUS then says the action failed.
- Undo covers the file and setting changes that register an undo step (see `core/undo.py`). It does not cover changes made inside other apps.

## Voice Lock

- Voice clones and good loudspeaker replays of your voice can pass, especially at BALANCED. Confirmations are off by default, so an accepted voice can delete files or shut down the PC.
- When someone talks over you, about half of your commands are rejected.
- Target-speaker extraction is not used. No real-time model was reliable enough.

## NEXUS Remote

- Works only while the PC is on and NEXUS is running. Wake-on-LAN needs supported hardware and another device on your home network to send the wake packet. A phone on Tailscale cannot wake a fully powered-off PC by itself.
- The Windows lock screen and UAC prompts are not visible or controllable remotely. This is by design.
- Screen streaming is JPEG over WebSocket, not WebRTC. It is fine on Wi-Fi, but expect lower frame rates on mobile data.

## Codebase

- `main.py` (about 4,100 lines) and `gui/window.py` (about 3,400 lines) are large. They should be split, see `ROADMAP.md`.
- `tools/test_phase9.py` hangs under offscreen Qt on Linux (pre-existing; passes on Windows per earlier reports).
- `tools/test_desktop.py` has 2 Linux-only errors: `pyautogui` cannot be installed headless, and the OpenCV build has no HOG detector. Both pre-existing.

## Screen reading and Urdu replies (2026-12-16)

- **The local pipeline's Urdu voice is online** (Microsoft's speech service through edge-tts, not an official API) unless ElevenLabs `eleven_v3` is your voice. Piper has no Urdu voice, and an ordinary Windows install has none either.
- **Screen text** comes from the accessibility tree. Games, remote desktops, videos and some canvas apps expose none. NEXUS then uses OCR if an OCR engine is installed, or the picture alone.

## Omnivision

* Windows foreground windows only. Switch to the target within the inspection countdown. Coordinates follow the active display. Voice switching to a different monitor and resolving ambiguous references such as the other button are incomplete. One physical monitor was available. Large, changing, hardware-rendered or incomplete accessibility surfaces may be refused or blank.
* UIA properties report source evidence, not statistical certainty. OCR misses, duplicates and coarse error classifications occur. OpenCV gives geometric candidates, not semantic icon labels. Visual-only clicks require repeated OCR agreement, a shape, explicit postconditions and policy approval. No arbitrary blind click fallback. The overlay is transient and single-target. It does not annotate every control or continuously track moving targets.
* Screen grants are required. No persistent scene history. Masking cannot identify every secret or secure custom control. The Remote desktop stream has separate monitor-wide exposure. Proactive alerts are local, rate-limited error hints only. Stop discards pending observations, but in-flight OS or provider work can take time to return.
* Direct spreadsheet extraction supports regular accessible grids. Arbitrary PDFs, diagrams, equations and code explanations depend on the selected model or the document tools. Unfamiliar errors do not cause unattended project edits. Automated visual source repair is limited to the documented Python correction. It requires a named project and explicit code execution approval.
* Remote visual queries are read-only plus highlighting. Existing remote mission restrictions remain. No new cloud credentials, model weights, continuous model calls or GPU-specific runtime were installed. Native Windows tests do not cover all third-party apps, real network accounts or hardware audio.
