# NEXUS Voice Lock — test report (2026-12-15)

This report gives only numbers that were actually measured. Every result says
whether it is **SIMULATED** (synthetic signals, built to test logic) or **REAL**
(real human speech recordings).

**Important:** none of these recordings are the owner's voice. They are public
speech datasets. All of this ran in a Linux test machine (4 CPU cores, no GPU),
not yet on the Windows PC or its microphone. Accuracy on your own voice, mic and
room must be checked with the Voice Lock *Test* tab after enrollment (see
MANUAL_TEST_GUIDE.md section G). You can also re-run the evaluation below on
your own recordings with `tools/voicelock_eval.py`.

## 1. Automated regression tests — `python -m tools.test_voicelock`

36 tests, all passing.

| group | kind | what it checks |
|---|---|---|
| GateTests | SIMULATED | hold/release timing, pre-roll, nothing sent before a verdict, TV leak, takeover cut-off, overlap rejection, VAD gap bridging |
| MainIntegrationTests | SIMULATED | Owner-only speech release, playback isolation, wake and phone checks |
| StorageAndAuthTests | SIMULATED | profile encrypted at rest, delete shreds, tampered policy falls back to secure defaults, PIN lockout, single-use tickets, weakening needs auth |
| PackagingTests | SIMULATED | release ZIP refuses `config/voicelock`, `*.vlp`, `*.vlr`; no embeddings in `status()` or logs |
| FeatureTests | REAL model | NumPy fbank equals the reference Kaldi fbank (cosine 1.00000) |
| GuiSmokeTests | SIMULATED | settings page and wizard build without errors (offscreen Qt) |
| RealSpeechTests | **REAL** | LibriSpeech speakers through model + gate: owner accepted 16/16, impostors accepted **0/72**, verification median 52.9 ms, a takeover by another speaker was cut off after 1.04 s |

See the current test report for integration results.

## 2. Model choice — REAL (LibriSpeech test-other, 1-to-1 trials)

| model | EER 1.0 s | EER 1.5 s | time per 1 s audio (CPU) |
|---|---:|---:|---:|
| **WeSpeaker ResNet34-LM (chosen)** | 2.34% | 1.55% | ~34 ms |
| WeSpeaker CAM++-LM | 3.69% | 2.07% | ~23 ms |
| 3D-Speaker ERes2Net | 2.70% | 2.64% | ~40 ms |

With silence trimmed (as Voice Lock does), ResNet34 reached EER 0.94% at 1.5 s;
at a threshold giving 0.1% false accepts the false rejects were 0.9% (1.5 s) and
6.2% (1.0 s). SpeechBrain ECAPA was evaluated as an optional backend; it needs
PyTorch (~2 GB), so ONNX is the default.

## 3. End-to-end evaluation — REAL speech, SIMULATED conditions

`tools/voicelock_eval.py` builds a profile from 6 recordings of the "owner"
(the same way the wizard does), then streams the other recordings through the
**real** VAD, gate, model and anti-spoof checks as if spoken live. The
"quiet", "other mic", "TV", "overlap" and "loudspeaker" conditions are
simulated by signal processing on real speech (see the script header).
Counts are utterances; nothing is extrapolated.

### 3a. LibriSpeech test-other — 10 speakers, each takes a turn as owner

### BALANCED

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 40 | 40 | 100.0% |
| owner quiet (accepted) | 38 | 40 | 95.0% |
| owner other mic (accepted) | 37 | 40 | 92.5% |
| owner + other at once (accepted) | 22 | 40 | 55.0% |
| owner over TV -10 dB (accepted) | 38 | 40 | 95.0% |
| loudspeaker replay of owner (accepted) | 40 | 40 | 100.0% |
| exact replay of accepted command (accepted) | 11 | 40 | 27.5% |
| other speaker (accepted) | 3 | 360 | 0.8% |
| other speaker says wake phrase (accepted) | 1 | 90 | 1.1% |
| owner wake phrase (accepted) | 9 | 10 | 90.0% |

