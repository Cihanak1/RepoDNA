# RepoDNA v0.10.0 — Validation & Independent 25-Question Self-Review

## Test & Verification Summary

- **Backend Unit, Multilingual AST, Quality, Security & Differential Suite**: `319 passed, 1 skipped` (`pytest -q backend/tests`)
- **Backend Static Checks**: `ruff check backend` (0 issues), `mypy backend` (0 issues across 150 files)
- **Frontend Static & Unit Checks**: `npm run typecheck` (0 errors), `npm run lint` (0 warnings), `npm test` (9 files / 48 tests passed), `npm run build` (0 errors)
- **Real-Browser Playwright E2E (`e2e/deep-code-intelligence.spec.ts`)**: `2 passed` (Chromium + Microsoft Edge), 0 Axe WCAG 2.2 AA critical/serious violations, 0 console errors, 0 horizontal overflow across `1920x1080`, `1440x900`, `1366x768`, `768x1024`, `390x844`.
- **11-Repository OSS Benchmarks**: 11/11 passed with 100% warm-cache hit, 60x–306x warm speedup, and 322.78 MB peak RSS.

## Independent 25-Question Self-Review Audit

1. **Are C#, Java, C, and C++ backed by real Tree-sitter grammars rather than regex?** Yes — `tree-sitter-c-sharp`, `tree-sitter-java`, `tree-sitter-c`, `tree-sitter-cpp` (all MIT-licensed) are installed, verified in `treesitter_parser.py` and `multilang_extractors.py`.
2. **Does `capabilities.py` degrade honestly if a grammar is missing?** Yes — verified by `test_project_metadata_xxe_blocking_and_capability_degradation`.
3. **Are syntax errors in broken files disclosed rather than silently ignored?** Yes — `has_syntax_error=True` on `ParsedFileData` and `SymbolDefinition`; confirmed on broken C# fixture and real C/C++ repos (`jq`, `fmt`).
4. **Are `.csproj`, `pom.xml`, `build.gradle`, and `compile_commands.json` parsed strictly as untrusted static data with XXE & path-escape blocking?** Yes — verified by `UnsafeMetadataError` tests and `rejected_external_paths >= 1`.
5. **Is `LanguageSupportLevel.PARTIAL_STATIC` preserved honestly for C#/Java/C/C++?** Yes — AST parsing != compiler semantic analysis; backward compatibility with `test_api_and_cli.py` preserved.
6. **Does the complexity engine avoid Python recursion errors on deeply nested inputs?** Yes — iterative DFS capped at `_MAX_AST_DEPTH = 128`, verified by `test_complexity_golden_metrics_unsupported_none_and_deep_nesting_guard`.
7. **Does complexity return `None` (never `0`) for unsupported languages?** Yes — verified in unit tests.
8. **Does duplicate detection eliminate hash-collision false positives?** Yes — Winnowing candidates are verified against exact normalized token slices.
9. **Is duplicate detection bounded against O(N²) blowup?** Yes — `_MAX_BUCKET_SIZE = 40`, `_MAX_VERIFIED_GROUPS = 150`, setting `incomplete_coverage=True` when reached.
10. **Are generated/Designer files excluded from clone noise?** Yes — `*.Designer.cs`, `*.g.cs`, `*.generated.*` excluded.
11. **Does unused-code analysis protect public APIs, overrides, Spring/DI annotations, and WinForms `btnSave_Click` handlers while still flagging real private unused helpers?** Yes — real bug found and fixed in `unused.py` (`not sym.name.startswith("_") and "_" in sym.name`), verified by both backend unit test and real-browser E2E.
12. **Does static test mapping explicitly disclose it is NOT runtime code coverage?** Yes — enforced in model disclosure, API, CLI, MCP, and UI (verified in E2E).
13. **Are security signals AST-only (ignoring comments/strings) and strictly secret-redacted?** Yes — verified by `test_security_signals_ast_only_and_secret_redaction`.
14. **Are `.repodna/quality.yml` configs size-bounded and schema-validated (rejecting unknown rules)?** Yes — 256 KB cap + `QualityConfigError` on unknown rules.
15. **Are finding IDs line-movement-resistant and deterministic?** Yes — `qf_<16hex>` derived from `rule_id|file_path|symbol_key|discriminator`.
16. **Are suppressed findings explicitly shown as `SUPPRESSED` rather than silently dropped?** Yes — verified by `test_quality_config_validation_unknown_rule_rejection_and_suppressions`.
17. **Does `ruleset_fingerprint` invalidate the SQLite WAL cache whenever `.repodna/quality.yml` changes?** Yes — verified by `test_differential_quality_equivalence_and_ruleset_cache_invalidation`.
18. **Are cold and warm-cached quality reports deterministically identical?** Yes — `export_quality_to_json(cold, deterministic=True) == export_quality_to_json(warm_hit, deterministic=True)`.
19. **Does symbol impact analysis refuse to mark missing findings as resolved when coverage drops?** Yes — verified by `test_symbol_impact_removed_and_coverage_loss_guard` (`UNKNOWN_COVERAGE_LOSS`).
20. **Does Live Architecture Engine track `quality_freshness` independently of core `freshness`?** Yes — verified by `test_live_session_independent_quality_freshness`.
21. **Are all 4 new Tree-sitter grammar versions included in cache identity (`get_parser_and_grammar_fingerprint`)?** Yes — updated in `performance/identity.py`.
22. **Are all 7 new MCP tools read-only and bringing the total to 34 verified tools?** Yes — verified in `test_quality_api_cli_and_34_mcp_tools` and updated existing MCP count assertions.
23. **Does SARIF 2.1.0 export validate against the 2.1.0 schema structure via both REST API and CLI?** Yes — verified in backend tests and CI.
24. **Did real-browser E2E catch and fix any real UI/a11y defect?** Yes — fixed WCAG 2.5.3 `label-content-name-mismatch` on `open-command-palette-btn` in `HeaderBar.tsx`; re-verified 0 critical/serious Axe violations on Chromium and Edge.
25. **Was any analyzed repository's code, compiler, build script, or test suite ever executed?** No — 100% zero-execution static analysis preserved across all engines, CLI, API, MCP, and benchmarks.
