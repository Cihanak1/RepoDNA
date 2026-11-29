# RepoDNA v0.11.0 — Independent Security & Architecture Self-Review (28-Point Audit)

## 1. Real Findings Discovered & Remediated During Verification

| ID | Severity | Root Cause | Code Reference | Fix Commit | Regression Test |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F-01** | High | `expansion.py` used `.lstrip("./")` before checking `".."`, stripping `../../` from traversal paths | `backend/repodna/agent/expansion.py:137` | `a1f6b19` | `test_adversarial_cursor_tampering_cross_repo_and_path_traversal` |
| **F-02** | High | `base64.urlsafe_b64decode` silently ignored trailing bytes after `=` padding in HMAC continuation cursors | `backend/repodna/agent/context.py:70` | `a1f6b19` | `test_adversarial_cursor_tampering_cross_repo_and_path_traversal` |
| **F-03** | Medium | `AgentSessionStore._connect()` relied on `with sqlite3.connect()` (transaction-only) without closing handles, locking `-wal` on Windows | `backend/repodna/agent/sessions.py:52` | `a1f6b19` | `test_bounded_agent_session_isolation_eviction_and_corruption_healing` |
| **F-04** | Medium | `AgentInstaller._install_json_mcp` reset corrupt `mcp_config.json` to `{}` instead of failing closed | `backend/repodna/cli/installer.py:290` | `aa5e7ef` | `test_antigravity_setup_preserves_existing_mcp_entries_and_fails_closed_on_corrupt_json` |
| **F-05** | Low | `compute_snapshot_id` included differing `revision` strings between CLI (`WORKING_TREE`) and MCP (`HEAD`) | `backend/repodna/agent/service.py:66` | `a1f6b19` | `test_cli_rest_mcp_canonical_equivalence_and_safe_output_overwrite` |

Zero unresolved Critical or High severity findings remain.

## 2. 28-Question Security & Engineering Audit Checklist

1. **Task intent presented as LLM semantic understanding?** No — `classification_method = "deterministic_heuristic"` and `UNKNOWN` returned on ambiguous input (`task.py`).
2. **Exact vs. approximate token counts separated?** Yes — `ExactOrEstimated.EXACT` vs `ESTIMATED` (`token_budget.py`).
3. **Final serialized context included in budget?** Yes — final rendered Markdown/JSON re-counted and trimmed (`context.py`, `repo_map.py`).
4. **MCP envelope overhead explicitly disclosed?** Yes — `budget_scope = "serialized_payload_only"` + `envelope_overhead_note` (`models.py`).
5. **Fake compliance under tiny budgets?** No — `budget_compliant = False` + `required_minimum_budget` verified by test (`test_token_budget_exact_vs_estimated_and_small_budget_honesty`).
6. **Ranking uses real evidence?** Yes — Tree-sitter AST symbols, `EvidenceLedger`, and dependency graph (`localization.py`).
7. **Comment matches overshadow AST symbols?** No — BM25 indexes file paths + AST symbol names only (`ranking.py`, `test_localization_exact_symbol_beats_comment_and_abstains_honestly`).
8. **Verified vs. candidate graph edges separated?** Yes — `VERIFIED_EDGE_WEIGHT=1.0` vs `CANDIDATE_EDGE_WEIGHT=0.35`, separate `verified_ref`/`candidate_ref` blocks (`ranking.py`, `context.py`).
9. **Delta depends on unacknowledged client blocks?** No — requires explicit `known_block_ids` with safe `full_fallback` (`deltas.py`).
10. **Cursor can access another repository?** No — HMAC-signed and validated against `expected_repo_id` (`context.py`).
11. **Stale evidence bound to new snapshot?** No — snapshot ID and disk content hash verified; stale rejected (`evidence.py`, `expansion.py`).
12. **Hypothetical preflight presented as actual finding?** No — `is_hypothetical = True`, never mutates actual graph (`preflight.py`).
13. **Patch parser modifies source tree?** No — strictly read-only, exact in-memory projection only (`patch.py`).
14. **Postflight PASS claims runtime correctness?** No — explicit `verdict_scope_disclaimer` (`postflight.py`).
15. **Source content treated as instructions?** No — `untrusted_data_notice` + fence/injection neutralization + zero execution (`safety.py`).
16. **Secrets leak into output or telemetry?** No — `redact_secrets` applied across snippets/outputs; telemetry stores numeric metrics only (`safety.py`, `telemetry.py`).
17. **Agent session persistence bounded?** Yes — `MAX_AGENT_SESSIONS=100`, `MAX_AGENT_SESSIONS_BYTES=16MB`, TTL, `repo_id` isolation (`sessions.py`).
18. **MCP schema backward compatible?** Yes — all 34 legacy tools preserved in default `full` profile (`42` total) (`server.py`, `agent_tools.py`).
19. **MCP stdout strictly clean?** Yes — verified via real subprocess stdio protocol test (`test_real_mcp_subprocess_stdio_protocol_and_stdout_integrity`).
20. **Existing agent config preserved?** Yes — `.bak` backup, non-destructive merge, fail-closed on malformed JSON (`installer.py`).
21. **Benchmark ground truth independent?** Yes — authored independently and disk-verified at immutable SHAs (`build_dataset.py`).
22. **Held-out dataset used during tuning?** No — tuning based solely on dev split; held-out reported separately (`BENCHMARKS.md`).
23. **Actual LLM billing tokens confused with payload estimate?** No — explicitly distinguished in models, UI, and docs (`TOKEN-BUDGETS.md`).
24. **Fabricated real AI A/B test claims?** No — explicitly reported as `NOT VERIFIED — external agent evaluation unavailable`.
25. **Core, live, and quality engines preserved?** Yes — all 319 baseline backend tests + 48 baseline frontend tests remain green.
26. **Windows/Linux/macOS cleanup verified?** Yes — deterministic SQLite handle closure + cross-platform CI matrix (`ci.yml`).
27. **User-selected CLI output path safe?** Yes — refuses silent overwrite without `--overwrite` (`agent_cmd.py`).
28. **Release artifact verified via clean install?** Yes — wheel and sdist verified in isolated Python 3.12 virtualenv outside workspace.
