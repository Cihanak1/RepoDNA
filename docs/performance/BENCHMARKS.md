# RepoDNA v0.8.0 — Verified 7-Repository Performance Benchmarks

All measurements below were collected unmocked on real open-source repositories after the final release-gate hardening pass (including SQLite error classification, physical disk quota enforcement, bounded zlib decompression, `CACHE_SCHEMA_VERSION = 2`, ordered alias + hidden config fingerprinting, and single-call `git status --porcelain=v2 --branch` freshness verification). No analyzed repository code was executed.

- **Environment**: Windows 11 (`10.0.26300`), Python `3.12.10`, 16 logical CPUs (`Intel i7-13620H`), 32 GB RAM (identical hardware to v0.7.0 baseline).
- **Reproducible Harness**: [`benchmarks/run_v08_benchmarks.py`](../../benchmarks/run_v08_benchmarks.py)
- **Raw Data Artifacts**:
  - v0.7.0 Baseline: [`benchmarks/results/baseline_profile.json`](../../benchmarks/results/baseline_profile.json)
  - v0.8.0 Post-Hardening Results: [`benchmarks/results/v08_performance_benchmarks.json`](../../benchmarks/results/v08_performance_benchmarks.json)

---

## 1. Benchmark Scope & Comparability Audit

To avoid hidden methodology drift, each scenario's exact scope is explicitly separated:
- **Scenario A (Cold Full E2E)**: `run_repository_analysis(mode="full", use_cache=False)` + `SymbolIndexer(use_cache=False)` — median of 3 runs on identical commit SHA and hardware.
- **Scenario B (Warm Core Snapshot)**: `run_repository_analysis(mode="auto", use_cache=True)` ONLY (Layer-2 SQLite WAL warm snapshot hit + `git status --porcelain=v2 --branch` freshness check) — median of 5 runs.
- **Scenario C (Warm Core + Brain E2E)**: `run_repository_analysis(mode="auto", use_cache=True)` + `SymbolIndexer(use_cache=True)` (Layer-2 + Layer-1B hits) — median of 5 runs.
- **Scenarios D–J (Incremental / Fallback / Recovery)**: Core `run_repository_analysis` ONLY on isolated non-git directory copies, comparing `incremental_ms` directly against `clean_full_ms` measured on the **exact same isolated copy in the same run**, plus 100% canonical equivalence check.
- **Scenario K (Parallel Worker Scaling)**: Core `run_repository_analysis(mode="full", use_cache=False, workers=1|2|4|auto)` ONLY — median of 3 runs.

### Comparability Disclosure (v0.7.0 Baseline vs v0.8.0)
- **Repository Commit SHA Parity**: **7 / 7 repositories** match the exact v0.7.0 baseline commit SHA (`RepoDNA` is checked out via temporary detached worktree at `ca0edc2837935a3561beef4c5d703db2ba3e7116`).
- **File / Symbol / Reference Parity**: **6 / 6 external repositories** (`requests`, `flask`, `zod`, `express`, `chi`, `ripgrep`) match exact file counts, LOC, edges, symbols, and references 100%. Clean detached `RepoDNA@ca0edc28` has `197` tracked files vs `198` in `baseline_profile.json` (1-file difference because `benchmarks/profile_performance_engine.py` existed untracked in the working tree when the v0.7.0 baseline was captured).
- **OS Page-Cache Note**: `baseline_profile.json` captured a single cold pass immediately post-clone (cold OS filesystem cache on `express`, `chi`, and `ripgrep`), whereas Scenario A uses median of 3 runs. Same-run incremental vs full speedups in Section 2 eliminate OS page-cache variance completely.

---

## 2. End-to-End Speedup Matrix (v0.7.0 Baseline vs v0.8.0 Post-Hardening)

| Repository | Language | Files / LOC | SHA Parity | v0.7.0 E2E (Core+Brain) | v0.8.0 Cold E2E (`--no-cache`) | Cold Speedup | v0.8.0 Warm E2E (Cached) | Warm E2E Speedup | v0.8.0 Warm Core Snapshot | Physical Disk / Logical Payload |
| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`colinhacks/zod`** | TypeScript | 641 / 124,857 | Exact | `42,798.0 ms` | **`3,186.3 ms`** | **13.43×** | **`1,177.8 ms`** | **36.34×** | **`377.9 ms`** | `2.40 MB` / `1.67 MB` |
| **`expressjs/express`** | JavaScript | 194 / 20,640 | Exact | `3,357.2 ms` | **`797.1 ms`** | **4.21×** | **`327.5 ms`** | **10.25×** | **`153.3 ms`** | `0.48 MB` / `0.26 MB` |
| **`BurntSushi/ripgrep`** | Rust | 221 / 59,537 | Exact | `2,948.3 ms` | **`1,156.7 ms`** | **2.55×** | **`323.8 ms`** | **9.11×** | **`189.4 ms`** | `0.54 MB` / `0.30 MB` |
| **`RepoDNA@v0.7.0`** | Python/TS | 197 / 43,354 | Exact | `3,049.0 ms` | **`1,477.9 ms`** | **2.06×** | **`451.2 ms`** | **6.76×** | **`228.4 ms`** | `0.95 MB` / `0.64 MB` |
| **`go-chi/chi`** | Go | 110 / 10,977 | Exact | `1,339.7 ms` | **`445.6 ms`** | **3.01×** | **`193.1 ms`** | **6.94×** | **`119.6 ms`** | `0.33 MB` / `0.19 MB` |
| **`psf/requests`** | Python | 123 / 14,660 | Exact | `1,012.1 ms` | **`561.0 ms`** | **1.80×** | **`248.2 ms`** | **4.08×** | **`140.6 ms`** | `0.46 MB` / `0.30 MB` |
| **`pallets/flask`** | Python | 225 / 25,359 | Exact | `1,518.9 ms` | **`766.8 ms`** | **1.98×** | **`371.2 ms`** | **4.09×** | **`172.3 ms`** | `0.80 MB` / `0.54 MB` |

