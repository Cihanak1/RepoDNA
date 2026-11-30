# RepoDNA v0.13.0 — 30-Point Independent Source-Code Self-Review

| # | Review Question | Verdict | Concrete Evidence |
| :---: | :--- | :---: | :--- |
| 1 | Repository identity collision possible? | NO (PASS) | `compute_canonical_repository_id` hashes canonical path (`identity.py`) |
| 2 | Same-basename repos mistakenly merged? | NO (PASS) | `test_same_basename_repositories_produce_distinct_ids` |
| 3 | Workspace config opens unauthorized paths? | NO (PASS) | Explicit user manifest + safe path resolution (`manifest.py`) |
| 4 | Cross-workspace context leakage possible? | NO (PASS) | Context compiled strictly from target `WorkspaceAnalysisResult` (`context.py`) |
| 5 | Remote OpenAPI `$ref` SSRF possible? | NO (PASS) | `test_openapi_blocks_remote_ref_ssrf_and_handles_circular_refs` |
| 6 | Local `$ref` escapes workspace root? | NO (PASS) | Strict `relative_to(repo_root)` containment (`contracts.py`) |
| 7 | Recursive schema unbounded memory? | NO (PASS) | Visited-set cycle guard + depth/size caps (`contracts.py`) |
| 8 | Package name equality creates false VERIFIED edge? | NO (PASS) | Ambiguous/candidate resolution separates verified vs candidate (`topology.py`) |
| 9 | Unverified runtime service topology claims? | NO (PASS) | Explicit static-only limitations (`services.py`, `SERVICE-CATALOG.md`) |
| 10 | Request/response variance directions correct? | YES (PASS) | `test_contract_compatibility_variance_semantics` |
| 11 | Unsupported schemas marked `UNKNOWN`? | YES (PASS) | Disclosed honestly in `contracts.py` & `compatibility.py` |
| 12 | Missing repo shown as clean workspace? | NO (PASS) | `test_missing_repository_produces_honest_incomplete_policy_verdict` |
| 13 | Snapshot vector freshness accurate? | YES (PASS) | `check_workspace_freshness` + `/api/workspaces/{id}/freshness` |
| 14 | Stale workspace published as current? | NO (PASS) | Freshness vector tracks per-repo snapshot & dirty state |
| 15 | Cache key covers membership & config? | YES (PASS) | `manifest_fingerprint` + `policy_fingerprint` + per-repo identity |
| 16 | Shared cancellation impacts other workspace? | NO (PASS) | Scoped per-workspace orchestrator state (`federation.py`) |
| 17 | Nested worker explosion possible? | NO (PASS) | Bounded `MAX_CONCURRENT_REPOS` thread pool (`federation.py`) |
| 18 | Agent context exceeds global token budget? | NO (PASS) | `pack.used_tokens <= pack.token_budget` verified in unit & benchmark suites |
| 19 | Cursor escapes authorized repository? | NO (PASS) | HMAC/repo-bound cursors preserved from v0.11.0 |
| 20 | Contract evidence leaks secrets? | NO (PASS) | Structural schema keys only; no raw credential values exported |
| 21 | Workspace graph cycle confidence accurate? | YES (PASS) | `verified_cycles` vs `candidate_cycles` separated (`topology.py`) |
| 22 | SARIF location bound to wrong repo? | NO (PASS) | Workspace CI mode writes separate `repodna-workspace-report.json` (`sarif_path=""`) |
| 23 | VS Code diagnostics cross-root leakage? | NO (PASS) | `isPathWithinAuthorizedRoots` verified in `extension.test.ts` |
| 24 | Existing CLI behavior preserved? | YES (PASS) | All v0.12.0 CLI commands preserved + `repodna workspace ...` added |
| 25 | All 42 legacy MCP tools preserved? | YES (PASS) | `47` total MCP tools (`42` legacy + `5` read-only workspace tools) |
| 26 | PyPI collision safely remediated? | YES (PASS) | Audited & fixed in commit `423e03f`; `repodna` never published to PyPI |
| 27 | VS Code host verification honestly reported? | YES (PASS) | Loopback handshake/workspace/disposal + clean VSIX install verified; interactive Electron GUI host test disclosed as not run headless |
| 28 | Benchmark ground truth independent/honest? | YES (PASS) | Explicitly disclosed as synthetic fixture ground truth (`BENCHMARKS.md`) |
| 29 | All analyses obey zero-execution rule? | YES (PASS) | 100% static AST, YAML/JSON, TOML, XML parsing |
| 30 | Final artifacts verified in clean install? | YES (PASS) | Verified in clean isolated Python 3.12 venv & clean VS Code profile |
