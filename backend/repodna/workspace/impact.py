"""Bounded cross-repository change impact propagation engine."""

from __future__ import annotations

from collections import deque

from repodna.workspace.models import (
    MAX_IMPACT_HOPS,
    MAX_IMPACT_NODES,
    ContractCompatibilityFinding,
    CrossRepositoryEdge,
    ImpactLevel,
    ResolutionStatus,
    WorkspaceAnalysisResult,
    WorkspaceImpactItem,
    WorkspaceImpactReport,
)


def compute_workspace_impact(
    result: WorkspaceAnalysisResult,
    *,
    changed_alias: str,
    changed_targets: list[str] | None = None,
    compatibility_findings: list[ContractCompatibilityFinding] | None = None,
    max_hops: int = 4,
    max_nodes: int = 200,
) -> WorkspaceImpactReport:
    """Traces bounded downstream consumer repositories impacted by changes in `changed_alias`."""
    capped_hops = min(max(max_hops, 1), MAX_IMPACT_HOPS)
    capped_nodes = min(max(max_nodes, 1), MAX_IMPACT_NODES)

    changed_ref = next((r for r in result.snapshot.repositories if r.alias == changed_alias), None)
    if changed_ref is None:
        return WorkspaceImpactReport(
            workspace_id=result.workspace_id,
            changed_repository_id="unknown",
            changed_alias=changed_alias,
            changed_targets=changed_targets or [],
            limitations=[f"Repository alias '{changed_alias}' not found in workspace snapshot."],
        )

    # Reverse adjacency: target_repo_id -> incoming edges from downstream consumer repos
    reverse_adj: dict[str, list[CrossRepositoryEdge]] = {}
    for edge in result.topology.edges:
        if edge.target_repository_id:
            reverse_adj.setdefault(edge.target_repository_id, []).append(edge)

    direct: list[WorkspaceImpactItem] = []
    transitive: list[WorkspaceImpactItem] = []
    visited: set[str] = {changed_ref.repository_id}
    queue: deque[tuple[str, int, bool, list[str], list[str]]] = deque(
        [(changed_ref.repository_id, 0, True, [], [])]
    )
    truncated = False

    while queue:
        curr_id, hop, all_verified, via_edges, ev_list = queue.popleft()
        if hop >= capped_hops:
            continue
        for edge in reverse_adj.get(curr_id, []):
            consumer_id = edge.source_repository_id
            if consumer_id in visited:
                continue
            if len(visited) >= capped_nodes:
                truncated = True
                break
            visited.add(consumer_id)
            next_hop = hop + 1
            is_verified = all_verified and (edge.resolution_status == ResolutionStatus.VERIFIED)
            if next_hop == 1:
                level = ImpactLevel.DIRECT_VERIFIED if is_verified else ImpactLevel.DIRECT_CANDIDATE
            else:
                level = ImpactLevel.TRANSITIVE_VERIFIED if is_verified else ImpactLevel.TRANSITIVE_CANDIDATE

            item = WorkspaceImpactItem(
                repository_id=consumer_id,
                repository_alias=edge.source_alias,
                impact_level=level,
                hop_distance=next_hop,
                via_edge_ids=[*via_edges, edge.edge_id],
                candidate_symbols=[edge.source_symbol_or_file] if edge.source_symbol_or_file else [],
                evidence=[*ev_list, *edge.evidence][:12],
            )
            if next_hop == 1:
                direct.append(item)
            else:
                transitive.append(item)
            queue.append((consumer_id, next_hop, is_verified, item.via_edge_ids, item.evidence))

    limitations = [
        "Cross-repository impact is derived from static package/contract/route edges and does not prove runtime failure."
    ]
    if result.snapshot.missing_or_failed_count > 0:
        limitations.append(
            f"{result.snapshot.missing_or_failed_count} workspace repository(s) were missing or failed; affected consumers may be incomplete."
        )
    if truncated:
        limitations.append(f"Impact traversal capped at {capped_nodes} nodes / {capped_hops} hops.")

    return WorkspaceImpactReport(
        workspace_id=result.workspace_id,
        changed_repository_id=changed_ref.repository_id,
        changed_alias=changed_ref.alias,
        changed_targets=changed_targets or [],
        direct_impacts=direct,
        transitive_impacts=transitive,
        compatibility_findings=compatibility_findings or [],
        truncated=truncated,
        limitations=limitations,
    )
