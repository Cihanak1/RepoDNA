# RepoDNA v0.14.0 — Verified Baseline

- **Baseline Release:** `v0.13.0 — Multi-Repository Intelligence`
- **Verified Main SHA:** `0483eec0365da5be00560fcef052fb3ecb3a2345`
- **Main Commit Count:** `251`
- **Development Branch:** `feat/v0.14-professional-workstation`
- **Baseline Test Suite:**
  - Backend: `358 passed, 1 skipped`, `ruff` 0 errors, `mypy` 0 errors (`199` files)
  - Frontend: `51 passed (51)` (`11` test files), `tsc` 0 errors, `eslint --max-warnings 0`
  - VS Code Extension: `9 passed (9)` (`1` test file), `tsc` 0 errors
  - MCP Tools: `47` read-only tools (`42` legacy + `5` workspace)
  - Main CI: `8/8 PASS` (`46423274497`)
- **Frontend Baseline Metrics:**
  - `frontend/src/App.tsx`: `1,233` lines
  - Production bundle (`vite build`): `index.js` `808.35 kB` (`222.99 kB` gzip), `DependencyGraph.js` `99.25 kB`, `index.css` `83.49 kB`
  - Top-level navigation: `11` flat horizontal tabs in `HeaderBar.tsx`
  - Wheel frontend bundling: **NOT BUNDLED** (`repodna start` did not serve built `frontend/dist` from installed wheel)
