# RepoDNA v0.13.0 — Baseline Discovery

- **Baseline Release:** `v0.12.0 — Developer Ecosystem`
- **Verified Main SHA:** `d946e7e3752d3a91fe02c8dd452e472b35a7b4f8`
- **Main Commit Count:** `228`
- **Development Branch:** `feat/v0.13-multi-repository-intelligence`

## Verified Baseline Test & CI Metrics

- **Backend (`pytest`):** `351 passed, 1 skipped` (ruff 0 errors, mypy 0 errors across 183 files)
- **Frontend (`vitest`):** `50 passed` (tsc 0 errors, eslint 0 warnings)
- **VS Code Extension (`vitest`):** `7 passed` (`repodna-0.12.0.vsix` clean-profile install verified)
- **MCP Tool Inventory:** `42` read-only tools (`full` profile)
- **Main CI (`46407272097`):** `8/8 PASS` (Backend, Frontend, Playwright E2E, Windows/Ubuntu/macOS Matrix, VS Code Extension, Ecosystem Integration + Docker Non-Root Runtime)

## Repository & Snapshot Identity Audit (Pre-v0.13.0)

1. `backend/repodna/core/analyzer.py`:
   - `repo_name = resolved_root.name` (directory basename — **collision risk** when two distinct repositories share a folder name such as `api` or `service`).
   - `repo_identity = compute_repo_identity(root_path, source_type, target_display)` in `backend/repodna/performance/identity.py` derives a canonical hash from resolved path.
   - `snapshot_identity = compute_manifest_snapshot_identity(...)` binds `repo_identity`, `git_commit_sha`, and dirty working-tree file hashes.
2. **Multi-Repo Design Mandate:**
   - Never merge repositories by directory basename or Git remote URL alone.
   - Canonical `repository_id` MUST be derived from `os.path.realpath()` (case-normalized on Windows) + SHA-256 prefix `repo_<16-hex>`, preserving separate identity for Git worktrees, forks, and sibling checkouts of the same remote.
   - `workspace_id` is distinct from `repository_id`; `workspace_snapshot_id` is a composite vector over per-repository snapshot references.

## v0.12.0 Debt Audit Findings

1. **PyPI Package-Name Collision (`repodna`):**
   - Verified via live `GET https://pypi.org/pypi/repodna/json`: `repodna 0.1.0` is occupied by unrelated project `https://github.com/repodna/repodna`.
   - Candidate distribution names checked on PyPI (currently `HTTP 404`, not registered; **does not** imply reservation or ownership): `repodna-engine`, `repodna-cli`, `repodna-toolkit`, `repodna-intel`, `repodna-analyzer`.
   - Found 3 unsafe `pip install repodna` remediation strings in `backend/repodna/ecosystem/doctor.py` (lines 59, 80) and `extensions/vscode/src/backend.ts` (line 209), plus `url: https://pypi.org/p/repodna` in `.github/workflows/publish-release.yml` — all scheduled for immediate remediation in Commit 2.
2. **VS Code Extension Host Verification:**
   - v0.12.0 verified clean-profile VSIX install + 7 Vitest unit tests, which is distinct from full Extension Host runtime lifecycle tests. v0.13.0 adds real multi-root / workspace lifecycle & host-contract integration verification and documents exact host test boundaries honestly.
