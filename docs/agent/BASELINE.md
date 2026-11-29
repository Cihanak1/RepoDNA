# RepoDNA v0.11.0 — Verified Baseline Report

**Operation:** RepoDNA v0.11.0 — AI Agent Intelligence  
**Baseline Release:** `v0.10.0` (Deep Code Intelligence)  
**Verified `main` SHA:** `3787d2467d7ca777657aafeabacd1d7e74b86f61`  
**Baseline Commit Count (`origin/main`):** `177`  
**Development Branch:** `feat/v0.11-ai-agent-intelligence`  
**Verified Main CI Run:** `46295200382` (`completed / success`, 6/6 jobs)

---

## 1. Environment & Toolchain Verification

| Component | Verified Value |
| :--- | :--- |
| OS | Windows (PowerShell) |
| Python | `3.12.10` (`.venv`) |
| Node.js | `v26.13.0` |
| MCP Python SDK | `mcp 2.3.0` (`LATEST_PROTOCOL_VERSION = 2026-07-28`) |
| Tree-sitter | `0.26.0` + 9 language grammars (Python, JS, TS, Go, Rust, C#, Java, C, C++) |
| FastAPI / Pydantic | `fastapi 0.162.2` / `pydantic 2.14.3` |
| Ruff / Mypy / Pytest | `ruff 0.17.4` / `mypy 2.4.1` / `pytest 9.2.0` |
| GitHub CLI | `gh 2.102.0` (authenticated as `Cihanak1`) |
| Optional `tiktoken` | Not installed in default `.venv` (heuristic fallback active) |

---

## 2. Baseline Test & Static Check Results

| Suite | Command | Result |
| :--- | :--- | :--- |
| Backend Pytest | `python -m pytest -q` | **319 passed, 1 skipped** (101.38s) |
| Backend Ruff | `python -m ruff check backend` | **All checks passed** |
| Backend Mypy | `python -m mypy backend/repodna` | **Success: no issues found in 113 source files** |
| Frontend Vitest | `npm.cmd test -- --run` | **48 passed** (9 test files) |
| Frontend Build | `npm.cmd run build` (`tsc -b && vite build`) | **Clean production build** |
| MCP Tool Inventory | `RepoDNAMCPServer().handle_request(tools/list)` | **34 tools**, `16,540` bytes JSON (~4,135 heuristic tokens) |

---

## 3. Existing Engine Audit (Pre-v0.11.0)

### 3.1 Context Builder (`backend/repodna/context/builder.py`)
- **Modes:** `compact`, `focused`, `deep`.
- **Tokenization:** Attempts `tiktoken.get_encoding("cl100k_base")`; falls back to `max(1, len(text) // 4)` (`heuristic_chars`).
- **Known Gaps Addressed in v0.11.0:**
  - Hardcoded `analysis_version="0.5.0"` in responses.
  - Treats `tiktoken_cl100k` as exact (`is_savings_estimated = (method != "tiktoken_cl100k")`) regardless of target model encoding.
  - Does not distinguish exact vs. estimated tokenizer semantics or conservative safety margins for approximate estimators.
  - Sequential pop pruning (`evidence_records -> evidence -> relevant_modules -> summary`) can drop evidence citations before lower-priority items and does not report structured `omitted_sections`, `omitted_candidates`, `required_minimum_budget`, or `budget_compliant`.
  - No task intent understanding, no repository map compilation, no content-addressable context blocks or acknowledged delta packs, no progressive expansion cursors, no preflight/postflight verification.
  - Estimates raw codebase tokens via `lines_code * 8` heuristic without separating serialized payload tokens from MCP protocol/tool-schema overhead.

### 3.2 Smart Context Retrieval (`backend/repodna/brain/retrieval.py`)
- Deterministic identifier tokenization (`camelCase`, `PascalCase`, `snake_case`), `SYNONYM_MAP` expansion, domain-anchor abstention, misleading comment guard, and 1-hop dependency proximity boost (`+6.0` for files connected to top 3 seeds with score >= 35.0).
- **Known Gaps Addressed in v0.11.0:**
  - No task-conditioned intent/signal extraction (error messages, stack traces, qualified names, Turkish/English Unicode normalization, layer hints).
  - No BM25 lexical weighting or bounded Personalized PageRank / multi-hop graph propagation with separate verified vs. candidate edge weights.
  - No quality finding, test relationship, or live changed-file signal integration.

### 3.3 Evidence Ledger (`backend/repodna/brain/evidence.py`)
- Tracks `EvidenceReference` with SHA-256[:16] content hash and staleness checks (`FRESH`, `REVISION_MISMATCH`, `LINE_SHIFT`, `CONTENT_CHANGED`, `FILE_DELETED`).
- **Known Gaps Addressed in v0.11.0:**
  - Needs agent-level validation status (`VERIFIED`, `STALE`, `UNAVAILABLE`, `PARTIAL`, `INVALID`), repository scope binding, capability disclosure, secret redaction with explicit redacted provenance semantics, and evidence deduplication in large context packs.

### 3.4 MCP Server (`backend/repodna/mcp/server.py`)
- Dual engine: official `mcp` SDK v2.3.0 (`MCPServer`) + JSON-RPC stdio fallback (`PROTOCOL_VERSION = "2024-11-05"`).
- Exposes 34 read-only tools totaling `16,540` bytes of `tools/list` JSON metadata.
- Enforces `allowed_roots` workspace boundary and logs strictly to `stderr`.
- **Known Gaps Addressed in v0.11.0:**
  - Needs opt-in tool profiles (`minimal`, `architecture`, `code-intelligence`, `full` — default preserves all existing tools + new agent tools), accurate `ToolAnnotations` (`read_only_hint=True`, `destructive_hint=False`, `idempotent_hint=True`, `open_world_hint=False`), protocol-level subprocess test suite, and new agent intelligence tools.

### 3.5 Persistent Cache & Live Engine
- `repodna/performance/cache.py`: SQLite WAL + `BEGIN IMMEDIATE` + `LockFileEx`/`fcntl` cross-process locks + `classify_sqlite_error` (`corrupt` / `transient` / `operational`).
- `repodna/live/`: Independent live watcher session with bounded queues and independent core vs. quality freshness tracking.
- Agent sessions in v0.11.0 MUST remain decoupled from live watcher sessions and never auto-start file monitoring.

### 3.6 External Benchmark Fixtures
All 10 external repositories are already staged in `benchmarks/fixtures/external/`:
`chi`, `dapper`, `express`, `flask`, `fmt`, `gson`, `jq`, `requests`, `ripgrep`, `zod` (plus `RepoDNA` itself = 11 repositories).
