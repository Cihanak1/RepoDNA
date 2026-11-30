# RepoDNA v0.12.0 — Verified Ecosystem Baseline

**Operation:** RepoDNA v0.12.0 — Developer Ecosystem  
**Baseline Stable Release:** `v0.11.0` — AI Agent Intelligence  
**Verified `main` SHA:** `4071080090f90d302a280721274dc3ec4a63a646`  
**Baseline Commit Count (`origin/main`):** `207`  
**Development Branch:** `feat/v0.12-developer-ecosystem`  
**Verified Main CI Run:** `46312466644` (`completed / success`, 6/6 jobs)

---

## 1. Host Environment & External Channel Audit

| Component / Channel | Verified Local State |
| :--- | :--- |
| OS / Shell | Windows (PowerShell) |
| Python | `3.12.10` (`.venv`) |
| Node.js / npm | `v26.13.0` / `11.20.0` |
| VS Code CLI | Installed: `1.145.2` (`c4453f8e`, x64) |
| Docker CLI / Daemon | `docker.exe` installed; local Docker Desktop Linux daemon not running (real Docker build/runtime verified in GitHub Actions `ubuntu-latest` CI) |
| GitHub CLI (`gh`) | Authenticated as `Cihanak1` (`repo`, `workflow` scopes) |
| PyPI Package Name `repodna` | **OCCUPIED** (`HTTP 200`, `repodna 0.1.0` owned by `https://github.com/repodna/repodna`) — cannot publish unauthorized to `repodna` on PyPI |
| VS Code Marketplace / Open VSX | No publisher PAT configured — VSIX built and clean-profile tested locally; Marketplace reported `NOT PUBLISHED` |

---

## 2. Baseline Verification Results

| Check | Result |
| :--- | :--- |
| Backend Pytest (verified at `4071080`) | `335 passed, 1 skipped` |
| Backend Ruff | `All checks passed!` |
| Backend Mypy (`mypy backend`) | `Success: no issues found in 174 source files` |
| Frontend Vitest | `50 passed` (10 test files) |
| MCP Tool Inventory (`full` default) | `42` tools (`34` legacy + `8` agent intelligence) |
| Main CI (`46312466644`) | `6/6 PASS` |
