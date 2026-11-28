# RepoDNA v0.8.0 — Verified 7-Repository Performance Benchmarks

All measurements below were collected unmocked on real open-source repositories without executing any analyzed repository code.

- **Environment**: Windows 11 (`10.0.26300`), Python `3.12.10`, 16 logical CPUs (`Intel i7-13620H`), 32 GB RAM.
- **Reproducible Harness**: [`benchmarks/run_v08_benchmarks.py`](../../benchmarks/run_v08_benchmarks.py)
- **Raw Data Artifacts**:
  - v0.7.0 Baseline: [`benchmarks/results/baseline_profile.json`](../../benchmarks/results/baseline_profile.json)
  - v0.8.0 Verified Results: [`benchmarks/results/v08_performance_benchmarks.json`](../../benchmarks/results/v08_performance_benchmarks.json)
- **Methodology**: Scenario A (cold `--mode full --no-cache`) reports median of 3 iterations; Scenarios B & C (warm SQLite WAL cache) report median of 5 iterations; Scenarios D–J run on isolated temporary copies and assert 100% canonical equivalence against a clean uncached full scan after every mutation.

---

## 1. End-to-End Speedup Matrix (v0.7.0 Baseline vs v0.8.0 Performance Engine)

| Repository | Language | Files / LOC | v0.7.0 E2E (Core+Brain) | v0.8.0 Cold E2E (`--no-cache`) | Cold Speedup | v0.8.0 Warm E2E (Cached) | Warm E2E Speedup | v0.8.0 Warm Core Snapshot | Warm Core Speedup (vs v0.7.0 Core) | Cache Size |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`colinhacks/zod`** | TypeScript | 641 / 124,857 | `42,798.0 ms` | **`3,137.4 ms`** | **13.64×** | **`1,142.2 ms`** | **37.47×** | **`340.2 ms`** | **4.44×** | `2.40 MB` |
| **`expressjs/express`** | JavaScript | 194 / 20,640 | `3,357.2 ms` | **`792.2 ms`** | **4.24×** | **`311.1 ms`** | **10.79×** | **`137.5 ms`** | **22.06×** | `0.48 MB` |
| **`BurntSushi/ripgrep`** | Rust | 221 / 59,537 | `2,948.3 ms` | **`1,169.4 ms`** | **2.52×** | **`311.7 ms`** | **9.46×** | **`153.8 ms`** | **13.66×** | `0.54 MB` |
| **`RepoDNA` (self)** | Python/TS | 214 / 45,500+ | `3,049.0 ms` | **`1,438.9 ms`** | **2.12×** | **`391.6 ms`** | **7.79×** | **`153.2 ms`** | **4.36×** | `1.06 MB` |
| **`go-chi/chi`** | Go | 110 / 10,977 | `1,339.7 ms` | **`462.0 ms`** | **2.90×** | **`181.2 ms`** | **7.39×** | **`108.7 ms`** | **11.33×** | `0.33 MB` |
| **`psf/requests`** | Python | 123 / 14,660 | `1,012.1 ms` | **`527.0 ms`** | **1.92×** | **`214.3 ms`** | **4.72×** | **`110.6 ms`** | **2.98×** | `0.46 MB` |
| **`pallets/flask`** | Python | 225 / 25,359 | `1,518.9 ms` | **`738.5 ms`** | **2.06×** | **`339.1 ms`** | **4.48×** | **`146.4 ms`** | **2.81×** | `0.79 MB` |

> **Historical context on `colinhacks/zod`**: RepoDNA v0.5.0 required `198.38 s` for cold Zod indexing; v0.7.0 baseline on this machine was `42.80 s` (`38.46 s` spent in $O(R \times F)$ reference resolution). RepoDNA v0.8.0 reduces cold E2E to **`3.14 s`** (**13.64× vs v0.7.0**, **63.2× vs v0.5.0**) and warm E2E to **`1.14 s`** (**37.47× vs v0.7.0**), while preserving exact symbol (`3,696`), reference (`55,287`), verified (`2,178`), and candidate (`2,322`) counts.

---

## 2. Incremental Mutation & Recovery Scenarios (D–J)

Every single cell below was verified for **100% canonical semantic equivalence** (`total_files`, `total_lines_code`, sorted `edges`, sorted `cycles`, `overall_score`, `grade`, `findings`) against an uncached `--mode full --no-cache` ground-truth run (**49/49 checks passed**):

| Repository | D: Leaf Edit | E: Public Symbol Edit | F: Add Module | G: Delete Module | H: Rename Module | I: Config Switch Fallback | J: Corrupted DB Recovery | Equivalence (7/7) |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | :---: |
| **`colinhacks/zod`** | `351.7 ms` | `377.1 ms` | `353.6 ms` | `261.2 ms` | `346.0 ms` | `resolver_config_changed` | `1,014.4 ms` | **PASS** |
| **`RepoDNA`** | `132.1 ms` | `128.3 ms` | `121.7 ms` | `82.4 ms` | `112.2 ms` | `resolver_config_changed` | `507.4 ms` | **PASS** |
| **`BurntSushi/ripgrep`** | `132.2 ms` | `158.6 ms` | `123.2 ms` | `92.6 ms` | `137.9 ms` | `resolver_config_changed` | `650.8 ms` | **PASS** |
| **`pallets/flask`** | `125.3 ms` | `129.7 ms` | `116.6 ms` | `82.0 ms` | `114.7 ms` | `resolver_config_changed` | `257.0 ms` | **PASS** |
| **`expressjs/express`** | `114.0 ms` | `121.3 ms` | `101.4 ms` | `70.0 ms` | `102.7 ms` | Incremental (`package.json` newline) | `267.3 ms` | **PASS** |
| **`psf/requests`** | `73.4 ms` | `74.1 ms` | `78.9 ms` | `44.9 ms` | `65.9 ms` | `resolver_config_changed` | `166.4 ms` | **PASS** |
| **`go-chi/chi`** | `69.1 ms` | `68.6 ms` | `70.7 ms` | `45.0 ms` | `66.0 ms` | `resolver_config_changed` | `182.1 ms` | **PASS** |

---

## 3. Scenario K — Parallel Worker Scaling Calibration

Cold full core analysis (`--mode full --no-cache`, median of 3 runs):

| Repository | `workers=1` | `workers=2` | `workers=4` | `workers=auto` (Default) | Observation |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **`colinhacks/zod`** (641 files) | `1,432.6 ms` | `1,388.1 ms` | `1,206.9 ms` | **`1,186.1 ms`** | Batched ProcessPool + parallel I/O accelerates large cold parses. |
| **`RepoDNA`** (214 files) | `772.7 ms` | `895.4 ms` | `809.3 ms` | **`755.6 ms`** | `auto` avoids Windows process-spawn overhead below threshold, outperforming manual multi-process overrides. |

---

## 4. Memory & Repository Pin Inventory

Peak process RSS across the entire 7-repo sequential benchmark remained bounded at **`95.9 MB – 215.3 MB`** (no runaway memory growth across repeated runs).

| Repository | Pinned Commit SHA | License |
| :--- | :--- | :--- |
| `psf/requests` | `3c7baaa05ab4aa49cc819ce3a819d260de19c157` | Apache-2.0 |
| `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | BSD-3-Clause |
| `colinhacks/zod` | `19c40d2072288b4cafec851e9d056a72a88e5973` | MIT |
| `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | MIT |
| `go-chi/chi` | `c64ed7d6635f33a8b2feaff7dcfa55677023ac7d` | MIT |
| `BurntSushi/ripgrep` | `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` | MIT / Unlicense |
