# Performance report · NEXUS 1.1.0 · 2026-12-15

Every number below was measured on a Linux test machine with 4 CPU cores and no GPU, using offscreen Qt and Python 3.13. **None of them were measured on your Windows PC.** Measurements from earlier releases are cited from their own reports.

## Before and after this release (same machine, same method)

| Measure | 1.0.x baseline (before the upgrade) | 1.1.0 | Method |
|---|---|---|---|
| `import main` (start-up import cost) | 0.58 / 0.63 / 0.61 s | 0.47 / 0.49 / 0.50 s | 3 cold runs each, no `__pycache__`. The difference is within noise: no regression |
| Peak memory after `import main` | 109.6–109.9 MB | 101.4–101.7 MB | `ru_maxrss` |
| Research modules loaded at start-up | n/a | **No.** `core.research` loads on the first search | `sys.modules` check |
| Execution-ledger overhead per tool call | n/a | 105 µs (begin, finish and one JSON log line) | 2,000 calls |
| Research router per request | n/a | 17 µs | 117 held-out requests × 20 |

## Research timing (bounded by design)

| Path | Bound | Measured |
|---|---|---|
| LIVE answer (`web_search` mode live) | at most 3 queries and 3 pages read in parallel, 12 s overall deadline | Real page fetch of pypi.org: 0.3 s including robots.txt. End to end with a real search engine is **BLOCKED** here, because search hosts are not reachable from the build machine |
| LIVE `research` mode | 5 pages, 22 s deadline | Not measured (same reason) |
| Search provider failure | 12 s timeout, 1 retry, then parked for 2 min | `test_research.ProviderTests` |
| Repeated search | Served from the 20-minute cache | `test_cache_fallback_and_parking` |
| DEEP research | The user's own time budget (background, never blocks the conversation) | Inherited engine. First live upstream run: 3 min 06 s for a 4-minute budget |

## Inherited measurements (not re-measured in 1.1.0)

| Area | Number | Source |
|---|---|---|

| Speaker verification per call | median 55–90 ms, p90 under 140 ms (CPU) | `docs/VOICE_LOCK_TEST_REPORT.md` §4 |
| Owner speech start to verdict | median 1.23 s, p90 1.8 s | same |
| Voice Lock idle CPU | 0.25% of one core | same |
| Voice Lock model memory | +87 MB | same |
| Remote screen streaming | only while a phone is viewing. JPEG over WebSocket with ack flow control and adaptive quality | `docs/REMOTE_TEST_REPORT.md` |

## Resource rules that hold in this release

- Optional models are not loaded at start-up. Voice Lock loads its model in the background, and research loads on first use.
- Nothing polls when no phone is connected. Screen capture runs only while a phone views the screen.
- Audio queues are bounded (mic queue at 50 blocks, playback at 20 s), and the research caches are capped: 256 searches and 64 pages.
- Every network call has a timeout. Retries are bounded, and failing providers are parked instead of retried forever.

## Still to measure on your PC (UNTESTED)

Start-up to window, idle CPU and RAM with the GUI open, GUI responsiveness while research runs, speech-recognition latency, app launch latency, end-to-end research time, remote streaming latency and bandwidth, and API usage per day. The steps are in `RELEASE_CHECKLIST.md`.
