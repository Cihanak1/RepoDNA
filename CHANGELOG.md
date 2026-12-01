# Changelog

All notable changes to **RepoDNA** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.2] - 2026-12-01

### MCP Registry & Distribution Compatibility (Python `repodna-engine`)
- **Official MCP Registry Preparation (`server.json`)**: Added root `server.json` conforming to official MCP Registry schema `2025-12-11/server.schema.json` for namespace `io.github.cihanak1/repodna`, documenting `stdio` transport, `uvx` launch arguments, optional `--allowed-root` / `REPODNA_ALLOWED_ROOTS` fail-closed root configuration, and `REPODNA_MCP_TOOL_PROFILE`. *(Publication to the official MCP Registry occurs after the `v1.0.2` PyPI release.)*
- **PyPI Package Ownership Marker (`README.md`)**: Added the required `<!-- mcp-name: io.github.cihanak1/repodna -->` ownership marker to `README.md` so it is embedded in built Wheel `METADATA` and SDist `PKG-INFO` long descriptions for official MCP Registry verification.
- **Backwards-Compatible CLI Alias & Direct `uvx` Support (`pyproject.toml`)**: Preserved `repodna = "repodna.cli.main:main"` and added `repodna-engine = "repodna.cli.main:main"` so MCP clients can invoke `uvx repodna-engine==1.0.2 mcp` directly without `--from` workarounds.
- **Distribution Versioning**: Bumped Python distribution (`repodna-engine`) to `1.0.2`; VS Code Marketplace extension (`Cihanak1.repodna-vscode`) remains at `v1.0.1` with full compatibility.

## [1.0.1] - 2026-11-30

### Security & Reliability Closure (`SEC-01` – `SEC-15`, `COR-01` – `COR-04`)
- **Workspace & MCP Authorization (`SEC-01`, `COR-01`)**: Enforced fail-closed `authorized_roots` containment across all 5 MCP workspace tools (`allowed_roots`) and all REST workspace routes (including cached freshness checks), and fixed `_get_agent_service` to pass canonical resolved paths to `SymbolIndexer`.
- **Contract & Historical Evidence Containment (`SEC-02`, `SEC-03`)**: Enforced symlink/containment/size/binary guards on architecture contract discovery & reading and applied centralized `is_sensitive_relative_path` blocking (`.env*`, private keys, credential files/dirs) to Git historical blob evidence.
- **Unified Secret Redaction & Bounded Expansion (`SEC-04`, `SEC-11`, `SEC-12`)**: Centralized `redact_secrets_unified` (multiline PEM key blocks, modern PAT/API tokens, Bearer headers, DB URI credentials, quoted/unquoted assignments) across Brain, History, Legacy Context, Agent Context, REST, and MCP; migrated `ProgressiveContextExpander` to `safe_read_evidence_file`.
- **Local API Session Auth, Host/Origin & VS Code Identity (`SEC-05`, `SEC-13`, `SEC-14`)**: Added per-launch `REPODNA_API_TOKEN` with `HttpOnly; SameSite=Strict` cookie bootstrap for same-origin bundled WebUI, exact-origin enforcement, strict `Host` validation (rejecting missing `Host` and production `testserver`), HMAC-SHA256 `instance_proof` handshake verification and `redirect: 'error'` in the VS Code extension, `localResourceRoots: []` in Webview, and `fs.realpathSync` containment in diagnostics.
- **Bounded YAML, OpenAPI Containment, Live SQLite Recovery & Plugin ReDoS (`SEC-07` – `SEC-10`)**: Added alias-disabled bounded YAML loader (`safe_yaml.py`), symlink/containment guards on OpenAPI discovery, non-blocking exclusive revalidate-quarantine-rebuild recovery in `LiveStatePersistence`, and a structural linear-time regex validator for declarative plugins.
- **Correctness, Cache Lifecycle & UI Race (`COR-02` – `COR-04`)**: Closed MCP/REST/Workspace snapshot freshness blind spots (C/C++ extensions, `.repodna/*`, content hashing, revision-keyed quality cache), integrated `quality_reports` into SQLite cache migration/clear/quota/recovery, and fixed frontend health-hydration race + `setActiveTab('studio')` consistency.
- **Supply Chain, SBOM & Distribution (`SEC-06`, `SEC-15`)**: Rebuilt `scripts/generate_sbom.py` for full transitive Python runtime + exact `package-lock.json` versions + `%40`-encoded PURLs (`68` components, `42` dependency nodes), verified `0` vulnerabilities via `pip-audit` and `npm audit --omit=dev`, SHA-pinned all third-party GitHub Actions, added root `action.yml` with `branding:` and self-contained install, and added a 128×128 PNG VS Code extension icon.
- **Validation**: Verified installed Wheel & SDist full browser E2E, 20/20 Playwright stability runs, real Electron VS Code `1.145.2` Host functional workflow, `86.67%` (`13/15`) negative-task abstention on held-out AI evaluation, `1,050`/`5,050`-file large-repository stress benchmarks, and genuine 60-minute live soak test.

## [1.0.0] - 2026-11-30

### Added & Hardened for Public Launch
- **Production Hardening & Adversarial Regression Suite (`backend/tests/test_v100_production_hardening.py`)**: Verified path traversal/mixed-separator containment across plugins and WebUI assets, malformed/deeply nested AST resilience, strict secret redaction in quality & SARIF 2.1.0 exports, concurrent SQLite WAL cache reads/writes, workspace snapshot freshness detection, and 47-tool MCP contract freeze.
- **Python Distribution Identity Resolution (`pyproject.toml`, `.github/workflows/publish-release.yml`)**: Adopted unambiguous distribution name `repodna-engine` (HTTP 404 on PyPI; preserves `import repodna` and `repodna` CLI) to permanently eliminate confusion with the unrelated third-party `repodna` PyPI package.
- **Real VS Code Extension Host Runtime Workflow (`extensions/vscode/src/hostTest/index.ts`, `scripts/run-host-test.mjs`)**: Verified live loopback backend handshake (`47` MCP tools) and real runtime command execution (`repodna.doctor`, `repodna.analyzeWorkspace`, `repodna.openArchitecture`) inside genuine Electron `Code.exe 1.145.2` with clean process teardown.
- **Expanded Real OSS Multi-Repository Validation (`benchmarks/results/v100_real_multi_repo_validation.json`)**: Validated **1.0000 precision / 1.0000 recall** on two distinct real interconnected open-source stacks: Pallets (`markupsafe@3.0.2` + `jinja@3.1.5` + `flask@3.1.0`, 402 files) and Encode (`httpcore@1.0.7` + `httpx@0.28.1`, 205 files).
- **Supply-Chain SBOM, Documentation & Launch Assets**: Added CycloneDX 1.5 JSON SBOM generator (`scripts/generate_sbom.py`), `SECURITY.md`, `CONTRIBUTING.md`, `docs/release/*` (Threat Model, Security Audit, Public API Freeze, 40-Point Go/No-Go Review), reproducible `demo/` workspace, overhauled `README.md`, and `launch/` drafts.

## [0.14.0] - 2026-11-30

### Added
- **Professional Workstation Shell & Design System (`frontend/src/`)**:
  - Added High-Contrast theme (`:root[data-contrast="high"]`), reduced-motion media queries, and standardized focus/surface tokens in `tokens.css`.
  - Added versioned corruption-safe layout persistence (`LAYOUT_SCHEMA_VERSION = 2`) and sanitized recent-workspace management in `utils/preferences.ts`.
  - Built 7-domain `WorkstationActivityRail.tsx`, compact `WorkstationStatusBar.tsx` (mode, contrast, reset-layout, live status, `47 MCP` trust badge), bounded `UnifiedFindingsView.tsx` (`25` rows/page, architecture + quality), and `ReportCenterView.tsx` (JSON, HTML, SARIF 2.1.0, Passport).
  - Added `professional-workstation.test.tsx` (`56` frontend tests passing) and real-browser Playwright `e2e/professional-workstation.spec.ts`.
- **Bundled Production WebUI in Python Wheel (`backend/repodna/webui/`, `api/app.py`, `pyproject.toml`)**:
  - FastAPI now serves the compiled production Workstation UI at `/` and `/assets/*` (strictly path-contained, verified in `test_webui_serving.py`) directly from installed release wheels.
