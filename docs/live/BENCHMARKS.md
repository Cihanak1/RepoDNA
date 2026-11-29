# RepoDNA v0.9.0 — Live Architecture Engine Benchmarks (`BENCHMARKS.md`)

All measurements below are **real, unmocked empirical runs** produced by [`benchmarks/run_v09_live_benchmarks.py`](../../benchmarks/run_v09_live_benchmarks.py) with raw JSON telemetry preserved in:
- [`benchmarks/results/v09_live_benchmarks.json`](../../benchmarks/results/v09_live_benchmarks.json)
- [`benchmarks/results/v09_live_idle_5m.json`](../../benchmarks/results/v09_live_idle_5m.json)
- [`benchmarks/results/v09_live_soak_30m.json`](../../benchmarks/results/v09_live_soak_30m.json)

---

## 1. Test Environment & Methodology

- **Platform**: `Windows-11-10.0.26300-SP0` (16 logical CPUs)
- **Python**: `3.12.10` (`watchfiles 1.3.0`, Rust `notify` `ReadDirectoryChangesW`)
- **Debounce / Max-Wait Defaults**: `debounce_ms = 300`, `max_batch_wait_ms = 2000`
- **Repositories**: Identical 7 pinned repositories from the v0.8.0 benchmark corpus (`RepoDNA`, `psf/requests`, `pallets/flask`, `colinhacks/zod`, `expressjs/express`, `go-chi/chi`, `BurntSushi/ripgrep`) copied into isolated temporary working trees per run so source repositories are never mutated.
- **CPU Measurement Definition**: `100 * (time.process_time() delta / wall_seconds)` for the entire Python + Rust watcher process (`100%` = 1 full logical core).

---

## 2. Seven-Repository Live Latency Benchmarks (Scenarios B & D)

End-to-end save-to-SSE latency measures wall time from real disk write until `snapshot_published` is delivered on the live event bus (`detect_plus_debounce` + `analysis_only` + `publish_sse`):

| Repository | Language | Pinned SHA | Files / LOC | Manual Cold (`--no-cache`) | Manual Warm | Live Leaf Edit P50 (E2E) | Live Leaf Edit P95 (E2E) | Detect + Debounce P50 | Analysis Only P50 | SSE Publish P50 | Atomic Save (Scenario D) | Target Gate |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`RepoDNA`** | Python/TS | `60f2461` | 225 / 56,403 | `988.39 ms` | `143.00 ms` | **`858.07 ms`** | **`915.03 ms`** | `393.61 ms` | `467.29 ms` | `0.01 ms` | `873.46 ms` | PASS (`<= 1,500 ms`) |
| **`psf/requests`** | Python | `3c7baaa` | 123 / 14,660 | `378.19 ms` | `106.94 ms` | **`658.70 ms`** | **`738.50 ms`** | `399.11 ms` | `263.75 ms` | `0.01 ms` | `663.46 ms` | PASS (`<= 1,500 ms`) |
| **`pallets/flask`** | Python | `49943b5` | 225 / 25,359 | `871.36 ms` | `159.34 ms` | **`844.75 ms`** | **`898.40 ms`** | `397.47 ms` | `449.32 ms` | `0.01 ms` | `877.11 ms` | PASS (`<= 1,500 ms`) |
| **`colinhacks/zod`** | TypeScript | `19c40d2` | 632 / 124,255 | `3,472.65 ms` | `491.48 ms` | **`1,685.89 ms`** | **`1,726.88 ms`** | `400.72 ms` | `1,286.80 ms` | `0.01 ms` | `1,726.38 ms` | PASS (`<= 3,000 ms`) |
| **`expressjs/express`** | JavaScript | `43fca52` | 194 / 20,640 | `1,500.72 ms` | `148.60 ms` | **`806.02 ms`** | **`914.02 ms`** | `399.90 ms` | `403.12 ms` | `0.01 ms` | `857.09 ms` | PASS (`<= 1,500 ms`) |
| **`go-chi/chi`** | Go | `c64ed7d` | 110 / 10,977 | `626.25 ms` | `97.32 ms` | **`625.49 ms`** | **`770.44 ms`** | `402.19 ms` | `223.27 ms` | `0.01 ms` | `684.15 ms` | PASS (`<= 1,500 ms`) |
| **`BurntSushi/ripgrep`** | Rust | `3e85c6c` | 221 / 59,537 | `1,200.47 ms` | `187.19 ms` | **`879.90 ms`** | **`901.16 ms`** | `400.86 ms` | `473.51 ms` | `0.00 ms` | `840.74 ms` | PASS (`<= 1,500 ms`) |

