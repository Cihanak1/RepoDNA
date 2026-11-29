# RepoDNA v0.8.0 — Performance Engine Architecture

## 1. Design Philosophy & Invariants

RepoDNA v0.8.0 introduces a local-first, zero-execution **Performance Engine** designed around five strict invariants:

1. **Exact Semantic Equivalence**: Every cached (`warm_snapshot`) or incremental (`incremental`) run must produce the exact same files, dependency edges, Tarjan SCCs, elementary cycles, graph metrics, health score, rule findings, symbols, and cross-module references as a clean `--mode full --no-cache` run.
2. **Zero Untrusted Execution**: RepoDNA never runs build scripts, package managers, Git hooks, or target repository code. All analysis remains pure static Tree-sitter CST/AST parsing and deterministic graph/rule computation.
3. **Zero Unsafe Deserialization**: All persistent cache payloads are UTF-8 JSON compressed with `zlib` and protected by SHA-256 integrity digests. `pickle`, `marshal`, `shelve`, and unsafe YAML loaders are prohibited and enforced by automated AST security tests.
4. **Repository Hygiene**: Cache artifacts are never written inside analyzed repositories. They reside in an OS-standard user application cache directory (overridable via `REPODNA_CACHE_DIR`).
5. **Conservative Fallback**: Whenever incremental safety cannot be guaranteed (resolver config mutation, limit changes, parser/schema version change, corrupted cache, or excessive blast radius), the engine automatically falls back to a full analysis and records an explicit machine-readable `FallbackReason`.

---

## 2. Pipeline Architecture

```mermaid
flowchart TD
    A[ScanRequest\nmode=auto|incremental|full, use_cache, workers] --> B[Workspace Discovery & Security Guards\nSymlink / Root / Size / File Count Limits]
    B --> C[Parallel I/O & SHA-256 Fingerprinting\nThreadPoolExecutor bounded]
    C --> D[Snapshot Identity & Resolver Fingerprint\nmanifest_sha256 + limits_fp + resolver_fp + parser_fp]
    D --> E{Layer-2 Warm Snapshot\nSQLite WAL Lookup}
    E -- Hit & Valid --> F[Hydrate AnalysisResult\nmode=warm_snapshot, cache_status=hit]
    E -- Miss --> G[Snapshot Delta & Decision Engine\ncompute_snapshot_delta + compute_affected_closure]
    G --> H{Execution Plan}
    H -- Full / Conservative Fallback --> I[Layer-1A File Cache Lookup + Bounded Parse\nSequential or Batched ProcessPool]
    H -- Incremental --> J[Reuse Unchanged CachedFileArtifacts\nReparse Only Changed + Closure Files]
    I --> K[Import Resolution & Graph Engine\nInteger-Indexed Tarjan SCC + Johnson Cycles]
    J --> K
    K --> L[Git Insights & Deterministic Health Rubric]
    L --> M[Atomic SQLite WAL Commit\nLayer-1A File Artifacts + Layer-2 Snapshot]
    M --> N[AnalysisResult + PerformanceMetrics]
```

---

## 3. Core Subsystems

### 3.1 Artifact Identity (`backend/repodna/performance/identity.py`)
- **`repo_identity`**: SHA-256 digest of `(source_type, canonical resolved path, git root commit if available, target_display)`. Prevents collisions between repositories sharing directory names.
- **`parser_fingerprint`**: Deterministic digest combining `CACHE_SCHEMA_VERSION`, `repodna.__version__`, installed `tree-sitter` grammar metadata, and resolver version. Any parser or rule-engine upgrade automatically invalidates obsolete entries.
- **`limits_fingerprint`**: Encodes `max_files`, `max_file_size_bytes`, `max_total_size_bytes`, and `timeout_seconds` so truncated scans never pollute full-limit scans.
- **`resolver_config_fingerprint`**: Content SHA-256 over detected resolver configuration files (`pyproject.toml`, `tsconfig.json`, `jsconfig.json`, `package.json`, `go.mod`, `Cargo.toml`, etc.).
- **`snapshot_identity`**: Composite SHA-256 over all sorted `(rel_path, content_sha256, size_bytes)` entries plus `limits_fingerprint`, `resolver_config_fingerprint`, and `parser_fingerprint`. Same-size / same-mtime content mutations are always detected via content SHA-256.

