# Repository Map & Token-Budgeted Context Compiler

## 1. Repository Map Compiler (`repodna/agent/repo_map.py`)

Compiles deterministic, bounded, token-aware repository maps in 6 modes:
`overview`, `task-focused`, `symbol-focused`, `architecture-focused`, `test-focused`, `change-focused`.

- **Signatures First:** Exports public/exported symbol signatures, line ranges, evidence IDs, entrypoints, architectural boundaries, related static tests, and quality signals. Full source bodies are never dumped into default maps.
- **Coverage Transparency:** Explicitly lists `supported_languages`, `partial_static_languages`, `unsupported_languages`, and `coverage_limitations`.

## 2. Context Compiler (`repodna/agent/context.py`)

Compiles structured `ContextPack` responses composed of content-addressable `ContextBlock`s:
- Required high-priority blocks: `task_summary`, `repo_overview`, critical `constraint` blocks (preserved even under tight budgets).
- Ranked candidate blocks: `file`, `verified_ref`, `candidate_ref` (strictly separated), `test`, `quality`, `live_change`, plus deduplicated `evidence`, `known_unknowns`, and `suggested_next_inspections`.
- **Final Serialized Payload Verification:** After greedy packing against `effective_budget`, the final rendered payload is re-counted; lowest-priority non-required blocks are trimmed if needed.
- **Continuation Cursors:** When candidates are omitted, an HMAC-signed `ContinuationCursor` bound to `(repo_id, snapshot_id, task_id, offset)` is emitted. Cross-repository, stale-snapshot, or tampered cursors are rejected cleanly.
