# RepoDNA v0.10.0 — Release Gate Checklist

| Gate | Requirement | Status | Evidence |
| :--- | :--- | :---: | :--- |
| G1 | Multilingual Tree-sitter AST (C#, Java, C, C++) + safe project metadata | PASS | `test_multilang_ast_and_capabilities.py` (4/4), 11-repo benchmarks |
| G2 | Complexity, Duplicates, Unused Candidates, Test Mapping, Security Signals, Rules, Debt, Impact, SARIF 2.1.0 | PASS | `test_quality_engines_and_security.py` (5/5), `test_quality_differential_api_cli_mcp.py` (4/4) |
| G3 | Full Backend Regression Suite + Ruff + Mypy | PASS | `319 passed, 1 skipped`, `ruff=0`, `mypy=0` (150 files) |
| G4 | Frontend Typecheck + ESLint + Vitest + Vite Production Build | PASS | `typecheck=0`, `eslint=0`, `48/48` Vitest, `vite build=0` |
| G5 | Real-Browser Playwright E2E (Chromium + Edge), Axe WCAG 2.2 AA, 5 Viewports, TR/EN | PASS | `2/2` passed, 0 Axe violations, 6 screenshots visually inspected |
| G6 | 11-Repository OSS Benchmarks (Cold vs Warm Cache, Bounded RSS) | PASS | `v010_intelligence_benchmarks.json`, 11/11 warm cache hit, 322.78 MB peak RSS |
| G7 | Independent 25-Question Self-Review & Complete `docs/intelligence/` | PASS | `VALIDATION.md` (25/25 audited) |
| G8 | Isolated Clean-Install Packaging Verification (Wheel + Sdist) | PENDING (Next Step) | To be verified in two isolated Python 3.12 venvs |
| G9 | 3-OS GitHub Actions CI Green on PR HEAD & Merged `main` HEAD | PENDING (Next Step) | 6/6 CI jobs (`backend`, `frontend`, `e2e`, `ubuntu`, `windows`, `macos`) |
| G10 | Annotated Tag `v0.10.0` & GitHub Release with SHA-256 Digests | PENDING (Next Step) | Final release publication |
