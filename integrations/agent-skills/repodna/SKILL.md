---
name: repodna
description: "Evidence-based repository intelligence platform for architecture discovery, dependency graph tracing, change impact blast radius, circular dependency detection, PR architecture guarding, architecture refactoring advisory, and architecture contract enforcement."
---

# RepoDNA — AI-Native Repository Intelligence & Repository Brain

RepoDNA provides deterministic, read-only architectural and code intelligence for AI coding agents (Antigravity, Codex, Claude Code, Cursor). It extracts Tree-sitter AST dependency graphs, tracks cross-module symbol definitions and call sites, calculates Robert C. Martin instability metrics, detects circular dependency cycles (Tarjan SCC), verifies architectural contracts, generates graph-theoretic refactoring recommendations, and manages an immutable Evidence Ledger with staleness detection.

---

## 1. Fast Routing & Tool Invocation Matrix (34 MCP Tools)

RepoDNA provides 34 read-only MCP tools:

| Category | Tool Name | When to Use | Key Arguments |
| :--- | :--- | :--- | :--- |
| **Discovery** | `repodna_repository_overview` | First repo discovery, stack, LOC, hubs, cycles | `target="."`, `format="text"` |
| **Discovery** | `repodna_architecture_map` | High-level package/module clustering & layers | `target="."`, `level="clusters"`, `limit=30` |
| **Discovery** | `repodna_get_passport` | Structural identity, AST coverage, hubs, v2 brain summaries | `target="."`, `version="2.0"`, `format="json"` |
| **Navigation** | `repodna_find_modules` | Module feature location, symbol/module discovery | `target="."`, `query="..."`, `limit=10` |
| **Navigation** | `repodna_module_dependencies` | Inspect incoming & outgoing imports of a file | `target="."`, `file_path="..."`, `depth=1` |
| **Navigation** | `repodna_search_code` | Smart retrieval across code, symbols, and architecture | `target="."`, `query="..."`, `limit=10` |
| **Navigation** | `repodna_find_symbol` | Search Tree-sitter indexed symbols by name, kind, file | `target="."`, `name="..."`, `kind="function"` |
| **Intelligence** | `repodna_trace_symbol` | Trace callers, callees, imports, container & blast radius | `target="."`, `symbol_name="..."`, `symbol_id="..."` |
| **Intelligence** | `repodna_get_evidence` | Retrieve verified architectural citations & staleness | `target="."`, `evidence_id="..."`, `file_path="..."` |
| **Intelligence** | `repodna_build_context` | Budget-aware context (compact/focused/deep) for LLMs | `target="."`, `mode="focused"`, `max_tokens=2000` |
| **Governance** | `repodna_module_findings` | Audit violations (`ARCH-001` .. `ARCH-006`, `SEC-001`) | `target="."`, `rule_id="ARCH-001"` (opt) |
| **Governance** | `repodna_get_contract` | Read `.repodna/architecture.yml` rules & layers | `target="."`, `format="yaml"` |
| **Governance** | `repodna_check_contract` | Evaluate repo against architecture contract rules | `target="."`, `mode="enforce"` |
| **Governance** | `repodna_pr_guardian` | PR assessment between Git revisions with pass/fail verdict | `target="."`, `base_ref="HEAD~1"`, `head_ref="HEAD"` |
| **Refactoring** | `repodna_refactoring_advisor` | Prescribe optimal refactorings, cycle breaking edge, decoupling steps | `target="."`, `category="circular_dependency_reduction"` |
| **Delta** | `repodna_architecture_diff` | Structural diff between two Git revisions | `target="."`, `base_ref="HEAD~1"`, `head_ref="HEAD"` |
| **Delta** | `repodna_change_impact` | Pre-edit blast radius & affected dependents check | `target="."`, `changed_files=["..."]` |
| **History** | `repodna_history_snapshots` | List historical architecture snapshots and schema versions | `target="."`, `limit=20` |
| **History** | `repodna_history_analyze` | Analyze immutable architecture snapshot for past Git commit | `target="."`, `commit_sha="<sha>"` |
| **History** | `repodna_history_diff` | Compute semantic evolution diff across revisions | `target="."`, `base_sha="<sha>"`, `head_sha="<sha>"` |
| **History** | `repodna_history_timeline` | Trace chronological architectural trajectory across commits | `target="."`, `limit=30` |
| **History** | `repodna_history_evidence` | Non-destructive historical Git blob inspection with verification | `target="."`, `commit_sha="<sha>"`, `file_path="..."` |
| **Coverage** | `repodna_analysis_coverage` | Verify AST coverage ratio and unverified rules | `target="."` |
| **Live** | `repodna_live_status` | Read-only live session state, freshness, watcher health & PID liveness | `target="."` |
| **Live** | `repodna_live_changes` | Recent bounded working-tree live architectural deltas | `target="."`, `limit=20` |
| **Live** | `repodna_live_alerts` | Active/acknowledged/resolved live architectural & operational alerts | `target="."`, `status="ACTIVE"` |
| **Live** | `repodna_live_context` | Combined live status, alerts, and recent working-tree deltas for AI agents | `target="."`, `limit=10` |
| **Quality** | `repodna_code_quality` | Deep Code Intelligence quality summary, debt index, findings, and SARIF metadata | `target="."` |
| **Quality** | `repodna_get_quality_findings` | Filtered/paginated `QUAL-001`..`QUAL-010` quality findings with evidence IDs | `target="."`, `category="complexity"`, `limit=50` |
| **Quality** | `repodna_symbol_complexity` | Per-symbol cyclomatic, nesting-weighted complexity & AST contributors | `target="."`, `sort_by="cyclomatic"`, `limit=50` |
| **Quality** | `repodna_find_duplicates` | Verified Type-1 / Type-2 structural clone groups with bounded coverage disclosure | `target="."`, `limit=50` |
| **Quality** | `repodna_unused_candidates` | Conservative unused private/internal review candidates (never proven dead code) | `target="."`, `limit=50` |
| **Quality** | `repodna_test_relationships` | Static AST/naming test-to-production mapping (NOT runtime code coverage) | `target="."`, `limit=50` |
| **Quality** | `repodna_symbol_change_impact` | Symbol-level change impact & quality delta with coverage-loss guard | `target="."` |

