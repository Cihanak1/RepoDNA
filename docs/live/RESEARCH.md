# RepoDNA v0.9.0 — Technical Field Research

**Date:** 2026-11-29  
**Scope:** Filesystem observation backends, Server-Sent Events (SSE), FastAPI lifespan concurrency, incremental analysis architecture, SQLite WAL safety, Git machine-readable status, and React Flow live graph performance.

---

## 1. Filesystem Monitoring Backend Evaluation

### Candidates Compared

| Criterion | `watchfiles` (Rust `notify` crate) | `watchdog` | Pure-Python Polling Fallback |
| :--- | :--- | :--- | :--- |
| **Native OS Backends** | Windows `ReadDirectoryChangesW`, Linux `inotify`, macOS `FSEvents` | Windows `ReadDirectoryChangesW`, Linux `inotify`, macOS `FSEvents`/`kqueue` | Cross-platform `os.scandir(follow_symlinks=False)` |
| **License** | MIT | Apache-2.0 | Built-in Python stdlib |
| **Dependency Footprint** | **Already installed** (`watchfiles 1.3.0` via `uvicorn[standard]`); prebuilt wheels for Win/macOS/Linux | Adds new runtime dependency | Zero external dependencies |
| **Burst / Storm Behavior** | Coalescing & raw event batching occur in Rust before crossing FFI into Python — low GIL pressure | Dispatches every OS event through Python callbacks, prone to GIL contention during `git checkout` / burst edits | Bounded O(N) periodic scan; never overflows OS watch queues |
| **Windows Handle Release** | Empirically verified on Windows 11 (`watchfiles 1.3.0`): `stop_event.set()` with `rust_timeout=200ms` exits cleanly and immediately releases directory handles (`shutil.rmtree` succeeds immediately) | Historically requires careful observer `stop()`/`join()` and can hold directory handles briefly on Windows | Zero persistent OS directory watch handles |
| **Network FS / Restricted Env** | Native events may not fire on NFS/SMB/WSL mounts (supports `force_polling=True`) | Native events unreliable on NFS/SMB; requires `PollingObserver` | Works reliably everywhere (higher idle CPU than native) |
| **Limitation** | Reports `(Change.added|modified|deleted, path)` without native move pairing; OS queue overflow can still miss events under extreme bursts | Event ordering/duplication varies across OSes; no authoritative freshness guarantee | Higher idle I/O and detection latency (`poll_interval_ms`) |

### Decision
- **Primary Native Observer**: **`watchfiles`** (declared explicitly as `watchfiles>=1.0.0` in `pyproject.toml`, zero new third-party ecosystem bloat since `uvicorn[standard]` already ships it, MIT license, Rust-level batching, clean Windows handle release).
- **Fallback Observer**: Custom **`PollingFilesystemObserver`** built on Python stdlib `os.scandir` with strict `follow_symlinks=False`, symlink/NTFS-junction containment checks, and configurable poll interval (used on `--polling`, network filesystems, or automatic fallback when native observer cannot start or crashes).
- **Single Watcher Dependency**: We do NOT install `watchdog` alongside `watchfiles`.
- **Correctness Invariant (Inspired by `rust-analyzer` / `salsa`)**: Filesystem watcher events are treated strictly as **invalidation hints**, never as the sole source of truth. Authoritative state is always determined from content-verified filesystem manifests via v0.8.0's SHA-256 `SnapshotManifest` and `ReconciliationEngine`.

---

## 2. Server-Sent Events (SSE) vs WebSocket

| Criterion | Server-Sent Events (`text/event-stream`) | WebSocket |
| :--- | :--- | :--- |
| **Directionality** | Server-to-client push + standard REST endpoints for client commands (pause/resume/reconcile/ack) | Full-duplex bidirectional frames |
| **Browser Native Support** | Built-in `EventSource` API with automatic reconnect & `Last-Event-ID` header | Requires manual reconnect, heartbeat, and replay protocol |
| **Proxy / Firewall / HTTP** | Standard HTTP/1.1 & HTTP/2 `text/event-stream` with `Cache-Control: no-cache` | Requires HTTP Upgrade handshake |
| **FastAPI Integration** | Native `StreamingResponse` (or `sse-starlette`), clean `asyncio.CancelledError` disconnect handling | Extra connection state machine |
| **Security Model** | Standard HTTP Origin/Host validation; no upgrade-smuggling surface | Cross-Site WebSocket Hijacking (CSWSH) surface |

### Decision
- Use **SSE (`text/event-stream`)** over FastAPI `StreamingResponse` (zero extra framework coupling, full control over `id:`, `event:`, `data:`, `: heartbeat`, `retry:`, `Last-Event-ID` header + query fallback, bounded per-subscriber `asyncio.Queue`, and explicit `stream_reset` event when replay buffer is exceeded).
- Do **not** add WebSocket infrastructure for v0.9.0.

