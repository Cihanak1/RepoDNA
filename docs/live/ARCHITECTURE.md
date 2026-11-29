# RepoDNA v0.9.0 — Live Architecture Engine Design

**Version:** `v0.9.0`  
**Status:** Active Implementation Blueprint  
**ADR:** [`docs/design/ADR-004-LIVE-ARCHITECTURE-ENGINE.md`](../design/ADR-004-LIVE-ARCHITECTURE-ENGINE.md)

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
  subgraph Workspace["User Workspace (Local Opt-In Only)"]
    FS["Source Tree & Config Files"]
    GitMeta["Targeted Git Metadata\n(.git/HEAD, index, refs)"]
  end

  subgraph LiveEngine["Live Architecture Engine (backend/repodna/live/)"]
    Obs["ResilientObserver\nNative watchfiles / Polling Fallback"]
    Filt["Path Boundary & Ignore Filter\n(Symlink/Junction Guard + Self-Event Block)"]
    Coord["EventCoordinator\nBounded Queue + Debounce + Max-Wait + Coalescer"]
    Sched["LiveSession Scheduler\nGeneration-Aware + Single In-Flight + Superseded Guard"]
    Reconcile["ReconciliationEngine\nSHA-256 Content Manifest + Git/Config Probe"]
    Diff["LiveDiffEngine\nStructural Delta (Modules, Edges, Cycles, Contracts, Symbols)"]
    Alerts["LiveAlertManager\nDeduplicated Coverage-Aware Lifecycle"]
    Hist["LiveHistoryStore\nBounded Timeline + Cross-Process WAL State"]
    Bus["LiveEventBus\nMonotonic Sequence + Replay Ring + Bounded Subscribers"]
  end

  subgraph CoreV08["v0.8.0 Performance Engine (Single Analysis Source)"]
    Analyzer["core/analyzer.py\nrun_repository_analysis()"]
    Cache["SQLite WAL Cache\nrepodna_perf_cache.sqlite3"]
  end

  subgraph Consumers["Interfaces"]
    API["FastAPI REST + SSE\n/api/live/sessions/*"]
    CLI["CLI: repodna watch\n(table & JSONL)"]
    MCP["MCP Read-Only Tools\n(4 Live Tools via WAL State)"]
    UI["React Workstation\nLive Mode + Stable Graph + Timeline + Alerts"]
  end

  FS --> Obs
  GitMeta --> Obs
  Obs --> Filt --> Coord --> Sched
  Reconcile --> Sched
  Sched --> Analyzer <--> Cache
  Analyzer --> Diff --> Alerts
  Diff --> Hist
  Alerts --> Hist
  Sched --> Bus
  Hist --> MCP
  Bus --> API --> UI
  Bus --> CLI
```

---

## 2. Module Boundaries (`backend/repodna/live/`)

| Module | Responsibility |
| :--- | :--- |
| `models.py` | Domain enums (`LiveSessionState`, `FreshnessLevel`, `WatcherBackend`, `NormalizedEventKind`, `LiveEventType`, `AlertCategory`, `AlertStatus`), valid state transition matrix, resource limit models, typed event envelopes, delta/alert/history/diagnostics schemas. |
| `filtering.py` | Reuses `core/analyzer.py` ignore rules + `.gitignore` / `.repodnaignore` via `pathspec`, blocks symlinks/junctions/escapes (`is_safe_subpath`), prevents self-event loops (RepoDNA cache & generated artifacts), classifies resolver/ignore configs and targeted Git metadata paths. |
| `observer.py` | `NativeWatchfilesObserver` (Rust `notify`), `PollingFilesystemObserver` (stdlib `os.scandir` fallback), and `ResilientObserver` (bounded exponential backoff restart + automatic degraded fallback). Lightweight callback only — zero heavy work on watcher thread. |
| `coordinator.py` | `EventCoordinator` with deterministic injectable clock, bounded pending event buffer, queue-overflow detection (never silent drops — flags `RECONCILIATION_REQUIRED` + `DEGRADED`), per-path event coalescing (`CREATE->MODIFY`, `DELETE->CREATE`, `MOVE->MOVE`, etc.), normal debounce + hard `max_batch_wait_ms` cap. |
| `reconciliation.py` | `ReconciliationEngine` computing authoritative SHA-256 content manifests, workspace config hashes, and Git state (`--porcelain=v2 --branch`) for startup, overflow recovery, resume, Git/config changes, and periodic freshness checks. |
| `diff.py` | `LiveDiffEngine` wrapping `ArchitectureDiffEngine` + `ContractEvaluator` to produce typed `LiveArchitectureDelta` between consecutive verified working-tree snapshots, including symbol/public-interface deltas, candidate vs verified renames, coverage regression/recovery, and `has_architectural_changes`. |
| `alerts.py` | `LiveAlertManager` maintaining stable-ID deduplicated alerts across `ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`, `UNKNOWN` with coverage-aware resolution guards (never marks cycle/contract alerts resolved when coverage drops). |
| `history.py` | `LiveHistoryStore` managing bounded in-memory + optional SQLite WAL live timeline (`repodna_live_state.sqlite3`, outside target repos) and cross-process session state snapshots with PID liveness verification. |
| `events.py` | `LiveEventBus` with generation-scoped monotonic sequence IDs, bounded replay ring buffer, `Last-Event-ID` resume & `stream_reset` authoritative resync, bounded per-subscriber queues with non-blocking slow-client protection, and bounded payload sanitization (no raw source/secrets). |
| `session.py` | `LiveSession` (generation-aware single-in-flight scheduler, superseded result rejection, pause/resume/stop race safety, reconciliation timer) and `LiveSessionManager` (bounded concurrent sessions, workspace isolation, FastAPI lifespan shutdown). |

---

## 3. Core Correctness Invariants

1. **Single Analysis Engine**: Live sessions invoke `run_repository_analysis()` from v0.8.0 directly; no duplicate analyzer pipeline exists.
2. **Event Stream Is Advisory; Manifest Is Authoritative**: Coalescing and watching optimize detection latency, but final snapshot equivalence is always anchored to content-verified SHA-256 manifests.
3. **No Stale Current Publication**:
   - Let `G_obs` = `latest_observed_change_generation`, `G_start` = generation captured when analysis begins, `G_pub` = last published verified generation.
   - An analysis result may only be published as `VERIFIED_CURRENT` when `session.state == ANALYZING`, `session.session_generation == start_session_generation`, and `session.observed_change_generation == G_start`.
   - Otherwise, the result is rejected as superseded (`analysis_superseded`), `freshness` remains `CHANGE_PENDING`/`STALE`, and a follow-up analysis converges on `G_obs`.
4. **Stop/Pause Race Isolation**: Stopping or pausing a live session sets its session-local cancel flag and transitions state under lock before publishing; an in-flight worker finishing concurrently sees the transition and cannot overwrite `STOPPED`/`PAUSED` state or emit a fresh snapshot.
5. **Manual vs Live Scan Isolation**: Manual `/api/jobs` scans and live session analyses have completely independent cancel tokens and lifecycle state; stopping a live session can never cancel a user's manual scan.
6. **Zero Secret / Source Leakage**: SSE events, live deltas, alerts, and live history entries carry only structural metadata, relative paths, symbol names, rule IDs, and evidence references — never raw source code bodies or credential values.
7. **Strict Local-First Opt-In**: Monitoring is disabled by default, requires explicit local directory selection (never home root, drive root, system directories, or remote GitHub URLs), and never executes target repository code.
