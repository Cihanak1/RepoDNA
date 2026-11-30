# RepoDNA — Developer Repository Intelligence Platform

[![CI](https://github.com/Cihanak1/RepoDNA/actions/workflows/ci.yml/badge.svg)](https://github.com/Cihanak1/RepoDNA/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/release-v0.14.0-38bdf8)](https://github.com/Cihanak1/RepoDNA/releases)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178c6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-10b981.svg)](./LICENSE)

**RepoDNA** is an evidence-based, local-first Professional Workstation for Multi-Repository Intelligence, AI Agent Intelligence, deep code quality, and live architecture analysis.

---

## Professional Workstation (v0.14.0 Release)

RepoDNA v0.14.0 unifies every RepoDNA capability into a coherent, keyboard-first, accessible developer workstation and closes carryover verification debt ahead of v1.0.0:

- **IDE-Inspired Docked Workstation Shell (`WorkstationActivityRail`, `WorkstationStatusBar`)**: Organizes all capabilities into 7 coherent domains (Architecture, Code Intel, Findings, Changes, Agent, Workspaces, Reports) with Light/Dark/High-Contrast themes (`tokens.css`), reduced-motion support, TR/EN localization, and versioned corruption-safe layout persistence (`LAYOUT_SCHEMA_VERSION = 2`).
- **Unified Findings Investigation & Report Center (`UnifiedFindingsView`, `ReportCenterView`)**: Combines Architecture Guardian and Code Quality findings in a single bounded (`25` rows/page) filterable table with direct graph navigation, plus a unified Report Center for deterministic JSON, HTML, SARIF 2.1.0, and Repository Passport exports.
- **Bundled Production WebUI inside the Python Wheel (`repodna/webui/`)**: Official release wheels now bundle the compiled React Workstation UI and serve it directly at `http://127.0.0.1:8000/` via `repodna start` with strict asset path containment.
- **Real VS Code Extension Host Verification**: Verified activation and registration of all `12` `repodna.*` commands inside a genuine isolated Electron VS Code Extension Host (`1.145.2`) via `extensions/vscode/scripts/run-host-test.mjs`.
- **Real Interconnected Open-Source Multi-Repository Validation**: Verified on `pallets/markupsafe@3.0.2` + `pallets/jinja@3.1.5` + `pallets/flask@3.1.0` (`402` real files) with **1.0000 precision / 1.0000 recall**, `3/3` warm incremental reuse, and `0.053 ms` cross-repo impact (`markupsafe -> jinja -> flask`).
- **Safe Installation**: Install from [GitHub Releases](https://github.com/Cihanak1/RepoDNA/releases) (`pip install repodna-0.14.0-py3-none-any.whl`). Do **not** run `pip install repodna` (PyPI `repodna` belongs to an unrelated project).

---

## Multi-Repository Intelligence (v0.13.0 Release)

RepoDNA v0.13.0 extends RepoDNA's deterministic, zero-execution intelligence across multiple explicitly authorized local repositories via `repodna-workspace.yml`:

- **Canonical Repository Identity & Secure Manifests (`repodna.workspace.identity`, `manifest`)**: Hashes canonical paths so same-basename repositories are never merged; blocks executable manifest keys, duplicate aliases, and unauthorized paths; marks missing repositories honestly as `MISSING` / `INCOMPLETE` / `INCONCLUSIVE`.
- **Multilingual Package Resolution & Version Constraints (`repodna.workspace.packages`)**: Static metadata extraction across Python, JS/TS, C#, Java, Go, Rust, and C/C++ with ecosystem-aware constraint checks and explicit `AMBIGUOUS_PROVIDER` detection.
- **Zero-Execution Static Service Catalog & SSRF-Safe OpenAPI 3.0/3.1 Contracts (`services`, `contracts`, `compatibility`)**: Extracts static routes/specs, blocks remote `$ref` SSRF and circular `$ref` DoS, and evaluates variance-aware structural compatibility (`BREAKING`, `POTENTIALLY_BREAKING`, `NON_BREAKING`, `UNKNOWN`).
- **Federated Incremental Orchestration, Topology, Impact & Policies (`federation`, `topology`, `impact`, `policies`)**: Bounded concurrency, per-repository incremental reuse (`9/10` repos reused on single-repo edit in `10`-repo benchmark), verified vs candidate edges/cycles, bounded hop impact propagation, and declarative workspace policies.
- **Global Token-Budgeted Workspace Agent Context, 47 Read-Only MCP Tools & Workstation UI**: Adds `5` new read-only workspace MCP tools (preserving all `42` legacy tools = `47` total), `repodna workspace ...` CLI, `/api/workspaces/*` REST API, `WorkspaceIntelligenceView` React Workstation, VS Code multi-root client helpers, and GitHub Action `workspace-manifest` mode.
- **Safe Installation & PyPI Collision Notice**: `repodna` on PyPI is occupied by an unrelated project (`github.com/repodna/repodna`). Install strictly from official [GitHub Releases](https://github.com/Cihanak1/RepoDNA/releases) (`pip install repodna-0.13.0-py3-none-any.whl`) or source checkout.

---

## Developer Ecosystem (v0.12.0 Release)

RepoDNA v0.12.0 integrates RepoDNA's deterministic, zero-execution architecture, quality, and AI agent intelligence directly into developers' daily tools and CI/CD workflows:

- **Shared Ecosystem Protocol (`1.0`) & Expanded `repodna doctor` (`repodna.ecosystem`)**: Adds `GET /api/ecosystem/handshake`, `GET /api/ecosystem/doctor`, standardized `CLIExitCode` (`0`–`4`), and `repodna doctor --format json` while preserving all **42** read-only MCP tools.
- **Zero-Execution Declarative Plugin SDK (`repodna.plugins`, `sdk/`, `examples/plugins/`)**: Pure YAML/JSON rule packs (Schema `1.0`) with 8 declarative rule kinds, ReDoS regex guard, executable-key rejection, repo-boundary containment, bounded evaluation (`5000 ms` / `200 findings/rule`), deterministic SHA-256 cache fingerprinting, `repodna plugin validate|inspect|list|test|schema` CLI, and 4 validated official example packs (**0.925 ms** median evaluation overhead on RepoDNA's 388 files).
- **VS Code Extension (`extensions/vscode/`)**: Native extension (`repodna-dev.repodna-vscode`) with `untrustedWorkspaces.supported = "limited"`, loopback-only backend URL validation, 6 Activity Bar TreeViews, 12 commands, UTF-16 Unicode diagnostics, CSP-nonce-hardened Architecture Webview, Vitest security test suite, and installable `repodna-0.12.0.vsix` verified in a clean VS Code profile.
- **Hardened Composite GitHub Action & Reusable Templates (`integrations/github-action/`, `examples/workflows/`)**: Zero-shell-interpolation Python runner, strict Git ref validation, randomized `GITHUB_OUTPUT` delimiters, honest shallow-clone `INCONCLUSIVE` reporting, validated SARIF 2.1.0 export, and 4 fork-safe workflow templates.
- **Hardened Multi-Stage Non-Root Docker Distribution (`docker/`)**: Multi-stage Node 22 + Python 3.12 container running strictly as non-root `10001:10001` with `read_only: true`, `/workspace:ro`, `cap_drop: ALL`, `127.0.0.1:8000:8000` loopback binding, and live CI runtime verification.
- **Honest Distribution Disclosure** ([`docs/ecosystem/RELEASE-GATE.md`](./docs/ecosystem/RELEASE-GATE.md)): Python wheel/sdist and VSIX are published on GitHub Releases with `SHA256SUMS.txt`. PyPI (`repodna` occupied by unrelated project `github.com/repodna/repodna`), VS Code Marketplace, Open VSX, GitHub Marketplace, and GHCR remain honestly marked `NOT PUBLISHED`; release-gated OIDC Trusted Publishing and GHCR workflows are provided in `.github/workflows/publish-release.yml`.

---

## AI Agent Intelligence (v0.11.0 Release)

RepoDNA v0.11.0 transforms RepoDNA into a deterministic, local-first, read-only **AI Agent Intelligence** infrastructure with zero LLM API keys and zero target-repository code execution:

| Agent Intelligence Workstation (1440px) | Responsive Mobile Agent View (390px) |
| :---: | :---: |
| ![Agent Workstation Desktop](./docs/design/after/agent-workstation-1440x900.png) | ![Agent Workstation Mobile](./docs/design/after/agent-workstation-390x844.png) |

### AI Agent Intelligence Core Capabilities
- **Deterministic EN/TR Task Understanding & Hybrid Localization (`repodna.agent.task`, `ranking`, `localization`)**: Combines Unicode/Turkish normalization, exact file/symbol matching, identifier-aware BM25, and bounded task-seeded Personalized PageRank (verified edges > candidate edges, hub damping, misleading-comment guard, honest abstention). Task intent is explicitly labeled `deterministic_heuristic`.
- **Token-Aware Repository Maps & Context Compiler (`repodna.agent.repo_map`, `context`, `token_budget`)**: 6-mode signature-first repository maps and content-addressable `ContextBlock` packing with strict `exact` vs `estimated` tokenizer disclosure, 10% safety margin for estimated tokenizers, final serialized payload verification, and HMAC-signed repository+snapshot-bound continuation cursors.
- **Progressive Expansion & Acknowledged Delta Packs (`repodna.agent.expansion`, `deltas`)**: On-demand bounded expansion across 8 target types and client-acknowledged delta packs (`known_block_ids`) with safe `full_fallback` and verified reconstruction equivalence.
- **Change Preflight, Read-Only Patch Intelligence & Postflight Verification (`repodna.agent.preflight`, `patch`, `postflight`)**: Pre-edit impact plans separating verified impact from `is_hypothetical=true` risks, bounded read-only unified diff inspection with fail-closed exact projection, and snapshot-backed postflight verification (`PASS`/`WARNING`/`FAIL`/`INCONCLUSIVE`) with explicit static-only disclaimer (never claims runtime test passage).
- **42 Read-Only MCP Tools & Opt-In Tool Profiles (`repodna.mcp`)**: Preserves all 34 legacy tools in the default `full` profile + 8 new v0.11.0 tools (`repodna_task_context`, `repodna_repository_map`, `repodna_expand_context`, `repodna_change_preflight`, `repodna_inspect_patch`, `repodna_change_postflight`, `repodna_verify_evidence`, `repodna_agent_capabilities`). Opt-in `--tool-profile minimal` (9 tools) cuts `tools/list` metadata by **77.0%**.
- **Verified 11-Repository 104-Task Benchmarks** ([`docs/agent/BENCHMARKS.md`](./docs/agent/BENCHMARKS.md)):
  - Held-out split (`52` tasks across `11` repos): **`92.68%` File Recall@5**, **`95.24%` Symbol Recall@5**, **`0.8545` nDCG@5**, **`95.12%` evidence coverage**, **`0.00%` false verified evidence rate**, **`100%` budget compliance** across `512..8,192` tokens, **`54.99 ms` P50 retrieval latency**, and **`95.5%`** repeated payload reduction via acknowledged delta packs.
  - External AI agent A/B evaluation: `NOT VERIFIED — external agent evaluation unavailable`.

---

Built for AI coding agents, software architects, and engineering teams, RepoDNA combines **Deep Code Intelligence** (9-language Tree-sitter AST analysis for Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, and C++, explainable complexity, Winnowing Type-1/Type-2 clone detection, conservative unused-code candidates, static test mapping, AST security signals, and SARIF 2.1.0), a real-time **Live Architecture Engine**, a persistent SQLite WAL **Performance Engine**, architectural guardrails, graph-theoretic refactoring advisory, and cryptographic evidence citations inside a local-first workstation.

---

## Deep Code Intelligence (v0.10.0 Release)

RepoDNA v0.10.0 expands RepoDNA into a 9-language **Deep Code Intelligence** workstation with zero target-code execution, strict static-analysis honesty, ruleset-fingerprinted SQLite WAL caching, and full SARIF 2.1.0 / CLI / MCP / Web UI support:

| Quality Overview & Debt Hotspots (1440px) | C# AST Complexity Contributors (1920px) | Verified Type-2 Clone Groups (1920px) |
| :---: | :---: | :---: |
| ![Quality Overview](./docs/design/after/quality-overview-1440.png) | ![Quality Complexity](./docs/design/after/quality-complexity-1920.png) | ![Quality Duplicates](./docs/design/after/quality-duplicates-1920.png) |

| Turkish Localization (`TR`, 1366px) | Tablet Responsive View (768px) | Mobile Responsive View (390px) |
| :---: | :---: | :---: |
| ![Quality Turkish](./docs/design/after/quality-turkish-1366.png) | ![Quality Tablet](./docs/design/after/quality-tablet-768.png) | ![Quality Mobile](./docs/design/after/quality-mobile-390.png) |

### Deep Code Intelligence Core Capabilities
- **9-Language Tree-sitter AST & Safe Metadata Readers**: Adds MIT-licensed `tree-sitter-c-sharp`, `tree-sitter-java`, `tree-sitter-c`, and `tree-sitter-cpp` grammars alongside Python, TypeScript, JavaScript, Go, and Rust, plus XXE-safe / path-bounded read-only readers for `.csproj`, `pom.xml`, `build.gradle`, and `compile_commands.json` (`docs/intelligence/LANGUAGE-CAPABILITIES.md`).
- **Explainable Complexity Engine (`repodna.quality.complexity`)**: Iterative depth-capped AST walk computing cyclomatic complexity, nesting-weighted complexity, nesting depth, and line-level `ComplexityContributor` breakdowns — returning `None` (never fake `0`) for unsupported languages.
- **Verified Type-1 / Type-2 Clone Detection (`repodna.quality.duplicates`)**: Bounded Winnowing k-gram index with exact normalized token-slice verification, generated/Designer file exclusion, and explicit `incomplete_coverage` disclosure when bounded caps trigger.
- **Conservative Unused Candidates & Static Test Mapping**: Protects public APIs, overrides, framework/DI annotations, and WinForms `Control_Event` handlers; maps static test relationships across pytest/unittest, Jest/Vitest, Go testing, Rust `#[test]`, xUnit/NUnit/MSTest, JUnit/TestNG, and C/C++ test suites while explicitly disclosing it is **NOT** runtime code coverage.
- **AST Security Signals, Configurable Rules (`QUAL-001`..`QUAL-010`) & SARIF 2.1.0**: AST-only structural security indicators with strict `[REDACTED]` secret masking, `.repodna/quality.yml` ruleset fingerprinting with automatic SQLite WAL cache invalidation, explicit `SUPPRESSED` finding visibility, line-movement-resistant `qf_<hash>` IDs, and SARIF 2.1.0 export via REST API and CLI (`repodna quality|complexity|duplicates|unused|test-map`).
- **34 Read-Only MCP Tools & Live Quality Freshness**: Adds 7 read-only Deep Code Intelligence MCP tools (`repodna_code_quality`, `repodna_get_quality_findings`, `repodna_symbol_complexity`, `repodna_find_duplicates`, `repodna_unused_candidates`, `repodna_test_relationships`, `repodna_symbol_change_impact`) and tracks `quality_freshness` independently of core `freshness` inside Live sessions.
- **Verified 11-Repository Multilingual Benchmarks** (raw JSON in [`benchmarks/results/v010_intelligence_benchmarks.json`](./benchmarks/results/v010_intelligence_benchmarks.json), report in [`docs/intelligence/BENCHMARKS.md`](./docs/intelligence/BENCHMARKS.md)):
  - Benchmarked across `RepoDNA`, `psf/requests`, `pallets/flask`, `colinhacks/zod`, `expressjs/express`, `go-chi/chi`, `BurntSushi/ripgrep`, **`DapperLib/Dapper` (C#)**, **`google/gson` (Java)**, **`jqlang/jq` (C)**, and **`fmtlib/fmt` (C++)** with `11/11` warm cache hits (**60×–306×** warm speedup) and **`322.78 MB`** peak RSS.

---

## Live Architecture Engine (v0.9.0 Release)

RepoDNA v0.9.0 introduces an opt-in, local-first, zero-execution **Live Architecture Engine** that continuously tracks working-tree architectural drift, circular dependencies, contract violations, and dependency graph updates as you save files — without ever executing target repository code or leaving loopback:

| Live Workstation & New Cycle Alert (1920px) | Stable Incremental Graph Update (1920px) | Advanced Live Diagnostics (1440px) |
| :---: | :---: | :---: |
| ![Live Cycle Alert](./docs/design/after/live-new-cycle-alert-1920.png) | ![Live Graph Update](./docs/design/after/live-graph-update-1920.png) | ![Live Diagnostics](./docs/design/after/live-advanced-diagnostics-1440.png) |

| Resolved Timeline & Turkish (`TR`, 1366px) | Honest Paused / Stale Tablet View (768px) | Responsive Mobile Live View (390px) |
| :---: | :---: | :---: |
| ![Live Turkish](./docs/design/after/live-turkish-1366.png) | ![Live Paused Tablet](./docs/design/after/live-paused-tablet-768.png) | ![Live Mobile](./docs/design/after/live-mobile-390.png) |

### Live Architecture Engine Core Capabilities
- **Cross-Platform Native Watching & Resilient Fallback**: Uses `watchfiles` (Rust `notify`: `ReadDirectoryChangesW` on Windows, `inotify` on Linux, `FSEvents` on macOS) with an automatic pure-Python polling fallback, bounded exponential backoff recovery, and strict repository boundary / symlink / Windows NTFS junction / self-event prevention (`repodna.live`).
- **Authoritative Freshness & Single-In-Flight Scheduling**: Filesystem events are coalesced via debounce (`300 ms`) + anti-starvation ceiling (`2,000 ms`) and verified against SHA-256 file manifests, resolver/workspace config hashes, and read-only Git status. Mid-analysis edits reject stale snapshots (`analysis_superseded`) cleanly so outdated graphs are never published as `VERIFIED_CURRENT`.
- **Typed SSE Event Protocol & Loopback Security**: Versioned Server-Sent Events (`GET /api/live/sessions/{id}/events`) with `Last-Event-ID` replay, explicit `stream_reset` on replay gap or slow-subscriber backpressure, recursive raw-source/secret redaction, FastAPI lifespan graceful shutdown, and `loopback_security_middleware` blocking DNS rebinding (`Host`) and untrusted `Origin` CSRF.
- **Stable Incremental Graph & Live Guardian Alerts**: React Flow preserves existing node positions and user viewport/zoom during live updates (no jarring `fitView` resets). Deduplicated live alerts distinguish `ACTIVE`, `ACKNOWLEDGED` (`is_underlying_issue_present=true`), `RESOLVED`, and coverage-drop `UNKNOWN` states.
- **CLI Watch & 27 Read-Only MCP Tools**: Run `repodna watch . --format table|jsonl` in terminals/pipelines, and let AI agents query live state across processes via 4 new read-only MCP tools (`repodna_live_status`, `repodna_live_changes`, `repodna_live_alerts`, `repodna_live_context`) backed by PID-verified SQLite WAL persistence (`27` MCP tools total).
- **Verified Empirical Live Benchmarks** (full methodology & raw JSON in [`docs/live/BENCHMARKS.md`](./docs/live/BENCHMARKS.md)):
  - **5-Minute Native Idle Overhead**: **`0.11%`** of 1 logical core (`0.33 s` CPU / `300 s`), `+0.07 MB` RSS, `0` leaked threads/handles.
  - **30-Minute Continuous Soak (`60` real edits)**: `60/60` converged (`0` failures), **`0.83%`** avg CPU, `+2.67 MB` bounded RSS, `1 -> 3 -> 1` threads.
  - **End-to-End Save-to-SSE P95 Latency**: `738.5 ms` (`psf/requests`), `770.4 ms` (`go-chi/chi`), `898.4 ms` (`pallets/flask`), `901.2 ms` (`BurntSushi/ripgrep`), `914.0 ms` (`expressjs/express`), `915.0 ms` (`RepoDNA`), and **`1,726.9 ms`** on large TypeScript monorepo **`colinhacks/zod`** (632 files / 124,255 LOC).

---

## Performance Engine (v0.8.0 Release)

RepoDNA v0.8.0 introduces a local-first, zero-execution **Performance Engine** built on Python stdlib SQLite WAL caching, content-addressable incremental analysis, bounded parallelism, and $O(1)$ cross-reference indexing:

| Advanced Workstation Performance Telemetry (1440px) | Guardrails & Persistent Cache Controls | Turkish Localization (`TR`) |
| :---: | :---: | :---: |
| ![Performance Diagnostics](./docs/design/after/perf-advanced-1440.png) | ![Cache Settings Modal](./docs/design/after/perf-settings-dialog-1440.png) | ![Turkish Performance Telemetry](./docs/design/after/perf-turkish-1440.png) |

### Performance Engine Core Capabilities
- **Persistent SQLite WAL Artifact Cache (`v2`)**: Stores content-addressable Layer-1A (AST file parse), Layer-1B (deep `SymbolIndexer` extraction), and Layer-2 (repository snapshot) artifacts outside analyzed repositories (`REPODNA_CACHE_DIR` overridable), using pure JSON + bounded streaming `zlib` decompression + SHA-256 verification (zero `pickle`), physical + logical 512 MB LRU quota enforcement, strict SQLite error classification with cross-process recovery locking, and automatic corruption self-healing.
- **Incremental Analysis with Conservative Fallback**: Computes content SHA-256 manifest deltas, order-preserving resolver alias fingerprints, hidden/root semantic config hashes (`.repodna/architecture.yml`, `.gitignore`, `.repodnaignore`, `.mailmap`, `tsconfig.json`, `jsconfig.json`, `go.mod`, `pyproject.toml`, `package.json`), and `git status --porcelain=v2 --branch` freshness so unchanged files are reused safely without stale hits.
- **Algorithmic Hot-Path Optimization**: Eliminates $O(R \times F)$ specifier scans in `SymbolIndexer` (~452× faster reference resolution on `colinhacks/zod`), introduces integer-indexed Tarjan SCC / Johnson cycle graph structures, and separates React Flow layout geometry from selection state in the Web UI.
- **Verified 7-Repository Speedups** (v0.7.0 → v0.8.0 on identical pinned commit SHAs; full scope & methodology in [`docs/performance/BENCHMARKS.md`](./docs/performance/BENCHMARKS.md)):

| Repository | Files / LOC | v0.7.0 E2E | v0.8.0 Cold E2E (`--no-cache`) | v0.8.0 Warm E2E | Warm Speedup | Incremental Leaf Edit |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **`colinhacks/zod`** (TS) | 641 / 124,857 | `42.80 s` | **`3.19 s`** (13.43×) | **`1.18 s`** | **36.34×** | **`373.1 ms`** |
| **`expressjs/express`** (JS) | 194 / 20,640 | `3.36 s` | **`0.80 s`** (4.21×) | **`0.33 s`** | **10.25×** | **`111.6 ms`** |
| **`BurntSushi/ripgrep`** (Rust) | 221 / 59,537 | `2.95 s` | **`1.16 s`** (2.55×) | **`0.32 s`** | **9.11×** | **`135.6 ms`** |
| **`RepoDNA@v0.7.0`** (Py/TS) | 197 / 43,354 | `3.05 s` | **`1.48 s`** (2.06×) | **`0.45 s`** | **6.76×** | **`113.3 ms`** |
| **`go-chi/chi`** (Go) | 110 / 10,977 | `1.34 s` | **`0.45 s`** (3.01×) | **`0.19 s`** | **6.94×** | **`69.6 ms`** |
| **`psf/requests`** (Python) | 123 / 14,660 | `1.01 s` | **`0.56 s`** (1.80×) | **`0.25 s`** | **4.08×** | **`81.0 ms`** |
| **`pallets/flask`** (Python) | 225 / 25,359 | `1.52 s` | **`0.77 s`** (1.98×) | **`0.37 s`** | **4.09×** | **`131.8 ms`** |

---

## Architecture Refactoring Advisor (v0.7.0 Release)

RepoDNA v0.7.0 introduces the **Architecture Refactoring Advisor** — a deterministic, graph-theoretic advisory engine that transforms structural findings into actionable, prioritized architectural refactoring blueprints:

| Refactoring Advisor Overview & Executive KPI Strip | Cross-Navigation to Dependency Graph |
| :---: | :---: |
| ![Advisor Overview](./docs/design/after/advisor-overview.png) | ![Cross Navigation Graph](./docs/design/after/advisor-cross-navigation-graph.png) |

### Refactoring Advisor Core Pillars
- **Deterministic & Evidence-Based (No LLM Dependency)**: All recommendations are computed deterministically using Tarjan SCCs, Johnson cycle enumeration, efferent coupling ($C_e$), instability ($I$), architectural layer hierarchies, and hub centrality.
- **Cycle Breaking Optimization**: For circular dependencies, mathematically selects the candidate edge to break that minimizes symbol dependency weight while maximizing the instability reduction delta.
- **Architectural Boundary Enforcement**: Detects layer boundary inversions (e.g. Domain directly importing Presentation/API tiers) and god file architectural hubs ($\ge 14$ connections or $\ge 300$ non-comment LOC).
- **Workstation Cross-Navigation**: Jump directly from any refactoring recommendation card into the live 3-Pane Architecture Studio graph (`Inspect in Graph`), or copy prompt-ready instructions for AI agents (`Copy Prompt`).

---

## Architecture Time Machine (v0.6.0 Release)

RepoDNA v0.6.0 introduces the **Architecture Time Machine** — a zero-execution, deterministic Git evolution intelligence engine that reconstructs, compares, and audits code architectures across arbitrary historical revisions without modifying active working trees:

| Time Machine Scrubber & Snapshot | Historical Git Blob Evidence Inspector |
| :---: | :---: |
| ![Timeline & Snapshot](./docs/design/after/timemachine-1-timeline-snapshot.png) | ![Evidence Modal](./docs/design/after/timemachine-2-evidence-modal.png) |

| Architectural Evolution Diff | Progression Trends (Zero Fake Zeros) | Turkish Localization |
| :---: | :---: | :---: |
| ![Evolution Diff](./docs/design/after/timemachine-3-evolution-diff.png) | ![Trends Table](./docs/design/after/timemachine-4-trends.png) | ![Turkish Localization](./docs/design/after/timemachine-5-turkish.png) |

---

## Intelligence Workstation (v0.5.0 Browser Verification)

| Intelligence Workstation (Desktop 1366px) | Symbol Trace & Downstream Impact |
| :---: | :---: |
| ![Intelligence Workstation](./docs/design/after/intelligence-workstation-1366.png) | ![Studio Live](./docs/design/after/intelligence-workstation-studio.png) |

| Command Palette (`Ctrl+K`) | Explainable Health Report | Responsive Mobile View |
| :---: | :---: | :---: |
| ![Command Palette](./docs/design/after/commands.png) | ![Health Report](./docs/design/after/report.png) | ![Mobile Responsive](./docs/design/after/intelligence-workstation-390.png) |

---

## Repository Brain & Code Intelligence (v0.5.0 Release)

RepoDNA v0.5.0 introduces the **Repository Brain** — a zero-execution, evidence-based code intelligence engine designed specifically for AI agents and engineering teams:

### 1. Smart Context Retrieval (`repodna search`)
- **Deterministic Multi-Factor Scoring**: Evaluates query intent, exact symbol matching, identifier tokenization (camelCase, PascalCase, snake_case), semantic synonyms (`auth` ↔ `authentication`/`token`, `database` ↔ `storage`/`sql`), and graph coupling (architectural hubs and cycle risk).
- **Comment-Noise & Evidence Guard**: Distinguishes authentic AST code symbols from comments/docstrings; demotes misleading comments with transparent score explanations.
- **Explainable Relevance Tiers**: Groups matches into `HIGH`, `MEDIUM`, and `LOW` tiers with agent-readable match rationales.

### 2. Deep Symbol Intelligence & Cross-Module Tracing (`repodna symbols`)
- **Tree-sitter AST Extraction**: Extracts functions, classes, methods, interfaces, types, signatures, and container hierarchies across Python, TypeScript, JavaScript, Go, and Rust.
- **Reference Resolution Status**: Explicitly classifies every symbol usage into:
  - `VERIFIED`: Statically proven import and call chains.
  - `CANDIDATE`: Syntactically plausible matches without verified import linkage.
  - `UNRESOLVED`: Dynamic invocations or unsupported language constructs.
- **Blast Radius & Impact Tracer**: Calculates upstream callers, direct caller modules, downstream blast radius, and cycle warnings.

### 3. Cryptographic Evidence Ledger (`repodna evidence`)
- **Deterministic Citations (`ev_<sha256>`)**: Every structural fact and symbol definition is linked to an immutable evidence citation tied to file path and Git revision.
- **Staleness Verification**: Detects file drift and revision changes, preventing AI agents from reasoning on outdated or modified code.
- **Honest Language Disclosure**: Distinguishes `full_ast`, `partial_static`, and `unsupported` language capabilities; prevents false certainty.

### 4. Repository Passport v2 (`repodna passport`)
- Portable, deterministic architectural identity manifest (`.repodna/passport.json`).
- Schema v2.0.0 adds structural entrypoints, cross-module dependency links, verified findings, and strict privacy guards.
- Fully backward-compatible with v1.0.0 manifests.

### 5. Intelligence Workstation UI
- Dedicated **Intelligence Workstation** tab with 4 live interactive sub-workspaces:
  - **Smart Code Explorer**: Natural language and symbol search with instant AST result previews.
  - **Symbol Relationships**: Interactive call graph, caller/callee inspection, and blast radius viewer.
  - **Evidence Ledger**: Cryptographic citation inspector with live staleness verification.
  - **Agent Context Generator**: Preset token budgeting (500 tokens, 2000 tokens, and minimal contract mode).
- Full bilingual localization (English & Türkçe) and responsive viewports (Desktop, Tablet, Mobile).

### 6. Extended MCP Architecture Suite (17 Tools Total)
The official Model Context Protocol (MCP) server expands to 17 tools:
- Architecture Core: `repodna_repository_overview`, `repodna_architecture_map`, `repodna_find_modules`, `repodna_module_dependencies`, `repodna_module_findings`, `repodna_architecture_diff`, `repodna_change_impact`, `repodna_analysis_coverage`.
- Governance: `repodna_get_passport`, `repodna_get_contract`, `repodna_check_contract`, `repodna_pr_guardian`.
- Repository Brain: `repodna_search_code`, `repodna_find_symbol`, `repodna_trace_symbol`, `repodna_get_evidence`, `repodna_build_context`.

---

## Benchmark Metrics & Evaluation Integrity

RepoDNA v0.5.0 has been rigorously benchmarked against independent real-world production codebases without executing untrusted repository code:

| Metric | `psf/requests` (Python) | `colinhacks/zod` (TypeScript) |
| :--- | :--- | :--- |
| **Commit SHA** | `3c7baaa` | `19c40d2` |
| **License** | Apache-2.0 | MIT |
| **Files / LOC** | 123 / 14,660 | 641 / 124,857 |
| **AST Coverage** | 100.0% | 100.0% |
| **Indexed Symbols** | 942 | 3,696 |
| **Total References** | 3,262 | 55,287 |
| **Verified References** | 679 | 2,178 |
| **Indexing Time** | **1.056 s** | **198.38 s** |
| **Memory Footprint (RSS)**| 52.39 MB | 152.04 MB |
| **Search Latency P50** | **6.87 ms** | **66.29 ms** |
| **Evidence Citations** | 942 fresh | 3,696 fresh |
| **Passport v2 Status** | Valid (0 leaks) | Valid (0 leaks) |
| **Context Budget Compliance**| 489 / 500 tokens | 479 / 500 tokens |

### Known Limitations & Performance Boundaries
- **Large Repositories & Cold First-Run**: Cold end-to-end indexing of `colinhacks/zod` (641 files, 124,857 LOC, 55,287 cross-references) completes in **3.19 s** in v0.8.0 (down from `42.80 s` in v0.7.0 and `198.38 s` in v0.5.0), and warm cached re-scans complete in **1.18 s**. See [`docs/performance/BENCHMARKS.md`](./docs/performance/BENCHMARKS.md) and [`docs/performance/ARCHITECTURE.md`](./docs/performance/ARCHITECTURE.md) for full methodology and multi-repository metrics.
- **Dynamic Invocations**: Reflective, dynamic `eval()`, or computed calls remain classified as `UNRESOLVED` so static uncertainty is always disclosed explicitly.
- **Static Analysis Only**: RepoDNA does not run package managers, scripts, or build steps.

---

---

## Precision Engineering Workstation

The current workspace adds resizable Explorer and Inspector panels, a canvas focus mode,
persistent panel widths and graph preferences, package coverage summaries, and a command
palette with recent commands. Mobile and tablet use Files / Canvas / Inspector navigation.

Use **Ctrl/Cmd+K** for commands, **/** for file search, **Alt+F** for canvas focus,
**Alt+I** for the inspector, and **Escape** to leave focus or a dialog. Panel separators
support dragging, arrow keys, Home and End. Select a node and use **Zoom to selection**
for readable detail; **Fit & Reset** restores the deterministic overview.

[Design audit, before/after captures, validation and performance evidence](docs/design/DELIVERY.md).
RepoDNA Workstation version: **v0.4.0**.

---

## Architecture Guardian & Governance (v0.4.0 Feature Suite)

RepoDNA v0.4.0 introduces continuous architectural governance and safety gates for pull requests and CI/CD pipelines:
- **PR Architecture Guardian (`repodna guardian`):** Assesses branch architectural drift across commits. Isolates newly introduced cycles from pre-existing ones, flags contract regressions, and issues clear safety verdicts (`PASS`, `WARNING`, `FAIL`, `INCONCLUSIVE`).
- **Architecture Contract Engine (`repodna contract`):** Enforces declarative module dependency boundary rules (`.repodna/architecture.yml`) with support for POSIX pattern matching, severities, baselines, and `advisory` vs `enforce` modes.
- **Repository Passport (`repodna passport`):** Generates portable, deterministic architectural manifests (`.repodna/passport.json`) providing verifiable structural facts (hubs, boundaries, AST coverage) for AI coding agents.
- **Extended MCP Architecture Suite (12 Tools):** Adds `repodna_get_passport`, `repodna_get_contract`, `repodna_check_contract`, and `repodna_pr_guardian` to the official MCP SDK server.
- **Precision Workstation UI:** Native Guardian Overview, Contract Inspector, and Passport Viewer tabs with bilingual (TR/EN) support.
- **GitHub Actions Integration:** Production workflow template for automated PR architecture gating with zero host privilege escalation.

### Architectural Verdict vs CI Exit Code

RepoDNA explicitly decouples **engineering architecture verdict** from **CI process exit code**:
- **Verdict (`PASS`, `WARNING`, `FAIL`, `INCONCLUSIVE`):** Reflects objective mathematical facts. A newly introduced circular dependency or an unsuppressed contract violation always receives a `FAIL` verdict.
- **CI Gating Modes:**
  - **Advisory Mode (`--mode advisory` — Default):** Informs developers of architectural regressions and risk factors in the PR Step Summary without failing the build (`exit 0`). Ensures non-blocking adoption for existing codebases.
  - **Enforce Mode (`--mode enforce`):** Blocks CI pipelines (`exit 1`) when verified high-severity contract errors or new circular dependency cycles are introduced. Inconclusive coverage drops return exit code `2`.

---

## AI-Native Repository Intelligence (v0.3.0 Feature Suite)

RepoDNA transforms from a human workstation dashboard into an evidence-based repository intelligence infrastructure for AI coding agents:
- **Model Context Protocol (MCP SDK v2):** Exposes 8 read-only architectural tools over stdio (`python -m repodna.mcp`).
- **One-Command Agent Setup:** Connects seamlessly with Google Antigravity (`repodna setup --agent antigravity`) and OpenAI Codex (`repodna setup --agent codex`).
- **Environment Doctor:** Two-tier diagnostic motor (`repodna doctor`) testing core parsers and validating live MCP connection handshakes.
- **Git Architecture Diff:** Compare commits for architectural drift, cycle regressions, and score deltas (`repodna diff HEAD~1 HEAD`).
- **Token-Budgeted Context:** Calibrated context builder (`repodna context --mode compact|focused|deep`) providing a -99.6% synthetic architectural context reduction.

## System Architecture

```mermaid
flowchart LR
  subgraph Inputs["Target Sources (Explicit Consent)"]
    LocalDir["Local Directory Path"]
    GitHubURL["Public HTTPS GitHub URL"]
    DemoPreset["Labeled Demo Dataset"]
  end

  subgraph Security["Security & Guardrail Layer"]
    Validator["SSRF & URL Validator\nPath Traversal & Symlink Guard\nFile Size / Count / Timeout Limits"]
    TempClone["Isolated Temp Git Clone\ncore.hooksPath=empty\ncore.symlinks=false"]
  end

  subgraph CoreEngine["UI-Independent Core Engine (repodna)"]
    Parsers["Tree-sitter & AST Parsers\nPython, TS/TSX, JS/JSX, Go, Rust\n+ Static C/C++/Java/C#"]
    Resolver["Internal Module & Package\nImport Resolver"]
    GraphEngine["Tarjan SCC & Cycle Engine\nFan-In (Ca), Fan-Out (Ce), Instability (I)"]
    GitAnalyzer["Git History & Churn Hotspot\nBus-Factor Analyzer"]
    RulesEngine["Explainable Rule-Based\nArchitecture Health Rubric"]
    Exporters["Deterministic Exporters\nJSON & Standalone HTML"]
  end

  subgraph Interfaces["Consumer Interfaces"]
    CLI["Standalone Python CLI\nrepodna analyze"]
    FastAPI["FastAPI Backend Server\nSync & Async Progress/Cancel API"]
    WebUI["React 19 + TypeScript + React Flow\n3-Pane Architecture Studio"]
  end

  LocalDir --> Validator
  GitHubURL --> Validator --> TempClone
  DemoPreset --> CoreEngine
  Validator --> CoreEngine
  TempClone --> CoreEngine
  Parsers --> Resolver --> GraphEngine --> RulesEngine --> Exporters
  GitAnalyzer --> RulesEngine
  CoreEngine --> CLI
  CoreEngine --> FastAPI --> WebUI
```

### Module Structure

```text
RepoDNA/
├── pyproject.toml                  # Python 3.12+ package, CLI entrypoint, Ruff/Mypy/Pytest config
├── README.md                       # English architecture, setup, usage, security & test documentation
├── LICENSE                         # MIT License
├── SECURITY.md                     # Threat model, SSRF/symlink/secret boundaries & vulnerability policy
├── CONTRIBUTING.md                 # Contribution guidelines & development workflow
├── CHANGELOG.md                    # Release history
├── .github/workflows/ci.yml        # GitHub Actions CI pipeline
├── backend/
│   ├── repodna/
│   │   ├── schemas/models.py       # Typed Pydantic v2 data contracts
│   │   ├── security/validators.py  # HTTPS GitHub URL allowlist, SSRF block, symlink & secret guards
│   │   ├── storage/workspace.py    # Hardened temporary Git clone & automatic cleanup
│   │   ├── parsers/                # Tree-sitter AST & static import/symbol extractors + path resolver
│   │   ├── graph/engine.py         # Tarjan SCC, elementary cycle finder, Fan-In/Out & Instability (I)
│   │   ├── git_insights/analyzer.py# Read-only Git commit history, bus-factor & churn hotspot calculator
│   │   ├── rules/health.py         # Explainable rule-based Architecture Health engine
│   │   ├── reports/exporter.py     # Deterministic JSON & standalone self-contained HTML report generator
│   │   ├── core/analyzer.py        # Orchestrator with progress callbacks, cancellation & timeouts
│   │   ├── api/app.py              # FastAPI server (sync scan, async jobs, cancel, exports, safe browse)
│   │   └── cli/main.py             # Standalone Python CLI scanner
│   └── tests/                      # Pytest unit, security, graph, CLI & FastAPI integration suite
└── frontend/
    ├── src/
    │   ├── api/client.ts           # Typed API client
    │   ├── types/repodna.ts        # TypeScript domain models
    │   ├── utils/graphLayout.ts    # Deterministic Layered, Cluster & Radial graph layouts + filters
    │   ├── components/             # 3-Pane Studio (HeaderBar, SummaryStrip, ExplorerSidebar,
    │   │                           # DependencyGraph, InspectorPanel, HealthReportView, FolderBrowserDialog)
    │   └── __tests__/              # Vitest component & layout unit tests
    └── e2e/repodna.spec.ts         # Playwright real-browser end-to-end verification suite
```

---

## Key Features

1. **Explicit Consent Local Scanning & Hardened GitHub Cloning**:
   - Never scans local directories automatically in the background; local scans begin only when explicitly triggered by the user.
   - Clones public `https://github.com/<owner>/<repo>` repositories into disposable temporary directories with Git hooks (`core.hooksPath`) and symbolic links (`core.symlinks=false`) disabled. Source code is **never** executed.
2. **Multi-Language Tree-sitter AST & Static Import Resolution**:
   - **Full AST Support (`full_ast`)**: Python (`.py`), TypeScript (`.ts`, `.tsx`), JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`), Go (`.go`), and Rust (`.rs`).
   - **Partial Static Support (`partial_static`)**: C/C++ (`.c`, `.h`, `.cpp`, `.hpp`), Java (`.java`), Kotlin (`.kt`), and C# (`.cs`). Reported separately under `partial_static_languages_detected` (`static using/include scan only; no AST symbol or namespace-to-file graph resolution`) and excluded from `ARCH-005` orphan deductions.
   - **Full Transparency (`unsupported`)**: Files in other languages (`.rb`, `.php`, `.swift`, `.sql`, `.yaml`, `.md`, etc.) are counted in LOC and language distribution and explicitly listed under **Unsupported Languages** in the Transparency Report. Dynamic imports (`__import__`, `import(expr)`) and unresolved relative paths are explicitly reported with line numbers.
3. **Explainable, Rule-Based Architecture Health Rubric**:
   - Deterministic, evidence-backed scoring with no LLM guesswork. For repositories with sufficient `full_ast` dependency coverage ($\ge 50\%$ of total LOC), the rubric starts at `100.0` points (`status="evaluated"`) and reports an explicit `confidence` level (`high` when $\ge 80\%$ AST LOC, `medium` when $50\%\text{–}79.9\%$ AST LOC) separated by both **LOC coverage** (`ast_loc_coverage_pct`) and **file coverage** (`ast_file_coverage_pct`).
   - When `full_ast` coverage is below $50\%$ of total LOC (e.g., `partial_static` C#/Java/C++ dominant repositories where AST namespace-to-file graph edges are not constructed), RepoDNA sets `dependency_graph_evaluated=false`, `status="insufficient_dependency_coverage"`, `overall_score=null`, `grade="N/A"`, and `confidence="low"` (`Not evaluated — Insufficient dependency coverage`), marking graph-dependent rules (`ARCH-001`, `ARCH-002`, `ARCH-003`, `ARCH-005`) as `Not evaluated` under `unverified_rules` while still evaluating complexity (`ARCH-004`), directory depth (`ARCH-006`), and secret hygiene (`SEC-001`). For empty repositories (`0` files), RepoDNA reports `status="insufficient_data"`.
   - Evaluates deterministic engineering rules with explicit mathematical formulas, thresholds, evidence, and remediation:
     - `ARCH-001`: **Circular Dependency Violations (ADP)** — Tarjan SCC (`scc_count`) & Johnson blocked-set elementary cycle enumeration (`cycle_count`, bounded by `max_cycles=25` per SCC, `max_total_cycles=100`, `25,000` operations, and `0.75s` timeout per SCC with `cycles_truncated` disclosure). `deduction = min(30.0, 6.0 * cycle_count + 1.2 * nodes_in_cycles)`.
     - `ARCH-002`: **Excessive Efferent Coupling (High Fan-Out)** — Flags modules importing $\ge 8$ internal modules. `deduction = min(15.0, sum((fan_out - 7) * 1.5))`.
     - `ARCH-003`: **Stable Dependencies Principle (SDP) Inversion** — Flags stable modules ($I \le 0.35$, `fan_in >= 2`) depending on volatile modules ($I \ge 0.70$, $\Delta I \ge 0.40$). `deduction = min(15.0, 3.0 * sdp_violation_edges)`.
     - `ARCH-004`: **Oversized Modules / God File Risk** — Flags code modules exceeding `450` non-comment LOC. `deduction = min(15.0, max(2.0, sum((lines_code - 450) / 100 * 2.0)))`.
     - `ARCH-005`: **Isolated / Orphaned Modules** — Flags non-entrypoint modules with zero internal graph edges when $\ge 3$ orphans or $> 25\%$ of code files. `deduction = min(10.0, 1.5 * orphan_files_count)`.
     - `ARCH-006`: **Excessive Directory Hierarchy Depth** — Flags paths nested $\ge 6$ levels deep. `deduction = min(5.0, max(1.0, 0.5 * files_with_depth_ge_6))`.
     - `SEC-001`: **Potential Secret or Sensitive File Exposure** — Flags committed `.env` / private key files or high-confidence token patterns (with values redacted). `deduction = min(20.0, 7.5 * files_with_secret_warnings)`.
4. **Interactive 3-Pane Architecture Studio**:
   - **Left (Repository Explorer)**: Search by file path or AST symbol name, filter by language or AST support level, and toggle quick filters for **In Cycle**, **Hubs**, and **Orphans**.
   - **Center (Interactive Dependency Graph)**: Powered by `@xyflow/react` with **Layered Hierarchy**, **Directory Clusters**, and **Radial Ring** layouts, **Zoom/Pan/FitView**, **MiniMap**, **1-Hop Neighborhood Focus**, and **Circular Dependency Highlighting**.
   - **Right (Module Deep Inspector)**: Inspect per-file LOC, Fan-In ($C_a$), Fan-Out ($C_e$), Instability ($I$), participating Circular Dependency chains, clickable internal imports & dependents, external packages, unresolved/dynamic imports, AST symbols, Git churn, and triggered health rules.
5. **JSON & Standalone HTML Export**:
   - Export complete machine-readable JSON or a self-contained, dark/light-aware HTML executive architecture report from either the Web UI or the CLI.

---

## Installation & Quick Start

### 0. Windows Quick-Start (Zero Friction)

For Windows users, launch RepoDNA with a single click:
- Double-click `start-repodna.bat`, or
- Run in PowerShell: `.\start-repodna.ps1`

The quick launcher validates Python/Node.js dependencies, starts the FastAPI daemon, and launches the interactive workstation in your default browser.

Alternatively, launch via the built-in CLI command:
```bash
repodna start --open-browser
```

### Prerequisites
- **Python**: `3.12+`
- **Node.js**: `20+` (tested with Node.js LTS)
- **Git**: Installed and available on `PATH`

### 1. Backend & Standalone CLI Setup

```bash
# Install backend package and development/test dependencies
python -m pip install -e ".[dev]"

# Verify CLI help
python -m repodna.cli.main --help
```

### 2. Frontend Setup

```bash
cd frontend
npm install
```

### 3. Running the Full-Stack Platform

Start the FastAPI backend server on port `8000`:

```bash
python -m uvicorn repodna.api.app:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the Vite development server on port `5173`:

```bash
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173` in your browser.

---

## Standalone CLI Usage

RepoDNA's core analysis engine runs independently of the web UI via `python -m repodna.cli.main`:

```bash
# Analyze a local directory (auto incremental + persistent SQLite WAL cache)
repodna analyze .
repodna analyze . --mode full --no-cache --workers 4

# Inspect or clear persistent cache & run performance diagnostics report
repodna cache stats
repodna cache clear
repodna performance report . --format json

# Architecture Refactoring Advisor recommendations
repodna advisor .
repodna advisor . --category circular_dependency_reduction --format markdown
repodna advisor . --min-severity high --format json -o advisor-report.json

# Start the full-stack workstation
repodna start --port 8000 --open-browser

# Export a deterministic JSON report
repodna analyze . --format json --output repodna-report.json

# Export a standalone, self-contained HTML report
repodna analyze . --format html --output repodna-report.html

# Architectural diff between two Git revisions
repodna diff HEAD~1 HEAD

# Architecture Time Machine commands
repodna history snapshots .
repodna history analyze <commit_sha> .
repodna history diff --base <base_sha> --head <head_sha> .
repodna history timeline . --limit 30

# Repository Brain code intelligence commands
repodna search "auth token jwt" .
repodna symbols . --name "HistoricalSnapshotEngine"
repodna evidence . --file "backend/repodna/history/engine.py"

# Generate token-budgeted architectural context for AI agents
repodna context --mode compact

# Run local Model Context Protocol (MCP) stdio server
repodna mcp

# Diagnose environment, parsers, and agent integrations
repodna doctor
```

---

## AI Agent Integration (Agent Skill & MCP Server)

RepoDNA transforms from a human-facing workstation into an **AI-Native Repository Intelligence Platform**. AI coding agents (such as Google Antigravity, Claude Code, and OpenAI Codex) can query architectural boundaries, trace coupling, evaluate change impact, and check for architectural regressions with minimal token consumption.

### 1. One-Command Setup

Install the RepoDNA Skill and configure MCP for your agent automatically:

```bash
# Automatically detect installed agents and configure them
repodna setup --agent auto

# Or configure a specific agent
repodna setup --agent antigravity
repodna setup --agent claude
repodna setup --agent codex

# Preview planned changes without modifying any files
repodna setup --dry-run

# Verify integration status
repodna setup --verify

# Safely uninstall RepoDNA from agent configurations
repodna setup --uninstall
```

### 2. Manual Agent Skill Installation

RepoDNA adheres strictly to the open [Agent Skills Specification](https://agentskills.io/specification).
To install manually, copy the `integrations/agent-skills/repodna` directory into your agent's skill path:

- **Google Antigravity / Universal Skills:**
  ```bash
  mkdir -p .agents/skills/
  cp -r integrations/agent-skills/repodna .agents/skills/repodna
  ```
- **Claude Code:**
  ```bash
  mkdir -p .claude/skills/
  cp -r integrations/agent-skills/repodna .claude/skills/repodna
  ```
- **OpenAI Codex:**
  ```bash
  mkdir -p .codex/skills/
  cp -r integrations/agent-skills/repodna .codex/skills/repodna
  ```

### 3. Model Context Protocol (MCP) Setup

Add RepoDNA's local stdio server to your agent's MCP configuration (with optional `--allowed-root` to constrain workspace access boundaries):

- **Google Antigravity (`.agents/mcp_config.json` or `~/.gemini/config/mcp_config.json`):**
  ```json
  {
    "mcpServers": {
      "repodna": {
        "command": "python",
        "args": ["-m", "repodna.mcp", "--allowed-root", "."]
      }
    }
  }
  ```
- **OpenAI Codex (`.codex/config.toml` or `~/.codex/config.toml`):**
  ```toml
  [mcp_servers.repodna]
  command = "python"
  args = ["-m", "repodna.mcp", "--allowed-root", "."]
  cwd = "."
  ```
- **Claude Desktop / Claude Code (`claude_desktop_config.json` / `.mcp.json`):**
  ```json
  {
    "mcpServers": {
      "repodna": {
        "command": "python",
        "args": ["-m", "repodna.mcp", "--allowed-root", "."]
      }
    }
  }
  ```

### 4. Available MCP Tools (23 Tools Total)

#### Architecture Core (8 Tools)
| Tool Name | Parameters | Purpose |
| :--- | :--- | :--- |
| `repodna_repository_overview` | `target` | Returns executive health grade, AST coverage, and key architectural hubs. |
| `repodna_architecture_map` | `target`, `level`, `limit` | Provides package clusters and inter-cluster dependency relationships. |
| `repodna_find_modules` | `target`, `query`, `limit` | Discovers files matching keywords, symbol names, or hub status. |
| `repodna_module_dependencies` | `target`, `file_path`, `depth` | Traces incoming and outgoing internal dependency links. |
| `repodna_module_findings` | `target`, `file_path`, `rule_id` | Details architectural violations (cycles, high fan-out) and remediation. |
| `repodna_architecture_diff` | `target`, `base_ref`, `head_ref` | Compares two Git revisions for new cycles, removed edges, and score delta. |
| `repodna_change_impact` | `target`, `changed_files` | Evaluates blast radius (direct & transitive dependents) before code edits. |
| `repodna_analysis_coverage` | `target` | Reports AST coverage honesty, unverified rules, and language support. |

#### Governance & Verification (4 Tools)
| Tool Name | Parameters | Purpose |
| :--- | :--- | :--- |
| `repodna_get_passport` | `target` | Retrieves portable repository architecture passport (v2.0.0). |
| `repodna_get_contract` | `target` | Inspects declarative architectural boundary rules and constraints. |
| `repodna_check_contract` | `target` | Evaluates current architecture against contract rules with explainable violations. |
| `repodna_pr_guardian` | `target`, `base_ref`, `head_ref` | Evaluates pull request drift, newly introduced cycles, and merge verdict. |

#### Architecture Refactoring Advisor (1 Tool)
| Tool Name | Parameters | Purpose |
| :--- | :--- | :--- |
| `repodna_refactoring_advisor` | `target`, `category`, `min_severity`, `format`, `force` | Prescribes actionable refactoring blueprints, candidate cycle breaking edges, and decoupling steps. |

#### Repository Brain & Symbol Intelligence (5 Tools)
| Tool Name | Parameters | Purpose |
| :--- | :--- | :--- |
| `repodna_search_code` | `target`, `query`, `limit` | Multi-factor smart context retrieval with anti-hallucination comment guards. |
| `repodna_find_symbol` | `target`, `name`, `kind`, `container` | Precision AST symbol queries with container hierarchy and signatures. |
| `repodna_trace_symbol` | `target`, `symbol_name`, `file_path` | Blast radius tracer identifying callers, dependent modules, and cycle risk. |
| `repodna_get_evidence` | `target`, `evidence_id`, `verify_staleness` | Cryptographic evidence retrieval (`ev_<sha256>`) with live staleness checks. |
| `repodna_build_context` | `target`, `focus`, `token_budget`, `mode` | Token-budgeted architectural context builder for AI coding agents. |

#### Architecture Time Machine (5 Tools)
| Tool Name | Parameters | Purpose |
| :--- | :--- | :--- |
| `repodna_history_snapshots` | `target`, `limit` | Lists cached historical architecture snapshots and schema versions. |
| `repodna_history_analyze` | `target`, `commit_sha`, `use_cache` | Extracts and analyzes immutable snapshot for any past Git commit. |
| `repodna_history_diff` | `target`, `base_sha`, `head_sha` | Computes semantic evolution diff (added, removed, modified, renamed modules). |
| `repodna_history_timeline` | `target`, `commits`, `limit` | Traces chronological architectural trajectory across commit sequences. |
| `repodna_history_evidence` | `target`, `commit_sha`, `file_path`, `line_start`, `line_end` | Reads cryptographically verified historical Git blob snippet without modifying workspace. |

### 5. Troubleshooting & Diagnostics

Run the built-in diagnostic tool to check Python runtime, Tree-sitter grammars, Git binary, and agent integration:

```bash
repodna doctor
```

> **Verification Notice:** Local MCP stdio transport, Antigravity `.agents/skills` integration, and Claude/Codex JSON configuration structures were verified in automated tests. Third-party GUI-specific auto-discovery depends on the host agent's version.

---

## Limitations & Transparency

- **Static Analysis Scope**: Dynamic runtime reflection, metaprogramming (`eval`, dynamic `importlib.import_module(var)`), or dependency injection containers wired via external XML/YAML files cannot be statically linked to a target file. RepoDNA explicitly records dynamic import calls under `unresolved_imports` with `reason="dynamic_import"` so they are never silently hidden.
- **Git Churn & Bus-Factor Estimation Boundaries**:
  - **Window**: Inspects up to `max_commits=200` recent commits via read-only `git log -n 200 --date=short --pretty=format:COMMIT%x1f%h%x1f%an%x1f%ad%x1f%s --name-only` with `-c core.quotepath=false`.
  - **Hotspot Churn Risk Formula**: $\text{ChurnRisk} = \text{commits} \times \log_2(\max(\text{LOC}, 10))$, ranking the top 12 frequently modified high-LOC modules.
  - **Bus-Factor Heuristic**: Counts the minimum number of top contributors required to account for $\ge 60\%$ of scanned commits. Note that this is a commit-count heuristic over the recent commit window (`--depth 50` on remote shallow clones) and does not weight line-level blame ownership or historical author email aliases unless `.mailmap` is configured.
- **GitHub Host Scope**: By design, remote cloning initially supports only canonical `https://github.com/<owner>/<repo>` URLs over port 443 to prevent SSRF against internal networks or unverified Git servers.
- **Large Monorepo Guardrails**: Default scan limits (`max_files=2500`, `max_file_size_bytes=1MB`, `max_total_size_bytes=100MB`, `timeout_seconds=60s`) protect workstation memory and CPU. These limits are user-configurable in both the UI (**Guardrails** dialog) and CLI (`--max-files`, `--max-file-size`, `--timeout`), and any truncation is prominently reported in `transparency.truncated_by_limits`.
- **Incremental Cache & Hash Verification**: Analyses are cached in-memory keyed by git revision and repository fingerprint. For repositories containing up to 300 files, direct Blake2b content hashing is enforced across all files, preventing cache desynchronization even if file timestamps (`mtime_ns`) and sizes remain identical. For larger repositories, fast incremental stat caching `(size, mtime_ns)` is utilized; callers can supply `force=True` on any MCP tool to bypass cache unconditionally.
- **Local-First Access Boundary Guard**: The MCP server operates under a strict read-only boundary. Only directories within explicitly authorized `--allowed-root` paths (or validated non-root project working directories) may be accessed. Queries targeting paths outside authorized boundaries or invocations from system root / user home without explicit flags trigger a `ROOT_VIOLATION` security error.

---

## Performance Benchmarks

Measured on **Windows 11 (Python 3.12.10, Tree-sitter 0.25.2, Microsoft Edge Headless via Playwright)** across deterministic multi-language fixture repositories (Python, TypeScript, Go, Rust) using median of 3 warmed-up runs (`tracemalloc` peak memory measured in a dedicated pass):

| Repository Tier | Files & Edges | Scan Duration (Before → After) | Parse Duration (Before → After) | Graph Construction | Peak Memory (`tracemalloc`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Small** | 30 files, 33 edges | `27.24 ms` → **`20.08 ms`** | `12.30 ms` → **`10.48 ms`** | `0.89 ms` | `1.16 MB` |
| **Medium** | 180 files, 239 edges | `160.24 ms` → **`116.02 ms`** | `76.50 ms` → **`65.69 ms`** | `4.54 ms` | `1.96 MB` |
| **Large** | 600 files, 816 edges | `512.43 ms` → **`458.09 ms`** | `247.78 ms` → **`251.10 ms`** | `19.50 ms` | `5.94 MB` |
| **Adversarial Cyclic Mesh** | 16 files, 80 bidirectional edges (`1` SCC, `25` capped cycles, `cycles_truncated=True`) | **`39.52 ms`** | — | Bounded by `max_cycles=25` / `25k` ops | `1.09 MB` (Cancel latency: `1.63 ms`) |

- **Browser UI Responsiveness (Live 60-file Repository)**:
  - Initial Application Render: `294 ms`
  - Module Selection & Inspector Update Latency: `40 ms`
  - Directory Package Collapse (`60 modules` → `23 package clusters`): `486 ms` (including `fitView` layout transition)

---

## Roadmap

- **`v0.2.0`**: Full Tree-sitter AST import & package resolution for Java, Kotlin, C#, and Ruby (`Gemfile` / `require_relative`).
- **`v0.3.0`**: Call-graph symbol-level edge resolution and SARIF export for GitHub Code Scanning integration.
- **`v0.4.0`**: Web Worker off-thread force-directed layout for 5,000+ node monorepos and diff-mode architecture comparison between two Git refs.

---

## Testing, Linting & Verification Commands

### Backend Verification

```bash
# Run pytest unit, integration, differential & security suite
python -m pytest -v

# Run Ruff linter
python -m ruff check backend

# Run Mypy static type checker
python -m mypy backend
```

### Frontend Verification

```bash
cd frontend

# Run TypeScript compiler typecheck
npm run typecheck

# Run ESLint
npm run lint

# Run Vitest unit tests
npm test

# Build production bundle
npm run build
```

### End-to-End Browser Verification (Playwright)

```bash
cd frontend
npx playwright test
```

---

## License

Released under the [MIT License](./LICENSE).