---

## 2. Agent Workflows for Antigravity & Codex

### Workflow 1: Repository Discovery & Orientation
1. Call `repodna_repository_overview(target=".")` to understand languages, lines of code, hub modules, and cycle groups.
2. Call `repodna_get_passport(target=".", version="2.0")` to obtain the verified Repository Passport v2 manifest with entrypoints and module roles.

### Workflow 2: Relevant Symbol Lookup & Disambiguation
1. Call `repodna_search_code(target=".", query="auth token validator")` to locate primary candidate files and symbols with relevance explanations.
2. If multiple symbols share the same name (e.g. `validate`), call `repodna_find_symbol(target=".", name="validate")` to inspect all candidates.
3. Call `repodna_trace_symbol(target=".", symbol_id="sym_...")` with the specific deterministic `symbol_id` to unambiguously trace callers and blast radius.

### Workflow 3: Token-Budgeted Context Building
1. Call `repodna_build_context(target=".", mode="focused", query="<task_description>", max_tokens=2000)`.
2. Inspect the returned Markdown: it contains verified architectural summaries, relevant module dependencies, and exact evidence references.
3. Check `is_savings_estimated` and `token_counting_method` (`tiktoken_cl100k` vs `heuristic_chars`).

### Workflow 4: Evidence Retrieval & Staleness Detection
1. For every critical code claim, retrieve the citation via `repodna_get_evidence(target=".", evidence_id="ev_...")` or `file_path="..."`.
2. Always inspect the `staleness_reason`:
   - `FRESH`: Verified exact snippet at recorded coordinates.
   - `LINE_SHIFT`: Code moved in file (delta lines recorded); line numbers shifted.
   - `CONTENT_CHANGED`: Code snippet was modified since index creation.
   - `REVISION_MISMATCH`: Evidence was created on a different Git revision.
   - `FILE_DELETED`: File was removed or emptied.
3. **Evidence Discipline:** Never present stale evidence as freshly verified. If evidence is missing or stale, state so explicitly.

### Workflow 5: Pre-Edit Safety & PR Architecture Guardian
1. Before modifying high-impact modules, call `repodna_change_impact(target=".", changed_files=["src/core.py"])`.
2. Before opening a PR or completing a branch task, call `repodna_pr_guardian(target=".", base_ref="main", head_ref="HEAD")`.
3. Check the verdict (`PASS`, `WARNING`, `FAIL`). Any circular dependency (`ARCH-001`) or layer breach is a blocker.

