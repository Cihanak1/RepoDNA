# RepoDNA v0.9.0 — Live Session Lifecycle (`SESSION-LIFECYCLE.md`)

This document defines the Live Architecture Session state machine, generation isolation rules, concurrency invariants, and shutdown guarantees implemented in `backend/repodna/live/models.py` and `backend/repodna/live/session.py`.

---

## 1. Domain Identity Separation

RepoDNA strictly separates three distinct identities:
1. **`workspace_identity`**: Deterministic hash of canonical repository root (`compute_repo_identity`).
2. **`session_id` + `session_generation`**: Runtime monitoring session identity (`live_<hex12>`). Every new session created for the same workspace increments `session_generation` (`1, 2, 3, ...`), ensuring events or reconnect cursors from a stopped session can never corrupt a restarted session.
3. **`snapshot_identity`**: Authoritative v0.8.0 content-addressable snapshot hash covering file SHA-256 manifest, resolver/workspace config hashes, Git revision/dirty state, limits, and parser/schema versions.

---

## 2. Lifecycle States & Valid Transitions

```mermaid
stateDiagram-v2
    [*] --> STARTING
    STARTING --> WATCHING
    STARTING --> ANALYZING
    STARTING --> DEGRADED
    STARTING --> STOPPING
    STARTING --> FAILED

    WATCHING --> DEBOUNCING
    WATCHING --> ANALYZING
    WATCHING --> PAUSED
    WATCHING --> DEGRADED
    WATCHING --> STOPPING
    WATCHING --> FAILED

    DEBOUNCING --> ANALYZING
    DEBOUNCING --> WATCHING
    DEBOUNCING --> PAUSED
    DEBOUNCING --> DEGRADED
    DEBOUNCING --> STOPPING
    DEBOUNCING --> FAILED

    ANALYZING --> WATCHING
    ANALYZING --> DEBOUNCING
    ANALYZING --> PAUSED
    ANALYZING --> DEGRADED
    ANALYZING --> STOPPING
    ANALYZING --> FAILED

    PAUSED --> WATCHING
    PAUSED --> STOPPING
    PAUSED --> FAILED

    DEGRADED --> WATCHING
    DEGRADED --> DEBOUNCING
    DEGRADED --> ANALYZING
    DEGRADED --> PAUSED
    DEGRADED --> STOPPING
    DEGRADED --> FAILED

    STOPPING --> STOPPED
    STOPPING --> FAILED
    STOPPED --> [*]
    FAILED --> STOPPING
    FAILED --> STOPPED
```

Invalid transitions (for example `STOPPED -> WATCHING`, `PAUSED -> ANALYZING`, or `WATCHING -> STOPPED` bypassing `STOPPING`) raise `InvalidStateTransitionError` in `validate_state_transition()`.

---

## 3. Single-In-Flight, Generation-Aware Scheduling

Each `LiveSession` runs a single dedicated scheduler thread (`repodna_live_<id>`):

1. **Observer Callback Isolation**: Filesystem callbacks (`_on_observer_event`) execute zero heavy analysis. They acquire the session lock briefly to enqueue the normalized `FilesystemEvent`, increment `_observed_change_generation`, transition `WATCHING -> DEBOUNCING`, and signal `_wake_event`.
2. **Debounce + Anti-Starvation Ceiling**: `EventCoordinator` coalesces redundant events within `debounce_ms` (default `300 ms`) while guaranteeing flush within `max_batch_wait_ms` (default `2000 ms`) under continuous saves.
3. **At Most One Analysis In Flight**: Before calling `run_repository_analysis`, the scheduler captures `start_gen = _observed_change_generation` and `start_session_gen = session_generation`, transitioning to `ANALYZING` with `_analysis_in_progress = True`.
4. **No Stale Publication (Superseded Rejection)**:
   - When analysis finishes, the scheduler verifies under lock that the session has not stopped/paused, `session_generation == start_session_gen`, and `_observed_change_generation == start_gen` with no pending queue or reconciliation requests.
   - If newer edits arrived during analysis, the completed result is **never published as current**: the session emits `analysis_superseded`, increments `total_analyses_superseded`, transitions to `DEBOUNCING` (`CHANGE_PENDING`), and converges cleanly in one follow-up pass.
   - `analysis_in_progress` stays `True` through delta and alert computation and clears atomically under lock right when leaving `ANALYZING`.
5. **Manual Scan Isolation**: Live sessions use a session-private `_analysis_cancel_event` and never interfere with or cancel manual `/api/jobs` scans.

---

## 4. Multi-Workspace Bounding & Isolation

`LiveSessionManager` enforces:
- **Bounded Concurrency**: Maximum `4` active live sessions by default (`DEFAULT_MAX_CONCURRENT_SESSIONS = 4`). Attempts beyond the cap fail explicitly with HTTP `429` (`MAX_LIVE_SESSIONS_REACHED`).
- **Workspace Deduplication**: Calling `POST /api/live/sessions` for a canonical repository root that already has an active session returns the existing session instead of spawning duplicate watchers.
- **Strict Isolation**: Each session owns its own `ResilientObserver`, `EventCoordinator`, `LiveAlertManager`, `LiveHistoryStore`, and `LiveEventBus`.
- **Abandoned Idle Reaping**: Active sessions with zero subscribers exceeding `idle_timeout_seconds` (default `3600 s`) are stopped automatically.
- **Cross-Process Heartbeat**: Every `30 s` (including while idle or `PAUSED`), `_scheduler_loop` persists a lightweight heartbeat timestamp to `repodna_live_state.sqlite3` so external read-only MCP processes accurately distinguish alive sessions from crashed/dead PIDs.

---

## 5. Graceful Shutdown

Stopping a session (`DELETE /api/live/sessions/{id}`, `Ctrl+C` in `repodna watch`, or FastAPI `@asynccontextmanager` lifespan exit) performs idempotent cleanup:
1. Transitions to `STOPPING`, sets `_stop_event` and `_analysis_cancel_event`, clears pending queue.
2. Stops `ResilientObserver` outside the session lock (avoiding callback deadlocks) and joins the watcher/recovery threads so all OS directory handles release immediately.
3. Joins `_scheduler_thread`.
4. Transitions to `STOPPED`, publishes `session_stopped`, persists final `STOPPED` status to SQLite WAL, and closes all active SSE/sync subscriber queues cleanly.
