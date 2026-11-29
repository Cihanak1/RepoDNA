# ADR-004: RepoDNA v0.9.0 Live Architecture Engine

- **Status**: Accepted (Implementing in v0.9.0)
- **Date**: 2026-11-29

## Context

RepoDNA v0.8.0 achieved sub-second incremental re-analysis (`70–373 ms` single-leaf edits across 7 real repositories) via a persistent SQLite WAL artifact cache and content-addressable SHA-256 manifests. However, users and AI coding agents still had to trigger scans manually after editing files. To support continuous architectural feedback during active development, v0.9.0 introduces the **Live Architecture Engine**.

## Decisions

1. **Native `watchfiles` Observer + Stdlib `PollingFilesystemObserver` Fallback**:
   - Adopt `watchfiles` (MIT, Rust `notify` crate — already present in the runtime graph via `uvicorn[standard]`) as the primary cross-platform native observer (`ReadDirectoryChangesW` / `inotify` / `FSEvents`), declared explicitly in `pyproject.toml`.
   - Provide a pure-Python stdlib `PollingFilesystemObserver` fallback (`os.scandir`, `follow_symlinks=False`) for `--polling`, network filesystems, and automatic degraded fallback when native watching fails.
   - Do not bundle multiple third-party watcher frameworks (e.g., omit `watchdog`).

2. **Server-Sent Events (SSE) over WebSockets**:
   - Use typed, schema-versioned SSE (`text/event-stream`) with monotonic `(session_generation, sequence)` event IDs, bounded replay ring buffers, `Last-Event-ID` resume, `stream_reset` resync on replay gaps, periodic heartbeats, and bounded per-subscriber queues that isolate slow clients.
   - Control operations (`pause`, `resume`, `reconcile`, `stop`, `acknowledge`) use explicit REST endpoints protected by loopback Origin/Host middleware.

3. **Dedicated SQLite WAL Live State Database (`repodna_live_state.sqlite3`)**:
   - Persist optional live timeline metadata and cross-process session state in a dedicated SQLite WAL file inside `get_default_cache_dir()` (outside analyzed repositories), separate from `repodna_perf_cache.sqlite3`.
   - Reuse v0.8.0's SQLite safety protocol (`classify_sqlite_error`, `_cross_process_rw_lock`, `BEGIN IMMEDIATE`, `busy_timeout`, bounded payload sizes).
   - Enables read-only MCP tools in separate processes to inspect honest live session status, freshness, deltas, and alerts (verified with owner PID liveness) without introducing a standalone background daemon or risking lock contention / LRU interference with the performance artifact cache.

4. **Advisory Watch Events + Authoritative SHA-256 Reconciliation**:
   - Watcher callbacks perform only lightweight boundary/filter checks and bounded enqueueing.
   - Authoritative snapshot equivalence is always computed via v0.8.0's SHA-256 content manifest, ordered resolver config fingerprint, and `git status --porcelain=v2 --branch`.
   - Generation-aware scheduling rejects superseded results before publication and converges on the latest working tree without cancellation storms.

5. **Loopback Security Hardening**:
   - Replace wildcard CORS (`allow_origins=["*"]`) with loopback-only origin validation (`localhost`, `127.0.0.1`, `[::1]`) and `Host` header validation to mitigate CSRF and DNS rebinding attacks while preserving local browser, CLI, and test compatibility.

## Consequences

- Zero new heavyweight dependencies; MIT-compatible runtime footprint.
- Deterministic, verifiable convergence across Windows, Linux, and macOS regardless of native watcher event ordering or coalescing differences.
- Honest freshness and coverage-aware alerts with zero fabricated live state across processes.
- Full backward compatibility with all v0.8.0 APIs, CLI commands, 23 existing MCP tools (expanded cleanly to 27 read-only tools), and performance cache guarantees.
