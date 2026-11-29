# ADR-005: Deep Code Intelligence Architecture (v0.10.0)

- **Status**: Accepted
- **Date**: 2026-11-29
- **Context**: RepoDNA v0.9.0 delivers fast cached/incremental architecture analysis and live monitoring for Python, TypeScript/JavaScript, Go, and Rust, while C#, Java, C, and C++ remain regex-based `partial_static` scanners without deep symbol intelligence, complexity metrics, clone detection, unused-code review, static test mapping, or symbol-level quality rules.
- **Decision**:
  1. Adopt official MIT-licensed `tree-sitter-c-sharp`, `tree-sitter-java`, `tree-sitter-c`, and `tree-sitter-cpp` grammars inside the existing thread-local Tree-sitter parser infrastructure with explicit `SUPPORTED` / `PARTIAL` / `UNSUPPORTED` capability reporting and syntax-error partial extraction flags.
  2. Extend `DeepSymbolExtractor` and `SymbolIndexer` in-place (no duplicate symbol index) while preserving backward-compatible `sym_<hash>` and `ev_<hash>` identities.
  3. Build `repodna.quality` as a deterministic, zero-execution, evidence-backed quality intelligence layer (complexity, Type-1/Type-2 Winnowing clone detection with exact token verification, conservative unused-code candidates, multi-ecosystem static test mapping, bounded AST security signals, configurable `.repodna/quality.yml` rule engine, explainable technical debt, symbol-level change impact, and SARIF 2.1.0 export).
  4. Integrate quality caching with v0.8.0 SQLite WAL cache using ruleset + grammar + snapshot fingerprints, and integrate quality deltas with v0.9.0 Live Architecture Engine using independent `quality_freshness` tracking.
- **Consequences**:
  - Zero runtime code execution, zero compiler/SDK installation requirements, and zero regression on default manual/live analysis paths.
  - Honest static analysis boundaries are enforced across every API, CLI, MCP, and UI surface.