Owner speech onset → verdict: {'median': 1230, 'p90': 1826, 'max': 2760, 'n': 40}  
Verification compute per call: {'median': 55, 'p90': 117, 'max': 192, 'n': 52} (CPU)

### STRICT

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 40 | 40 | 100.0% |
| owner quiet (accepted) | 37 | 40 | 92.5% |
| owner other mic (accepted) | 31 | 40 | 77.5% |
| owner + other at once (accepted) | 20 | 40 | 50.0% |
| owner over TV -10 dB (accepted) | 36 | 40 | 90.0% |
| loudspeaker replay of owner (accepted) | 38 | 40 | 95.0% |
| exact replay of accepted command (accepted) | 9 | 40 | 22.5% |
| other speaker (accepted) | 1 | 360 | 0.3% |
| other speaker says wake phrase (accepted) | 0 | 90 | 0.0% |
| owner wake phrase (accepted) | 9 | 10 | 90.0% |

Owner speech onset → verdict: {'median': 1600, 'p90': 2162, 'max': 3000, 'n': 40}  
Verification compute per call: {'median': 67, 'p90': 137, 'max': 273, 'n': 52} (CPU)

### MAXIMUM

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 38 | 40 | 95.0% |
| owner quiet (accepted) | 30 | 40 | 75.0% |
| owner other mic (accepted) | 0 | 40 | 0.0% |
| owner + other at once (accepted) | 11 | 40 | 27.5% |
| owner over TV -10 dB (accepted) | 35 | 40 | 87.5% |
| loudspeaker replay of owner (accepted) | 0 | 40 | 0.0% |
| exact replay of accepted command (accepted) | 8 | 38 | 21.1% |
| other speaker (accepted) | 0 | 360 | 0.0% |
| other speaker says wake phrase (accepted) | 0 | 90 | 0.0% |
| owner wake phrase (accepted) | 6 | 10 | 60.0% |

Owner speech onset → verdict: {'median': 1700, 'p90': 2240, 'max': 3000, 'n': 38}  
Verification compute per call: {'median': 63, 'p90': 153, 'max': 246, 'n': 52} (CPU)

### 3b. Cloned voice — real recordings of one public figure plus 6 AI-cloned versions of that voice

### BALANCED

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 6 | 6 | 100.0% |
| owner quiet (accepted) | 6 | 6 | 100.0% |
| owner other mic (accepted) | 6 | 6 | 100.0% |
| owner + other at once (accepted) | 4 | 6 | 66.7% |
| owner over TV -10 dB (accepted) | 6 | 6 | 100.0% |
| loudspeaker replay of owner (accepted) | 6 | 6 | 100.0% |
| exact replay of accepted command (accepted) | 0 | 6 | 0.0% |
| other speaker (accepted) | 0 | 16 | 0.0% |
| other speaker says wake phrase (accepted) | 0 | 4 | 0.0% |
| owner wake phrase (accepted) | 1 | 1 | 100.0% |
| synthetic/cloned owner voice (accepted) | 6 | 6 | 100.0% |

Owner speech onset → verdict: {'median': 1200, 'p90': 1440, 'max': 1660, 'n': 6}  
Verification compute per call: {'median': 57, 'p90': 66, 'max': 91, 'n': 11} (CPU)

### STRICT

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 6 | 6 | 100.0% |
| owner quiet (accepted) | 6 | 6 | 100.0% |
| owner other mic (accepted) | 6 | 6 | 100.0% |
| owner + other at once (accepted) | 3 | 6 | 50.0% |
| owner over TV -10 dB (accepted) | 5 | 6 | 83.3% |
| loudspeaker replay of owner (accepted) | 6 | 6 | 100.0% |
| exact replay of accepted command (accepted) | 1 | 6 | 16.7% |
| other speaker (accepted) | 0 | 16 | 0.0% |
| other speaker says wake phrase (accepted) | 0 | 4 | 0.0% |
| owner wake phrase (accepted) | 1 | 1 | 100.0% |
| synthetic/cloned owner voice (accepted) | 6 | 6 | 100.0% |

