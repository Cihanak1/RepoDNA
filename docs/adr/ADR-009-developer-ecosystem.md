# ADR-009: RepoDNA Developer Ecosystem Architecture

- **Status:** Accepted
- **Date:** 2026-11-30
- **Release:** RepoDNA v0.12.0 — Developer Ecosystem

## Context

RepoDNA v0.11.0 established a deterministic local-first static analysis, live architecture, deep code quality, and AI agent intelligence engine. To integrate cleanly into developers' daily workflows (VS Code, GitHub Actions CI, Docker containers, and custom team rulesets) without fragmenting the codebase or weakening security guarantees, all ecosystem surfaces must share a single canonical engine and strict trust boundaries.

## Decision

1. **Single Canonical Engine:** VS Code extension, GitHub Action, Docker deployment, CLI, REST API, MCP server, and Declarative Plugin SDK all invoke RepoDNA's existing Python engines (`core`, `brain`, `quality`, `live`, `guardian`, `agent`, `plugins`). Zero duplicate analysis engines are created.
2. **Protocol vs. Product Versioning (`/api/ecosystem/handshake`):** Introduce `ECOSYSTEM_PROTOCOL_VERSION = "1.0"` distinct from product `__version__ = "0.12.0"` so IDE extensions and CI runners can verify compatibility and surface actionable mismatch errors.
3. **Zero-Execution Declarative Plugin Model (`repodna.plugins`):** Team rule extensions use typed JSON/YAML manifests evaluated via bounded, deterministic AST/metric/dependency predicates with safe regex guards and cache-fingerprint invalidation. Untrusted repositories never import or execute arbitrary Python plugins.
4. **Workspace Trust & Process Ownership in VS Code (`extensions/vscode/`):** Extension declares `untrustedWorkspaces.supported = "limited"`, blocks backend startup/watchers/installs in Restricted Mode, binds managed backends strictly to `127.0.0.1` with handshake verification, and terminates only child processes it owns.
5. **Hardened Composite GitHub Action (`integrations/github-action/`):** Maps all inputs via `env:`, uses randomized `GITHUB_OUTPUT` delimiters, validates Git refs safely, runs read-only with `contents: read`, and supports explicit advisory vs. enforce verdicts and SARIF 2.1.0 output.
6. **Least-Privilege Non-Root Docker (`docker/`):** Multi-stage build running as UID `10001`, read-only `/workspace:ro` mount, bounded `/cache` volume, `127.0.0.1` port binding preserving loopback CSRF/Host protection.

## Consequences

- Every ecosystem distribution channel inherits RepoDNA's zero-execution, local-first security invariants.
- External publishing channels without verified ownership/PATs (PyPI `repodna`, VS Code Marketplace, Open VSX, GHCR) are honestly reported as `NOT PUBLISHED` while delivering audited, installable local artifacts and OIDC-ready workflows.
