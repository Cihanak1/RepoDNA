# Task Normalization & Hybrid Task Localization

## 1. Deterministic Task Understanding (`repodna/agent/task.py`)

`parse_agent_task()` extracts structured search signals from English, Turkish, and mixed-language task descriptions using deterministic heuristics:
- Unicode NFC normalization + Turkish diacritic folding (`ç/ğ/ı/İ/ö/ş/ü`) while preserving original code identifiers.
- Extraction of explicit file paths, `camelCase`/`PascalCase`/`snake_case` symbols, qualified names (`a.b.c`, `A::B::C`), exception/error names, stack trace references, frameworks, layer hints, and language hints.
- Bilingual Turkish-to-English domain bridge terms (e.g., `önbellek -> cache`, `döngüsel -> circular/cycle`, `kimlik doğrulama -> auth/validation`).
- **Honest Classification Boundary:** Intent classification (`BUG_FIX`, `FEATURE`, `REFACTOR`, `INVESTIGATION`, `TESTING`, `PERFORMANCE`, `SECURITY_REVIEW`, `ARCHITECTURE_REVIEW`, `DOCUMENTATION`, `UNKNOWN`) is explicitly tagged `classification_method = "deterministic_heuristic"` and NEVER presented as LLM semantic understanding. Ambiguous inputs honestly return `UNKNOWN` with `0.0` confidence.

## 2. Hybrid Localization (`repodna/agent/ranking.py`, `localization.py`)

Candidate files are ranked by combining:
1. **Exact file path & stack trace references** (highest priority)
2. **Exact & qualified AST symbol matches** (`score_symbol_match`) — comment/docstring text is excluded from BM25 symbol indexing so misleading comments cannot hijack verified AST symbols.
3. **Identifier-aware Okapi BM25** over file paths and AST symbol identifiers.
4. **Bounded Task-Seeded Personalized PageRank (PPR):** Runs over a bounded BFS subgraph (`max_hops <= 4`, `max_nodes <= 1500`). Verified AST reference edges (`1.0`) strictly outweigh candidate edges (`0.35`). High-degree architectural hubs that only match weak generic terms receive explicit hub damping so unrelated hubs do not dominate results.
5. **Contextual Signals:** Static test relationships (`QualityReport.test_mapping`), architecture findings, quality findings, and active working-tree live changes.
6. **Honest Abstention:** When no repository file or symbol matches task domain anchors, localization abstains honestly (`abstained = True`, `candidates = []`) instead of returning unrelated hubs.
7. **Deterministic Ordering:** Ties break deterministically by `(score desc, has_exact desc, verified_evidence_count desc, file_id asc)`. Scores are relevance weights, NOT probabilities.