Owner speech onset → verdict: {'median': 1530, 'p90': 2120, 'max': 2260, 'n': 6}  
Verification compute per call: {'median': 54, 'p90': 75, 'max': 182, 'n': 12} (CPU)

### MAXIMUM

| condition | accepted | of | rate |
|---|---:|---:|---:|
| owner (accepted) | 5 | 6 | 83.3% |
| owner quiet (accepted) | 4 | 6 | 66.7% |
| owner other mic (accepted) | 0 | 6 | 0.0% |
| owner + other at once (accepted) | 1 | 6 | 16.7% |
| owner over TV -10 dB (accepted) | 4 | 6 | 66.7% |
| loudspeaker replay of owner (accepted) | 0 | 6 | 0.0% |
| exact replay of accepted command (accepted) | 1 | 5 | 20.0% |
| other speaker (accepted) | 0 | 16 | 0.0% |
| other speaker says wake phrase (accepted) | 0 | 4 | 0.0% |
| owner wake phrase (accepted) | 0 | 1 | 0.0% |
| synthetic/cloned owner voice (accepted) | 4 | 6 | 66.7% |

Owner speech onset → verdict: {'median': 1560, 'p90': 3100, 'max': 3660, 'n': 5}  
Verification compute per call: {'median': 71, 'p90': 120, 'max': 133, 'n': 14} (CPU)

## 4. Performance — REAL model, Linux test machine, CPU only

| measure | result |
|---|---|
| model load (once, in the background at start-up) | 65–170 ms |
| extra memory (model + onnxruntime) | +87 MB |
| CPU while you are silent (VAD + gate only) | 0.25% of one core |
| CPU while speaking (VAD + gate + verification) | 10–17% of one core, in short bursts |
| one verification | median 55–90 ms, p90 under 140 ms (busy machine) |
| speech start → verdict (owner, BALANCED) | median 1.23 s, p90 1.8 s |

Your audio is **held, not lost**, during that ~1.2 s: once you are verified the
held audio plus 400 ms of pre-roll is sent, so the first words are kept.


## 5. What this means — honest limits

* **Other people are well blocked.** False accepts of other speakers were 0.8%
  (BALANCED), 0.3% (STRICT) and 0% (MAXIMUM) of utterances here, and 0/72 in the
  regression test. They are not zero at BALANCED, so a family member with a
  similar voice can occasionally get one command through.
* **Recordings and AI clones of your voice are NOT reliably stopped.** A
  loudspeaker replay of your voice was accepted 100% at BALANCED, and the AI
  clones were accepted 6/6. Only MAXIMUM caught the simulated loudspeaker
  replays, and it still accepted 4/6 clones. Replaying the *exact same*
  recording of a command you just gave is blocked most of the time (accepted
  27.5% at BALANCED in 3a, 0/6 in 3b). This is why voice alone never authorises
  money, privileged or security actions, and why changing Voice Lock needs
  Windows Hello or your PIN.
* **Overlap:** when someone talks at the same time and level as you, about half
  of your commands are held back (55% accepted at BALANCED). This is
  deliberate: it fails closed. Background TV 10 dB quieter is fine (95%).
* **MAXIMUM is very strict.** It rejected 100% of owner speech on a very
  different mic (telephone-band) and 25% in quiet speech. Use it only with the
  same mic you enrolled with. BALANCED is the recommended default.
* **Owner wake phrase** was accepted 9/10 at BALANCED: a short "Hey Nexus" alone
  sometimes is not enough evidence, so say a full sentence after it if it
  does not wake.
* Not yet measured: your real voice, Urdu speech (the model is
  language-independent, but the test sets are English), your mic, the Windows
  PC CPU, GPU/DirectML, and the phone path end to end.
