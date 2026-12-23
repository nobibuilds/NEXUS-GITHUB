# NEXUS Voice Lock — owner-only voice

Voice Lock makes NEXUS respond only to its enrolled owner. Anyone else can
talk near it, or say "Hey Nexus", and nothing happens. Their speech never
leaves the computer, no tool runs, no memory is read and NEXUS keeps talking.

Two systems work together:

* **Speech recognition** works out *what* was said. This is unchanged:
  Gemini Live or the local Whisper pipeline.
* **Speaker verification** works out *who* said it. This is new, and it runs
  locally *before* speech recognition. Unverified speech is never sent to
  either one.

## First start

1. Start NEXUS with `NEXUS_RUN.bat`. The launcher installs `onnxruntime` and
   checks the speaker model (`models/voicelock/`, about 27 MB). If the model
   is missing, the launcher downloads it once and checks its SHA-256.
2. A few seconds after the window opens, NEXUS asks **"Make NEXUS respond only
   to your voice?"** Choose *Set up now*. You can also choose *Remind me next
   time*, or *Don't use Voice Lock*. You can always enroll later from
   **Setup drawer → 🛡 VOICE LOCK**.
3. Choose a **recovery PIN** (6 or more characters). You need it to change
   Voice Lock later. Windows Hello also works wherever it is set up.
4. Read the **12 sentences** aloud. They are in English, Urdu and mixed
   Urdu/English, and include commands and conversation. Some are fast, some
   quiet, some excited, and one is read a little further from the mic. This
   gives about 1–2 minutes of speech. Each recording is checked before it is
   kept:
   * it must contain enough speech;
   * the background noise must not be too loud (signal-to-noise ≥ 12 dB);
   * it must not be clipped;
   * it must contain only one voice;
   * from the fourth recording on, it must sound like your earlier ones.

   Any recording that fails a check is explained, and you record it again.
   At least 8 good recordings and 45 seconds of speech are needed.
5. **Build my voice profile.** NEXUS:
   * computes a voiceprint for every 3 s of your speech;
   * sets the thresholds by scoring your own recordings (leave-one-out)
     against 200 other voices that ship with the model;
   * saves the encrypted profile;
   * deletes the raw recordings, unless you ticked *Keep my enrollment
     recordings*. Kept recordings are stored encrypted.
6. **Test**: say any sentence. You see the match score and the threshold.
   Owner-Only Mode is now on, and it stays on across restarts.

## What happens when someone speaks

```
mic → listening gate (main.py)
    → voice activity detection
    → SpeakerGate (core/voicelock/gate.py), per utterance:
        hold the audio locally (pre-roll included)
        after 1.2 s of speech: voiceprint → compare with your profile
          ├─ owner (and anti-spoofing agrees) → release everything held,
          │     stream the rest live, re-check every 2 s (takeover protection)
          ├─ clearly someone else → discard, send silence instead
          └─ unsure → listen longer (up to 2.5 s), then decide
    → Gemini Live / local pipeline (speech recognition, AI, tools)
```

* **Between utterances** NEXUS sends digital silence to the provider. This
  keeps the provider's turn-taking working, but the room is never streamed.
* **Playback.** The microphone gate closes before playback and rejects queued frames captured before the next listening turn.
* **Wake word.** "Hey Nexus" is not enough by itself. The last 3 seconds of
  audio, which include the phrase, must match your voice. During a
  conversation you do not repeat the wake word, because every utterance is
  verified anyway.
* **Takeover.** If someone carries on straight after you, without a pause,
  the rolling re-check stops sending their audio. In simulation this took
  about 2.7 s. If there is a pause, their speech starts a new utterance and
  is checked before anything is sent.
* **Overlapping voices.** If two people take turns in one instruction, it is
  rejected as ambiguous ("more than one voice"). If they speak at exactly the
  same moment, the mix scores lower than you alone. At MAXIMUM it is usually
  rejected, but at BALANCED it is often accepted (see the results below).
  Separating one speaker out of a mix (target-speaker extraction) was
  evaluated and is **not** used. No local model we could ship separates
  overlapping speakers reliably enough on a laptop CPU, so NEXUS rejects the
  ambiguous cases instead of guessing.
