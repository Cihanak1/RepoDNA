# RepoDNA v0.9.0 — Release Gate Verification (`RELEASE-GATE.md`)

**Target Release**: `v0.9.0 — Live Architecture Engine`  
**Verified Baseline**: `main @ e14c0b703d90d46cd1ae8ecb0d47375da3f96920` (`v0.8.0`, 128 commits)  
**Branch**: `feat/v0.9-live-architecture`  
**Gate Verdict**: **READY FOR PR, CI MATRIX & v0.9.0 RELEASE**

---

| # | Release Gate | Verification Evidence | Status |
| :--- | :--- | :--- | :--- |
| 1 | **Single Target Version (`0.9.0`) & Metadata Parity** | `pyproject.toml`, `backend/repodna/__init__.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/version.ts`, `start-repodna.ps1`, `start-repodna.bat`, `CHANGELOG.md` all aligned at `0.9.0`. | **PASS** |
| 2 | **Backend Test Suite (Zero Regressions)** | `pytest -q backend/tests`: **306 passed, 1 skipped** (0 failed; +21 live tests over `285 passed, 1 skipped` baseline). | **PASS** |
| 3 | **Backend Lint & Static Types** | `ruff check backend`: 0 errors; `mypy backend`: 0 issues across 131 source files. | **PASS** |
| 4 | **Frontend Typecheck, Lint, Unit Tests & Production Build** | `npm run typecheck`: 0 errors; `npm run lint --max-warnings 0`: 0 warnings; Vitest: **8 files / 46 passed**; `vite build`: succeeded. | **PASS** |
| 5 | **Differential Semantic Equivalence** | `backend/tests/test_live_differential.py`: Live incremental snapshots match clean cold `--no-cache` analysis across initial, edit, cycle add, cycle fix, and deletion states. | **PASS** |
| 6 | **Adversarial Concurrency & Lifecycle Safety** | `test_live_integration_and_concurrency.py`: Superseded mid-analysis rejection, pause/resume reconciliation, queue overflow recovery, workspace deletion & Windows handle release, slow subscriber isolation, and WAL corruption quarantine all verified. | **PASS** |
| 7 | **Security Boundaries (Local-First, Loopback-Only, Opt-In, Zero-Execution)** | DNS rebinding (`403 FORBIDDEN_HOST`), untrusted Origin CSRF (`403 FORBIDDEN_ORIGIN`), tightened loopback CORS, symlink/NTFS junction/traversal blocking, home-dir & remote URL watch rejection, and secret/raw-source event payload redaction verified. | **PASS** |
| 8 | **Real-Browser Playwright E2E, Axe WCAG 2.2 AA & 5 Viewports** | `frontend/e2e/live-architecture.spec.ts`: **2/2 passed** (Chromium + Edge), 0 console/page errors, 0 critical/serious Axe violations, 0 horizontal overflow across `1920`, `1440`, `1366`, `768`, `390` + TR/EN; existing 4 Playwright suites **5/5 passed**. | **PASS** |
| 9 | **7-Repository Live Latency & Burst Benchmarks** | `benchmarks/results/v09_live_benchmarks.json`: All 6 small/medium repos P95 `738–915 ms` (`<= 1,500 ms` target); `colinhacks/zod` (632 files / 124k LOC) P95 `1,727 ms` (`<= 3,000 ms` target); 100/500-file bursts converge cleanly. | **PASS** |
| 10 | **5-Minute Native Idle & 30-Minute Soak Stability** | `v09_live_idle_5m.json`: `0.1094%` single-core CPU (`<= 1.0%` target), `+0.07 MB` RSS, 0 thread/handle leaks. `v09_live_soak_30m.json`: 60/60 edits converged (`0` failures), `0.83%` avg CPU, `+2.67 MB` RSS plateau, `1 -> 3 -> 1` threads. | **PASS** |
| 11 | **Clean-Install Packaging Verification (`wheel` + `sdist`)** | Built cleanly with `python -m build` (0 warnings, `tests/` excluded from wheel). Verified in two separate isolated Python 3.12 virtualenvs outside the workspace (`repodna 0.9.0`, `watchfiles 1.3.0`, 27 MCP tools, `doctor`, `analyze`, `cache stats`, `watch --format jsonl`). | **PASS** |
| 12 | **Independent 20-Point Self-Review** | All 20 questions audited in `docs/live/VALIDATION.md`; 3 real findings resolved (`80432a7`, `f5237f6`) with regression tests. | **PASS** |
| 13 | **Documentation & Agent Skill Parity** | `docs/live/{BASELINE,RESEARCH,ARCHITECTURE,EVENT-PROTOCOL,SESSION-LIFECYCLE,FRESHNESS,SECURITY,FAILURE-MODES,BENCHMARKS,VALIDATION,RELEASE-GATE}.md`, `ADR-004`, `README.md`, `CHANGELOG.md`, and all 3 `SKILL.md` copies synchronized. | **PASS** |
| 14 | **CI Cross-Platform Matrix (Ubuntu / Windows / macOS)** | Verified on GitHub Actions PR HEAD prior to standard merge and `v0.9.0` tagging. | **PENDING CI RUN** |