- **Carryover Verification Debt Closed**:
  - Verified real Electron VS Code Extension Host (`1.145.2`) activation and all `12` `repodna.*` commands in isolated profile (`extensions/vscode/src/hostTest/index.ts`, `scripts/run-host-test.mjs`).
  - Validated Multi-Repository Intelligence on real interconnected Pallets OSS repos (`markupsafe@3.0.2`, `jinja@3.1.5`, `flask@3.1.0` — `402` files, `1.0000` precision/recall, `3/3` warm reuse) in `benchmarks/results/v014_real_multi_repo_validation.json`.
- **Documentation & Self-Review**:
  - Published ADR-011 and complete `docs/workstation/*.md` suite including 30-point independent product self-review (`VALIDATION.md`).

## [0.13.0] - 2026-11-30

### Added
- **Multi-Repository Workspace Intelligence (`repodna.workspace`)**:
  - Typed domain models (`models.py`), canonical path repository identity preventing basename collision (`identity.py`), and secure `repodna-workspace.yml` manifest validation rejecting executable keys and duplicate aliases (`manifest.py`).
  - Multilingual static package metadata index & ecosystem-specific version constraint evaluation (`packages.py`), zero-execution static service catalog (`services.py`), and bounded SSRF-safe OpenAPI 3.0/3.1 contract parser blocking remote `$ref` and bounding circular `$ref` (`contracts.py`).
  - Variance-aware structural compatibility engine (`compatibility.py`), evidence-backed cross-repository topology & verified/candidate cycle detection (`topology.py`), bounded cross-repository change impact (`impact.py`), declarative workspace architecture policies (`policies.py`), bounded federated incremental orchestrator (`federation.py`), and global token-budgeted workspace agent context compiler (`context.py`).
- **CLI, REST API, 47 Read-Only MCP Tools, UI, VS Code & GitHub Action**:
  - Added `repodna workspace create|add|remove|analyze|impact|context` CLI commands and `/api/workspaces/analyze|impact|context|{id}/freshness` REST endpoints.
  - Added `5` new read-only workspace MCP tools (`repodna_workspace_overview`, `repodna_workspace_dependencies`, `repodna_workspace_contracts`, `repodna_workspace_impact`, `repodna_workspace_context`), preserving all `42` legacy tools (`47` total).
  - Built `WorkspaceIntelligenceView.tsx` (TR/EN, verified/candidate edge filtering, contracts, impact, policies, freshness, agent context; `51` frontend tests passing).
  - Integrated workspace client & multi-root evidence isolation in `extensions/vscode/` (`9` tests passing) and optional `workspace-manifest` mode in `integrations/github-action/`.
- **Distribution Safety, Tests, Benchmarks & Documentation**:
  - Hardened installation guidance against third-party `repodna` PyPI name collision.
  - Added differential/adversarial/integration test suite (`test_multi_repository_intelligence.py`), real multi-repository benchmarks (`benchmarks/results/v013_multi_repo_benchmarks.json`), ADR-010, working `examples/repodna-workspace.yml`, and complete `docs/multi-repo/*.md` documentation suite.

## [0.12.0] - 2026-11-30

### Added
- **Shared Ecosystem Protocol & Doctor (`repodna.ecosystem`)**:
  - Added versioned `ECOSYSTEM_PROTOCOL_VERSION = "1.0"`, standardized `CLIExitCode` (`0`–`4`), `GET /api/ecosystem/handshake`, `GET /api/ecosystem/doctor`, and `repodna doctor --format json [--check-docker]`.
- **Zero-Execution Declarative Plugin SDK (`repodna.plugins`, `sdk/`, `examples/plugins/`)**:
  - Implemented versioned YAML/JSON declarative plugin schema (`1.0`), ReDoS regex guard, explicit rejection of executable keys (`script`, `command`, `exec`, `eval`, `python`, `hook`, etc.), path-traversal containment, bounded evaluator (`8` rule kinds, `MAX_FINDINGS_PER_RULE=200`, `MAX_EVAL_TIME_MS=5000`), and deterministic SHA-256 `compute_plugins_fingerprint()`.
  - Added `repodna plugin validate|inspect|list|test|schema` CLI commands, JSON Schema `sdk/declarative-plugin-schema-v1.json`, and 4 validated official example packs (`layered-architecture.yml`, `csharp-winforms-quality.yml`, `python-maintainability.yml`, `typescript-dependency-rules.yml`).
- **VS Code Extension (`extensions/vscode/`)**:
  - Built `repodna-dev.repodna-vscode` with `untrustedWorkspaces.supported = "limited"`, loopback-only backend URL validation, 6 native TreeViews, Status Bar, 12 commands, UTF-16 Unicode diagnostics (`unicodeRange.ts`), CSP-nonce-hardened Architecture Webview (`webview.ts`), Vitest security/unit test suite (`7` passed), and installable VSIX verified in a clean VS Code profile.
- **Hardened Composite GitHub Action & Reusable Templates (`integrations/github-action/`, `examples/workflows/`)**:
  - Implemented zero-shell-interpolation Composite Action (`action.yml` + `run_action.py`) with strict Git ref validation, randomized `GITHUB_OUTPUT` EOF delimiters, honest shallow-clone `INCONCLUSIVE` reporting, validated SARIF 2.1.0 output, and 4 fork-safe workflow templates.
- **Hardened Docker Distribution & Release-Gated Publishing (`docker/`, `.github/workflows/publish-release.yml`)**:
  - Added multi-stage Node 22 + Python 3.12 non-root (`10001:10001`) `docker/Dockerfile` and hardened `docker/docker-compose.yml` (`read_only: true`, `/workspace:ro`, `cap_drop: ALL`, `127.0.0.1:8000:8000`).
  - Added release-gated PyPI OIDC Trusted Publishing (`id-token: write`, guarded by `vars.ENABLE_PYPI_PUBLISH == 'true'` due to existing third-party `repodna` package on PyPI) and GHCR workflow.
- **Tests, CI Expansion, Benchmarks & Documentation**:
  - Added `backend/tests/test_ecosystem_plugins_action_and_contracts.py` (`16` passed), expanded `.github/workflows/ci.yml` with `vscode-extension` and `ecosystem-integration` (live GitHub Action + real Docker non-root runtime verification), added real benchmarks (`benchmarks/results/v012_ecosystem_benchmarks.json`), ADR-009, and complete `docs/ecosystem/*.md` documentation suite.

## [0.11.0] - 2026-11-30

### Added
- **AI Agent Intelligence Layer (`repodna.agent`)**:
  - Typed, versioned domain models (`models.py`), trust-boundary secret redaction & prompt-injection defense-in-depth (`safety.py`), and deterministic EN/TR Unicode task normalization (`task.py`) with honest `deterministic_heuristic` intent classification.
  - Hybrid task localization (`ranking.py`, `localization.py`) combining exact path/symbol matching, identifier-aware BM25, bounded task-seeded Personalized PageRank (verified edges > candidate edges, hub damping), quality/test/live signals, and honest abstention.
  - 6-mode deterministic, signature-first `RepositoryMapCompiler` (`repo_map.py`) and token-budgeted `ContextCompiler` (`context.py`, `token_budget.py`) with strict `exact` vs `estimated` tokenizer semantics, 10% safety margin, final payload verification, and HMAC-signed repository+snapshot-bound continuation cursors.
  - Progressive context expansion (`expansion.py`), client-acknowledged delta context packs with safe `full_fallback` (`deltas.py`), read-only `ChangePreflightEngine` (`preflight.py`), bounded read-only unified diff parser with fail-closed exact projection (`patch.py`), and snapshot-backed `ChangePostflightEngine` (`postflight.py`) with coverage-loss guard and static-only disclaimer.
  - Machine-verifiable agent evidence validation (`evidence.py`), bounded optional SQLite WAL `AgentSessionStore` decoupled from live watcher sessions (`sessions.py`), local-first opt-out telemetry (`telemetry.py`), and canonical `AgentIntelligenceService` (`service.py`).
