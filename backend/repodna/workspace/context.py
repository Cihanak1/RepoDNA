"""Workspace-aware AI Agent Context Compiler with strict global token budget & attribution.

Invariants:
- Enforces ONE global token budget across all repositories in the workspace (never per-repo full budget).
- Applies a 10% safety margin for estimated token counts (`tokenizer_mode = "estimated"`).
- Every emitted block carries explicit `repository_id` and `repository_alias` attribution.
- Scoped strictly to `result.workspace_id` (zero cross-workspace leakage).
"""

from __future__ import annotations

import hashlib
import math
import re

from repodna.workspace.models import (
    WorkspaceAnalysisResult,
    WorkspaceContextBlock,
    WorkspaceContextPack,
)

_TOKEN_WORD_RE = re.compile(r"[a-zA-Z0-9_çğıöşüÇĞİÖŞÜ]+")


def _estimate_tokens(text: str) -> int:
    # Conservative 4-chars-per-token estimate with 10% safety margin
    raw = max(1, math.ceil(len(text) / 4.0))
    return math.ceil(raw * 1.1)


def _normalize_terms(text: str) -> set[str]:
    lowered = text.lower().replace("ı", "i").replace("İ", "i")
    return {m.group(0) for m in _TOKEN_WORD_RE.finditer(lowered) if len(m.group(0)) >= 2}


def _score_relevance(task_terms: set[str], candidate_text: str) -> int:
    if not task_terms:
        return 1
    cand_terms = _normalize_terms(candidate_text)
    return len(task_terms & cand_terms)


def compile_workspace_context(
    result: WorkspaceAnalysisResult,
    *,
    task: str,
    token_budget: int = 2048,
) -> WorkspaceContextPack:
    """Packs the highest-relevance cross-repository blocks within a single global token budget."""
    budget = max(256, min(token_budget, 32768))
    task_terms = _normalize_terms(task)

    scored_candidates: list[tuple[int, WorkspaceContextBlock]] = []

    def _add_candidate(
        repo_id: str,
        repo_alias: str,
        category: str,
        title: str,
        content: str,
        evidence: list[str],
        priority_boost: int = 0,
    ) -> None:
        est = _estimate_tokens(f"{title}\n{content}")
        bid = f"wblk_{hashlib.sha256(f'{result.workspace_id}|{repo_id}|{category}|{title}'.encode()).hexdigest()[:12]}"
        score = _score_relevance(task_terms, f"{repo_alias} {category} {title} {content}") + priority_boost
        scored_candidates.append(
            (
                score,
                WorkspaceContextBlock(
                    block_id=bid,
                    repository_id=repo_id,
                    repository_alias=repo_alias,
                    category=category,
                    title=title,
                    content=content,
                    estimated_tokens=est,
                    evidence=evidence,
                ),
            )
        )

    # 1. Repository summaries
    for ref in result.snapshot.repositories:
        body = (
            f"Repository '{ref.alias}' ({ref.display_name}) status={ref.status.value}, "
            f"languages={','.join(ref.languages) or 'none'}, files={ref.total_files}, "
            f"health={ref.health_score} ({ref.health_grade}), commit={ref.commit_sha or 'nogit'}."
        )
        _add_candidate(
            ref.repository_id,
            ref.alias,
            "repository_overview",
            f"Repository: {ref.alias}",
            body,
            [f"snapshot:{ref.snapshot_id or 'none'}"],
            priority_boost=2,
        )

    # 2. Cross-repository edges
    for edge in result.topology.edges:
        body = (
            f"{edge.source_alias} --[{edge.kind.value} / {edge.resolution_status.value}]--> "
            f"{edge.target_alias or 'external'} ({edge.source_symbol_or_file} -> {edge.target_symbol_or_file}). "
            f"{edge.note}"
        ).strip()
        _add_candidate(
            edge.source_repository_id,
            edge.source_alias,
            "cross_repo_edge",
            f"Edge: {edge.source_alias} -> {edge.target_alias or 'external'}",
            body,
            edge.evidence[:4],
            priority_boost=3 if edge.resolution_status.value == "VERIFIED" else 1,
        )

    # 3. API contracts
    for ctr in result.contracts:
        ops_summary = ", ".join(f"{o.method} {o.path}" for o in ctr.operations[:8])
        body = (
            f"Contract '{ctr.title}' ({ctr.format}, {ctr.support_status}) at {ctr.file_path}: "
            f"{len(ctr.operations)} operation(s) [{ops_summary}]."
        )
        _add_candidate(
            ctr.repository_id,
            ctr.repository_alias,
            "api_contract",
            f"Contract: {ctr.repository_alias}/{ctr.file_path}",
            body,
            [f"{ctr.repository_alias}:{ctr.file_path}"],
            priority_boost=3,
        )

    # 4. Workspace policy findings
    for pf in result.policy_report.findings:
        _add_candidate(
            result.workspace_id,
            pf.source_alias or "workspace",
            "workspace_policy",
            f"Policy [{pf.verdict.value}]: {pf.rule_id}",
            pf.message,
            pf.evidence[:4],
            priority_boost=4,
        )

    # Sort deterministically by relevance descending, then block_id
    scored_candidates.sort(key=lambda pair: (-pair[0], pair[1].block_id))

    selected: list[WorkspaceContextBlock] = []
    used_tokens = 0
    omitted = 0

    for _, blk in scored_candidates:
        if used_tokens + blk.estimated_tokens <= budget:
            selected.append(blk)
            used_tokens += blk.estimated_tokens
        else:
            omitted += 1

    limitations = [
        "Token counts are conservative estimates (with 10% safety margin), not exact LLM provider billing tokens.",
        *result.limitations,
    ]

    return WorkspaceContextPack(
        workspace_id=result.workspace_id,
        workspace_snapshot_id=result.snapshot.workspace_snapshot_id,
        task=task,
        token_budget=budget,
        used_tokens=used_tokens,
        tokenizer_mode="estimated",
        blocks=selected,
        omitted_count=omitted,
        limitations=limitations,
    )