* **NEXUS Remote.** Voice from your paired phone goes through its own gate.
  The authenticated phone is not enough: the voice must be yours too. Your
  phone is told when a voice was not recognised. Typed commands from the
  desktop and from paired phones work as before.
* **Fail closed.** If the model or the profile cannot be loaded, voice
  commands are **disabled**. Nobody is accepted; NEXUS does not fall back to
  accepting everyone. Typed commands keep working, and the Voice Lock page
  explains how to recover.

## Settings (Setup drawer → 🛡 VOICE LOCK)

| Setting | What it does |
|---|---|
| Owner-Only Mode | On by default after you enroll. Turning it off requires authentication. |
| Voice profile status | When it was enrolled or updated, seconds of speech used, number of recordings and improvements, model, and any quality warning. |
| Enroll / Re-enroll voice | Re-enrolling replaces your profile and requires authentication. |
| Improve profile | Adds 4 recordings, for example with a new microphone. Requires authentication. Your profile is **never** updated from everyday speech. |
| Delete profile | Securely deletes the profile and any kept recordings. Requires authentication. |
| Verification level | BALANCED, STRICT or MAXIMUM (see below). Lowering it requires authentication. |
| Anti-spoofing | Replay and channel checks. Switching it off requires authentication. |
| Background speaker rejection | Rejects instructions that contain two voices. Switching it off requires authentication. |
| Microphone | The same setting as AUDIO DEVICES. |
| Live match score | Score and threshold of the last decision. |
| Test my voice / Test someone else | Records 4 s and shows whether it was accepted. |
| Recovery | Pause the lock for 30 minutes after authenticating, or change the recovery PIN. |
| Diagnostics | Model, device, thresholds, verification time and recent verdicts |

### Levels

* **BALANCED** (recommended). Threshold at least 0.38. The first verdict
  comes after 1.2 s of speech.
* **STRICT.** Threshold at least 0.42, plus the 99.9th percentile of the
  200-voice impostor cohort. The first verdict comes after 1.5 s of speech.
* **MAXIMUM.** Threshold at least 0.46. Uncertain matches are rejected, and
  the channel check also rejects. This blocks a different-sounding microphone
  too, so use *Improve profile* with every microphone you use.

Every level trades two mistakes against each other: accepting someone who is
not you (false acceptance) and ignoring you (false rejection). Each threshold
is the higher of a fixed floor and a value calibrated on your own enrollment.

## Security model

* **Changes are local-only, never by voice.** Enrolling or replacing a
  voice, deleting or improving the profile, switching off Owner-Only Mode or
  a protection, lowering the level, and pausing all need **Windows Hello**
  or the **recovery PIN**. The PIN is stored as a salted scrypt hash. After
  5 wrong attempts there is a 30 s lockout, which doubles each time. Passing
  the check gives the desktop page a ticket valid for 3 minutes. Tools,
  plugins, the AI, NEXUS Remote and anything spoken cannot create a ticket.
* **Storage.** Everything lives in `config/voicelock/`:
  * `profile.vlp` holds the voiceprints;
  * `policy.vlp` holds the settings;
  * `auth.vlp` holds the PIN hash.

  Each file is encrypted with Windows DPAPI for your Windows account and
  bound to its own name. A file that has been edited or swapped does not open.
  An unreadable policy is treated as the secure defaults with the lock
  enforced. If the profile is deleted while the lock is on, voice commands
  stay disabled until you re-enroll with authentication.
* **Never exported.** `.gitignore` excludes the profile data, the file tools
  and NEXUS Remote refuse `*.vlp` / `*.vlr` files, and the status shown in the
  UI never contains voiceprints. `tools/make_release_zip.py` refuses to build
  a ZIP containing any of it.
* **Orders run without a confirmation.** `features.action_confirmations` is off
  by the owner's choice, so an accepted voice can shut down the PC or delete
  files. Voice Lock's own settings still need Windows Hello, your PIN or the
  passphrase.
