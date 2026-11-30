# RepoDNA v0.13.0 — Multi-Repository Architecture

RepoDNA v0.13.0 layers **Multi-Repository Intelligence** (`backend/repodna/workspace/`) on top of the existing single-repository analyzer, symbol indexer, quality engine, performance engine, and agent context compiler without rewriting or duplicating per-repository analysis.

## Architectural Separation

- **Workspace vs Repository**: A `Workspace` (`workspace_id`) explicitly references authorized `WorkspaceRepositoryEntry` members via `repodna-workspace.yml`. A single repository can belong to multiple workspaces without sharing mutable state.
- **Multi-Repository Workspace vs VS Code Multi-Root**: VS Code multi-root folders are never auto-enrolled into persistent RepoDNA manifests; explicit manifest configuration is required.
- **Federated Orchestrator (`federation.py`)**: Reuses `run_repository_analysis()` per member under bounded concurrency (`MAX_CONCURRENT_REPOS`), skips reparsing untouched repositories via per-repository snapshot caching, and recomputes only cross-repository edges, policies, and topology.
- **Interfaces**: Exposes `repodna workspace ...` CLI, `/api/workspaces/*` REST endpoints, `5` new read-only MCP tools (`47` total; all `42` legacy tools preserved), `WorkspaceIntelligenceView` React UI, VS Code workspace client helpers, and GitHub Action `workspace-manifest` mode.
