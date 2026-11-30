# RepoDNA v0.12.0 — Developer Ecosystem Architecture

RepoDNA v0.12.0 extends the local-first, zero-execution repository intelligence engine into developers' daily environments without duplicating analysis logic or weakening security guarantees.

## Core Design Principles

1. **Single Authoritative Engine**: All static AST analysis, architecture graphs, quality findings, live deltas, declarative plugin evaluation, and AI agent context packing execute inside the Python `repodna` engine.
2. **Versioned Ecosystem Protocol (`1.0`)**: Every external client (VS Code Extension, GitHub Action, Docker health probes, CLI doctor) negotiates compatibility via `GET /api/ecosystem/handshake?client_protocol=1.0`.
3. **Strict Zero-Execution Boundary**: RepoDNA never executes target repository code, build scripts, tests, or Python plugin code.
4. **Loopback-Only Local Binding**: Local servers bind to `127.0.0.1` by default. Containerized deployments expose port `8000` internally and map `127.0.0.1:8000:8000` on the host in `docker/docker-compose.yml`.

## Distribution & Integration Surfaces

| Surface | Path | Protocol / Interface |
| :--- | :--- | :--- |
| Ecosystem API Contracts | `backend/repodna/ecosystem/` | `GET /api/ecosystem/handshake`, `GET /api/ecosystem/doctor`, `CLIExitCode` |
| Declarative Plugin SDK | `backend/repodna/plugins/`, `sdk/` | JSON Schema `1.0`, `repodna plugin ...` CLI, 4 YAML example packs |
| VS Code Extension | `extensions/vscode/` | Local HTTP loopback + SSE (`/api/live/events`), Workspace Trust `limited` |
| Composite GitHub Action | `integrations/github-action/` | Env-only input passing, randomized `GITHUB_OUTPUT`, SARIF 2.1.0 |
| Container Distribution | `docker/Dockerfile`, `docker/docker-compose.yml` | Multi-stage Node 22 + Python 3.12 non-root (`10001:10001`), `:ro` mount |
| Release Distribution | `.github/workflows/publish-release.yml` | Release-gated PyPI OIDC Trusted Publishing & GHCR |