> **Historical context on `colinhacks/zod`**: RepoDNA v0.5.0 required `198.38 s` for cold Zod indexing; v0.7.0 baseline on this machine was `42.80 s` (`38.46 s` spent in $O(R \times F)$ reference resolution). RepoDNA v0.8.0 (post-hardening) reduces cold E2E to **`3.19 s`** (**13.43× vs v0.7.0**, **62.3× vs v0.5.0**) and warm E2E to **`1.18 s`** (**36.34× vs v0.7.0**), while preserving exact symbol (`3,696`), reference (`55,287`), verified (`2,178`), and candidate (`2,322`) counts.

---

## 3. Incremental Mutation & Recovery Scenarios (D–J — Same-Copy Apples-to-Apples)

Every mutation scenario below ran on an isolated non-git copy and asserted **100% canonical semantic equivalence** against a clean `--mode full --no-cache` scan on the **identical copy in the same run** (**49/49 checks passed**):

| Repository | D: Leaf Edit (vs Same-Copy Full) | E: Public Symbol Edit | F: Add Module | G: Delete Module | H: Rename Module | I: Config Switch Fallback | J: Corrupted DB Recovery | Equiv (7/7) |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | :---: |
| **`colinhacks/zod`** | `373.1 ms` vs `872.7 ms` (**2.34×**) | `374.2 ms` | `371.3 ms` | `270.1 ms` | `364.1 ms` | `resolver_config_changed` | `958.5 ms` | **PASS** |
| **`RepoDNA@v0.7.0`** | `113.3 ms` vs `401.1 ms` (**3.54×**) | `122.3 ms` | `114.9 ms` | `72.0 ms` | `109.0 ms` | `resolver_config_changed` | `445.6 ms` | **PASS** |
| **`BurntSushi/ripgrep`** | `135.6 ms` vs `558.0 ms` (**4.11×**) | `152.3 ms` | `133.5 ms` | `86.3 ms` | `134.8 ms` | `resolver_config_changed` | `593.8 ms` | **PASS** |
| **`pallets/flask`** | `131.8 ms` vs `205.2 ms` (**1.56×**) | `131.6 ms` | `131.8 ms` | `82.0 ms` | `118.3 ms` | `resolver_config_changed` | `251.2 ms` | **PASS** |
| **`expressjs/express`** | `111.6 ms` vs `216.6 ms` (**1.94×**) | `102.2 ms` | `107.5 ms` | `73.8 ms` | `109.8 ms` | `resolver_config_changed` | `277.1 ms` | **PASS** |
| **`psf/requests`** | `81.0 ms` vs `121.8 ms` (**1.50×**) | `76.8 ms` | `75.7 ms` | `45.7 ms` | `68.0 ms` | `resolver_config_changed` | `171.9 ms` | **PASS** |
| **`go-chi/chi`** | `69.6 ms` vs `154.0 ms` (**2.21×**) | `74.1 ms` | `73.9 ms` | `42.2 ms` | `70.0 ms` | `resolver_config_changed` | `177.4 ms` | **PASS** |

---

## 4. Scenario K — Parallel Worker Scaling Calibration (Core Analysis Only)

Cold full core analysis (`run_repository_analysis(mode="full", use_cache=False)`, median of 3 runs):

| Repository | `workers=1` | `workers=2` | `workers=4` | `workers=auto` (Default) | Observation |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **`colinhacks/zod`** (641 files) | `1,480.8 ms` | `1,399.6 ms` | `1,212.7 ms` | **`1,215.9 ms`** | Batched ProcessPool + parallel I/O accelerates large cold parses. |
| **`RepoDNA@v0.7.0`** (197 files) | `862.4 ms` | `986.5 ms` | `956.9 ms` | **`846.6 ms`** | `auto` avoids Windows process-spawn overhead below threshold, outperforming manual multi-process overrides. |

---

## 5. Memory & Pinned Repository Inventory

Peak process RSS across the entire 7-repo sequential benchmark remained bounded at **`90.8 MB – 214.7 MB`**.

| Repository | Pinned Commit SHA | License |
| :--- | :--- | :--- |
| `RepoDNA` (v0.7.0 baseline) | `ca0edc2837935a3561beef4c5d703db2ba3e7116` | MIT |
| `psf/requests` | `3c7baaa05ab4aa49cc819ce3a819d260de19c157` | Apache-2.0 |
| `pallets/flask` | `49943b5a94413a530761350f04e896f76e8d620e` | BSD-3-Clause |
| `colinhacks/zod` | `19c40d2072288b4cafec851e9d056a72a88e5973` | MIT |
| `expressjs/express` | `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | MIT |
| `go-chi/chi` | `c64ed7d6635f33a8b2feaff7dcfa55677023ac7d` | MIT |
| `BurntSushi/ripgrep` | `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` | MIT / Unlicense |
