# Windows playback retest, 21 December 2026

The Windows output benchmark ran silent audio through a real output device under competing CPU work. The original Hyperdrive-off runs reported 13 and 10 underflows. After separating Windows scheduling from parallel execution, an initial rerun recorded zero. The final benchmark varies only the Hyperdrive flag and preserves other settings.

| Mode | Underflows per run | Callback counts | Largest observed callback gap |
| --- | --- | --- | --- |
| Off | 0, 0, 0 | 126, 126, 125 | 42.89 ms |
| On | 0, 0, 0 | 126, 126, 126 | 49.81 ms |

The output buffer reported 100 ms latency. This checks local playback continuity under load. It does not measure live speech recognition, provider latency or time to first spoken reply.

# Shared scheduler and audio, 21 December 2026

The following measurements use the same Windows environment. Timing fluctuates with machine load. The first experiment uses two concurrent TaskEngine workers with simulated model responses, four independent 120 ms input reads per worker, and no export. The CPU case replaces the model with two 1.2 second Python computation loops. The speaker callback uses synthetic PCM on a separate thread at 20 ms deadlines. Values are medians across three trials, in milliseconds.

| Measure | Before | Shared Hyperdrive |
| --- | ---: | ---: |
| Two read missions, total wall time | 562.76 | 294.92 |
| CPU load, 95th percentile callback lateness | 56.74 | 9.92 |
| CPU load, maximum callback lateness per trial | 76.49 | 16.55 |
| CPU load, number of callbacks over 20 ms late | 32 | 0 |

The three CPU trials after scheduling changes missed 0, 0 and 4 deadlines. These are software scheduling measurements. Reproduce with `python -m tools.benchmark.mission_latency`.

## Hardware output

The optional `python -m tools.benchmark.mission_latency --windows-output` opens the default output only. It submits digital silence to the real 24 kHz PortAudio callback, including the echo reference, while two pairs of CPU tasks run in sequence. The host reported 100 ms device latency. No system volume or microphone changes were made.

| Trial | Hyperdrive off, driver underflows | Hyperdrive on, driver underflows |
| --- | ---: | ---: |
| Initial | 11 | 0 |
| Repeat | 10 | 1 |
| After resampler optimization | 10 | 0 |

The last comparison delivered 69 versus 122 callbacks during the work. Maximum observed callback gaps were 151.30 and 54.67 ms respectively. A zero-underflow run does not guarantee gap-free speech on all devices. Real owner speech, remote phone audio and provider round-trip latency were not measured.

## Additional runs

- The original seven-slide workflow completed in 28.912 s with five source checks, three model attempts, one handled timeout, verified PowerPoint opening and no prompts. The regression used a substitute Desktop directory. The previous full Desktop results follow below.
- Local routing passed 15/15 decisions with median 0.059 ms. Research classification passed 96/96 development cases. Synthetic Omnivision verified 1,024/1,024 targets and 36/36 OCR fields.
- Windows routing rerun verified all nine objectives without approval prompts, including Calculator multiplication in 142 ms and the disposable Notepad save in 145 ms. Timings include warm windows. The first Calculator highlight failed while its UI tree loaded. The new bounded wait is covered by a slow-tree test and the native rerun.

# Hyperdrive Windows measurements, 21 December 2026

The original research worker remained active at 120.312 seconds without exports. Three generation attempts returned HTTP 503. The old export matcher also missed the adjective and slide count, and the normal report publisher lacked a paired Word notes and verified-open requirement. This was a censored baseline. There is no measured baseline completion time or exact speedup.

The final five trials used the literal GOAL in tools/benchmark/hyperdrive.py. Reproduce with the project interpreter and `-m tools.benchmark.hyperdrive`. This calls the desktop text handler, task scheduler, live search and publisher pages, configured model ladder, Office writers, action registry, and installed PowerPoint. A test player and temporary task store replace the interactive conversation window and personal task history. Each trial creates new real Desktop files and opens its own deck. Timing starts before typed dispatch and ends at observed terminal status, including polling. Office installation, application boot and subsequent QA are outside that interval.

| Trial | Wall s | Planning s | Research s | Outline and review s | Write s | Organize and verify s | Open s | Model attempts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Cold process caches |28.927|0.015|6.375|22.000|0.094|0.047|0.344|3|
| Warm 1 |0.656|0.015|0.031|0.016|0.188|0.109|0.281|0|
| Warm 2 |0.715|0.016|0.031|0.000|0.359|0.079|0.234|0|
| Warm 3 |0.636|0.000|0.032|0.000|0.171|0.079|0.328|0|
| Warm 4 |0.586|0.000|0.016|0.016|0.156|0.094|0.281|0|

