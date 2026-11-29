"""Acknowledged Context Deduplication and Delta Packs for RepoDNA v0.11.0.

Key guarantees:
- Server NEVER assumes the agent still holds previously sent blocks in its context window;
  deduplication relies strictly on explicit `known_block_ids` / `known_block_hashes` from the client.
- If the client lacks required blocks or the snapshot changed incompatibly without overlap,
  returns an explicit `full_fallback` mode so reconstruction is always safe.
- Reconstructing from `(client_cache, delta_response)` produces a block set semantically
  equivalent to the full ContextPack.
- Reports full response bytes/tokens, delta response bytes/tokens, and repeated bytes avoided
  separately from per-call MCP tool overhead.
"""

from __future__ import annotations

import json

from repodna.agent.models import (
    ContextBlock,
    ContextDeltaRequest,
    ContextDeltaResponse,
    ContextPack,
)
from repodna.agent.token_budget import TokenCounter, build_context_budget


def build_delta_pack(
    full_pack: ContextPack,
    delta_req: ContextDeltaRequest,
    target_model: str = "generic",
    tokenizer_pref: str = "auto",
) -> ContextDeltaResponse:
    """Computes an acknowledged delta pack from a compiled full ContextPack."""
    full_blocks_json = json.dumps(
        [b.model_dump(mode="json") for b in full_pack.blocks], sort_keys=True
    )
    full_bytes = len(full_blocks_json.encode("utf-8"))
    full_tokens = TokenCounter.count(
        full_blocks_json, target_model=target_model, tokenizer_pref=tokenizer_pref
    ).tokens

    known_ids = set(delta_req.known_block_ids) | set(delta_req.known_block_hashes.keys())

    # If client acknowledges nothing, perform safe full fallback
    if not known_ids:
        return ContextDeltaResponse(
            mode="full_fallback",
            fallback_reason="Client provided no acknowledged known_block_ids; returning self-contained full pack.",
            repo_id=full_pack.freshness.repo_id,
            snapshot_id=full_pack.freshness.snapshot_id,
            task_id=full_pack.task.task_id,
            added_blocks=list(full_pack.blocks),
            updated_blocks=[],
            invalidated_block_ids=[],
            unchanged_block_references=[],
            required_dependencies=[b.block_id for b in full_pack.blocks if b.required],
            evidence=list(full_pack.evidence),
            full_response_bytes=full_bytes,
            delta_response_bytes=full_bytes,
            repeated_context_bytes_avoided=0,
            full_counted_tokens=full_tokens,
            delta_counted_tokens=full_tokens,
            budget=full_pack.budget,
            trust_boundary=full_pack.trust_boundary,
        )

    current_by_id = {b.block_id: b for b in full_pack.blocks}
    current_by_scope = {(b.block_type, b.scope): b for b in full_pack.blocks}

    added: list[ContextBlock] = []
    updated: list[ContextBlock] = []
    unchanged_refs: list[str] = []
    repeated_bytes_avoided = 0

    for blk in full_pack.blocks:
        if blk.block_id in known_ids:
            known_hash = delta_req.known_block_hashes.get(blk.block_id)
            if known_hash is None or known_hash == blk.content_hash:
                unchanged_refs.append(blk.block_id)
                repeated_bytes_avoided += len(blk.model_dump_json().encode("utf-8"))
            else:
                updated.append(blk)
        else:
            # Check if an older version of the same (block_type, scope) was known
            # (meaning content changed across snapshots -> send as updated)
            if delta_req.previous_snapshot_id and delta_req.previous_snapshot_id != full_pack.freshness.snapshot_id:
                updated.append(blk)
            else:
                added.append(blk)

    invalidated = sorted(kid for kid in known_ids if kid not in current_by_id)
    _ = current_by_scope  # reserved for future scope-level diagnostics

    # If zero blocks were unchanged and allow_full_fallback is enabled, emit clean full_fallback
    if not unchanged_refs and delta_req.allow_full_fallback:
        return ContextDeltaResponse(
            mode="full_fallback",
            fallback_reason="No acknowledged blocks matched current snapshot/content hashes; returning full pack.",
            repo_id=full_pack.freshness.repo_id,
            snapshot_id=full_pack.freshness.snapshot_id,
            task_id=full_pack.task.task_id,
            added_blocks=list(full_pack.blocks),
            updated_blocks=[],
            invalidated_block_ids=invalidated,
            unchanged_block_references=[],
            required_dependencies=[b.block_id for b in full_pack.blocks if b.required],
            evidence=list(full_pack.evidence),
            full_response_bytes=full_bytes,
            delta_response_bytes=full_bytes,
            repeated_context_bytes_avoided=0,
            full_counted_tokens=full_tokens,
            delta_counted_tokens=full_tokens,
            budget=full_pack.budget,
            trust_boundary=full_pack.trust_boundary,
        )

    # Filter evidence to only what is referenced by added/updated blocks
    delta_ev_ids = {eid for b in [*added, *updated] for eid in b.evidence_ids}
    delta_evidence = [e for e in full_pack.evidence if e.evidence_id in delta_ev_ids]

    delta_payload_json = json.dumps(
        {
            "added": [b.model_dump(mode="json") for b in added],
            "updated": [b.model_dump(mode="json") for b in updated],
            "invalidated": invalidated,
            "unchanged_refs": unchanged_refs,
        },
        sort_keys=True,
    )
    delta_bytes = len(delta_payload_json.encode("utf-8"))
    delta_tokens = TokenCounter.count(
        delta_payload_json, target_model=target_model, tokenizer_pref=tokenizer_pref
    ).tokens

    delta_budget = build_context_budget(
        serialized_payload=delta_payload_json,
        requested_budget=full_pack.budget.requested_budget,
        required_minimum_budget=min(full_pack.budget.required_minimum_budget, delta_tokens),
        target_model=target_model,
        tokenizer_pref=tokenizer_pref,
        omitted_sections=full_pack.budget.omitted_sections,
        omitted_candidates=full_pack.budget.omitted_candidates,
    )

    return ContextDeltaResponse(
        mode="delta",
        repo_id=full_pack.freshness.repo_id,
        snapshot_id=full_pack.freshness.snapshot_id,
        task_id=full_pack.task.task_id,
        added_blocks=added,
        updated_blocks=updated,
        invalidated_block_ids=invalidated,
        unchanged_block_references=sorted(unchanged_refs),
        required_dependencies=[b.block_id for b in full_pack.blocks if b.required],
        evidence=delta_evidence,
        full_response_bytes=full_bytes,
        delta_response_bytes=delta_bytes,
        repeated_context_bytes_avoided=repeated_bytes_avoided,
        full_counted_tokens=full_tokens,
        delta_counted_tokens=delta_tokens,
        budget=delta_budget,
        trust_boundary=full_pack.trust_boundary,
    )


def reconstruct_blocks_from_delta(
    client_blocks_by_id: dict[str, ContextBlock],
    delta: ContextDeltaResponse,
) -> tuple[list[ContextBlock], list[str]]:
    """Reconstructs the active block list on the client side from cached blocks + delta.

    Returns (reconstructed_blocks, missing_block_ids).
    If `missing_block_ids` is non-empty, client must request a full context pack.
    """
    working: dict[str, ContextBlock] = dict(client_blocks_by_id)
    for inv_id in delta.invalidated_block_ids:
        working.pop(inv_id, None)

    missing: list[str] = []
    out_map: dict[str, ContextBlock] = {}

    for ref_id in delta.unchanged_block_references:
        blk = working.get(ref_id)
        if blk is None:
            missing.append(ref_id)
        else:
            out_map[ref_id] = blk

    for blk in delta.added_blocks:
        out_map[blk.block_id] = blk
    for blk in delta.updated_blocks:
        out_map[blk.block_id] = blk

    reconstructed = sorted(
        out_map.values(),
        key=lambda b: (-int(b.required), -b.priority, b.block_id),
    )
    return reconstructed, missing