### 3.2 Two-Layer Persistent SQLite WAL Cache (`backend/repodna/performance/cache.py`)
- **Layer-1A (`file_artifacts`)**: Content-addressable per-file parse results (`CachedFileArtifact`) containing raw imports, declared symbols, line metrics, and secret warnings.
- **Layer-1B (`brain_artifacts`)**: Content-addressable deep `SymbolIndexer` extraction artifacts (`CachedBrainFileArtifact`) storing symbols, raw references, and evidence items hydrated via Pydantic v2 Rust `TypeAdapter`.
- **Layer-2 (`repo_snapshots`)**: Full serialized `AnalysisResult` + `SnapshotManifest` keyed by `(repo_identity, snapshot_identity)` for sub-200ms unchanged re-scans.

### 3.3 Incremental Decision Engine (`backend/repodna/performance/incremental.py`)
- Computes exact `SnapshotDelta`: `added`, `modified`, `deleted`, and content-hash-matched `renamed` files.
- Computes transitive reverse-dependency closure (`compute_affected_closure`) using the prior snapshot's edge graph so edits to shared modules invalidate dependent modules as needed.
- Triggers explicit conservative fallback (`FallbackReason`) when:
  - `mode_forced_full` (`--mode full`)
  - `cache_disabled` (`--no-cache`)
  - `no_previous_snapshot`
  - `resolver_config_changed`
  - `limits_changed`
  - `parser_or_schema_changed`
  - `change_ratio_exceeded` (over 50% of files changed)
  - `corrupted_cache_recovered`

### 3.4 Empirically Calibrated Bounded Parallelism (`backend/repodna/performance/parallel.py`)
Empirical profiling on Windows 11 with `py-tree-sitter` 0.26 revealed:
- **File I/O + SHA-256 hashing**: `ThreadPoolExecutor(max_workers=4)` yields a **13.26×** speedup (`586 ms -> 44 ms` on `colinhacks/zod`) because file reads and OpenSSL SHA-256 release the Python GIL.
- **Tree-sitter AST parsing**: `py-tree-sitter` retains the GIL during `parser.parse()`, so multi-threading parses yields `0.98×` (no gain). Therefore:
  - Small/medium workloads (`< 220` files or `< 1.5 MB` to parse) run sequentially with thread-local cached Tree-sitter parsers (zero process-spawn overhead).
  - Large CPU-bound cold parse workloads (`>= 220` files and `>= 1.5 MB`, or explicit `--workers > 1`) dispatch coarse-grained batches to a bounded `ProcessPoolExecutor` (safe under Windows `spawn` and POSIX `forkserver`/`spawn`).

### 3.5 Algorithmic Hot-Path Optimizations
- **Symbol & Cross-Reference Resolution (`backend/repodna/brain/indexer.py`)**: Replaced $O(R \times F)$ linear `Path.stem` scans per reference with $O(1)$ pre-built stem maps, memoized `_resolve_module_specifier`, and $O(1)$ per-file symbol/import lookup dictionaries. Reduced `colinhacks/zod` reference resolution from **38,459 ms** to **~85 ms** (**~452× speedup**).
- **Deep Symbol Extractor (`backend/repodna/brain/extractor.py`)**: Pre-splits source lines once per file, uses copy-on-write `scope_shadows` sets, and skips irrelevant CST branches.
- **Graph Engine (`backend/repodna/graph/engine.py`)**: Added `GraphIndex` with integer-indexed adjacency arrays for Tarjan SCC, weakly connected components, and Johnson blocked-set cycle enumeration.

### 3.6 API, CLI, MCP & Frontend Integration
- **FastAPI (`backend/repodna/api/app.py`)**: In-flight duplicate job coalescing, real-time `ScanProgress` cache/reused/reparsed telemetry, `GET /api/cache/stats`, `POST /api/cache/clear`, and `GET /api/analyses/{id}/performance`.
- **CLI (`backend/repodna/cli/main.py`)**: `repodna analyze --mode --no-cache --workers`, `repodna cache stats|clear`, `repodna performance report`.
- **MCP Server (`backend/repodna/mcp/server.py`)**: Preserves all 23 read-only tools and strict stdout cleanliness while exposing `snapshot_freshness` and `persistent_cache_hit` telemetry.
- **Frontend Workstation**: Simple mode compact latency/mode pill, Advanced mode Performance Engine diagnostics card, Guardrails & Cache management modal, geometry-separated React Flow graph layout (`computeBaseGraphLayout` / `applySelectionToLayout`), compact edge truncation disclosure, and CSS `content-visibility: auto` containment on side panels.
