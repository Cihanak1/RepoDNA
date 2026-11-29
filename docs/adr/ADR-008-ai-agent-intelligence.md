# ADR-008: Local-First Deterministic AI Agent Intelligence Architecture

- **Status:** Accepted
- **Date:** 2026-11-29
- **Release:** RepoDNA v0.11.0 — AI Agent Intelligence

## Context

AI coding agents operating on large, multilingual repositories face three recurring failure modes:
1. Context bloat and untracked token budgets from dumping entire files or bloated tool schemas.
2. Unverified or stale code claims lacking line-accurate source provenance.
3. Blind code edits that introduce circular dependencies, break high-fan-in hubs, or regress architectural contracts.

## Decision

1. **Unified Shared Service Layer (`repodna/agent/service.py`):** All agent intelligence operations (task localization, repository maps, token-budgeted context compilation, progressive expansion, acknowledged delta packs, preflight, read-only patch inspection, postflight, evidence verification, capabilities, and local diagnostics) live in a single canonical service consumed identically by MCP, CLI, and REST.
2. **Deterministic Local-First Zero-Execution Design:** No LLM API keys, no cloud accounts, and no repository code/test/build execution. Task intent classification is explicitly labeled `deterministic_heuristic`.
3. **Strict Tokenizer & Budget Honesty:** Exact token counts are reported ONLY when a matching local tokenizer is loaded; otherwise counts are labeled `estimated` with a 10% safety margin and verified against the final serialized payload.
4. **Acknowledged Delta Packs:** The server never assumes clients retain prior blocks; deduplication requires explicit `known_block_ids` with automatic `full_fallback`.
5. **Decoupled Bounded Sessions:** Optional SQLite WAL `AgentSessionStore` is independent of v0.9.0 Live Architecture watcher sessions (`live_watcher_attached = False`) and never persists raw prompts or source code.
6. **Backward-Compatible MCP Evolution:** All 34 legacy MCP tools remain available in the default `full` profile (42 tools total), while opt-in `--tool-profile minimal` (9 tools) cuts `tools/list` metadata bytes by 77.0%.

## Consequences

- Agents receive verifiable, bounded, evidence-grounded context across 9 Tree-sitter AST languages without external API dependencies.
- Static postflight verdicts (`PASS`/`WARNING`/`FAIL`/`INCONCLUSIVE`) remain clearly distinguished from runtime test execution.
