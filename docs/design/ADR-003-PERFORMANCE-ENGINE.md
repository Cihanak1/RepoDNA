# ADR-003: RepoDNA v0.8.0 Performance Engine Architecture

- **Status**: Accepted (Implemented in v0.8.0)
- **Date**: 2026-11-29

## Context

Profiling RepoDNA v0.7.0 across seven real-world repositories revealed three structural bottlenecks:
1. `SymbolIndexer._resolve_cross_references()` performed linear $O(R \times F)$ `Path.stem` scans per reference, accounting for **89.9%** (`38.46s / 42.80s`) of cold end-to-end analysis on `colinhacks/zod`.
2. Every repeated or single-file-edit scan re-read, re-parsed, and re-extracted every file in the repository from scratch with no persistent cross-process artifact cache.
3. Frontend dependency graph selection changes re-ran full layout coordinate computation and directory collapsing on every click.

## Decisions

1. **Zero-Dependency Persistent SQLite WAL Cache (`sqlite3` + `zlib` + JSON + SHA-256)**:
   - Chosen over Redis, LMDB, or `pickle` files to maintain local-first simplicity, zero new runtime dependencies, safe multi-reader concurrency, and zero arbitrary-code-execution risk.
   - Stored exclusively outside analyzed repositories in user application cache storage (`REPODNA_CACHE_DIR` overridable).
2. **Content-Addressable SHA-256 Snapshots with Conservative Full Fallback**:
   - Content hashing via parallel `ThreadPoolExecutor` replaces `mtime`-only trust so same-mtime/same-size mutations and branch switches never return stale results.
   - Resolver configuration mutations (`pyproject.toml`, `tsconfig.json`, `go.mod`, `Cargo.toml`) or high change ratios (`> 50%`) trigger explicit conservative fallback to full analysis with machine-readable `FallbackReason`.
3. **Empirically Calibrated Hybrid Parallelism**:
   - Benchmarks proved `py-tree-sitter` retains the Python GIL during `parser.parse()` (`0.98×` under threads) while file I/O + SHA-256 gains **13.26×** under `ThreadPoolExecutor`.
   - Therefore, I/O+hashing always uses bounded `ThreadPoolExecutor`, while AST parsing uses sequential thread-local parsers below `220 files / 1.5 MB` and coarse-batched `ProcessPoolExecutor` above threshold.
4. **Algorithmic Hot-Path Elimination**:
   - Replaced $O(R \times F)$ specifier matching with $O(1)$ pre-indexed stem maps and memoized specifier resolution (~452× speedup on Zod reference resolution).
   - Replaced string-keyed Tarjan SCC / Johnson cycle inner loops with integer-indexed `GraphIndex` adjacency structures.
   - Split frontend React Flow layout into `computeBaseGraphLayout` (geometry) and `applySelectionToLayout` (selection/edge styling) plus CSS `content-visibility: auto` panel containment.

## Consequences

- `colinhacks/zod` cold E2E drops from `42.80s` to `3.14s` (`13.64×`); warm E2E drops to `1.14s` (`37.47×`).
- 100% canonical equivalence proven across 3 seeded multi-step Python mutation suites, TypeScript mutation suite, and all 49 benchmark mutation/recovery runs.
- Zero breaking changes to existing CLI flags, FastAPI endpoints, 23 MCP tools, or JSON/HTML export contracts.