- **MCP Protocol, Antigravity Setup, CLI, REST API & Web UI**:
  - Added 8 new read-only MCP tools (preserving all 34 legacy tools = `42` total in default `full` profile), opt-in `--tool-profile` (`minimal`, `architecture`, `code-intelligence`, `full`), advisory `ToolAnnotations`, and real MCP subprocess stdio protocol tests.
  - Hardened Antigravity `mcp_config.json` installer (`.bak` backup, fail-closed on malformed JSON, non-destructive merge) and streamlined synchronized `SKILL.md`.
  - Added `repodna agent context|map|preflight|inspect-patch|postflight|verify-evidence|diagnostics|capabilities` CLI commands and typed `/api/analyses/{id}/agent/*` + `/api/agent/*` REST endpoints.
  - Built `AgentIntelligenceWorkstationView.tsx` with 7 sections, TR/EN localization, Simple/Advanced mode, Vitest suite (`50` frontend tests passing), and real-browser Playwright E2E (`e2e/agent-intelligence.spec.ts`) with 0 critical/serious Axe WCAG violations and 5-viewport screenshots.
- **Evaluation Dataset, 11-Repository Benchmarks & Documentation**:
  - Authored `104` independently verified tasks (`52` dev + `52` held-out) across `11` repositories (`benchmarks/agent_intelligence/`) and published comparative 4-baseline benchmarks (`benchmarks/results/v011_agent_intelligence_benchmarks.json`), `docs/agent/*`, and `docs/adr/ADR-008-ai-agent-intelligence.md`.

## [0.10.0] - 2026-11-29

### Added
- **Multilingual Tree-sitter AST & Safe Project Metadata (`repodna.parsers`, `repodna.brain`)**:
  - Added MIT-licensed `tree-sitter-c-sharp`, `tree-sitter-java`, `tree-sitter-c`, and `tree-sitter-cpp` grammars, parsers, import/include resolvers, and deep symbol/scope/reference extractors (`multilang_extractors.py`) with `has_syntax_error` transparency and automatic grammar-unavailable degradation (`capabilities.py`).
  - Added safe read-only project metadata readers (`project_metadata.py`) for `.csproj`, `pom.xml`, `build.gradle`, and `compile_commands.json` with explicit XXE (`<!DOCTYPE`/`<!ENTITY`) rejection and repository-root path containment.
  - Extended `SymbolKind` (`ENUM`, `RECORD`, `CONSTRUCTOR`, `DESTRUCTOR`, `PROPERTY`, `FIELD`, `EVENT`, `NAMESPACE`, `MACRO`) and `SymbolDefinition` (`qualified_name`, `namespace_name`, `visibility`, `annotations`, `is_partial`, `is_override`, `has_syntax_error`) while keeping deterministic `symbol_id` backward-compatible.
  - Added all 4 new Tree-sitter grammar versions and `.repodna/quality.yml` / `compile_commands.json` to `performance/identity.py` cache fingerprints.
- **Deep Code Intelligence Quality Engines (`repodna.quality`)**:
  - **Complexity Engine (`complexity.py`)**: Iterative depth-capped AST walk (`_MAX_AST_DEPTH=128`) computing cyclomatic complexity, nesting-weighted complexity, max nesting depth, and line-level `ComplexityContributor` records; returns `None` (never `0`) for unsupported languages.
  - **Duplicate Detection (`duplicates.py`)**: Bounded Winnowing k-gram Type-1 and Type-2 normalized clone detector with exact token-slice verification, generated/Designer file exclusion, and explicit `incomplete_coverage` disclosure.
  - **Conservative Unused Candidates (`unused.py`)**: Identifies unreferenced private/internal functions and methods while protecting public APIs, overrides, framework/DI annotations, and WinForms `Control_Event` handlers.
  - **Static Test Relationship Mapping (`test_mapping.py`)**: Maps `direct_static_reference`, `indirect_static_reference`, `naming_candidate`, `no_observed_relationship`, and `unknown_unsupported` across pytest/unittest, Jest/Vitest, Go testing, Rust `#[test]`, xUnit/NUnit/MSTest, JUnit/TestNG, and C/C++ test suites with explicit non-runtime-coverage disclosure.
  - **AST Security Signals (`security_signals.py`)**: Structural AST indicators (`QUAL-008`..`QUAL-010`) ignoring comments/strings with strict `[REDACTED]` credential masking.
  - **Rule Engine, Debt, Symbol Impact & SARIF 2.1.0 (`config.py`, `rules.py`, `debt.py`, `impact.py`, `sarif.py`)**: Strict `.repodna/quality.yml` loader (256 KB cap, unknown rule rejection, deterministic `ruleset_fingerprint`), line-movement-resistant `qf_<hash>` IDs, explicit `SUPPRESSED` findings, coverage-loss guard (`UNKNOWN_COVERAGE_LOSS`), and SARIF 2.1.0 export.
- **Performance Cache, Live Engine, API, CLI, 34-Tool MCP & Web UI**:
  - Added ruleset-fingerprinted `quality_reports` table in `PersistentPerformanceCache` (`SQLite WAL`) and independent `quality_freshness` + `QUALITY_UPDATED` SSE events in `LiveSession`.
  - Added paginated REST endpoints (`/api/capabilities`, `/api/analyses/{id}/quality` with `?format=sarif`, `/findings`, `/complexity`, `/duplicates`, `/unused-code`, `/test-map`, `/symbol-impact`, `/api/live/sessions/{id}/quality`).
  - Added CLI commands `quality`, `complexity`, `duplicates`, `unused`, `test-map` and 7 read-only MCP tools (`34` total).
  - Added `CodeQualityWorkstationView.tsx` with 7 sub-tabs, SARIF 2.1.0 export, graph cross-navigation, TR/EN localization, and WCAG 2.2 AA compliance (also fixed `label-content-name-mismatch` on `HeaderBar.tsx` Command Palette button).
- **Verification, 11-Repository Benchmarks & Documentation**:
  - Added `test_multilang_ast_and_capabilities.py`, `test_quality_engines_and_security.py`, `test_quality_differential_api_cli_mcp.py`, `quality-workstation.test.tsx`, and real-browser Chromium + Edge `e2e/deep-code-intelligence.spec.ts` (`319` backend + `48` frontend + `2` E2E passed).
  - Benchmarked 11 real open-source repositories across 9 languages (`benchmarks/run_v010_intelligence_benchmarks.py`) and published full technical docs under `docs/intelligence/` and `docs/design/ADR-005-DEEP-CODE-INTELLIGENCE.md`.

## [0.9.0] - 2026-11-29

