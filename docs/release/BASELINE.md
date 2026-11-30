# RepoDNA v1.0.0 — Final Baseline

- **Baseline Release:** `v0.14.0 — Professional Workstation`
- **Verified Main SHA:** `0e8b6f3c5ad057e3b473c64b68ce0a096b827b5e`
- **Main Commit Count:** `264`
- **Development Branch:** `release/v1.0-production-hardening`
- **Verified Baseline Suites:**
  - Backend: `359 passed, 1 skipped`, `ruff` 0 errors, `mypy` 0 errors (`201` source files)
  - Frontend: `56 passed (56)` (`12` test files), `tsc` 0 errors, `eslint --max-warnings 0`, `npm audit --omit=dev` **0 vulnerabilities**
  - VS Code Extension: `9 passed (9)` + real Electron `Code.exe 1.145.2` activation & 12-command registration
  - MCP Server: `47` read-only tools (`42` legacy + `5` multi-repository workspace)
  - Main CI (`46443055441`): `8/8 PASS` (Backend, Frontend, Playwright E2E 9/9 with 0 Axe violations, Win/Mac/Linux matrix, VS Code VSIX, Docker non-root runtime)