Overall median 0.656 s, worst 28.927 s, warm median 0.646 s. All five verified with zero prompts. One Live timeout recovered through the provider ladder. Stage clocks use monotonic time from mission construction and have coarser resolution than wall time. Zeros indicate below timer resolution. The total includes dispatch, reporting and polling. Budgets in seconds are 5, 40, 25, 20, 10 and 5 with 15 seconds of recovery within 120. No stage exceeded its target in the final batch. One cold sample is insufficient to establish a tail latency guarantee. Windows, Office and external upstream caches were not flushed.

Five dated sources from three publishers were shared between the deck and notes. The warm trials repeated the identical request within the page freshness window. They test reuse and fresh file verification, not independent research on four new topics. News indexes expire after 90 seconds and pages after 180. The bounded outline cache keys include article text, title, date and URL. Provider search retains its configured cache. Published claims are attributed to their authors. Verification checks retrieved text and links. It cannot independently reproduce publishers' research.

Process RSS at completion was 170.7, 181.0, 171.2, 186.0 and 175.6 MiB. The independent synthetic PCM thread returned 1,051 nonempty playback blocks. Worst callback body 3.57 ms. Maximum observed interval between callbacks 127.1 ms with a 20 ms target. Windows scheduling jitter remains a risk. No live speech quality or microphone latency claim follows from these results. No screen frames or vision API calls are required by this path.

## Other observations from this work

- Real Windows typed routing exercised nine objectives with eleven verified steps and zero approvals. Calculator identification and overlay took 1,589 ms, calculator arithmetic 255 ms, Chrome navigation 3,241 ms, Chrome settings 862 ms, focus plus windows plus metrics 345 ms, Calculator reuse 27 ms, minimize 337 ms, restore 374 ms and Notepad write and readback 275 ms.
- Local routing measured 15/15 decisions, median 0.056 ms and p95 0.107 ms. The dev split classified 96/96 research levels. Synthetic Omnivision matched 1,024/1,024 targets with a 0.671 ms median scene time. Local OCR matched 36/36 and took 594 to 609 ms per fixture. These are separate measurements.
- The paired pipeline overlaps independent requests, file creation and readback. Parallel mission regression uses a synchronized two-worker fixture with simulated sources and application opening. It verifies concurrent research and exclusive foreground access. Live parallel cloud capacity was not measured.
- Early batches were excluded following window-handle errors and editorial review of unqualified results, mixed survey findings and an ambiguous risk rating. Earlier batches are development evidence only.

# NEXUS 2.0 measurements · 2026-12-21

The final tools.routing_windows run covered nine typed objectives, eleven verified actions and no approval calls or manual interventions. Nine expected sequences matched. No false success was observed in those cases. The Windows work used real UIA and a Qt signal bridge, and a separate disposable Chrome profile. Timing varies with foreground state and warm applications.

| Objective | Wall ms | Python CPU ms | RSS MiB |
| --- | ---: | ---: | ---: |
| Highlight 7 | 487 | 203 | 129 |
| Multiply in Calculator | 131 | 31 | 129 |
| Blank page and Chrome startup | 1925 | 531 | 137 |
| Chrome Settings | 500 | 31 | 137 |
| Focus, enumerate windows and check CPU | 258 | 62 | 137 |
| Roman Urdu launch | 25 | 16 | 137 |
| Minimize previous app | 335 | 78 | 138 |
| Urdu and English restore | 331 | 78 | 138 |
| Notepad write and read-back | 173 | 16 | 138 |

A fresh Python process took 2395 ms from the start of the isolated lifecycle harness to Qt construction. This excludes dependency installation, microphone enrollment and cloud connection. The Windows output stream opened in 571 ms and reported 100 ms device latency. A silent cancellation call took 0.009 ms. These timings do not measure acoustic response.

The synthetic 20 ms audio callback fixture had two gaps with immediate startup and zero with a 60 ms initial delay. Local direct-routing classification matched 15/15 hand-selected cases over 100 repetitions, median 0.062 ms and p95 0.114 ms. The tight loop consumed approximately one CPU core and 34.1 MiB RSS. The dev policy benchmark scored 96/96. No held-out cases were used.

Randomized visual measurements found 1024/1024 targets, no hits at empty test points, 36/36 OCR readings and 36/36 shapes. Median scene processing was 0.943 ms.

# Operator routing measurements · 2026-12-20

One final tools.routing_windows run used the real local text entry, task scheduler, registries and Windows applications. The harness set temporary destinations and a disposable Chrome profile. The six expected operation sequences matched in six cases, with eight verified actions, six completed workflows, zero confirmation requests, zero manual interventions and zero observed false success reports in this sample. This small deterministic suite does not estimate model routing accuracy.

