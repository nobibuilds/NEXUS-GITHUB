# Voice Lock guide

Voice Lock makes NEXUS respond only to your enrolled voice. Other people, the TV, a YouTube video and NEXUS's own voice are ignored.

The full technical description is in `docs/VOICE_LOCK.md`. The measured results are in `docs/VOICE_LOCK_TEST_REPORT.md`. This page is the practical guide.

## Set it up (about 3 minutes)

1. Start NEXUS with `NEXUS_RUN.bat`. About 6 seconds after the window opens, NEXUS offers Voice Lock setup. You can also open it any time from the Setup drawer: **🛡 VOICE LOCK**.
2. Set a **recovery PIN**. You need it, or Windows Hello, to weaken, pause, re-enroll or delete Voice Lock. Your voice can never do those things.
3. Read the 12 prompts aloud. They are in English, Urdu and mixed language, with commands, natural speech, quiet speech and different speeds. A recording that is too noisy, clipped, too short or has two voices is rejected and you are asked to repeat it.
4. Open the **Test** tab. Say a command, and NEXUS should accept you. Then ask someone else to speak, and they should be rejected.

## What it does, every time you speak

- Each new utterance is held on your PC until your voice is verified. This takes about 1.2 s. Nothing is lost: the held audio is sent once you are verified.
- Speech that is not yours is replaced by silence. It never reaches the AI, the tools, memory or research.
- Long speech is re-checked every 2 s, so another person cannot take over after you start.
- During playback, use Esc to stop speaking. The next spoken command still requires verification.
- Phone voice goes through the same check. A paired phone alone is not enough.

## Levels

| Level | Other voices accepted (measured on public speech) | Trade-off |
|---|---|---|
| BALANCED | 0.8% of utterances | Fastest. Recommended |
| STRICT | 0.3% | Slightly more "say that again" |
| MAXIMUM | 0% | Also rejects loudspeaker playback, but rejects more of your own quiet or overlapped speech |

## Honest limits

- **Recordings and AI clones of your voice can pass**, especially at BALANCED. Confirmations are off, so an accepted voice can also delete files or shut down the PC. Changing Voice Lock needs Windows Hello or your PIN.
- When someone talks over you at the same volume, about half of your commands are held back. This is deliberate: an uncertain command is rejected rather than executed.
- **Target-speaker extraction** (separating your voice out of a mix) was evaluated. No model was reliable and light enough for real-time use on Windows CPUs, so NEXUS rejects ambiguous audio instead.
- **Model choice**: WeSpeaker ResNet34-LM was chosen after benchmarking it against CAM++ and ERes2Net on real speech (`docs/VOICE_LOCK_TEST_REPORT.md` §2). SpeechBrain ECAPA-TDNN is an optional backend that needs PyTorch, about 1 GB.
- None of the accuracy numbers come from **your** voice, microphone or room yet. Use the Test tab and, if you want numbers, `tools/voicelock_eval.py`.

## If something goes wrong

- **Model missing or failed to load.** Voice commands stay off (fail closed), and typed commands still work. Run `NEXUS_REPAIR.bat`.
- **NEXUS keeps rejecting you.** Open Voice Lock, then **Improve**, and add samples in your usual room. Or switch to BALANCED (needs your PIN or Windows Hello).
- **Locked out of the settings.** Use the recovery PIN. After repeated wrong PINs there is a lockout period.
- **Moving to a new PC.** The profile is encrypted for your Windows account and is never put in the release ZIP. Enroll again on the new PC.
