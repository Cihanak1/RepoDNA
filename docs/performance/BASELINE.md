# RepoDNA v0.8.0 — Performance Engine Baseline Audit

**Audit Date:** 2026-11-29  
**Baseline Release:** `v0.7.0`  
**Baseline Commit SHA:** `ca0edc2837935a3561beef4c5d703db2ba3e7116`  
**Baseline Commit Count (`origin/main`):** `99`  
**Active Development Branch:** `feat/v0.8-performance-engine`

---

## 1. Hardware & Runtime Environment

| Component | Value |
| :--- | :--- |
| **OS** | Windows 11 (`Windows-11-10.0.26300-SP0`) |
| **CPU** | 13th Gen Intel(R) Core(TM) i7-13620H (10 physical cores / 16 logical processors) |
| **RAM** | 31.78 GB |
| **Python** | 3.12.10 (`.venv`) |
| **Node.js** | v26.13.0 |
| **Tree-sitter Grammars** | 5/5 installed (Python, JavaScript, TypeScript/TSX, Go, Rust) |

---

## 2. Baseline Verification & Test Suite Counts

| Suite | Command | Result | Count | Duration |
| :--- | :--- | :--- | :--- | :--- |
| **Backend Unit & Integration** | `python -m pytest -q` | **PASS** | 234 passed, 0 failed, 0 skipped | 69.80 s |
| **Backend Linter** | `python -m ruff check backend` | **PASS** | 0 errors | < 1 s |
| **Backend Typecheck** | `python -m mypy backend` | **PASS** | 0 issues across 105 source files | ~3 s |
| **Frontend Typecheck** | `npm run typecheck` (`tsc --noEmit`) | **PASS** | 0 errors | ~1 s |
| **Frontend Linter** | `npm run lint` (`eslint . --max-warnings 0`) | **PASS** | 0 warnings / 0 errors | ~1 s |
| **Frontend Unit Tests** | `npm test` (`vitest run`) | **PASS** | 6 files, 36 tests passed | 4.56 s |

---

## 3. Baseline Performance Measurements (7 Real Open-Source Repositories)

Measured via `benchmarks/profile_performance_engine.py` (uninstrumented wall-clock & CPU times, zero untrusted code execution, `benchmarks/results/baseline_profile.json`):

| Repository | Pinned SHA | Language | Files | LOC | Symbols | Refs | Core Scan (s) | Symbol Extract (s) | Ref Resolve (s) | **Total E2E (s)** | Search P50 (ms) | Peak RSS (MB) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **RepoDNA** | `ca0edc2` | Py / TS | 198 | 43,659 | 1,095 | 14,191 | 0.668 | 0.727 | 1.654 | **3.049** | 6.42 | 68.4 |
| **psf/requests** | `3c7baaa` | Python | 123 | 14,660 | 942 | 3,262 | 0.329 | 0.352 | 0.330 | **1.012** | 4.92 | 68.8 |
| **pallets/flask** | `49943b5` | Python | 225 | 25,359 | 2,280 | 4,552 | 0.412 | 0.425 | 0.682 | **1.519** | 9.44 | 68.8 |
| **colinhacks/zod** | `19c40d2` | TypeScript | 641 | 124,857 | 3,696 | 55,287 | 1.510 | 2.829 | **38.459** | **42.798** | 16.76 | 154.4 |
| **expressjs/express** | `43fca52` | JavaScript | 194 | 20,640 | 125 | 11,832 | 0.415* | 0.306 | 0.017 | **0.738*** | 2.34 | 103.7 |
| **go-chi/chi** | `c64ed7d` | Go | 110 | 10,977 | 488 | 0 | 1.232 | 0.108 | 0.000 | **1.340** | 1.72 | 154.4 |
| **BurntSushi/ripgrep** | `3e85c6c` | Rust | 221 | 59,537 | 743 | 0 | 0.726* | 0.847 | 0.000 | **1.573*** | 2.91 | 154.4 |

*\*Note on cold OS page cache vs warm page cache:* Immediately after cloning `expressjs/express` and `BurntSushi/ripgrep`, Windows cold filesystem scanning added ~2.6s and ~1.3s respectively (`3.034s` and `2.101s` in first pass); sub-phase profiling on warmed OS cache recorded `0.415s` and `0.726s`.
*\*Note on historical Zod 198.38s figure:* The v0.5.0 README recorded `198.38s` for Zod indexing prior to an intermediate `imports_internal_by_file` dict lookup fix; the true v0.7.0 baseline on this hardware is **`41.288s` indexing (`42.798s` end-to-end)** — still dominated 90% by cross-reference resolution.

### Core Scan Sub-Phase Breakdown (Warmed OS Page Cache)

