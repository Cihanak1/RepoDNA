# RepoDNA v1.0.0 — Final Execution Plan & Context Continuity

- **Baseline SHA:** `0e8b6f3c5ad057e3b473c64b68ce0a096b827b5e` (`264` commits)
- **Active Branch:** `release/v1.0-production-hardening`
- **Target Release:** `v1.0.0 — Architecture & Code Intelligence`

## Stages
1. Baseline, Capability Inventory, Independent Audit (`AUDIT-001..`), Threat Model & `SECURITY.md`
2. Adversarial Hardening Regression Suite (Filesystem traversal/UNC/symlinks, SQLite multiprocessing cache recovery, Snapshot freshness races, Malformed AST fuzzing, Secret redaction)
3. Real VS Code Extension Host Runtime Workflow (live backend + command execution + diagnostics + cleanup inside Electron `Code.exe`)
4. Expanded Real OSS Multi-Repository Validation (3 real interconnected stacks) & CycloneDX 1.5 SBOM + Supply-Chain Audit
5. Distribution Identity (`repodna-engine`), Public API Freeze, Reproducible `demo/` Project, `CONTRIBUTING.md`, `README.md` Overhaul & Launch Materials (`launch/`)
6. Version Bump `1.0.0`, Full Verification, Single Release PR #14, 8/8 CI Green, Standard Merge Commit, Main CI Green, Final Artifacts (`whl`, `tar.gz`, `vsix`, `cdx.json`, `SHA256SUMS.txt`), Clean Wheel & SDist E2E Verification, Tag `v1.0.0`, GitHub Release
