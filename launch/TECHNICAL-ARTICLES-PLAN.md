# RepoDNA — 8 Technical Articles Content Plan

Every article below is grounded in real, verified source code modules and committed benchmark artifacts in this repository. Publish across personal blog, Dev.to, Hashnode, or Medium (canonical URL pointing to your primary blog) over the 30–60 days following launch.

---

## Article 1: Designing a Zero-Execution Static Code Intelligence Engine in Python
- **Core thesis:** Why analyzing untrusted repositories must never execute target code, build scripts, or user plugins — and how RepoDNA enforces that boundary end-to-end.
- **Verified source code references:**
  - `backend/repodna/core/analyzer.py` (read-only analysis pipeline)
  - `backend/repodna/security/validators.py` & `backend/repodna/security/safe_yaml.py` (path containment, SSRF guards, safe YAML loading)
  - `backend/repodna/plugins/validator.py` & `backend/repodna/plugins/evaluator.py` (declarative zero-execution plugin evaluation)
  - `docs/release/THREAT-MODEL.md` & `SECURITY.md`
- **Target audience:** Application security engineers, DevTools builders, Python engineers.

## Article 2: Building a 9-Language Dependency Graph with Tree-sitter and Tarjan's SCC
- **Core thesis:** How to normalize import extraction across Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, and C++ without invoking compilers, and where static resolution must honestly report `INCOMPLETE`.
- **Verified source code references:**
  - `backend/repodna/parsers/treesitter_parser.py`
  - `backend/repodna/parsers/resolver.py`
  - `backend/repodna/parsers/capabilities.py`
  - `backend/repodna/rules/health.py` (cycle deductions, instability metrics)
- **Target audience:** Static analysis engineers, software architects.

## Article 3: Token-Budgeted Context Packing & Negative-Task Abstention for AI Coding Agents
- **Core thesis:** Why naive RAG dumps high-centrality hub files into agent context, how deterministic task localization + signature-first repo maps fit strict token budgets, and why abstaining on out-of-scope tasks (`86.67%` on 15 negative tasks) prevents agent drift.
- **Verified source code references:**
  - `backend/repodna/agent/localization.py`
  - `backend/repodna/agent/repo_map.py`
  - `backend/repodna/agent/token_budget.py`
  - `backend/repodna/agent/context.py` & `backend/repodna/agent/deltas.py`
  - `benchmarks/results/v101_ai_retrieval_abstention.json`
- **Target audience:** AI agent engineers, MCP developers.

## Article 4: Designing 47 Read-Only MCP Tools Without Context Bloat (Tool Profiles)
- **Core thesis:** Exposing dozens of MCP tools naively wastes prompt tokens before an agent reads a single file; how `--tool-profile minimal|architecture|code-intelligence|full` scopes capabilities cleanly.
- **Verified source code references:**
  - `backend/repodna/mcp/` (`server.py`, `workspace_tools.py`, `__main__.py`)
  - `backend/repodna/agent/preflight.py` & `backend/repodna/agent/postflight.py`
  - `docs/agent/MCP-PROTOCOL.md`
- **Target audience:** MCP server authors, Claude/Codex/Antigravity power users.

## Article 5: Incremental Caching & Content Hashing: Cutting 500-File Analysis from 1,046 ms to 261 ms
- **Core thesis:** How content-addressed AST caching, parallel parsing, and bounded watchfiles reconciliation achieve `4.02×` warm speedups and survive a 60-minute continuous soak test with `+2.92 MB` RSS growth and `0.37%` avg CPU.
- **Verified source code references:**
  - `backend/repodna/performance/cache.py`
  - `backend/repodna/performance/incremental.py`
  - `backend/repodna/performance/parallel.py`
  - `benchmarks/results/v101_large_repo_stress.json` & `benchmarks/results/v101_live_soak_60m.json`
- **Target audience:** Systems-minded Python engineers, performance engineers.

## Article 6: Honest Static Code Quality: Winnowing Clones, Bounded Complexity, and SARIF 2.1.0
- **Core thesis:** Why static quality tools lose developer trust when they overclaim — and how RepoDNA frames unused code as conservative candidates, masks secrets with `[REDACTED]`, and emits validated SARIF 2.1.0 for CI.
- **Verified source code references:**
  - `backend/repodna/quality/complexity.py`
  - `backend/repodna/quality/duplicates.py` (Winnowing Type-1/Type-2)
  - `backend/repodna/quality/unused.py`
  - `backend/repodna/quality/security_signals.py`
  - `backend/repodna/quality/sarif.py`
- **Target audience:** Engineering leads, CI/CD maintainers.

## Article 7: Multi-Repository Architecture Federation & SSRF-Safe OpenAPI Compatibility
- **Core thesis:** Tracking cross-repo dependencies and breaking OpenAPI 3.0/3.1 contract changes across services using explicit `repodna-workspace.yml` manifests — validated against real Pallets (`markupsafe`/`jinja`/`flask`) and Encode (`httpcore`/`httpx`) stacks.
- **Verified source code references:**
  - `backend/repodna/workspace/manifest.py`
  - `backend/repodna/workspace/federation.py`
  - `backend/repodna/workspace/contracts.py` & `backend/repodna/workspace/compatibility.py`
  - `backend/repodna/workspace/impact.py`
  - `benchmarks/results/v100_real_multi_repo_validation.json`
- **Target audience:** Platform engineers, microservice architects.

## Article 8: Building a CSP-Hardened, Workspace-Trust-Aware VS Code Extension for a Local Python Engine
- **Core thesis:** Engineering lessons from shipping `Cihanak1.repodna-vscode`: UTF-16 diagnostic range conversion for Unicode files, 128-bit nonce CSP Webviews, `untrustedWorkspaces: limited` enforcement, and real Electron Extension Host testing.
- **Verified source code references:**
  - `extensions/vscode/src/extension.ts`
  - `extensions/vscode/src/unicodeRange.ts`
  - `extensions/vscode/src/webview.ts`
  - `extensions/vscode/src/backend.ts`
  - `extensions/vscode/package.json`
- **Target audience:** VS Code extension authors, TypeScript/Electron developers.