| Repository | Total Core Scan | AST Parse | Secret Scan | Graph + SCC + Cycles | Git Insights | Health Rules | Discovery + I/O + Import Resolve |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **RepoDNA** | 0.678 s | 0.357 s (52.7%) | 0.006 s | 0.003 s | 0.181 s (26.7%) | 0.000 s | 0.131 s |
| **colinhacks/zod** | 1.491 s | 0.916 s (61.4%) | 0.013 s | 0.006 s | 0.160 s (10.7%) | 0.001 s | 0.395 s |
| **expressjs/express** | 0.415 s | 0.150 s (36.1%) | 0.001 s | 0.001 s | 0.146 s (35.2%) | 0.000 s | 0.118 s |
| **BurntSushi/ripgrep** | 0.726 s | 0.411 s (56.6%) | 0.009 s | 0.002 s | 0.163 s (22.5%) | 0.000 s | 0.141 s |

---

## 4. Confirmed Profiling Bottlenecks (cProfile Evidence)

From `benchmarks/results/baseline_cprofile_sample.json` (RepoDNA, 20.67M function calls):

1. **Critical — $O(R \times F)$ Unmemoized Module Specifier Resolution (`backend/repodna/brain/indexer.py:178`)**:
   - `_resolve_module_specifier` is called 5,313 times on RepoDNA (and tens of thousands of times on Zod) with zero caching.
   - When an import doesn't match a direct path (e.g. external packages or non-standard paths), lines 240–243 iterate over **every file in `self._symbols_by_file`** instantiating `Path(f).stem` — causing **681,234 `Path.stem` calls** on RepoDNA (`6.221s` / 85% of cProfile time) and **~20+ million `Path()` allocations** on Zod (`38.459s` uninstrumented!).
   - Inside `_resolve_cross_references`, every call reference runs linear scans (`next(...)`) across `self._symbols_by_file[file]` and `self._imports_by_file[file]`.

2. **High — Redundant AST Traversal Allocations & Re-splitting (`backend/repodna/brain/extractor.py`)**:
   - `scope_shadows = set(local_shadows)` is copied on **every single CST node visit** (421,628 recursive `visit()` calls in RepoDNA alone) even when no variable is bound!
   - `_extract_signature()` and `extract_evidence_snippet()` re-run `content.splitlines()` and `normalize_text_newlines()` for every single symbol definition instead of pre-splitting once per file.
   - `SymbolIndexer` re-reads and re-parses every file from disk with Tree-sitter a second time after `core/analyzer.py` already parsed the entire repository.

3. **High — Zero Persistent Cache & Zero Incremental Analysis**:
   - `core/analyzer.py` has zero persistent disk caching; every scan re-reads, re-parses, and recomputes the entire repository.
   - `api/app.py` only maintains a volatile in-memory `_RESULTS_BY_ID` / `_INDEXER_CACHE` lost on process restart and never shared with CLI or MCP.
   - `history/cache.py` stores per-commit JSON files in `.repodna/history_cache` inside the repo (or custom dir) for historical snapshots only — not reusable for live working tree incremental scans.

4. **Medium — Sequential AST Parsing & Git Subprocess Overhead**:
   - Core AST parsing is purely sequential (`0.916s` on Zod, `0.411s` on Ripgrep) and does not leverage bounded parallel execution with worker-local Tree-sitter parsers.
   - `git_insights/analyzer.py` spawns 4 separate `git` subprocesses sequentially per scan (~150–180ms overhead on Windows).

5. **Medium — Frontend Graph Layout Recomputation on Selection**:
   - `frontend/src/components/DependencyGraph.tsx` includes `selectedFileId`, `neighborIds`, and `highlightCycles` inside the same `useMemo` as `buildFlowElements()`, forcing full layout coordinate recomputation (`computeNodePositions`) on every single node click!

---

## 5. Existing Security Boundaries (Must Be Preserved)

- **Zero code execution** (`SECURITY.md`): Static Tree-sitter CST/AST parsing only; never execute user scripts, build systems, or Git hooks.
- **Hardened Git execution**: `GIT_TERMINAL_PROMPT=0`, `GIT_OPTIONAL_LOCKS=0`, `--no-optional-locks`, `core.symlinks=false`, `core.hooksPath` isolated, `protocol.file.allow=never`.
- **Symlink / NTFS junction blocking**: `entry.is_symlink()`, `follow_symlinks=False`, `is_safe_subpath(root, path)`.
- **Secret file redaction**: `SENSITIVE_FILENAMES` redacted without parsing raw contents.
- **MCP access boundaries**: Restricted local-first read-only policy with `REPODNA_ALLOWED_ROOTS`.

---

## 6. Known Technical Debt Identified at Baseline

1. Duplicate Tree-sitter parsing passes between `core/analyzer.py` (`parse_source_file`) and `brain/extractor.py` (`DeepSymbolExtractor`).
2. `api/app.py` uses a fixed 4-thread `ThreadPoolExecutor` with no duplicate-job deduplication for concurrent scans of the same target, and `409 Conflict` when polling `/result` before completion.
3. No unified persistent cache store outside the target repository directory (user app-data directory).
4. `frontend/package-lock.json` had a pre-existing unstaged 2-line version sync diff (`0.5.0 -> 0.7.0`) present prior to branch creation; preserved untouched per operational rules.