### Added
- **Live Architecture Engine (`repodna.live`)**:
  - Domain models and strict lifecycle state machine (`STARTING`, `WATCHING`, `DEBOUNCING`, `ANALYZING`, `PAUSED`, `DEGRADED`, `STOPPING`, `STOPPED`, `FAILED`) separating `workspace_identity`, `session_id` + `session_generation`, and v0.8.0 `snapshot_identity`, plus honest `FreshnessLevel` (`VERIFIED_CURRENT`, `CHANGE_PENDING`, `ANALYZING`, `STALE`, `DEGRADED`, `UNKNOWN`).
  - Cross-platform filesystem observation (`NativeWatchfilesObserver` powered by `watchfiles` / Rust `notify` with `ReadDirectoryChangesW`, `inotify`, and `FSEvents`, plus stdlib `PollingFilesystemObserver` fallback and `ResilientObserver` supervisor with bounded exponential backoff and automatic degraded polling fallback).
  - Strict repository boundary, symlink, Windows NTFS junction (`os.path.isjunction`), traversal, IDE scratch/atomic-save, and self-event loop prevention (`LivePathFilter`), with targeted Git metadata watching (`.git/HEAD`, `.git/index`, `.git/packed-refs`, `.git/refs/heads/*`, external Git worktree gitdirs) while suppressing `.git/objects/*` and `.git/*.lock` storms.
  - Bounded `EventCoordinator` with deterministic coalescing (`CREATED -> DELETED` no-op, atomic-save rename collapse, `CONFIG_CHANGED` escalation), configurable debounce (`300 ms`) + anti-starvation ceiling (`max_batch_wait_ms=2000 ms`), and non-silent queue overflow reconciliation (`max_pending_events=4096`).
  - Authoritative SHA-256 `ReconciliationEngine` reusing v0.8.0 parallel hashing, ordered resolver/workspace config fingerprints, and single-call `_fast_git_state()` so watcher hints never become authoritative truth.
  - `LiveDiffEngine` computing live structural deltas (verified SHA-256 vs candidate heuristic renames, added/removed modules & edges, public symbol changes, new/resolved cycles, contract violations, health deltas, `has_architectural_changes`) with AST coverage-drop guards preventing false cycle resolutions.
  - `LiveAlertManager` with deterministic alert IDs, deduplication, honest `ACKNOWLEDGED` semantics (`is_underlying_issue_present=True`), operational degradation alerts, and coverage-drop `UNKNOWN` transitions.
  - `LiveHistoryStore` & `LiveStatePersistence` backed by a dedicated SQLite WAL database (`repodna_live_state.sqlite3`) in the user's OS cache directory outside watched repositories, enforcing count/byte caps (`200` entries / `8 MB`), reusing v0.8.0 cross-process RW locking and `classify_sqlite_error` corruption quarantine vs transient contention handling, and verifying OS PID liveness + periodic 30-second heartbeats for cross-process MCP readers.
  - `LiveEventBus` with generation-scoped monotonic event IDs (`<session_generation>:<sequence>`), bounded replay ring (`500`), `Last-Event-ID` replay, explicit `stream_reset` signaling on replay gap or slow-subscriber queue overflow (`256`), and recursive secret/raw-source key stripping + `64 KB` payload cap.
  - Single-in-flight, generation-aware `LiveSession` scheduler rejecting superseded in-flight results cleanly without stale publication, and bounded `LiveSessionManager` (max `4` concurrent local sessions, canonical workspace deduplication, home-directory watch block, remote URL block, abandoned idle reaping).
- **Live REST API, SSE & Loopback Security (`repodna.api.app`)**:
  - FastAPI `@asynccontextmanager` lifespan gracefully shutting down all active live sessions and watcher threads on server exit.
  - `loopback_security_middleware` blocking DNS rebinding (`Host` validation -> `403 FORBIDDEN_HOST`) and cross-origin CSRF (`Origin` validation -> `403 FORBIDDEN_ORIGIN`), replacing wildcard CORS with an explicit loopback regex.
  - Endpoints: `POST/GET /api/live/sessions`, `GET/DELETE /api/live/sessions/{id}`, `GET /api/live/sessions/{id}/snapshot`, `POST /api/live/sessions/{id}/pause|resume|reconcile`, `GET/DELETE /api/live/sessions/{id}/history`, `GET /api/live/sessions/{id}/alerts`, `POST /api/live/sessions/{id}/alerts/{aid}/acknowledge`, and `GET /api/live/sessions/{id}/events` (`text/event-stream`).
- **Live CLI & Extended Read-Only MCP Suite (27 Tools Total)**:
  - `repodna watch [target]` supporting `--debounce-ms`, `--max-wait-ms`, `--workers`, `--format {table,jsonl}`, `--polling`, `--reconcile-interval`, `--max-files`, `--timeout`, `--no-cache`, `--duration`, `--max-events`, clean `Ctrl+C` teardown, and strict stdout JSONL cleanliness.
  - 4 new read-only cross-process MCP tools: `repodna_live_status`, `repodna_live_changes`, `repodna_live_alerts`, and `repodna_live_context` (preserving all 23 existing tools).
- **Frontend Live Architecture Workstation & Stable Graph Updates**:
  - Dedicated `Live` tab (`LiveWorkstationView.tsx`) with Simple/Advanced progressive disclosure, honest Freshness/Connection badges, Pause/Resume/Reconcile/Stop controls, Live Working-Tree Timeline (distinct from Git Time Machine), deduplicated Live Guardian Alerts with honest Acknowledge, full TR/EN localization, `aria-live="polite"` status announcements, and Command Palette integration.
  - Sequence-guarded `LiveEventStreamManager` (`frontend/src/utils/liveStream.ts`) handling `Last-Event-ID`, exponential backoff reconnection, and `stream_reset` REST resync.
  - Stable incremental graph layout (`mergeIncrementalBaseLayout`) preserving existing React Flow node positions and user viewport/zoom without live `fitView` resets, with reduced-motion-safe node change highlighting.
- **Verification, Benchmarks & Documentation**:
  - Unit, real-filesystem integration, adversarial concurrency, differential semantic equivalence (`test_live_differential.py`), frontend Vitest (`live-workstation.test.tsx`), and real-browser Playwright E2E (`frontend/e2e/live-architecture.spec.ts` passing Chromium + Edge with 0 critical/serious Axe WCAG violations and 5-viewport screenshots).
  - 7-repository live latency/burst benchmark suite (`benchmarks/run_v09_live_benchmarks.py`), 5-minute native idle test (`0.11%` of 1 core), and 30-minute soak verification.
  - Complete live architecture documentation under `docs/live/` (`BASELINE.md`, `RESEARCH.md`, `ARCHITECTURE.md`, `EVENT-PROTOCOL.md`, `SESSION-LIFECYCLE.md`, `FRESHNESS.md`, `SECURITY.md`, `FAILURE-MODES.md`, `BENCHMARKS.md`, `VALIDATION.md`, `RELEASE-GATE.md`) and `docs/design/ADR-004-LIVE-ARCHITECTURE-ENGINE.md`.

### Changed
- Added explicit `watchfiles>=1.0.0` runtime dependency in `pyproject.toml`.
- Fixed tablet (`768px`) header navigation wrapping in `frontend/src/workspace.css` so multi-tab navigation stays cleanly aligned horizontally.

## [0.8.0] - 2026-11-29

### Added
- **Performance Engine (`repodna.performance`)**:
  - Persistent SQLite WAL content-addressable cache (`PersistentPerformanceCache`, schema v2) stored strictly outside analyzed repositories (`REPODNA_CACHE_DIR` overridable) using pure JSON + bounded streaming `zlib` decompression + SHA-256 verification (zero `pickle`), physical + logical 512 MB LRU quota enforcement with WAL checkpointing and controlled compaction, strict SQLite error classification (`SQLITE_CORRUPT`/`SQLITE_NOTADB` vs transient lock contention/operational errors), cross-process recovery locking, and automatic corruption self-healing.
  - Layer-1A per-file parse cache (`file_artifacts`), Layer-1B deep `SymbolIndexer` extraction cache (`brain_artifacts`), and Layer-2 full repository snapshot cache (`repo_snapshots`).
  - Incremental Analysis Engine (`compute_snapshot_delta`, `compute_affected_closure`, `decide_execution_plan`) with content SHA-256 manifest hashing, order-preserving resolver alias fingerprinting, hidden/root workspace config hashing (`.repodna/architecture.yml`, `.gitignore`, `.repodnaignore`, `.mailmap`, `tsconfig.json`, `jsconfig.json`, `go.mod`, `pyproject.toml`, `package.json`), single-call `git status --porcelain=v2 --branch` freshness binding, transitive reverse-dependency closure, and conservative full-analysis fallback with machine-readable `FallbackReason`.
  - Empirically calibrated bounded parallelism (`read_and_hash_files_parallel` via `ThreadPoolExecutor`, `parse_files_bounded` via thread-local Tree-sitter parsers or coarse-batched `ProcessPoolExecutor` above threshold).
- **Performance API, CLI & MCP Integration**:
  - FastAPI endpoints: `GET /api/cache/stats`, `POST /api/cache/clear`, `GET /api/analyses/{analysis_id}/performance`, plus in-flight duplicate scan job coalescing and live `ScanProgress` cache/reused/reparsed telemetry.
  - CLI commands & flags: `repodna analyze --mode {auto,incremental,full} --no-cache --workers N`, `repodna cache stats|clear`, and `repodna performance report`.
  - MCP server exposes `snapshot_freshness` and `persistent_cache_hit` while preserving all 23 tools and strict stdout cleanliness.
