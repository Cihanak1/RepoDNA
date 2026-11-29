# RepoDNA v0.11.0 — AI Agent Intelligence Architecture

RepoDNA v0.11.0 adds a typed, local-first, read-only **AI Agent Intelligence** layer (`backend/repodna/agent/`) on top of RepoDNA's existing Repository Brain, Tree-sitter AST parsers, Persistent SQLite WAL Cache, Live Architecture Engine, and Deep Code Intelligence Quality Engine.

## 1. Unified Service Layer

MCP (`repodna/mcp/server.py`), CLI (`repodna/cli/agent_cmd.py`), and REST API (`repodna/api/agent_routes.py`) all delegate to a single canonical service: **`AgentIntelligenceService`** (`backend/repodna/agent/service.py`). This guarantees identical ranking, identical token budgeting, identical security boundaries, and canonical `task_id` / `snapshot_id` equivalence across all three surfaces.

## 2. Module Topology (`backend/repodna/agent/`)

| Module | Responsibility |
| :--- | :--- |
| `models.py` | Typed Pydantic v2 schemas (`AGENT_INTELLIGENCE_SCHEMA_VERSION = "0.11.0"`) and absolute resource bounds |
| `safety.py` | Secret redaction, defense-in-depth prompt-injection signal detection, and untrusted-data framing |
| `task.py` | Deterministic EN/TR Unicode task normalization, entity extraction, and heuristic intent classification |
| `ranking.py` | Identifier-aware BM25 lexical index + bounded task-seeded Personalized PageRank with verified vs. candidate edge weights |
| `localization.py` | Evidence-backed `TaskLocalizationEngine` with hub damping, quality/test/live integration, and honest abstention |
| `repo_map.py` | 6-mode deterministic, signature-first, token-aware `RepositoryMapCompiler` |
| `token_budget.py` | `TokenCounter` with strict exact vs. estimated disclosure, 10% safety margin, and final serialized payload verification |
| `context.py` | Content-addressable `ContextBlock` compiler, priority packing, and HMAC-signed repository+snapshot-bound cursors |
| `expansion.py` | Bounded progressive context disclosure (`file`, `symbol`, `evidence`, `dependency_path`, `finding`, `test_relationship`, `architecture_rule`, `live_change`) |
| `deltas.py` | Client-acknowledged delta packs with safe `full_fallback` and exact reconstruction equivalence |
| `preflight.py` | Read-only pre-edit `ChangePreflightEngine` separating verified impact from `is_hypothetical=True` risks |
| `patch.py` | Bounded read-only unified diff parser with fail-closed exact in-memory projection |
| `postflight.py` | Snapshot-backed before/after `ChangePostflightEngine` with coverage-loss guard and static-only disclaimer |
| `evidence.py` | Machine-verifiable evidence validation (`VERIFIED`, `STALE`, `UNAVAILABLE`, `PARTIAL`, `INVALID`) + redaction provenance |
| `sessions.py` | Bounded optional SQLite WAL `AgentSessionStore` decoupled from v0.9.0 Live Architecture watcher sessions |
| `telemetry.py` | Local-first opt-out numeric diagnostics (zero prompts, zero source code, zero external analytics) |
| `service.py` | Canonical `AgentIntelligenceService` orchestrating live & quality freshness |

## 3. Hard Architectural Boundaries

- **Deterministic & Local-First:** Zero LLM API keys, zero cloud dependencies, zero external telemetry.
- **Zero Execution:** Never executes analyzed repository code, build scripts, package hooks, `git apply`, or tests.
- **Identity Separation:** `task_id`, `session_id`, `repo_id`, `snapshot_id`, and `hypothetical_snapshot_id` are strictly distinct.
- **Session Decoupling:** Creating an `AgentSession` never starts or attaches a v0.9.0 Live Architecture file watcher (`live_watcher_attached = False`).
