# RepoDNA v0.9.0 — Authoritative Freshness & Reconciliation Model (`FRESHNESS.md`)

A core correctness rule of RepoDNA v0.9.0 is **Freshness Honesty**: the platform never presents cached, paused, or superseded analysis output as verified current truth.

---

## 1. Freshness States (`FreshnessLevel`)

| State | Meaning | When Active |
| :--- | :--- | :--- |
| `VERIFIED_CURRENT` | Authoritative SHA-256 manifest, resolver/workspace config hashes, and Git state match the latest published snapshot with zero pending events and a healthy observer. | After initial or incremental cycle publishes with matching generation and healthy watcher. |
| `CHANGE_PENDING` | Filesystem changes, manual reconcile, or resume-from-pause have been observed and are debouncing/waiting for analysis. | During `DEBOUNCING`, immediately after `resume()`, or after `analysis_superseded`. |
| `ANALYZING` | Authoritative reconciliation and v0.8.0 incremental analysis are currently executing. | During `ANALYZING` state. |
| `STALE` | Snapshot is known not to reflect current disk state (monitoring is paused, last analysis failed, or owner process stopped). | While `PAUSED`, after `analysis_failed`, or when cross-process MCP detects dead owner PID. |
| `DEGRADED` | Observer experienced an error, queue overflow, inaccessible workspace, or fell back to polling mode. | Whenever `observer.degraded_reason` is non-empty or overflow reconciliation is pending. |
| `UNKNOWN` | Session has just started and no verified snapshot has been established yet. | Initial `STARTING` state prior to first verified snapshot. |

---

## 2. Authoritative Reconciliation (`ReconciliationEngine`)

Filesystem watcher events are **hints**, never authoritative truth. OS notification queues can drop events, reorder atomic saves, or coalesce directory renames.

`backend/repodna/live/reconciliation.py` establishes authoritative disk truth on every live cycle using the exact v0.8.0 Performance Engine primitives:
1. **Boundary-Checked Discovery**: Walks the repository via `_discover_files()` respecting `IGNORED_DIRS`, `.gitignore`, `.repodnaignore`, binary/lockfile filters, and symlink/junction boundaries.
2. **Parallel SHA-256 Content Hashing**: Reuses `read_and_hash_files_parallel()` to compute deterministic SHA-256 digests of every tracked source file.
3. **Semantic Config & Resolver Hashing**: Hashes ordered resolver/workspace configs (`tsconfig.json`, `jsconfig.json`, `tsconfig.base.json`, `go.mod`, `Cargo.toml`, `pyproject.toml`, `package.json`, `.gitignore`, `.repodnaignore`, `.mailmap`, `architecture.yml`, `.repodna/architecture.yml`).
4. **Fast Git State**: Reads current branch, HEAD commit SHA, and dirty status via `_fast_git_state()` (single `git status --porcelain=v2 --branch` call, zero target code execution).
5. **Composite Snapshot Identity**: Computes the canonical v0.8.0 `snapshot_identity`. If `snapshot_identity == previous_snapshot_identity`, the cycle short-circuits cleanly as a verified no-op without unnecessary reparsing.

---

## 3. Triggers for Reconciliation

Authoritative reconciliation runs on:
- Initial session startup (`initial_startup`)
- Every flushed coalesced change batch
- Manual `POST /api/live/sessions/{id}/reconcile`
- `POST /api/live/sessions/{id}/resume` (captures all edits made while paused)
- Event queue overflow (`queue_overflow`) or native burst threshold (`>= 1000` raw events)
- Watcher crash recovery or polling fallback transition
- Config / ignore / Git metadata file edits (`.gitignore`, `.repodna/architecture.yml`, `.git/HEAD`, `.git/index`, `tsconfig.json`, `pyproject.toml`, etc.)
- Periodic safety sweep (`reconcile_interval_seconds`, default `60 s`)

---

## 4. Coverage-Drop Honesty & Differential Equivalence

1. **Coverage-Drop Guard**: In `LiveDiffEngine.compute_delta()` and `LiveAlertManager.evaluate_delta()`, if `dependency_graph_evaluated` becomes `False`, `truncated` becomes `True`, or `ast_loc_coverage_pct` drops below `50.0%`, existing active alerts (such as `NEW_CYCLE` or `CONTRACT_VIOLATION`) are **never marked `RESOLVED`**. Instead they transition to `AlertStatus.UNKNOWN` with `resolution_state = "unknown_coverage_drop"`.
2. **Single Analysis Engine**: Live sessions invoke the exact same `run_repository_analysis()` pipeline used by manual cold/warm/incremental scans. Differential equivalence tests (`backend/tests/test_live_differential.py`) verify that after edits, cycle introductions, cycle resolutions, and file deletions, the live session's latest snapshot matches a fresh cold `--no-cache` analysis on total files, edges, cycles, findings, and health score.
3. **Cross-Process MCP Honesty**: Read-only MCP tools (`repodna_live_status`, `repodna_live_changes`, `repodna_live_alerts`, `repodna_live_context`) check both OS PID liveness (`is_pid_alive`) and heartbeat recency (`<= 120 s`) when reading `repodna_live_state.sqlite3`. A crashed or killed watcher process is always disclosed honestly as `STOPPED` / `session_available: false`.
