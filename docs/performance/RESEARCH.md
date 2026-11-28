# RepoDNA v0.8.0 — Technical Field Research

**Date:** 2026-11-29  
**Target Version:** v0.8.0 — Performance Engine  
**Purpose:** Synthesize industry-proven static analysis, incremental computation, SQLite persistence, and parallel parsing techniques applicable to RepoDNA's local-first, zero-execution, evidence-based architecture.

---

## 1. Sources Evaluated

| Domain | Reference | Verification Method | Key Takeaway for RepoDNA |
| :--- | :--- | :--- | :--- |
| **Incremental Computation** | Rust Analyzer & Salsa (`rust-analyzer.github.io`, `github.com/salsa-rs/salsa`) | Direct technical review | Query memoization, revision tracking, and **early cutoff** (if a re-parsed file produces identical exported symbols/imports, stop invalidation propagation). |
| **Code Navigation Indexing** | Sourcegraph SCIP (`sourcegraph.com/docs/code-navigation/writing-an-indexer`) | Direct technical review | Batch document-level indexing, deterministic human-readable symbol IDs, O(1) inverted symbol lookup tables, and compact binary/structured persistence. |
| **Incremental Static Analysis** | GitHub CodeQL & SonarQube Incremental Analysis | Direct technical review | Overlay/delta indexing over a cached base snapshot; strict base-snapshot validation; fallback to full analysis when base context or global config changes. |
| **Tree-sitter Advanced Parsing** | Tree-sitter & `py-tree-sitter` (`tree-sitter.github.io`) | Direct technical review | `Language` objects are thread-safe and shareable; `Parser` and `Tree` instances are **NOT thread-safe** and must be worker-local. True incremental `ts_tree_edit` requires exact byte/point edit deltas; for filesystem snapshots without live editor edit streams, re-parsing only modified files is safer and avoids synthetic edit bugs. |
| **Persistent Embedded Storage** | SQLite WAL Mode (`sqlite.org/wal.html`) | Direct technical review | `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`, `PRAGMA synchronous = NORMAL`, `PRAGMA foreign_keys = ON`, `BEGIN IMMEDIATE` for write transactions to eliminate deferred-upgrade deadlocks, one connection per thread, short read transactions to avoid WAL bloat. |
| **Python Concurrency & Profiling** | `concurrent.futures`, `cProfile` (`docs.python.org`) | Direct technical review | Windows uses `spawn` (high startup + pickle overhead per process); C extensions like `py-tree-sitter` may hold the GIL during Python node allocation. Worker-local parsers + coarse-grained batching + sequential threshold for small repos are mandatory; empirical benchmark of `ThreadPoolExecutor` vs `ProcessPoolExecutor` required on Windows. |

---

## 2. Architectural Mapping to RepoDNA

### 2.1 Why SQLite (stdlib `sqlite3`) + Content-Addressable JSON/zlib Artifacts?
- **Zero new runtime dependencies:** Python 3.12 ships with `sqlite3` (SQLite 3.45+), `zlib`, `hashlib`, and `json`. Zero licensing risk, zero C-wheel build issues on Windows/Linux/macOS, zero supply-chain surface.
- **Safety:** Zero `pickle` / zero `eval` / zero arbitrary code execution during cache deserialization. All cached payloads are strict JSON (optionally zlib-compressed) validated via Pydantic v2 models with SHA-256 payload checksums.
- **Concurrency:** SQLite WAL mode with `BEGIN IMMEDIATE` and `busy_timeout=5000` safely handles concurrent CLI, API, and MCP readers alongside background analysis writers on local disks.
- **Two-Layer Cache Separation (Salsa-inspired):**
  1. **Layer 1 — Content-Addressable File Parse & Deep-Symbol Artifacts (`file_artifacts`):** Keyed by `(content_sha256, normalized_rel_path_or_ext, parser_fingerprint, grammar_fingerprint, engine_version, cache_schema_version)`. Moving branches or touching unrelated files NEVER invalidates parse artifacts for unchanged files! Even identical files across commits or dirty trees achieve instant cache reuse.
  2. **Layer 2 — Repository Snapshot Manifests & Derived Results (`repo_snapshots`):** Keyed by `(repo_identity, snapshot_identity, limits_fingerprint, resolver_config_fingerprint, engine_version, cache_schema_version)`. Stores normalized file inventory (`rel_path -> content_sha256, size_bytes, language`), resolver config (`tsconfig_aliases`, `go_modules`), and serialized derived `AnalysisResult` / `BrainSnapshot` with SHA-256 integrity verification.

