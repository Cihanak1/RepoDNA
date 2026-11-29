# Content-Addressable Context Blocks & Acknowledged Delta Packs

## 1. Content-Addressable Block Identity (`repodna/agent/context.py`)

Every `ContextBlock` carries:
- `block_id`: deterministic hash of `(snapshot_id, scope, content_hash)`
- `content_hash`: SHA-256[:16] of canonical JSON `(block_type, scope, payload)`
- `snapshot_id`, `scope`, `block_type`, `evidence_ids`

## 2. Acknowledged Delta Protocol (`repodna/agent/deltas.py`)

RepoDNA **never assumes** an AI agent still holds previously returned blocks in its context window (accounting for compaction, eviction, or session restarts).
- Clients explicitly pass `known_block_ids` and optional `known_block_hashes` + `previous_snapshot_id`.
- `build_delta_pack()` returns `added_blocks`, `updated_blocks`, `invalidated_block_ids`, `unchanged_block_references`, and `required_dependencies`.
- If the client acknowledges no matching blocks, RepoDNA safely returns `mode = "full_fallback"` with a self-contained pack.
- `reconstruct_blocks_from_delta()` reconstructs a block list semantically identical to the full `ContextPack` (verified by unit and differential tests).
- Savings report `full_response_bytes`, `delta_response_bytes`, `repeated_context_bytes_avoided`, `full_counted_tokens`, and `delta_counted_tokens` separately from per-call MCP tool overhead.
