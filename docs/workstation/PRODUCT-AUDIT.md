# RepoDNA v0.14.0 — Real Product Audit

## Key Usability & Architecture Findings from Codebase Inspection

1. **Navigation Sprawl (11 Flat Top-Level Tabs):** `HeaderBar.tsx` exposes `studio`, `intelligence`, `report`, `guardian`, `passport`, `timemachine`, `advisor`, `live`, `quality`, `agent`, and `workspace` as flat siblings. Users must remember which tab holds which investigation tool, and narrow screens crowd the top bar.
2. **Fragmented Findings Investigation:** Architecture Guardian findings, Quality Engine findings, Live Alerts, and Workspace Policy findings live in 4 separate views without a unified cross-category investigation table.
3. **No Unified Report Center:** JSON, HTML, SARIF, Passport, and Workspace exports are scattered across individual tabs and header buttons instead of a single auditable Report Center with metadata/limitations disclosure.
4. **No Versioned Layout & Recent Workspace Persistence:** `utils/preferences.ts` stores isolated keys without a schema version, corruption guard, reset-layout control, or recent-workspace management.
5. **Installed Wheel Missing Production UI:** `backend/repodna/api/app.py` does not mount built `frontend/dist` assets, meaning `pip install repodna-*.whl && repodna start` serves API routes only instead of the full Workstation UI.
6. **Carryover Verification Debt:**
   - Real VS Code Extension Host runtime verification (beyond VSIX clean-profile install + Vitest).
   - Real related open-source multi-repository benchmark (beyond synthetic 2/5/10-repo fixtures).