### Workflow 6: Refactoring Advice & Cycle Breaking
1. Call `repodna_refactoring_advisor(target=".")` to retrieve prioritized, deterministic refactoring recommendations.
2. For circular dependencies (`circular_dependency_reduction`), check `candidate_breaking_edge` and `action_steps` detailing which import to invert or extract based on minimum symbol dependency weight and highest instability delta.
3. For oversized hubs (`oversized_architectural_hub_review`), follow decomposition steps into cohesive sub-modules.
4. Validate metric improvements via `metric_delta_preview` and re-run `repodna_module_findings` to confirm resolution.

---

## 3. Real User Queries & Exact Guides (TR / EN)

### Q1: Codebase Purpose & Architecture / "Bu repository ne işe yarıyor ve mimarisi nasıl?"
- **Action:** Call `repodna_repository_overview(target=".")` and `repodna_get_passport(target=".", version="2.0")`.
- **Response Structure:**
  1. Primary programming languages and AST coverage percentage.
  2. Identified architectural hubs (highest Fan-In modules).
  3. Identified cycles (Tarjan SCC count).
  4. Core entrypoints and module layering from Passport v2.

### Q2: Locating Feature & Symbol / "Kullanıcı girişiyle ilgili sembolleri ve dosyaları bul"
- **Action:** Call `repodna_search_code(target=".", query="auth login session user credentials", limit=5)`.
- **Response Structure:**
  1. Top matching file paths ranked by composite relevance score with explainable reasons.
  2. Matched symbols with exact definitions, kind, and line numbers.
  3. Verified vs candidate reference indicators.

### Q3: Symbol Callers & Blast Radius / "X fonksiyonunu değiştirirsem nereler etkilenir?"
- **Action:** Call `repodna_trace_symbol(target=".", symbol_name="X")`. If ambiguous, supply `symbol_id` or `file_path`.
- **Response Structure:**
  1. Target symbol definition with evidence ID.
  2. Verified callers (proven AST references) vs candidate callers.
  3. Downstream impact count and dependent module list.
  4. Cyclic SCC warning if symbol participates in a circular dependency.

### Q4: Evidence Audit / "Bu mimari iddia hangi kaynak kanıtına dayanıyor?"
- **Action:** Call `repodna_get_evidence(target=".", evidence_id="ev_...")`.
- **Response Structure:**
  1. Evidence ID, Git commit revision, file path, line bounds.
  2. Staleness status (`FRESH`, `LINE_SHIFT`, `CONTENT_CHANGED`, etc.).
  3. Bounded code snippet verified against file content on disk.

### Q5: PR Architecture Guardian / "PR mimari kontrolden geçer mi?"
- **Action:** Call `repodna_pr_guardian(target=".", base_ref="main", head_ref="HEAD")`.
- **Response Structure:**
  1. Verdict (`PASS`, `WARNING`, `FAIL`).
  2. New circular dependencies introduced.
  3. Architecture contract rule violations.
  4. Health score delta and coupling drift.

### Q6: Refactoring Advice / "Bu projedeki döngüsel bağımlılıkları ve mimari sorunları nasıl çözerim?"
- **Action:** Call `repodna_refactoring_advisor(target=".", category="circular_dependency_reduction")`.
- **Response Structure:**
  1. Priority-ranked recommendations with severity badges.
  2. Optimal candidate edge to break with least symbol weight and highest instability delta.
  3. Action checklist and metric delta preview.

---

## 4. CLI Fallback Instructions (When MCP is Unavailable)

If running in terminal without MCP server:

```bash
# Live Architecture Engine (opt-in local watch mode)
repodna watch . --format table
repodna watch . --format jsonl --debounce-ms 300

# Architecture Refactoring Advisor
repodna advisor . --category circular_dependency_reduction --format markdown

# Single-command full-stack workstation start
repodna start --open-browser

# Context building
repodna context --mode focused --query "auth token" --max-tokens 2000

# Symbol search & inspection
repodna symbols --name "validate" --kind function

# PR architecture guard
repodna guardian assess --base main --head HEAD

# Passport v2 export
repodna passport generate --version 2.0 --format markdown
```
