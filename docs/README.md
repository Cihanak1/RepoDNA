# RepoDNA Documentation

> **Languages:** **English** | [Türkçe](./README.tr.md)

Understand your codebase before you change it. RepoDNA is an open-source, local-first architecture and code intelligence platform for developers and AI coding agents — with zero execution of analyzed target repository code.

---

## Getting Started

| Guide | Description |
| :--- | :--- |
| [Main README](../README.md) | Overview, quickstart (`pip install repodna-engine`), verified benchmarks, and security boundaries |
| [Unified Installation Guide](./ecosystem/INSTALLATION.md) | PyPI (`repodna-engine`), VS Code Marketplace (`Cihanak1.repodna-vscode`), GitHub Action, Docker, and MCP setup |
| [Reproducible Demo Workspace](../demo/README.md) | Run RepoDNA on the bundled multi-repository demo workspace |
| [Contributing Guide](../CONTRIBUTING.md) | Local development setup, test suite commands, and engineering rules |
| [Good First Issues](./GOOD-FIRST-ISSUES.md) | Scoped starter tasks for first-time open-source contributors |

---

## Core Platform Guides

### Workstation UI & Architecture
- [Workstation Information Architecture](./workstation/INFORMATION-ARCHITECTURE.md) — 7-domain Activity Rail, Unified Findings table, Report Center, and keyboard workflows
- [Architecture Guardian (ADR-002)](./design/ADR-002-ARCHITECTURE-GUARDIAN.md) — Declarative architecture contracts and cycle detection
- [Performance Engine (ADR-003)](./design/ADR-003-PERFORMANCE-ENGINE.md) — Incremental caching, content hashing, and memory guardrails
- [Live Architecture Engine (ADR-004)](./design/ADR-004-LIVE-ARCHITECTURE-ENGINE.md) — Opt-in local file watching and bounded SSE streaming
- [Deep Code Intelligence (ADR-005)](./design/ADR-005-DEEP-CODE-INTELLIGENCE.md) — Complexity, Winnowing clones, conservative unused candidates, static test mapping, and SARIF 2.1.0

### AI Agent Intelligence & MCP (47 Read-Only Tools)
- [AI Agent Architecture](./agent/ARCHITECTURE.md) — Deterministic EN/TR task localization and signature-first maps
- [MCP Protocol Reference](./agent/MCP-PROTOCOL.md) — Tool profiles (`minimal`, `architecture`, `code-intelligence`, `full`) and client integration
- [Context Compiler & Token Budgets](./agent/CONTEXT-COMPILER.md) — `exact` vs `estimated` tokenizer disclosure and delta packs
- [Change Preflight & Postflight Verification](./agent/CHANGE-PREFLIGHT.md) — Read-only impact checks before and after edits
- [Antigravity Integration](./agent/ANTIGRAVITY.md) — Using RepoDNA with Antigravity agents

### Multi-Repository Intelligence
- [Multi-Repository Architecture](./multi-repo/ARCHITECTURE.md) — Explicit `repodna-workspace.yml` federation, OpenAPI 3.0/3.1 compatibility, and cross-repo impact

### Developer Ecosystem & Integrations
- [Python Packaging & PyPI (`repodna-engine`)](./ecosystem/PYPI.md) — Verified PyPI distribution details and package-name disclosure
- [VS Code Extension (`Cihanak1.repodna-vscode`)](./ecosystem/VSCODE.md) — Marketplace installation, 6 Activity Bar views, 12 commands, and Workspace Trust
- [GitHub Action Integration](./ecosystem/GITHUB-ACTION.md) — Fork-safe Composite Action for CI PR annotations and SARIF uploads
- [Docker Deployment](./ecosystem/DOCKER.md) — Hardened non-root, read-only container image

---

## Verification, Benchmarks & Security

- [Security Policy](../SECURITY.md) & [Threat Model (`v1.0`)](./release/THREAT-MODEL.md) — Zero-execution guarantees and honest boundaries
- [Public API Freeze (`v1.0.0`)](./release/PUBLIC-API-FREEZE.md) — Stable CLI, HTTP, and MCP contracts
- [40-Point Go/No-Go Review](./release/GO-NO-GO-REVIEW.md) — Release engineering audit record
- [Benchmark Report](./benchmarks/BENCHMARK_REPORT.md) & [Raw Benchmark JSONs](../benchmarks/results/) — Reproducible performance, retrieval, abstention, multi-repo, and 60-minute soak metrics
- [Changelog](../CHANGELOG.md) — Full version history through `v1.0.1`