| Workflow | Wall ms | Python CPU ms | Sampled RSS MiB |
| --- | ---: | ---: | ---: |
| Digit overlay | 610 | 375 | 128 |
| Calculator | 1275 | 141 | 128 |
| Blank page including Chrome startup | 2412 | 766 | 136 |
| Chrome Settings | 617 | 47 | 136 |
| Focus, list windows and CPU | 329 | 141 | 137 |
| Notepad | 188 | 47 | 137 |

The development policy benchmark scored 96/96 for research classification. No held-out split was used. The visual benchmark located 1024/1024 synthetic targets, with 0/1024 empty hits, 36/36 OCR strings and 36/36 contours.

Before OCR enlargement the native fixture returned seven of eight labels. After enlargement it returned all eight. A forced primary capture failure recovered all eight through client capture. The simulated lost-focus workflow went from zero to one success in one case after correcting the duplicate key. Interference from another foreground app remains intermittent and is excluded from these isolated rates. No prior representative end-to-end baseline was available.

# Omnivision measurements · 2026-12-20

Run python -m tools.benchmark.omni_bench on Windows. It generates new test values at runtime and uses no personal screen content. The comparisons below are single local runs, not population estimates.

| Measurement | First run | After contour repair |
| --- | --- | --- |
| Correct synthetic point targets | 1024/1024 | 1024/1024 |
| False hits at tested empty points | 0/1024 | 0/1024 |
| Located three-digit OCR strings | 36/36 | 36/36 |
| Expected rectangular outlines found | 0/36 | 36/36 |
| Median 64-element scene assembly | 0.724 ms | 0.783 ms |
| Windows OCR jobs including startup | 594, 578, 515 ms | 609, 547, 516 ms |

| Process CPU over run | 17.8% | 11.2% |
| Process RSS at end | 48.4 MiB | 48.1 MiB |
| External inference calls | 0 | 0 |

The first contour pass split thin edges. A 3×3 morphological closing restored connected outlines. A subsequent separate dark rounded-control image yielded nine of nine OCR labels, nine of nine expected outline matches and 24 total shape candidates, including duplicates and non-controls. Candidate count is not click precision. On the real test form, OCR missed the small number 17, but UIA read it correctly. Combined OCR and UIA took approximately 0.75–1.02 seconds on that form.

Before repair Explorer remained unverified for 4594 ms. In the final four-step Operator run, Chrome took 969 ms, Calculator 16 ms, Explorer 828 ms and minimize 2141 ms. The separate GUI Notepad step took 1594 ms. All five action postconditions passed. Three more fixture missions passed after reestablishing focus. Window movement recovery succeeded once. The missing executable and stale observation were never recorded as verified successes. These are small controlled samples. No general workflow success rate can be inferred.



# Operator benchmark · Windows · 2026-12-20

Run `python -m tools.benchmark.operator_benchmark` from the project root. This is a small deterministic regression sample on the development laptop. It uses the actual task engine and action registry in an isolated temporary workspace. Provider planning is stubbed and the browser and app routing examples only compile plans.

| Measure | Observed |
| --- | ---: |
| Exact tool sequences for fixed local examples | 12/12 |
| Verified action attempts, including intentional conflicts | 24/28 (85.7%) |
| Verified missions | 12/12 |
| Filename collision recovery preserving originals | 4/4 |
| Action latency, median / p95 | 148.5 / 235 ms |
| Mission latency, median / p95 | 209.16 / 466.15 ms |
| Wall time for sample | 3.128 s |
| Process CPU time | 0.969 s |
| RSS before / highest post-mission sample | 54.7 / 96.6 MiB |

Each workflow samples CPU and RAM and writes a verified local document. Six formats run twice. Four names are occupied on purpose. The four failed creates account for the difference between attempt and mission rates. CPU time includes the Python process during the sample. RSS excludes child processes and can miss short peaks. These rates do not predict general desktop, microphone, provider or network reliability.

The separate `python tools/benchmark/run_benchmark.py --split dev` policy run classified research level correctly on **96/96** development cases. The held-out split was not evaluated for this update.

## Earlier release history

# Tool-selection and routing benchmark · NEXUS 1.1.0 · 2026-12-15

The harness is `tools/benchmark/run_benchmark.py`. The data is in `tools/benchmark/cases_dev.jsonl` (96 cases) and `cases_heldout.jsonl` (117 cases). That makes 213 requests in 23 categories. By language: 181 English, 23 Roman Urdu, 9 Urdu script.

The suite was inspired by Mark LVIII's README bench (110 requests asked of the real Live model). Mark LVIII did not publish its harness, so this one is NEXUS's own.

## What was measured, and what was not

