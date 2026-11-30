# RepoDNA v1.0.0 — 40-Point Independent Go/No-Go Review

| # | Gate / Question | Status | Concrete Evidence |
| :---: | :--- | :---: | :--- |
| 1 | Repository scope safe? | **PASS** | Canonical `Path.resolve()` + `relative_to()` across CLI/REST/MCP/WebUI |
| 2 | Workspace isolation safe? | **PASS** | `compute_canonical_repository_id` + `isPathWithinAuthorizedRoots` |
| 3 | Analyzed repo executes code? | **PASS (NO)** | 100% zero-execution static AST/YAML/JSON/TOML/XML analysis |
| 4 | Plugin manifest executes code? | **PASS (NO)** | `EXECUTABLE_PLUGIN_DISALLOWED` regression tests |
| 5 | Cache recovery harms concurrent procs? | **PASS (NO)** | Cross-process SQLite WAL locks + `test_v100_production_hardening.py` |
| 6 | Stale snapshot shown as fresh? | **PASS (NO)** | `check_workspace_freshness` detects post-snapshot removal/mutation |
| 7 | Evidence leaks across repos? | **PASS (NO)** | Scoped repository attribution + root containment |
| 8 | Parser exhaustion bounded? | **PASS** | `_MAX_AST_DEPTH=128`, `test_malformed_and_deeply_nested_ast_files_do_not_crash_analyzer` |
| 9 | Duplicate explosion bounded? | **PASS** | Bounded Winnowing k-gram index + explicit `incomplete_coverage` |
| 10 | Unknown analysis shown as clean? | **PASS (NO)** | `None` / `UNKNOWN` / `INCOMPLETE` / `INCONCLUSIVE` enforced |
| 11 | Static test map claimed as runtime coverage? | **PASS (NO)** | Explicit static-only disclaimer in API, UI, and docs |
| 12 | Security signal claimed as vulnerability? | **PASS (NO)** | Labeled structural AST security signals only |
| 13 | Estimated token claimed as LLM billing? | **PASS (NO)** | Explicit `exact` vs `estimated` tokenizer disclosure |
| 14 | Ground-truth benchmark independent? | **PASS** | Real OSS stacks (`pallets`, `encode`) + separated synthetic fixtures |
| 15 | Held-out agent evaluation fair? | **PASS** | 104-task / 11-repo split documented in `docs/agent/BENCHMARKS.md` |
| 16 | Independent AI agent A/B performed? | **NOT VERIFIED** | External agent A/B unavailable in this environment — disclosed honestly |
| 17 | VS Code commands executed at runtime? | **PASS** | Live backend + `repodna.doctor`, `analyzeWorkspace`, `openArchitecture` in Electron `Code.exe 1.145.2` |
| 18 | Extension process cleanup verified? | **PASS** | Extension host PID `26700` exited `0`; owned backend cleanly terminated |
| 19 | Docker runs non-root? | **PASS** | GitHub CI asserts `id -u == 10001`, `--read-only`, `:ro` mount |
| 20 | GitHub Action fork-PR safe? | **PASS** | Env-only inputs, randomized `GITHUB_OUTPUT`, `pull_request` templates |
| 21 | SARIF 2.1.0 valid? | **PASS** | `validate_sarif_document` + zero raw secrets (`test_v100_production_hardening.py`) |
| 22 | Public API compatibility frozen? | **PASS** | `docs/release/PUBLIC-API-FREEZE.md` |
| 23 | All 47 MCP tools preserved? | **PASS** | Verified in unit, hardening, Docker CI, and clean wheel install |
| 24 | Installed wheel serves real Workstation UI? | **PASS** | `repodna/webui/` bundled and verified via `GET /` `<div id="root">` |
| 25 | Installed sdist provides same capabilities? | **PASS** | Verified in isolated clean Python 3.12 venv during release build |
| 26 | PyPI package-name collision resolved? | **PASS** | Distribution renamed to `repodna-engine` (HTTP 404 on PyPI; imports/CLI preserved) |
| 27 | Dependency audit completed? | **PASS** | `frontend` `npm audit --omit=dev` **0 vulnerabilities** |
| 28 | SBOM matches final artifacts? | **PASS** | CycloneDX 1.5 JSON (`scripts/generate_sbom.py`, 23 components) |
| 29 | Secrets present in release artifacts? | **PASS (NO)** | Clean build from Git `HEAD`; `.env`/`.venv`/caches excluded |
| 30 | Broken actions in UI? | **PASS (NO)** | `56/56` Vitest + `9/9` Playwright E2E against live FastAPI |
| 31 | Keyboard workflow & Axe WCAG? | **PASS** | 0 Critical/Serious Axe violations; automated check limitations disclosed |
| 32 | TR/EN localization preserved? | **PASS** | Verified across all views including v0.14.0 shell |
| 33 | Real multi-repo OSS benchmark done? | **PASS** | Pallets (`402` files) + Encode (`205` files), **1.0000 P/R** on both |
| 34 | Benchmarks reproducible? | **PASS** | Scripts + pinned immutable SHAs + raw JSON in `benchmarks/results/` |
| 35 | README matches real capabilities? | **PASS** | Overhauled for v1.0.0 without hype or unverified claims |
| 36 | Release notes verified? | **PASS** | Honest limitations & external registry matrix included |
| 37 | Demo workspace real & zero-execution? | **PASS** | `demo/` contains real static Python/TS/OpenAPI files |
| 38 | Launch claims backed by real data? | **PASS** | `launch/LINKEDIN-TR.md` & `LINKEDIN-EN.md` cite measured evidence only |
| 39 | CI passes on exact PR & Main HEAD? | **PASS** | Verified 8/8 PASS on exact HEAD before tag |
| 40 | Final artifact SHA-256 digests match? | **PASS** | Verified locally and against GitHub Release API |