- **Frontend Performance Workstation & Large Graph Optimization**:
  - Simple mode compact execution mode/latency pill and Advanced mode Performance Engine diagnostics card (`cache_status`, reused/reparsed counts, workers, fallback reason) with full TR/EN localization.
  - Guardrails & Performance Cache controls modal (analysis mode, worker cap, cache toggle, live cache usage summary, one-click Clear Cache).
  - Separated React Flow layout geometry (`computeBaseGraphLayout`) from selection/styling (`applySelectionToLayout`), added honest compact-mode edge truncation disclosure, and added CSS `content-visibility: auto` containment on workspace panels.
- **Verification, Benchmarks & Documentation**:
  - 7-repository Scenario A–K benchmark suite (`benchmarks/run_v08_benchmarks.py`) covering `RepoDNA`, `psf/requests`, `pallets/flask`, `colinhacks/zod`, `expressjs/express`, `go-chi/chi`, and `BurntSushi/ripgrep` (49/49 mutation equivalence checks passed).
  - Seeded differential mutation equivalence suite (`test_differential_equivalence.py`), adversarial security suite (`test_performance_security.py`), Playwright Chromium performance E2E suite (`frontend/e2e/performance.spec.ts`), and cross-platform GitHub Actions matrix (`ubuntu-latest`, `windows-latest`, `macos-latest`).
  - Complete performance documentation under `docs/performance/` (`BASELINE.md`, `RESEARCH.md`, `ARCHITECTURE.md`, `BENCHMARKS.md`, `CACHE.md`, `FAILURE-MODES.md`, `VALIDATION.md`, `RELEASE-GATE.md`) and `docs/design/ADR-003-PERFORMANCE-ENGINE.md`.

### Changed
- **Symbol & Cross-Reference Resolution (`repodna.brain.indexer`, `extractor`, `evidence`)**: Eliminated $O(R \times F)$ linear `Path.stem` scans via pre-built $O(1)$ stem indexes, memoized module specifier resolution, and Pydantic v2 Rust `TypeAdapter` cache hydration — cutting `colinhacks/zod` cold E2E from `42.80 s` to **`3.19 s`** (**13.43×**) and warm E2E to **`1.18 s`** (**36.34×**).
- **Graph Engine (`repodna.graph.engine`)**: Added integer-indexed `GraphIndex` adjacency structures for Tarjan SCC, weakly connected components, and Johnson cycle enumeration.
- **Deterministic JSON Exporter (`repodna.reports.exporter`)**: Normalized volatile `performance` telemetry under `deterministic=True` so repeated exports remain byte-for-byte identical across cold, warm, and incremental runs.

### Fixed
- Mobile header navigation (`< 600px`) now preserves visible tab icons with accessible `aria-label` attributes and WCAG 2.2 compliant `28×28px` tap targets.

## [0.7.0] - 2026-11-11

### Added
- **Architecture Refactoring Advisor Engine (`repodna.advisor`)**:
  - Deterministic, graph-theoretic refactoring advisory engine analyzing dependency networks, Tarjan SCCs, Johnson elementary cycles, efferent coupling ($C_e$), instability ($I$), architectural layer hierarchies, and hub centrality.
  - Zero LLM/paid API dependencies: all recommendations are grounded in objective AST graph metrics and deterministic heuristics. Zero code rewriting of user codebases (advisory recommendations only).
  - 4 specialized refactoring recommendation categories:
    1. `circular_dependency_reduction`: Enumerates circular dependency cycles and calculates the optimal candidate edge to break based on minimum symbol dependency weight, highest instability delta, and cycle reduction potential.
    2. `high_coupling_module_review`: Flags modules with excessive efferent coupling ($C_e \ge 7$ or $I \ge 0.8$), prescribing facade patterns, dependency injection, and interface segregation.
    3. `layer_boundary_improvement`: Detects layer boundary inversions across architectural tiers (e.g. Domain -> Presentation/API bypass), proposing contract abstractions and inversion of control.
    4. `oversized_architectural_hub_review`: Identifies god files and excessive degree hubs (degree $\ge 14$ or non-comment LOC $\ge 300$), prescribing cohesive sub-module decomposition.
  - Deterministic severity classification (`critical`, `high`, `medium`, `low`) and deduplicated ordering.
  - Rich recommendation model including `target_modules`, `action_steps`, `expected_benefit`, `impact_description`, and `metric_delta_preview`.
  - Executive summary report with aggregate KPIs: `total_recommendations`, `critical_cycles`, `high_coupling_modules`, `layer_boundary_violations`, `oversized_hubs`.
- **Refactoring Advisor REST API**:
  - `GET /api/analyses/{analysis_id}/advisor`: Filterable by `category` and `min_severity`.
  - Scaled in-memory stored analysis cache from 25 to 100 entries to prevent premature cache eviction during high-volume test runs.
- **Extended Model Context Protocol (MCP) Suite (23 Tools Total)**:
  - New tool: `repodna_refactoring_advisor`:
    - Parameters: `target`, `category`, `min_severity`, `format`, `force`.
    - Returns structured recommendations, actionable remediation steps, and metric deltas for AI coding agents.
- **CLI Commands**:
  - `repodna advisor [target] [--category ...] [--min-severity ...] [--format {table,json,markdown}] [-o OUTPUT]`: Terminal-based refactoring advisory report generation with colorized table, JSON, or Markdown output.
  - `repodna start [--host ...] [--port ...] [--open-browser]`: Single-command full-stack launcher starting backend and static web workstation.
- **Windows Quick-Start & Developer Onboarding**:
  - `start-repodna.bat` and `start-repodna.ps1`: Zero-friction Windows launchers setting up dependencies, running health diagnostics, and opening the browser.
- **Refactoring Advisor UI & Unified Workstation**:
  - Dedicated **Refactoring Advisor** tab with Sparkles icon in the HeaderBar.
  - Executive KPI summary strip (Total Recommendations, Critical Cycles, High Coupling, Layer Inversions, Oversized Hubs).
  - Multi-category filter pills and minimum severity filter dropdown.
  - Interactive recommendation cards with severity badges, category tags, interactive action checklists, and metric delta previews.
  - "Copy Prompt" button generating prompt-ready instructions for AI coding assistants.
  - "Inspect in Graph" cross-navigation jumping directly from advisor cards to the module in the 3-Pane Architecture Studio graph.
  - Inspector Panel integration with "Open in Advisor" button for selected modules.
  - Command Palette integration (`Ctrl+K` -> `act-advisor`).
  - Full bilingual localization (English & Turkish).
- **Playwright End-to-End Verification**:
  - `frontend/e2e/advisor.spec.ts` verifying scan, navigation, filter pills, checklist interactions, and cross-navigation to Studio graph.
  - Production verification screenshots: `docs/design/after/advisor-overview.png` and `docs/design/after/advisor-cross-navigation-graph.png`.

## [0.6.0] - 2026-11-11