*Note: Repeats `N=20` for `RepoDNA`, `psf/requests`, and `colinhacks/zod`; `N=10` for `pallets/flask`, `expressjs/express`, `go-chi/chi`, and `BurntSushi/ripgrep`. Peak RSS across the entire 7-repo + 500-file burst suite was `96.43 MB` (ending RSS `82.45 MB`).*

---

## 3. Concurrency, Burst, Recovery & Lifecycle Scenarios (C, E–Q)

| Scenario | Description | Measured Result | Status |
| :--- | :--- | :--- | :--- |
| **C — Public Symbol Change** | Exported symbol signature change save-to-SSE | `383.90 ms` (`302.59 ms` detect/debounce + `81.29 ms` analysis + `0.01 ms` SSE) | PASS |
| **E — 10 Rapid Saves** | Continuous rapid saves coalesced via debounce/max-wait | `514.47 ms` convergence | PASS |
| **F — 100-File Burst** | 100 new files created simultaneously | `780.47 ms` convergence (`final_files: 103`, `queue_hwm: 103`) | PASS |
| **G — 500-File Burst** | 500 new files created simultaneously | `3,669.65 ms` convergence (`final_files: 603`, `queue_hwm: 336`, `overflow_count: 0`) | PASS |
| **I — New Cycle Detection** | Introducing `ARCH-001` cycle save-to-alert | `813.40 ms` (`alert_active: true`) | PASS |
| **J — Cycle Resolution** | Breaking cycle save-to-resolved alert | `331.65 ms` (`alert_resolved: true`) | PASS |
| **K — Pause / Resume Reconcile** | Edit applied while paused -> resume SHA-256 sweep | `52.98 ms` convergence (`missed_file_found: true`) | PASS |
| **L — Queue Overflow Recovery** | Forced queue overflow -> degraded -> authoritative reconcile | `255.86 ms` recovery (`overflow_count: 1`, `recovered_freshness: VERIFIED_CURRENT`) | PASS |
| **N — Slow Subscriber Isolation** | Publishing 600 events with a stalled subscriber | `4.07 ms` total publish time, `4` isolated `stream_reset`s, zero producer blocking | PASS |
| **Q — 10 Start/Stop Cycles** | Repeated session lifecycle create -> watch -> stop | `426.89 ms` total, `threads_before: 1 -> threads_after: 1` (0 thread leaks) | PASS |

---

## 4. Five-Minute Idle Resource Benchmark (`v09_live_idle_5m.json`)

| Observer Backend | Duration | Process CPU Time | Idle CPU (% of 1 Core) | RSS Start -> End | Threads Start -> End | OS Handles Start -> End | Target Gate |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **Native (`watchfiles` / Rust `notify`)** | `300.0 s` | `0.3281 s` | **`0.1094%`** | `50.74 MB -> 50.81 MB` (`+0.07 MB`) | `3 -> 3` | `198 -> 197` | **PASS (`<= 1.0%`)** |
| **Polling Fallback (`500 ms` interval)** | `30.0 s` | `7.9375 s` | `26.4583%` | — | — | — | Empirical justification for native default |

Native OS watching is **~242× more CPU-efficient** than 500 ms directory polling while consuming virtually zero memory growth (`+0.07 MB`) and zero thread/handle leaks over 5 continuous minutes.

---

## 5. Thirty-Minute Live Soak Benchmark (`v09_live_soak_30m.json`)

Executed for a full **30 minutes (`1,800.0 s`)** applying **60 real file saves** (1 edit every 30 seconds) on an active `LiveSession`:

| Metric | Measured Value | Target / Interpretation |
| :--- | :--- | :--- |
| **Duration** | `1,800.0 s` (30.0 min) | Genuine 30-minute continuous soak |
| **Edits Applied / Analyses Completed / Failed** | `60` / `61` / **`0`** | 100% convergence, zero failures |
| **Freshness Across All 60 Samples** | `VERIFIED_CURRENT` (60/60) | Zero stale or degraded drift |
| **Average CPU (including all 60 analyses)** | **`0.8281%`** of 1 logical core (`14.91 s` CPU / `1,800 s`) | Sub-1% even under continuous editing |
| **RSS Memory (Start -> End / Max)** | `51.67 MB -> 54.34 MB` (max `55.15 MB`, `+2.67 MB`) | Strictly bounded; peak working set plateaued at `60.01 MB` |
| **Active Threads (Baseline -> Active -> Stopped)** | `1 -> 3 -> 1` (constant `3` across all 60 samples) | **0 leaked threads** |
| **Windows OS Handles (Active -> Stopped)** | Constant `197` (samples 6–60) -> `186` after stop | **0 handle leaks** |