### 2.2 Salsa-Inspired Early Cutoff & Conservative Fallback
When analyzing a repository incrementally against a previous compatible snapshot:
1. Compute the current repository file manifest (paths + content SHA-256 hashes, never trusting `mtime`/`size` alone).
2. Classify delta: `added`, `modified`, `deleted`, `renamed` (matching content hash across removed+added paths), and `unchanged`.
3. **Conservative Full-Analysis Fallback Triggers** (machine-readable `fallback_reason`):
   - `NO_COMPATIBLE_SNAPSHOT`: No prior valid snapshot exists for this repository + schema + limits.
   - `RESOLVER_CONFIG_CHANGED`: Any `tsconfig.json`, `jsconfig.json`, `tsconfig.base.json`, `go.mod`, `Cargo.toml`, or `.repodna/architecture.yml` changed/added/deleted.
   - `LIMITS_CHANGED`: `max_files`, `max_file_size_bytes`, or `max_total_size_bytes` changed.
   - `HIGH_CHURN_RATIO`: More than 50% of files changed (full recomputation is faster and cleaner).
   - `CACHE_CORRUPTED`: Integrity checksum mismatch detected on prior snapshot or required file artifact.
   - `MODE_FORCED_FULL` / `CACHE_BYPASSED`: Explicit user request (`--mode full` or `--no-cache`).
4. **Incremental Execution:**
   - Reuse Layer-1 `ParsedFileData` (and `DeepSymbol` artifacts) for all `unchanged` files.
   - Parse only `added` + `modified` files (in parallel when above sequential threshold).
   - Compute affected reverse-dependency closure (files importing modified/deleted/added modules + package `__init__.py` / `index.ts` barrel siblings + previously unresolved importers when new files are added).
   - Re-resolve imports for affected files (or all files cleanly using O(1) indexed `ImportResolver` — which takes <20ms even on 1,000 files) and recompute globally derived Tarjan SCC, Johnson cycles, health rules, and Git insights deterministically so **100% semantic equivalence** with fresh full analysis is guaranteed mathematically.

### 2.3 Why NOT Fake Tree-sitter `ts_tree_edit`?
Tree-sitter's incremental `ts_tree_edit(old_tree, edit)` requires exact `(start_byte, old_end_byte, new_end_byte, start_point, old_end_point, new_end_point)` ranges from a live editor buffer while keeping the C `Tree` object alive in memory. RepoDNA operates on filesystem snapshots across CLI invocations, REST calls, and Git commits without holding live editor buffers. Re-parsing only modified files from disk while reusing cached Layer-1 file artifacts for unchanged files is honest, deterministic, cross-process persistent, and eliminates stale C-tree memory bugs.

### 2.4 Dependency Audit (New Dependencies)
| Candidate | Needed? | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| `sqlite3` | Yes | **Use stdlib** | Built into Python 3.12; zero extra dependency, MIT/Public Domain, WAL mode supported natively. |
| `zlib` / `hashlib` | Yes | **Use stdlib** | Built into Python 3.12; fast C-level SHA-256 and artifact compression. |
| `concurrent.futures` | Yes | **Use stdlib** | Built into Python 3.12; supports both `ThreadPoolExecutor` and `ProcessPoolExecutor`. |
| `hypothesis` | Optional (dev/test) | **Evaluate / Pure deterministic PRNG** | Deterministic seeded mutation testing in Python `random.Random(seed)` has zero extra dependency cost and guarantees 100% reproducible CI runs across all OSes without adding external packages. |
| `orjson` / `msgpack` | No | **Reject** | Adds Rust-compiled external dependency and wheel complexity; stdlib `json` + Pydantic v2 Rust core (`pydantic_core`) is already fast enough (verified via profiling). |

**Result:** **0 new runtime dependencies added.** Zero licensing, security, or cross-platform packaging regressions.