### Added
- **Architecture Time Machine Engine (`repodna.history`)**:
  - **Historical Snapshot Engine (`HistoricalSnapshotEngine`)**:
    - Analyzes past Git commit SHAs and references without modifying the active working tree or branch pointer, streaming `git archive --format=tar` into an isolated in-memory extraction pipeline.
    - Full AST extraction and symbol indexing across Python, TypeScript/TSX, JavaScript/JSX, Go, and Rust for any historical revision.
    - Security-hardened extraction protecting against zip-slip / tar-slip directory traversal, Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1-9`, `LPT1-9`), symlink escapes, and tarbomb size limits (`MAX_EXTRACT_SIZE_BYTES = 500MB`, `MAX_MEMBERS = 100,000`).
  - **Deterministic Multi-Tier Historical Cache (`HistoricalCache`)**:
    - Atomic filesystem persistence with cache keys incorporating repository identity, commit SHA, snapshot schema version, tree-sitter grammar versions, and analyzer configuration fingerprints.
    - Clean separation of deterministic architectural data from runtime execution metadata (`analyzed_at`, `analysis_duration_ms`, `cache_hit`), ensuring bitwise repeatable snapshot verification.
    - Windows-resilient atomic replace loop with exponential backoff on file-locking (`PermissionError` / WinError 32).
    - Corrupted entry detection and automatic self-healing fallback.
  - **Evolution Diff Engine (`EvolutionDiffEngine`)**:
    - Semantic comparison between historical snapshots (`base` vs `head`).
    - Granular module categorization: `added`, `removed`, `modified`, and `renamed` (detected via Git similarity heuristics and structural AST equivalence).
    - Longitudinal cycle tracking: `new_cycles`, `resolved_cycles`, and `persisting_cycles`.
    - Health score trajectory, coupling shifts, and architectural drift deltas.
  - **Historical Evidence Provider (`HistoricalEvidenceProvider`)**:
    - Non-destructive Git blob reading via `git cat-file -p <commit_sha>:<file_path>`.
    - Cryptographic SHA-256 content hashing and tamper verification with zero working tree side-effects.
  - **Historical Timeline Engine (`TimelineEngine`)**:
    - Sequential architectural trajectory generation across Git commit histories.
    - Explicit failure modeling: commits that fail analysis are captured with error messages, completely eliminating "zero fake zeros" from health metrics and trends.
    - Cooperative cancellation checkpoints allowing background jobs to cleanly abort upon request.
  - **Historical REST API & Asynchronous Job Infrastructure**:
    - Endpoints for commit history (`GET /history/commits`), snapshot extraction (`POST /history/snapshots`), evolution diff (`POST /history/diff`), timeline analysis (`POST /history/timeline`), and historical evidence inspection (`GET /history/evidence/{evidence_id}`).
    - Asynchronous background jobs (`POST /history/jobs`, `GET /history/jobs/{job_id}`, `POST /history/jobs/{job_id}/cancel`, `GET /history/jobs/{job_id}/result`).
    - Multi-analysis job isolation preventing cross-analysis data leakage or unauthorized job manipulation.
    - Completed job persistence: cancellation requests on finished jobs preserve status and results.
  - **Extended Model Context Protocol (MCP) Suite (22 Tools Total)**:
    - 5 new agent tools: `repodna_history_snapshots`, `repodna_history_analyze`, `repodna_history_diff`, `repodna_history_timeline`, `repodna_history_evidence`.
  - **Historical Intelligence Workstation UI**:
    - Dedicated "Time Machine" workspace featuring interactive timeline scrubber, commit search, snapshot module inspector, evolution diff viewer, and architecture trends table.
    - Historical Git Blob Evidence Inspector modal with syntax highlighting, line numbering, and cryptographic provenance verification.
    - Complete bilingual localization (TR/EN), keyboard shortcut collision guards, and responsive themes.
  - **CLI Commands**:
    - `repodna history snapshots [target]`
    - `repodna history analyze <commit_sha> [target]`
    - `repodna history diff <base_commit> <head_commit> [target]`
    - `repodna history timeline [target] [--limit ...]`
    - Global `--version` flag outputting version `0.6.0`.

## [0.5.0] - 2026-11-11

### Added
- **Repository Brain Core (`repodna.brain`)**:
  - Tree-sitter AST symbol extractor (`DeepSymbolExtractor`) extracting functions, classes, methods, interfaces, types, parameters, return types, signatures, and container hierarchies across Python, TypeScript/TSX, JavaScript/JSX, Go, and Rust.
  - Multi-factor deterministic smart context retrieval engine (`SmartRetrievalEngine`) scoring query intent, exact symbol matching, identifier tokenization, semantic synonyms, and graph coupling hubs.
  - Anti-hallucination and misleading comment guards demoting comments with explainable relevance scoring.
  - Hierarchical reference resolution separating symbol usages into `VERIFIED` (statically proven import and call chains), `CANDIDATE` (syntactically plausible matches), and `UNRESOLVED` (dynamic invocations).
  - Symbol impact and blast radius tracer (`SymbolTracer`) identifying direct callers, upstream dependent modules, and cycle warnings.
  - Cryptographic evidence ledger (`EvidenceLedger`) generating immutable citations (`ev_<sha256>`) tied to file path and Git commit SHA with active staleness verification.
- **Repository Passport v2 (`repodna.passport`)**:
  - Upgraded schema v2.0.0 supporting structural entrypoints, cross-module dependency links, verified findings, and strict privacy guards.
  - Two-way migration engine (`PassportMigrator`) maintaining full backward-compatibility with v1.0.0 manifests.
- **Token-Budgeted Context Engine (`repodna.context`)**:
  - Context generator enforcing strict token budgets across `compact`, `focused`, and `deep` presets, plus minimal contract mode.
  - Empirical token savings tracking and continuation pagination.
- **Intelligence Workstation UI**:
  - Precision Workstation tab with 4 dedicated workspaces: Smart Code Explorer, Symbol Relationships, Evidence Ledger, and Agent Context Generator.
  - Real-time AST previews, caller/callee inspection, staleness checking, and token budget meters.
  - Bilingual localization (TR/EN) and responsive viewports (Desktop, Tablet, Mobile).
- **Extended MCP Architecture Suite (17 Tools Total)**:
  - 5 new agent tools: `repodna_search_code`, `repodna_find_symbol`, `repodna_trace_symbol`, `repodna_get_evidence`, `repodna_build_context`.
- **CLI Commands**:
  - `repodna search <query> [target]`
  - `repodna symbols [target] [--name ...] [--kind ...] [--container ...]`
  - `repodna evidence [target] [--id ...] [--file ...] [--symbol ...]`
- **Production CI / E2E Automation**:
  - Integrated Playwright Chromium E2E test job in `.github/workflows/ci.yml` with real backend/frontend daemons and artifact uploads.

### Fixed & Hardened
- **Path Boundary & TOCTOU Security (`repodna.security`)**:
  - Replaced path-only checks with descriptor-based atomic opening (`os.open`) with `O_RDONLY | O_BINARY` and POSIX `O_NOFOLLOW`.
  - Open file descriptor containment verification (`_verify_fd_containment_and_type`) asserting regular files (`S_ISREG`) and size limits.
  - Windows NT handle path verification via `kernel32.GetFinalPathNameByHandleW` and `msvcrt.get_osfhandle(fd)` blocking symlink races.
- **Git Revision Provenance & Dirty Invalidation**:
  - Dynamic `git rev-parse HEAD` resolution replacing unverified symbolic branch names.
  - Deterministic snapshot identity (`git:{sha}+dirty.{hash}`) combining porcelain status, file sizes, mtime, and fast SHA-256 content hashes (for files <= 512KB).
- **Non-Git Fixture Symbol Extraction**:
  - Resolved Pydantic validation issue on `EvidenceReference.repository_revision` for non-git directories, defaulting safely to `"WORKING_TREE"` and fixing the 0-symbol issue in PayFlow.
- **Large Repository Reference Resolution Performance**:
  - Optimized `_resolve_cross_references` from $O(N)$ scanning to $O(1)$ set lookups across 55,000+ references.

## [0.4.0] - 2026-11-10

### Added
- **PR Architecture Guardian (`repodna.guardian`)**:
  - Continuous git revision comparison engine evaluating architectural drift across PR branches via `repodna guardian check <path> --base <ref> --head <ref>`.
  - Strict separation of **newly introduced** circular dependencies (`new_cycles`) from existing baseline cycles and resolved cycles (`resolved_cycles`).
  - Coverage-aware verdict engine producing unambiguous outcomes (`PASS`, `WARNING`, `FAIL`, `INCONCLUSIVE`).
  - Deterministic risk assessment scoring ($0$–$100$) and risk tier classification (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) based on verified cycles, contract violations, coupling spikes, and changed hub centrality.
  - Native GitHub Actions Job Summary output (`--format markdown`) and machine-readable JSON output (`--format json`).
- **Architecture Contract Engine (`repodna.contract`)**:
  - Versioned YAML architecture policy specification (`.repodna/architecture.yml`).
  - Typed Pydantic schema validation for contract rules, constraints (`disallow_imports`, `allow_imports`), and severities (`error`, `warning`, `info`).
  - Deterministic, ReDoS-safe path pattern matching implementing gitignore semantics via `pathspec`.
  - Dual policy execution modes: `advisory` (audit-only) and `enforce` (fails check on verified high-confidence violations).
  - Existing violation suppression via baseline file (`--baseline <path>`).
  - Unsupported language and unresolved import honesty disclosure with configurable `unknown_behavior` (`warn`, `ignore`, `fail`).
  - Complete CLI suite: `repodna contract init`, `repodna contract validate`, and `repodna contract check`.
- **Repository Passport (`repodna.passport`)**:
  - Portable, deterministic architectural identity manifest (`.repodna/passport.json`).
  - Verifiable structural metadata: Git commit SHA, Tree-sitter AST coverage percentage, and confidence grade.
  - Architectural hub inventory, module centrality metrics, identified boundaries, and verified findings.
  - Strict security and privacy boundaries: zero source code bodies, zero credentials/tokens, and normalized relative repository paths.
  - Complete CLI suite: `repodna passport generate` and `repodna passport validate`.
- **Extended MCP Architecture Suite (`repodna.mcp`)**:
  - Expanded official MCP SDK server from 8 to 12 read-only tools:
    - `repodna_get_passport`: Retrieve deterministic repository passport manifest.
    - `repodna_get_contract`: Inspect active architecture contract rules and policy.
    - `repodna_check_contract`: Evaluate target workspace against architectural contract rules.
    - `repodna_pr_guardian`: Assess pull request architecture drift, cycle delta, and verdict.
- **Precision Workstation UI (v0.4.0 Experience)**:
  - **Guardian Overview**: Interactive PR revision comparator, verdict badge, risk score meter, cycle delta breakdown, and markdown summary preview.
  - **Contract Inspector**: Live architectural policy rule viewer, pattern matching inspectors, and severity indicators.
  - **Passport Viewer**: Repository identity card, structural hub analysis, module inventory, and passport JSON export.
  - Full bilingual localization (English & Türkçe) across all new views and metrics.
- **GitHub Actions Integration & Automation**:
  - Production GitHub Actions workflow template (`examples/github-actions/architecture-guardian.yml`) running under least-privilege permissions (`contents: read`).
  - Enterprise integration guide (`docs/integrations/github-actions.md`).
  - Updated internal CI (`.github/workflows/ci.yml`) testing contract validation, passport generation, and guardian assessment.

### Fixed & Hardened
- **Baseline Fail-Safe Validation (`repodna.contract.loader`)**:
  - Replaced silent empty set return on corrupted or missing baselines with explicit `FileNotFoundError` and `ValueError` validation errors.
  - Enforced `is_safe_subpath` repository boundary checks and 5 MB size limit on baseline files.
- **Contract Evaluation Correctness & Disambiguation (`repodna.contract.evaluator`)**:
  - Separated rule statuses into `rules_passed`, `rules_violated`, `rules_unmatched` (0 files matched), and `rules_unknown` (inconclusive due to unsupported AST or unresolvable imports).
  - Resolved multi-rule loop variable leak (`matching_files`) in coverage calculation.
  - Reinforced `unknown_behavior` (`fail`, `warn`, `ignore`) semantics across varying AST support levels.
- **Guardian Verdict vs CI Exit Code Decoupling (`repodna.guardian.engine`)**:
  - Decoupled engineering architectural verdict (`PASS`, `WARNING`, `FAIL`, `INCONCLUSIVE`) from process exit code (`should_block_ci`).
  - Default advisory mode now strictly informs users with exit code `0`, while enforce mode blocks CI (exit code `1`) on verified circular loops and contract errors.
- **Repository Passport Privacy & Revision Provenance (`repodna.passport`)**:
  - Automatically sanitizes target paths, stripping Windows username paths, user home folders, and tokens into relative project identifiers.
  - Verifies Git revision provenance against hexadecimal commit SHAs (`^[0-9a-fA-F]{7,40}$`), clearly distinguishing verified SHAs from unverified symbolic refs (`HEAD`).
  - Added strict privacy scanner in `validator.py` rejecting leaks with `SecurityValidationError`.
- **GitHub Actions Installation Reliability**:
  - Updated starter workflow to use pinned Git source distribution for pre-release stability and immutable pull_request event context commit SHAs (`github.event.pull_request.base.sha` and `github.event.pull_request.head.sha`).

## [0.3.0] - 2026-11-09

### Added
- **Official Model Context Protocol (MCP SDK v2) Server (`repodna.mcp`)**:
  - Implemented official Python MCP SDK (`mcp>=2.0.0`) integration on stdio transport.
  - Exposed 8 deterministic, read-only architectural intelligence tools:
    - `repodna_repository_overview`: Executive scorecard, health grade, AST coverage, and key hubs.
    - `repodna_architecture_map`: Package clusters, module hierarchy, and cross-cluster dependency links.
    - `repodna_find_modules`: Tree-sitter AST symbol and path relevance scoring with coupling metrics.
    - `repodna_module_dependencies`: Afferent ($C_a$) and efferent ($C_e$) direct and transitive dependency chains.
    - `repodna_module_findings`: Tarjan SCC circular dependency cycles (`ARCH-001`) and architectural rule violations.
    - `repodna_architecture_diff`: Bi-temporal commit and working tree architecture diffing with cycle regression tracking.
    - `repodna_change_impact`: Change Guardian pre-edit blast radius calculation and downstream risk classification.
    - `repodna_analysis_coverage`: AST grammar coverage ratio, unverified rules, and honest `N/A` guarantees.
  - Direct execution support via `python -m repodna.mcp`.
  - Strict protocol isolation (stdout reserved for JSON-RPC; all logs directed to stderr).
- **Git Architecture Diff Engine (`repodna.diff`)**:
  - Bi-temporal git revision and working tree architectural comparison via `repodna diff <base> [head]`.
  - Git-verified file rename tracking (`git diff -M --name-status`) distinguished from AST heuristic matching.
  - Critical cycle regression detection (`cycle_changes.new_cycles`) and health score delta tracking.
  - Hardened sandbox extraction with tar-slip path traversal guards (`is_safe_subpath`), symlink restrictions, and git revision validation.
- **Token-Budgeted Agent Context Builder (`repodna.context`)**:
  - Three calibrated density modes: `compact` (summary & hubs), `focused` (query-driven AST symbols & callers), and `deep` (complete graph metrics & findings).
  - Synthetic Architectural Context Reduction (-99.6% raw context reduction compared to naive whole-file prompting).
- **One-Command AI Agent Installer & Diagnostic Tool (`repodna setup`, `repodna doctor`)**:
  - Idempotent configuration for Google Antigravity (`.agents/mcp_config.json`) and OpenAI Codex (`.codex/config.toml` & `~/.codex/config.toml`).
  - Automatic `.bak` backups preserving existing user-defined tools and TOML sections.
  - Two-tier diagnostic motor in `repodna doctor` separating Core Engine (`HEALTHY`) from Agent Integration (`READY` / `INCOMPLETE` / `NOT INSTALLED ON HOST`).
  - Live stdio connection handshake verification before reporting `READY`.
  - `--repair` subcommand for refreshing missing or corrupted integrations.
- **Portable Agent Skill (`integrations/agent-skills/repodna`)**:
  - Standards-compliant `SKILL.md` package with bilingual (TR/EN) guidance, 5 canonical developer workflows, CLI fallback, and unsupported language honesty rules.
  - Enforced 100% mathematical guarantee against same-size same-mtime content modifications on repositories with <= 300 files via direct Blake2b hashing.
  - Implemented force=True parameter on all MCP tools for unconditional cache bypass on large repositories.
  - Hardened default workspace boundary against execution from drive root or user home directory, returning explicit ROOT_VIOLATION security errors.

## [0.2.0] - 2026-11-08

### Added
- **Workstation Experience & Cognitive Simplicity**:
  - Two operational modes: **Simple Mode** (default) with 4 essential summary cards and reduced cognitive clutter, and **Advanced Mode** with full 6-metric technical strip, Tarjan SCC cycle counts, Robert C. Martin Instability formula ($I = C_e / (C_a + C_e)$), and Git churn insights.
  - 4-step accessible **Guided Onboarding Tour** with keyboard navigation (arrows, Escape), focus management, persistent completion state, and one-click "Try Demo Architecture" action.
  - Contextual **InfoTooltip** component with WCAG-compliant ARIA attributes for plain-language explanations of `Fan-In`, `Fan-Out`, `Instability`, `SCC`, `Circular Dependency`, `AST Coverage`, and coverage-based `Confidence`.
  - **Full Bilingual Localization (English & Türkçe)** via `react-i18next` with zero-reload dynamic toggling, browser language detection, persistent `localStorage` preference, live `document.documentElement.lang` synchronization, and Turkish case-folding search (`normalizeSearchText`).
  - Two-tier **Explainable Health Report** featuring Executive Summary view and Deep Technical Audit view with localized rule titles and remediations (`ARCH-001` through `ARCH-006` and `SEC-001`).
  - Precision Engineering Workstation with semantic dark/light tokens, resizable panels with keyboard accessibility, canvas focus (`Alt+F`), persistent layout preferences, and mobile Files / Canvas / Inspector navigation.
  - Package coverage summaries, path/metrics clipboard actions, command grouping/history, and zoom to selection.
  - Full automated Axe WCAG A/AA accessibility test suite across five viewport sizes, themes, command palette, and live NiceWP analysis.

### Fixed
- Empty minimap, compact graph overlaps, light-theme contrast and rapid command-palette reopen race.
- Unsupported modules no longer receive a generic healthy label; unverified report categories no longer display zero-score bars.
- Export feedback checks the response before reporting a download; partial-static coverage semantics remain unchanged.
- Backend error codes and deterministic architectural health rule descriptions mapped to user-facing translations while preserving canonical rule IDs and API fields.

### Performance
- Lazy-loaded graph and report views; quieter edge labels and memoized graph nodes.
- Vite production build under 4.1s; zero bundle bloat.


## [0.1.1] - 2026-11-08

### Fixed
- **Async Scan Job Completion Race Condition (`HTTP 409 RESULT_NOT_READY` / `[POLL_ERROR]`)**:
  - Removed premature `ScanStatus.COMPLETED` progress notifications from `repodna.core.analyzer` before `AnalysisResult` construction and temporary clone directory cleanup (`CloneWorkspace.__exit__`) complete.
  - Added `_complete_job_atomically` in `repodna.api.app` so `_JOB_RESULTS[job_id]`, `_RESULTS_BY_ID`, and `_JOBS[job_id].status = ScanStatus.COMPLETED` are published atomically inside a single `_LOCK` acquisition using immutable `model_copy` snapshots.
  - Added single-flight sequential polling (`pollInFlightRef` + `scanSessionIdRef` + `setTimeout`), bounded exponential backoff retry (`fetchJobResultWithRetry`) for transient `409 RESULT_NOT_READY` responses, `Previous analysis` banner/badge labeling while a new scan is in progress, and automatic switching to **Architecture Studio** upon scan completion.
- **Analysis Coverage, Confidence & Low-Coverage Dependency Graph Reliability (`Cihanak1/NiceWP` Verification)**:
  - Separated file-based (`ast_file_coverage_pct`, `partial_static_file_coverage_pct`, `unsupported_file_coverage_pct`) and LOC-based (`ast_loc_coverage_pct`, `partial_static_loc_coverage_pct`, `unsupported_loc_coverage_pct`) coverage metrics in `TransparencyReport` and `ArchitectureHealthReport`.
  - Added `confidence` (`"high" | "medium" | "low" | "none"`), `confidence_reason`, `dependency_graph_evaluated`, `cycle_analysis_summary`, and `unverified_rules` to `ArchitectureHealthReport`.
  - When `full_ast` coverage is below `50%` of total LOC (such as `Cihanak1/NiceWP`, where 263 C# files / `92.2%` of LOC are `partial_static` and only 1 Python file / `0.2%` of LOC is `full_ast`), RepoDNA sets `dependency_graph_evaluated = False`, `status = "insufficient_dependency_coverage"`, `overall_score = None`, and `grade = "N/A"` (`Not evaluated — Insufficient dependency coverage`) instead of reporting a misleading `85/100` score or claiming repository-wide acyclicity.
  - Replaced unqualified acyclicity claims with bounded phrasing (`No cycles detected in analyzed graph (<X>% full_ast LOC, <Y>% full_ast files)` when evaluated, or `Not evaluated — Insufficient dependency coverage` when below threshold).
- **`partial_static` Language Transparency & Orphan Rule Boundary (C#, Java, Kotlin, C/C++)**:
  - Added `partial_static_languages_detected` and `partial_static_files_count` to `TransparencyReport` so `partial_static` languages are never misclassified under `supported_languages_detected` (`full_ast`).
  - Scoped `ARCH-005` (`Isolated / Potentially Unreferenced Modules`) and `FileNode.is_orphan` strictly to `full_ast` modules so `partial_static` files are not falsely penalized for having `0` resolved AST graph edges.

## [0.1.0-rc.1] - 2026-11-07 (Release Candidate 1)

### Added
- **Core Static AST Engine (`repodna.parsers`)**:
  - Single-pass C-level Tree-sitter CST parsing for Python, TypeScript (`.ts`/`.tsx`), JavaScript (`.js`/`.jsx`/`.mjs`), Go, and Rust with error-tolerant syntax recovery.
  - Partial static `#include` / `import` scanning for C, C++, Java, Kotlin, and C#.
  - Support for `tsconfig.json` / `jsconfig.json` `paths` and `baseUrl` aliases, `go.mod` module path prefix resolution, monorepo workspace packages (`packages/*`), Rust `mod foo;` declarations, and braced `use crate::a::{b, c}` imports.
  - Explicit transparency tracking for unsupported languages, unresolved internal imports, dynamic imports (`import(...)`, `__import__`), and skipped files.