* **Limits.** Voice Lock protects the *voice channel*. It is not a defence
  against someone who is signed in to your Windows account at the keyboard.

## Anti-spoofing: what it does and does not stop

| Attack | Protection | Measured (see results) |
|---|---|---|
| Replaying a command NEXUS already accepted (recorded in the room) | Fingerprints of accepted utterances, kept in memory only for 15 minutes; partial replays match too | mostly rejected: 27.5% still accepted at BALANCED, about 20% at STRICT/MAXIMUM |
| Playing a recording of you through a speaker | Channel check against your enrollment; rejects only at MAXIMUM | **mostly accepted at BALANCED/STRICT** |
| Voice cloning / synthetic speech of you | Speaker verification only; no shipped ML detector | **cloned speech was accepted** in our test |
| Someone imitating you | Speaker verification | see impostor rows |
| Someone saying "Hey Nexus" | Wake word must match your voice | see wake rows |

No synthetic-speech detector is shipped. The public ones we looked at
(AASIST-type models trained on ASVspoof) were trained on studio data and are
unreliable on real room microphones. NEXUS loads
`models/voicelock/antispoof.onnx` if you add one yourself. **Do not rely on
Voice Lock against a determined attacker who has good recordings of your
voice.** This is why sensitive actions keep their confirmations.

## Performance

* The model is loaded once, in the background, at start-up (about 0.1 s) and
  shared. Inference uses a GPU through onnxruntime (CUDA/DirectML) when one
  is available, and otherwise 2 CPU threads.
* Verification runs on its own worker thread and never blocks the audio
  callback or the PyQt6 window.
* When nobody speaks, nothing is computed beyond the existing VAD.
* Measured figures are in [VOICE_LOCK_TEST_REPORT.md](VOICE_LOCK_TEST_REPORT.md).

## Files

* `core/voicelock/`: `features.py`, `embedder.py`, `models.py`, `quality.py`,
  `profile.py`, `antispoof.py`, `verifier.py`, `gate.py`, `auth.py`,
  `runtime.py`, `settings.py`
* `gui/voicelock_page.py`: settings page, enrollment wizard, authentication
  dialog and first-run guide
* `models/voicelock/`: model, impostor cohort, `NOTICE.md` (licences)
* `tools/test_voicelock.py`: regression tests (`[SIM]` and `[REAL]`)
* `tools/voicelock_eval.py`: accuracy evaluation on real recordings, including
  your own
* `tools/make_release_zip.py`: builds the release ZIP without personal data

### Measuring your own voice

Put 8–12 recordings of yourself in `voices/me/`, and recordings of family or
friends (with their consent) in `voices/<name>/`. Then run:

```
.venv-nexus\Scripts\python tools\voicelock_eval.py voices --owner me --out logs\voicelock_eval.md
```

The report lists how often you were accepted (quiet, other microphone,
overlap, TV, replay) and how often the others were accepted, for each level.
These are the only numbers that describe *your* voice.

## Model evaluation

| Model | Status | Notes |
|---|---|---|
| **WeSpeaker ResNet34-LM (ONNX)** | **default** | Best of the three ONNX models tested at 1.0–1.5 s, the windows that matter for fast decisions. |
| WeSpeaker CAM++-LM (ONNX) | not used | Faster (about 23 ms), but worse at short windows. |
| 3D-Speaker ERes2Net (ONNX) | not used | No better than ResNet34, and slower. |
| SpeechBrain ECAPA-TDNN | optional backend (`backend: speechbrain`) | Needs PyTorch (about 1 GB). Not installed by the launcher and not measured here: its weights are hosted where this build environment could not download them. Re-enroll after switching. |

For each model, the table measured the equal error rate at 1.0 s and 1.5 s
windows and the inference time; the per-model numbers are in `models.py`.
The feature extractor (`features.py`) was checked against sherpa-onnx's
reference implementation and gives identical voiceprints (cosine 1.00000).
