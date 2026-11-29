# Change Preflight & Read-Only Patch Intelligence

## 1. Change Preflight (`repodna/agent/preflight.py`)

Before an AI agent edits code, it submits a `ChangeIntent` (`intended_files`, `intended_symbols`, `operation_type`, `proposed_dependency_edges`). RepoDNA returns an `ImpactPlan` containing:
- Directly and transitively affected modules (bounded BFS, `max_hops <= 4`)
- Verified impacted symbols vs. candidate impacted symbols (strictly separated)
- Related static tests (NOT runtime coverage) and existing quality/architecture findings
- **Hypothetical Risks (`is_hypothetical = true`):** e.g., if `proposed_dependency_edges` would close a cycle in the current dependency graph, it is reported strictly as a hypothetical risk and NEVER recorded as an actual repository cycle.

## 2. Bounded Read-Only Patch Intelligence (`repodna/agent/patch.py`)

`inspect_unified_diff()` parses unified diffs without ever mutating disk files or invoking `git apply`:
- Enforces `MAX_PATCH_BYTES` (1 MB), `MAX_PATCH_FILES` (100), `MAX_PATCH_HUNKS` (500), `MAX_PATCH_LINES` (20,000).
- Rejects path traversal (`..`) and absolute paths (`rejected_paths`).
- Marks binary/unsupported patches explicitly (`unsupported_files`).
- Performs **exact fail-closed in-memory projection** only (never fuzzy matching) and assigns a distinct `hypothetical_snapshot_id`.