- **Dependency Graph & Cycle Detection Engine (`repodna.graph`)**:
  - Iterative Tarjan Strongly Connected Components (`scc_count`) and Johnson's blocked-set canonical elementary cycle extraction (`cycle_count`), bounded by per-SCC `max_cycles=25`, global `max_total_cycles=100`, `25,000` operation budget, and `0.75s` timeout per SCC with `cycles_truncated` disclosure.
  - Per-module Fan-In ($C_a$), Fan-Out ($C_e$), Robert C. Martin Instability Index ($I = C_e / (C_a + C_e)$), hub detection, and orphan detection.
- **Explainable Architecture Health Engine (`repodna.rules`)**:
  - Deterministic 100-point rubric (`status="evaluated"`) evaluating Acyclic Dependencies Principle (`ARCH-001`), Efferent Coupling (`ARCH-002`), Stable Dependencies Principle (`ARCH-003`), Oversized Modules (`ARCH-004`), Isolated Modules (`ARCH-005`), Directory Nesting (`ARCH-006`), and Credential/Secret Hygiene (`SEC-001`).
  - Explicit `N/A` (`overall_score=None`, `grade="N/A"`, `status="insufficient_data"`) semantics for empty repositories (`0` files) so missing data is never reported as a synthetic 100/100 score.
