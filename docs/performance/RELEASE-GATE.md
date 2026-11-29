# RepoDNA v0.8.0 — Release Gate Checklist

| Gate Category | Criterion | Status | Evidence |
| :--- | :--- | :---: | :--- |
| **Correctness** | 100% semantic equivalence between warm/incremental and clean `--no-cache` full analysis | **PASS** | `test_differential_equivalence.py` (3 Python seeds + TS) + 49/49 benchmark mutation checks |
| **Correctness** | Deterministic JSON export remains byte-for-byte identical across cold, warm, and incremental runs | **PASS** | `test_comprehensive_scenarios.py::test_15_deterministic_export` |
| **Performance** | Verified apples-to-apples multi-repo speedup across 7 real open-source repos on identical pinned commit SHAs | **PASS** | `colinhacks/zod` 13.43× cold / 36.34× warm E2E; all 7 repos faster cold, warm, and incremental (`BENCHMARKS.md`) |
| **Cache Hygiene & Safety** | SQLite WAL v2 outside repo, strict error classification (`SQLITE_CORRUPT`/`NOTADB` only), cross-process recovery lock, physical + logical 512 MB quota, bounded streaming zlib | **PASS** | `CACHE.md`, `FAILURE-MODES.md`, `test_performance_cache.py`, `test_cache_concurrency_and_safety.py` |
| **Resilience** | Automatic recovery from corrupted SQLite DB, tampered blobs, unwritable paths, and mid-scan cancellation | **PASS** | `FAILURE-MODES.md`, `test_performance_security.py`, Benchmark Scenario J |
| **Security** | Zero untrusted code execution, zero `pickle`/unsafe deserializers, symlink & cross-repo isolation | **PASS** | `test_performance_security.py`, `SECURITY.md` |
| **Compatibility** | Backward-compatible API, CLI, JSON/HTML exports, and all 23 MCP tools with clean stdout | **PASS** | `test_performance_api_cli_mcp.py`, `test_mcp_and_skills.py` |
| **Frontend UX** | Simple/Advanced telemetry, TR/EN parity, cache management UI, large graph geometry separation, 5 viewports | **PASS** | `performance-workstation.test.tsx`, `performance.spec.ts`, 7 verified screenshots, 0 WCAG 2.2 AA violations |
| **Static Analysis** | Ruff 0 warnings, Mypy 0 errors, TypeScript 0 errors, ESLint 0 warnings, 0 cycles in RepoDNA | **PASS** | `VALIDATION.md`, `repodna analyze . --mode auto` |
| **Packaging** | Clean wheel & sdist build (`0.8.0`) + clean virtualenv CLI & 23 MCP tool smoke check | **PASS** | Verified in release preparation step |
| **CI Matrix** | GitHub Actions Backend, Frontend, Playwright Chromium E2E, and Cross-Platform Matrix (`ubuntu`, `windows`, `macos`) | **PENDING PR CI** | Verified on open PR `#` before release approval |
