# RepoDNA v0.10.0 — Deep Code Intelligence Architecture (`ARCHITECTURE.md`)

## 1. Architectural Principle: Extend, Do Not Duplicate

v0.10.0 extends RepoDNA's existing single AST pipeline (`repodna.parsers`), single `SymbolIndexer` + `EvidenceLedger` (`repodna.brain`), v0.8.0 `PersistentPerformanceCache` (`repodna.performance`), and v0.9.0 `LiveSession` (`repodna.live`) — without creating a second AST pipeline or a second symbol index.

---

## 2. Module Boundaries

```text
backend/repodna/
├── parsers/
│   ├── capabilities.py          # Unified language capability matrix (SUPPORTED / PARTIAL / UNSUPPORTED)
│   ├── treesitter_parser.py     # Extended with C#, Java, C, C++ Tree-sitter grammars + error flags
│   ├── resolver.py              # Extended with C# namespace, Java package, C/C++ header + metadata loaders
│   └── project_metadata.py      # Safe read-only XML/JSON metadata (.csproj defused, pom.xml, compile_commands.json)
├── brain/
│   ├── models.py                # Extended SymbolKind (ENUM, CONSTRUCTOR, PROPERTY, FIELD, NAMESPACE, RECORD, MACRO)
│   │                            # + qualified_name, visibility, annotations, is_partial, is_override, capability
│   ├── extractor.py             # Extended with C#, Java, C, C++ AST symbol & reference extractors + hardened Py/TS/Go/Rust
│   └── indexer.py               # Extended with C#/Java/C++ namespace/package/header cross-reference resolution
├── quality/                     # NEW unified Deep Code Intelligence package
│   ├── __init__.py
│   ├── models.py                # Unified Finding, Complexity, CloneGroup, UnusedCandidate, TestMapping,
│   │                            # SecuritySignal, TechnicalDebt, SymbolImpact, QualityReport, QualityConfig
│   ├── config.py                # Safe .repodna/quality.yml loader (strict schema, size cap, zero code execution)
│   ├── complexity.py            # Language-aware Cyclomatic + Nesting-Weighted Complexity with contributors
│   ├── duplicates.py            # Bounded Winnowing Type-1 / Type-2 clone detector with exact token verification
│   ├── unused.py                # Conservative Unused-Code Candidate analyzer with framework/WinForms/public exclusions
│   ├── test_mapping.py          # Multi-ecosystem Static Test-to-Source Relationship mapper
│   ├── security_signals.py      # Bounded AST-only security signals with secret redaction & CWE mappings
│   ├── rules.py                 # Configurable Quality Rule Engine + stable finding identity
│   ├── debt.py                  # Explainable Technical Debt synthesis + Refactoring Advisor integration
│   ├── impact.py                # Symbol-level before/after change impact analyzer
│   ├── sarif.py                 # Validated SARIF 2.1.0 + deterministic JSON/HTML quality exporter
│   └── engine.py                # Orchestrator integrating v0.8.0 cache (ruleset fingerprint) & v0.9.0 live deltas
```

---

## 3. Key Invariants

1. **Backward-Compatible Symbol IDs**: `SymbolDefinition.generate_id(...)` preserves its exact hash formula for all existing symbols; new fields (`qualified_name`, `visibility`, `annotations`, `is_partial`, `is_override`, `has_syntax_error`) have safe defaults.
2. **Cache Identity Completeness**: Quality cache keys include `snapshot_identity`, `parser_grammar_fingerprint`, `quality_engine_version`, `ruleset_fingerprint`, and `analysis_options`. Changing any rule threshold or enabling/disabling a rule in `.repodna/quality.yml` deterministically invalidates cached quality results.
3. **Live Freshness Separation**: Core architecture freshness (`freshness`) and quality intelligence freshness (`quality_freshness`) are tracked independently in `LiveSessionInfo` so a fresh architecture graph never misrepresents a pending or stale duplicate/quality scan.
4. **Opt-In / Progressive Quality Analysis**: Standard `run_repository_analysis()` remains fast and zero-regression by default; deep quality analysis runs via `QualityIntelligenceEngine`, dedicated `/api/analyses/{id}/quality*` endpoints, `repodna quality|complexity|duplicates|unused|test-map` CLI commands, and 7 bounded read-only MCP tools (`34` total).