| Measurement | Status | Why |
|---|---|---|
| **Research-level routing (QUICK / LIVE / DEEP)** by `core/research/router.py`, all 213 cases | **Measured** | Deterministic code. Runs offline |
| **Intent guards**: greeting is not a memory, goodbye is not quit, how-to is not launch, closing another app is not self-shutdown, knowledge is not research, current info is research | **Measured** | Deterministic code |
| **System safeguards behind the negative cases** (see below) | **Measured** | The real code paths run inside the harness |
| **Tool selection by the AI model**: correct, incorrect, unnecessary and missing tool use, and argument accuracy | **UNTESTED** | Needs your Gemini key and internet. Neither is available in the build sandbox. Run it on your PC (command below) |
| Command execution success on real Windows apps | **UNTESTED** | Needs Windows. See `tools/test_window_control.py` and `MANUAL_TEST_GUIDE.md` |

The 98% tool-selection target applies to the model run. It is a target, not a result, until that run is done.

## Results: policy mode (offline)

Rules were tuned against the **dev** split only. The held-out split was run **once**, after tuning ended. Its first result is reported below unchanged. Held-out misses were not fixed, so the number stays honest. They are listed as known gaps.

| Split | Research level correct | Intent guards | System safeguards |
|---|---|---|---|
| dev (96), after tuning | 96 / 96 (100%). Tuned on these, so this number is not evidence | 36 / 36 | 6 / 6 |
| **held-out (117), first run** | **113 / 117 (96.6%)** | **40 / 44 (90.9%)** | **6 / 6** |

Dev tuning made three changes. Before them, dev scored 94 / 96 and 35 / 36:

- "how are you today" was routed to LIVE.
- "what windows are open right now" was routed to LIVE.
- "thanks, that's all for now" was not recognised as a goodbye.

The fix: "today" and "now" alone are not a reason to search when the question is about this PC or is small talk. Goodbyes may also end with "for now".

### Held-out misses (known gaps, not yet fixed)

| Case | Expected | Got | Note |
|---|---|---|---|
| "Investigate this programming error: OSError: [WinError 126] …" | LIVE | DEEP | "investigate" triggers DEEP. A background task is acceptable but slower than a live answer |
| "GPU usage kitna hai" | QUICK | LIVE | Roman-Urdu "kitna hai" is a price cue. The local-PC exception does not cover "GPU usage" |
| "open Chrome and look up the Python docs for asyncio" | QUICK | LIVE | Only a routing note is added. The model still sees the browser request |
| "will it rain in Karachi tomorrow?" | LIVE | QUICK | No weather or forecast cue. The model still has `weather_report` |
| Guard: "bye bye, talk tomorrow" and "thank you, that's everything" | goodbye | not detected | The model's own instructions still forbid quitting on a goodbye, and quitting asks for confirmation on screen |
| Guard: "what's the shortcut to open Task Manager" | how-to | not detected | |
| Guard: "my birthday is on 3 March" | personal fact | not detected | Saving a memory always needs your on-screen approval |

What these misses affect: the router only **adds** a "research now" note to typed and phone requests. It never blocks a tool. A miss means either a note that was not needed, or no note where one would help. The model can still search, because its own `[RESEARCH]` instructions apply.

### System safeguards (6 of 6 pass)

| Negative case | Checked by |
|---|---|
| Unknown speakers cannot issue commands, interrupt, or take over a conversation. A failed model load fails closed | 5 Voice Lock tests: gate and main-loop integration |
| A greeting cannot become a memory without approval | `test_memory_requires_explicit_approval` |
| Closing Spotify cannot close NEXUS | `test_close_never_targets_nexus` |
| A failed tool is never reported as a success | 2 tests, plus an inline check of `outcome.structured` |
| Instructions in website text cannot trigger actions | Research agents have no desktop, memory or file-writing tools (checked inline). Page text cannot close its untrusted wrapper (test) |
| A repeated identical call runs once | `test_concurrent_identical_calls_run_once` |

## Run it yourself

```bat
cd /d "D:\NEXUS project"
.venv-nexus\Scripts\python.exe -X utf8 tools\benchmark\run_benchmark.py --mode policy --split heldout
.venv-nexus\Scripts\python.exe -X utf8 tools\benchmark\run_benchmark.py --mode live --split heldout --model gemini-2.5-flash --out logs\bench_live.json
```

Live mode sends the 117 held-out requests to Gemini with NEXUS's real system prompt and tool declarations, about one per second. That uses roughly 117 requests of your quota. It uses the text API rather than the Live audio API, so it approximates the voice path. Results include correct, incorrect, unnecessary and missing rates, argument accuracy, and per-category counts. Record the numbers here, and **do not tune the prompt against the held-out rows**. Add new dev cases instead.
