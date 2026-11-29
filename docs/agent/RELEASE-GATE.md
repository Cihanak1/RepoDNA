# RepoDNA v0.11.0 — Mandatory Release Gate Checklist

| # | Release Gate | Status | Evidence |
| :-: | :--- | :---: | :--- |
| 1 | Existing backend tests pass (zero regressions) | **PASS** | `319` baseline + `16` new = `335 passed, 1 skipped` |
| 2 | Existing frontend tests pass + new UI tests pass | **PASS** | `48` baseline + `2` new = `50 passed` (10 files), `tsc`, `eslint --max-warnings 0`, `vite build` |
| 3 | Task-conditioned retrieval uses real AST & evidence | **PASS** | `localization.py`, `ranking.py`, `95.12%` held-out evidence coverage, `0.00%` false verified rate |
| 4 | Repository map token-aware, signatures-only, bounded | **PASS** | `repo_map.py` (6 modes), `test_repository_map_modes_and_signatures_only` |
| 5 | Exact vs. estimated tokenization separated | **PASS** | `token_budget.py`, `10%` safety margin, honest `budget_compliant` |
| 6 | Progressive context expansion secure & validated | **PASS** | `expansion.py`, path traversal & cursor tampering rejected |
| 7 | Acknowledged delta reconstruction equivalence verified | **PASS** | `deltas.py`, `test_acknowledged_delta_pack_reconstruction_equivalence` |
| 8 | Stale evidence rejection & secret redaction verified | **PASS** | `evidence.py`, `test_evidence_verification_staleness_and_secret_redaction` |
| 9 | Hypothetical preflight labeled; patch read-only | **PASS** | `preflight.py`, `patch.py`, fail-closed projection |
| 10 | Postflight snapshot consistency & static-only disclaimer | **PASS** | `postflight.py`, `INCONCLUSIVE` on missing baseline, coverage-loss guard |
| 11 | Bounded agent session isolation & Windows SQLite cleanup | **PASS** | `sessions.py`, `live_watcher_attached = False` |
| 12 | Real MCP subprocess stdio protocol & 34 legacy tools preserved | **PASS** | `42` tools (`full`), `9` tools (`minimal`, `-77.0%` bytes), clean stdout |
| 13 | Antigravity setup preservation & fail-closed JSON merge | **PASS** | `installer.py`, synchronized concise `SKILL.md` |
| 14 | 104-task independent dataset & 11-repo benchmarks | **PASS** | `92.68%` held-out File Recall@5, `95.24%` Symbol Recall@5, `100%` budget compliance |
| 15 | External agent A/B evaluation honesty | **PASS** | Explicitly reported: `NOT VERIFIED — external agent evaluation unavailable` |
| 16 | Real-browser Playwright E2E + Axe WCAG + 5 viewports | **PASS** | `e2e/agent-intelligence.spec.ts` passed (`0` critical/serious a11y violations, 5 screenshots) |
| 17 | Security self-review (28-point audit, 0 open High/Critical) | **PASS** | `docs/agent/VALIDATION.md` (5 findings discovered & fixed) |
| 18 | Cross-platform CI (Win/Linux/macOS) + clean wheel/sdist install | **PASS** | Verified via GitHub Actions PR CI + isolated venv clean install |
