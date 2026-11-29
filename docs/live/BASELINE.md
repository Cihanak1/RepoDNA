# RepoDNA v0.9.0 — Live Architecture Engine Baseline Audit

**Audit Date:** 2026-11-29  
**Baseline Release:** `v0.8.0 — Performance Engine`  
**Verified Baseline Commit SHA:** `e14c0b703d90d46cd1ae8ecb0d47375da3f96920`  
**Baseline `origin/main` Commit Count:** `128`  
**Active Development Branch:** `feat/v0.9-live-architecture`  
**Working Tree at Baseline:** Clean (zero uncommitted changes)

---

## 1. Hardware & Runtime Environment

| Component | Verified Value |
| :--- | :--- |
| **OS** | Windows 11 (`Windows-11-10.0.26300-SP0`) |
| **CPU** | 13th Gen Intel(R) Core(TM) i7-13620H (10 physical cores / 16 logical processors) |
| **RAM** | 31.78 GB |
| **Python** | `3.12.10` (`.venv`) |
| **Node.js** | `v26.13.0` |
| **GitHub CLI** | `gh 2.102.0` |
| **Key Python Dependencies** | `fastapi 0.162.2`, `uvicorn 0.54.0`, `pydantic 2.14.3`, `watchfiles 1.3.0`, `sse-starlette 3.7.0`, `mcp 2.3.0`, `pathspec 1.1.1`, `tree-sitter 0.26.0` (5/5 grammars: Python, JS, TS/TSX, Go, Rust) |
| **Key Frontend Dependencies** | `react 19.0.0`, `@xyflow/react 12.4.4`, `i18next 27.0.1`, `vite 6.4.5`, `vitest 3.2.7`, `@playwright/test 1.50.0` |

---

## 2. Baseline Verification Results (Pre-Change)

All checks executed on unmodified `main@e14c0b7`:

| Suite | Command | Status | Verified Result | Duration |
| :--- | :--- | :---: | :--- | ---: |
| **Backend Pytest** | `.venv/Scripts/python.exe -m pytest -q` | **PASS** | `285 passed, 1 skipped, 0 failed` | `90.46 s` |
| **Backend Ruff** | `.venv/Scripts/python.exe -m ruff check backend` | **PASS** | `0 errors` | `< 1 s` |
| **Backend Mypy** | `.venv/Scripts/python.exe -m mypy backend` | **PASS** | `0 issues across 117 source files` | `~3 s` |
| **Frontend Typecheck** | `npm.cmd run typecheck` | **PASS** | `0 errors` | `~1 s` |
| **Frontend ESLint** | `npm.cmd run lint` (`--max-warnings 0`) | **PASS** | `0 errors, 0 warnings` | `~1 s` |
| **Frontend Vitest** | `npm.cmd test` | **PASS** | `7 test files, 41 tests passed` | `8.49 s` |
| **Frontend Prod Build** | `npm.cmd run build` | **PASS** | `dist/ built cleanly` | `2.67 s` |

*Note on the 1 skipped backend test*: Pre-existing platform-conditional skip from v0.8.0 (symlink privilege skip on Windows without Developer Mode). Not caused by v0.9.0 changes.

---

## 3. Source-Code Audit of v0.8.0 Performance Engine Behavior

Inspected directly from `backend/repodna/core/analyzer.py`, `backend/repodna/performance/cache.py`, `backend/repodna/performance/identity.py`, `backend/repodna/performance/incremental.py`, `backend/repodna/performance/parallel.py`, and `backend/repodna/brain/indexer.py`:

### 3.1 What v0.8.0 Reuses Incrementally vs Recomputes Globally

