# ADR-010: Multi-Repository Intelligence Architecture

- **Status:** Accepted
- **Date:** 2026-11-30
- **Release:** v0.13.0 — Multi-Repository Intelligence

## Context

RepoDNA v0.12.0 analyzes single repositories with high fidelity (9-language Tree-sitter AST, SQLite WAL performance cache, live architecture, quality intelligence, AI agent context compiler, 42 MCP tools). Real engineering systems frequently span multiple independent repositories (API providers, web/mobile frontends, shared SDKs, microservices) connected via packages, OpenAPI contracts, and deployment configurations.

## Decision

1. **Federated Layer Over Single-Repo Engine (`backend/repodna/workspace/`):**
   - Reuse `run_repository_analysis`, `SymbolIndexer`, `QualityIntelligenceEngine`, `LiveSession`, and `AgentIntelligenceService` per repository. Do NOT build a duplicate single-repo analyzer.
2. **Strict Identity Isolation:**
   - `workspace_id` != `repository_id` != directory basename.
   - Canonical `repository_id = "repo_" + sha256(normalized_realpath)[:16]`.
   - Composite `WorkspaceSnapshot` vector tracks per-repo `snapshot_id`, `commit_sha`, `dirty`, `freshness`, and overall `consistency_status` (`VERIFIED_VECTOR`, `PARTIALLY_VERIFIED`, `CHANGES_PENDING`, `STALE`, `INCOMPLETE`, `UNKNOWN`).
3. **Zero-Execution & Authorized Membership:**
   - Explicit `repodna-workspace.yml` manifest with strict size/count/path validation.
   - Never auto-discover repositories from user home directory, never clone remotes automatically, never execute repo code or start services, and never fetch remote `$ref` URLs.
4. **Evidence-Backed Edges & Honest Variance Compatibility:**
   - Separate `VERIFIED`, `CANDIDATE`, `AMBIGUOUS`, `UNRESOLVED`, `EXTERNAL`, `UNSUPPORTED` edges.
   - Variance-aware OpenAPI 3.0/3.1 structural compatibility (`BREAKING`, `POTENTIALLY_BREAKING`, `NON_BREAKING`, `UNKNOWN`).
   - Bounded cross-repository impact propagation and declarative workspace policy enforcement (missing repo -> `INCONCLUSIVE`, never `PASS`).
5. **Global Resource & Token Budgets:**
   - Bounded workspace concurrency (`max_concurrent_repos=4`, global worker cap) and isolated shared-analysis cancellation.
   - Single global token budget across workspace repositories for AI Agent context packing with strict per-block repository attribution.

## Consequences

- Zero regression on single-repository mode or existing 42 MCP tools.
- Adds 5 read-only workspace MCP tools (`47` total in `full` profile), `repodna workspace ...` CLI, `/api/workspaces/...` REST API, Workspace Intelligence UI tab, VS Code workspace awareness, and GitHub Action workspace mode.