---

## 3. FastAPI Lifespan & AsyncIO Concurrency

Per FastAPI official lifespan documentation (`@asynccontextmanager async def lifespan(app: FastAPI)`):
- All long-lived live sessions, watcher threads, background scheduler tasks, and active SSE subscriber queues are registered with a single `LiveSessionManager` attached to application lifecycle.
- On ASGI shutdown (`lifespan` exit), `LiveSessionManager.shutdown_all()` signals stop events to all watchers, broadcasts `session_stopped` and sentinel close markers to all active SSE subscribers so streams terminate promptly, cancels/drains in-flight analysis workers with bounded join timeouts, and finalizes SQLite WAL state cleanly.
- Blocking v0.8.0 analysis runs execute in a bounded worker thread pool off the AsyncIO event loop, bridging events safely via `loop.call_soon_threadsafe` or thread-safe event callbacks.

---

## 4. Incremental Architecture & Generation Invariants

Drawing from Salsa / rust-analyzer revision-based incremental computation:
- Every live session maintains two distinct monotonic counters:
  1. `session_generation` (increments if a session is recreated/restarted — isolates stale events across restarts).
  2. `observed_change_generation` (increments whenever normalized filesystem events, git metadata changes, config changes, or manual reconcile requests arrive).
- Every analysis execution captures `start_generation = session.observed_change_generation` **before** scanning the filesystem.
- **No-Stale-Publication Invariant**: When analysis completes, if `session.observed_change_generation != start_generation` OR session state is `STOPPING`/`STOPPED`/`PAUSED`, the completed result MUST NOT be published as `VERIFIED_CURRENT`. Instead, `analysis_superseded` is emitted and a bounded follow-up run converges on the latest state.
- **Anti-Starvation**: Under continuous rapid edits, `EventCoordinator` enforces a bounded `max_batch_wait_ms` (default `2000 ms`) so debouncing cannot postpone analysis indefinitely, and the scheduler finishes or checkpoints the current analysis rather than thrashing in an infinite cancel-restart loop.

---

## 5. SQLite WAL Concurrency & Cross-Process State

Per SQLite WAL (`sqlite.org/wal.html`) and corruption prevention (`sqlite.org/howtocorrupt.html`) documentation + v0.8.0 lessons learned:
- Keep live session state/history in a **dedicated SQLite WAL database** (`repodna_live_state.sqlite3`) inside `get_default_cache_dir()` (outside analyzed repositories), separate from `repodna_perf_cache.sqlite3` (see `ADR-004`).
- Rationale: isolates live session heartbeats/timeline writes from performance artifact cache lock contention and LRU eviction, while reusing v0.8.0's exact `_cross_process_rw_lock`, `classify_sqlite_error`, `BEGIN IMMEDIATE`, `PRAGMA busy_timeout`, and bounded payload sizes.
- Enables honest cross-process MCP queries (`repodna_live_status`, `repodna_live_changes`, `repodna_live_alerts`, `repodna_live_context`) by checking session owner PID liveness and heartbeat staleness without requiring a separate background daemon.

---

## 6. Git Machine-Readable Freshness

Per `git-status(1)`:
- `git --no-optional-locks -C <root> status --porcelain=v2 --branch` remains our single-call, zero-lock-mutation Git freshness probe (already proven in `core/analyzer.py:_fast_git_state`).
- For live watching, we **never** recursively watch `.git/objects` (which triggers thousands of pack/loose-object events during GC/fetch). Instead, we monitor only lightweight Git state indicators (`.git/HEAD`, `.git/index`, `.git/packed-refs`, `.git/refs/heads/*`, and for Git worktrees, the resolved `gitdir` pointer from the `.git` file), triggering targeted reconciliation on change.

---

## 7. React Flow Stable Live Updates

Per React Flow performance guidance (`reactflow.dev/learn/advanced-use/performance`):
- Custom `ModuleGraphNode` stays wrapped in `React.memo`.
- `computeBaseGraphLayout` is extended with **incremental position merging** (`mergeIncrementalPositions`):
  - Existing node IDs retain their exact prior `(x, y)` coordinates (plus any user-dragged `manualPositions` overrides).
  - Newly added nodes are positioned deterministically near the centroid of their connected neighbors (with collision avoidance) or in an unoccupied layer slot.
  - Removed nodes are dropped cleanly without disturbing surviving nodes.
- `FitViewController` removes `nodes.length` from its automatic trigger key during live updates so pan/zoom viewport is preserved seamlessly while files are added, edited, or deleted.
- Live visual highlights (added/modified nodes & edges) use subtle semantic border/stroke indicators and strictly respect `@media (prefers-reduced-motion: reduce)` with zero continuous pulsing animations.