- **Git Insights (`repodna.git_insights`)**:
  - Read-only commit history inspection (`%x1f` unit-separator delimiter, `core.quotepath=false` for Unicode paths), 60%-threshold bus-factor estimation, and file churn hotspot scoring.
- **Security & Guardrails (`repodna.security`, `repodna.storage`)**:
  - Strict HTTPS GitHub URL allowlisting, SSRF IP/localhost blocking, Git branch option-injection prevention, hardened temporary cloning (`build_hardened_git_env` allowlist, `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=<empty>`, `protocol.allow=never`, `protocol.https.allow=always`, `http.followRedirects=false`, `http.lowSpeedLimit=1024`, process-group tree termination), symlink/path-traversal protection, UTF-16 BOM source decoding, and configurable file/byte/timeout limits with cooperative cancellation.
- **Interfaces & Exporters**:
  - Standalone Python CLI (`python -m repodna.cli.main analyze ...` / `repodna analyze ...`) with `table`, `json`, and `html` output modes.
  - FastAPI backend (`repodna.api.app`) with synchronous scan, asynchronous progress/cancellation jobs, safe directory browsing, and deterministic JSON/HTML export endpoints.
  - React 19 + TypeScript + Tailwind CSS + React Flow (`@xyflow/react`) 3-pane engineering workstation with full Dark/Light theme support, `Ctrl+K` Command Palette, Directory Package Clustering, Graph Density controls, and responsive container-query tables.