| Pipeline Stage | Source Location | Warm Exact Hit (`warm_snapshot`) | Incremental Mode (`incremental`) | Conservative Full Fallback (`full`) |
| :--- | :--- | :--- | :--- | :--- |
| **1. Directory Discovery** | `core/analyzer.py:420-528` | Runs full `os.scandir` walk (blocks symlinks/junctions) | Runs full `os.scandir` walk | Runs full `os.scandir` walk |
| **2. File Read + SHA-256** | `performance/parallel.py:81-122` | Runs parallel `ThreadPoolExecutor` read+hash | Runs parallel read+hash (never trusts mtime/size alone) | Runs parallel read+hash |
| **3. Identity + Git State** | `core/analyzer.py:598-624` | Runs `collect_workspace_config_hashes` + `_fast_git_state` (`git --no-optional-locks status --porcelain=v2 --branch`) | Same | Same |
| **4. Layer-2 Snapshot Lookup** | `performance/cache.py:get_exact_snapshot` | **REUSED (returns cached `AnalysisResult`)** | Miss (file hash/config/git changed) | Bypassed/forced full |
| **5. Layer-1A AST File Parse** | `core/analyzer.py:707-809` | Skipped | **REUSED per unchanged file via `file_artifacts` content-SHA key; only modified/new files reparsed** | Reused if `reuse_file_cache=True` (e.g. high churn), skipped if `--mode full`/`--no-cache` |
| **6. Import Resolution & Graph** | `core/analyzer.py:848-883` | Skipped | **Global recomputation** over all `FileNode`s (fast: ~3-19 ms on 100-641 files via integer-indexed `GraphIndex`) | Global recomputation |
| **7. Git Insights** | `core/analyzer.py:886-899` | Skipped | **Global recomputation** (`git log` subprocess ~150-180 ms) | Global recomputation |
| **8. Architecture Health Rules** | `core/analyzer.py:902-911` | Skipped | **Global recomputation** (< 1 ms) | Global recomputation |
| **9. Deep SymbolIndexer (Brain)** | `brain/indexer.py` | **REUSED per unchanged file via Layer-1B `brain_artifacts`**; cross-reference resolution runs globally in O(1) indexed maps | Same (per-file Layer-1B reuse + global O(1) ref resolution) | Re-extracts all files if `use_cache=False` |

### 3.2 Critical v0.8.0 Safety Invariants to Preserve in v0.9.0

1. **SQLite Error Classification**: `classify_sqlite_error` strictly separates `corrupt` (`SQLITE_CORRUPT`, `SQLITE_NOTADB`) from `transient` (`SQLITE_BUSY`, `SQLITE_LOCKED`) and `operational` (`SQLITE_READONLY`, `SQLITE_FULL`, `SQLITE_IOERR`).
2. **Cross-Process RW Lock + WAL Reader Probe**: `_cross_process_rw_lock` (shared for normal connections, exclusive for recovery) combined with `PRAGMA wal_checkpoint(TRUNCATE)` + `PRAGMA locking_mode = EXCLUSIVE` + `BEGIN EXCLUSIVE` guarantees corruption recovery never unlinks an active database.
3. **Bounded Decompression**: Streaming `zlib.decompressobj()` caps (`16 MB` file, `32 MB` brain, `128 MB` snapshot) with SHA-256 verification.
4. **Complete Snapshot Identity**: Binds `repo_identity`, `git_commit_sha`, `limits_fp`, `resolver_fp` (order-preserving `tsconfig` aliases + hidden/root configs including `.repodna/architecture.yml`, `.gitignore`, `.repodnaignore`, `.mailmap`), `git_state_fp`, and every discovered file's `(rel_path, content_sha256, size_bytes)`.
5. **Path Containment**: `validate_local_directory`, `is_safe_subpath`, `validate_and_resolve_evidence_path`, and `safe_read_evidence_file` block symlinks, NTFS junctions, `..` traversal, drive/UNC escapes, and sensitive system/credential paths.

---

## 4. Known Baseline Limitations Addressed or Bounded in v0.9.0

1. **API CORS & Host Validation (`backend/repodna/api/app.py:111-117`)**: Baseline uses `allow_origins=["*"]` with no Host/Origin validation middleware. v0.9.0 hardens this to explicit loopback origin allowlisting + Host DNS-rebinding protection while maintaining local browser and CLI compatibility.
2. **No FastAPI Lifespan Shutdown Hook**: `app.py` currently creates a module-level `_EXECUTOR` without lifespan cleanup. v0.9.0 introduces an `@asynccontextmanager` lifespan to cleanly stop live watchers, close SSE subscribers, drain workers, and finalize SQLite stores.
3. **Graph Viewport Reset on Node Count Change (`DependencyGraph.tsx:400`)**: `FitViewController` includes `nodes.length` in `triggerKey`, which would jarring-reset pan/zoom every time a file is added or deleted in live mode. v0.9.0 decouples live incremental graph updates from automatic `fitView` resets and preserves node coordinates across updates.
4. **Cross-Process State Isolation**: FastAPI API server and MCP stdio server run in separate OS processes. v0.9.0 adds a dedicated local SQLite WAL live-state store (outside analyzed repositories) with PID liveness verification so MCP tools honestly inspect live sessions without fake singletons or extra daemons.
5. **External Benchmark Repositories Verified Present**: All 6 external repos exist under `benchmarks/fixtures/external/` (`requests`, `flask`, `zod`, `express`, `chi`, `ripgrep`) matching v0.8.0 pinned SHAs.
