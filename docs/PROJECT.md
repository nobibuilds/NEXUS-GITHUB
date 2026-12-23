# NEXUS · Programming for AI

## Introduction and problem

NEXUS is a native Windows assistant built on the MARK 58 project by FatihMakes. A person switching among a chat service, a document, reminders and desktop applications must repeatedly supply context. A language model can suggest a plausible action even when the operating system has refused it. This project studies how a desktop program can distinguish language generation, permission, execution and observable results.

## Objectives

1. Combine voice, text and selected visual context in one responsive Qt application.
2. Make model requests executable only through defined tool interfaces with appropriate boundaries.
3. Retain user-selected knowledge and scheduled work across sessions.
4. Expose what ran, what failed and what evidence is missing. Preserve useful local controls without a model.

## System architecture

| Layer | Responsibility |
|---|---|
| windows_product.py, ui.py, gui/ | Windowless bootstrap, one QApplication, setup, reactor, conversation, dashboard and permission controls. Worker events cross Qt signals. |
| main.py, providers/, core/gemini.py | Background asyncio voice session and provider-specific streaming or staged speech pipelines. Shared helper for supported model requests with deadlines and recovery. |
| core/action_loader.py, core/permissions.py, actions/ | Discover declarations, validate parameters and apply session grants or prompts. Workers use Windows APIs, accessibility, Playwright and local libraries. Structured outcome handling separates verified evidence from unconfirmed dispatch. Some legacy handlers still return prose. |
| core/tasks/, agents/ | Eight role profiles, tool allowlists, queues, dependencies, checkpoints, cancellation and report publication. Profiles configure shared inference infrastructure. |
| core/routines/, memory/ | Local schedules, reports, facts, preferences and opt-in history. Task, routine and memory records use local files. Settings and recognized secrets pass through config_manager. |
| packaging/windows/ | PyInstaller folder bundle with embedded CPython, Qt, OpenCV, native libraries and resources. MSI installs per user. |

A typical request travels from text or audio through a provider to a proposed tool call. NEXUS checks its arguments and access, executes in a worker, observes the result and sends the evidence back to the UI or provider. The local planner also accepts its own supported phrases without an LLM. The demo menu goes directly to the corresponding UI, leaving all gates in place.

## AI techniques and algorithms

- **Language and speech.** Gemini Live is a real-time route. A staged pipeline can separate transcription, language generation and speech synthesis. OpenAI-compatible endpoints can include Ollama. Wake recognition, microphone gating and playback interruption are separate from model reasoning. This project integrates existing models and does not train a foundation model.
- **Perception.** OpenCV resizes an image to at most 1,024 pixels per side. A histogram of oriented gradients represents local edge directions. A pretrained linear SVM scores candidate upright people at multiple scales. This is a limited detector. Visual question answering sends selected image data to a configured vision provider. Bundled YuNet and SFace loading does not establish a working biometric login.
- **Planning.** Ordered desktop steps validate tool arguments, stop on insufficient evidence and allow bounded recovery for safe observations. A background research task can plan subquestions, gather findings, check quotes and draft a report. Quote matching checks textual support, not factual truth.
- **Memory and scheduling.** Named facts and local text search provide explicit retrieval. The planner parses supported relative and recurring expressions into due times. Saved states and restart tests address duplicate deliveries. NEXUS must be running for local timers to fire.
- **Measurements.** psutil supplies processor, memory and cumulative network counters. Throughput is the change in bytes sent plus received divided by elapsed monotonic seconds and 1,048,576. GPU and thermal sensors depend on drivers. The reactor follows UI state and delivered input or playback samples.

- **Checking tool outcomes.** The file tools compare the target with its previous state before undoing an operation. The media worker stages output and checks whether it decodes. A desktop action can query an accessible control after changing it. Each method checks a specific result and can still miss other errors.

## Security and testing

Per-session capture grants, confirmation requests, input serialization, workflow stop checks, protected Windows settings and redacted diagnostics reduce risk. Treat transcripts, documents and website text as untrusted. Local reports and exported records can contain sensitive plaintext. A trusted plugin runs Python with the user's privileges. Neither local installation nor an offline setup selection guarantees network isolation.

Tests combine isolated profiles, fault injection, native Qt events, readback from disposable Windows controls, a local Chrome page, temporary documents, actual OpenCV inference and packaged smoke tests. Fixtures isolate difficult failures. They cannot certify account access, audio quality, model correctness or real-world vision accuracy. See [verification](VERIFICATION.md), [release review](RELEASE.md) and [demonstration](DEMO.md).

## Classroom evidence · Windows build 1.0.2

The evaluation covered 92 capabilities with 44 PASS, 36 PARTIAL, 1 FAIL, 9 BLOCKED, 2 UNTESTED. All 110 regression cases passed. A separate Windows test observed a failed foreground request, followed by two successful retries. Present that result as a limitation of desktop control. For speech, a Windows-generated wake phrase triggered one recognition callback while the unrelated control phrase triggered none. This two-sample experiment says little about different accents or noise. The [recorded results](EVIDENCE.md) distinguish controlled inputs from installed application behavior.

## Course presentation · approximately 45 seconds

“I built NEXUS by extending a native Python desktop assistant. The main design problem was deciding when a model's proposed action had actually happened. For example, when NEXUS edits a text field, it can ask Windows to read the new value back. The interface stays responsive because the model session and tools run outside the Qt UI thread. For vision, a local HOG and SVM detector finds possible people, while a separate model can interpret a selected image. The scheduler and memory keep useful state between sessions. I tested these layers independently and distinguished local evidence from features that still require a live provider or hardware.”

## Limitations and next experiments

Measure wake-word false activations and latency on consenting speakers, evaluate detection precision and recall on labeled images, verify real provider failures and multilingual conversations, and test installation on clean Windows machines. Extend structured readback to remaining legacy tools before broadening automation. Keep the upstream license and model attribution with the project.