"""Declarative zero-execution Workspace Architecture Guardian policy engine."""

from __future__ import annotations

from repodna.workspace.models import (
    CompatibilityClassification,
    ContractCompatibilityFinding,
    ResolutionStatus,
    WorkspaceManifest,
    WorkspacePolicyFinding,
    WorkspacePolicyKind,
    WorkspacePolicyReport,
    WorkspacePolicyVerdict,
    WorkspaceSnapshot,
    WorkspaceTopologyGraph,
)


def evaluate_workspace_policies(
    *,
    manifest: WorkspaceManifest,
    snapshot: WorkspaceSnapshot,
    topology: WorkspaceTopologyGraph,
    compatibility_findings: list[ContractCompatibilityFinding] | None = None,
) -> WorkspacePolicyReport:
    """Evaluates declarative workspace policies.

    Critical invariant:
    - If any repository member is missing/inaccessible/failed, workspace policy verdict
      cannot be PASS; it MUST be INCONCLUSIVE (or FAIL if a verified violation already exists).
    - Candidate edges are advisory (WARNING) unless `rule.enforce_on_candidates` is True.
    """
    findings: list[WorkspacePolicyFinding] = []
    has_fail = False
    has_warning = False

    for rule in manifest.policies:
        if rule.kind == WorkspacePolicyKind.FORBIDDEN_REPO_DEPENDENCY:
            src_alias = str(rule.params.get("from_alias", ""))
            dst_alias = str(rule.params.get("to_alias", ""))
            for edge in topology.edges:
                if edge.source_alias == src_alias and edge.target_alias == dst_alias:
                    is_verified = edge.resolution_status == ResolutionStatus.VERIFIED
                    if is_verified or rule.enforce_on_candidates:
                        verdict = WorkspacePolicyVerdict.FAIL if rule.severity == "critical" else WorkspacePolicyVerdict.WARNING
                    else:
                        verdict = WorkspacePolicyVerdict.WARNING
                    has_fail = has_fail or (verdict == WorkspacePolicyVerdict.FAIL)
                    has_warning = has_warning or (verdict == WorkspacePolicyVerdict.WARNING)
                    findings.append(
                        WorkspacePolicyFinding(
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            verdict=verdict,
                            message=f"Forbidden dependency '{src_alias}' -> '{dst_alias}' detected ({edge.resolution_status.value}).",
                            source_alias=src_alias,
                            target_alias=dst_alias,
                            evidence=edge.evidence,
                        )
                    )

        elif rule.kind == WorkspacePolicyKind.NO_CIRCULAR_REPO_DEPENDENCIES:
            target_cycles = topology.candidate_cycles if rule.enforce_on_candidates else topology.verified_cycles
            for cyc in target_cycles:
                verdict = WorkspacePolicyVerdict.FAIL if rule.severity == "critical" else WorkspacePolicyVerdict.WARNING
                has_fail = has_fail or (verdict == WorkspacePolicyVerdict.FAIL)
                has_warning = has_warning or (verdict == WorkspacePolicyVerdict.WARNING)
                findings.append(
                    WorkspacePolicyFinding(
                        rule_id=rule.rule_id,
                        kind=rule.kind,
                        severity=rule.severity,
                        verdict=verdict,
                        message=f"Circular cross-repository dependency: {' -> '.join(cyc.repository_aliases)}.",
                        evidence=cyc.edge_ids,
                    )
                )

        elif rule.kind == WorkspacePolicyKind.MAX_CROSS_REPO_COUPLING:
            max_out = int(rule.params.get("max_outgoing", 5))
            counts: dict[str, int] = {}
            for edge in topology.edges:
                if edge.resolution_status == ResolutionStatus.VERIFIED or rule.enforce_on_candidates:
                    counts[edge.source_alias] = counts.get(edge.source_alias, 0) + 1
            for alias, cnt in sorted(counts.items()):
                if cnt > max_out:
                    verdict = WorkspacePolicyVerdict.FAIL if rule.severity == "critical" else WorkspacePolicyVerdict.WARNING
                    has_fail = has_fail or (verdict == WorkspacePolicyVerdict.FAIL)
                    has_warning = has_warning or (verdict == WorkspacePolicyVerdict.WARNING)
                    findings.append(
                        WorkspacePolicyFinding(
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            verdict=verdict,
                            message=f"Repository '{alias}' has {cnt} outgoing cross-repo edges (max {max_out}).",
                            source_alias=alias,
                        )
                    )

        elif rule.kind == WorkspacePolicyKind.API_COMPATIBILITY_ENFORCEMENT:
            for cf in compatibility_findings or []:
                if cf.classification == CompatibilityClassification.BREAKING:
                    verdict = WorkspacePolicyVerdict.FAIL if rule.severity == "critical" else WorkspacePolicyVerdict.WARNING
                    has_fail = has_fail or (verdict == WorkspacePolicyVerdict.FAIL)
                    has_warning = has_warning or (verdict == WorkspacePolicyVerdict.WARNING)
                    findings.append(
                        WorkspacePolicyFinding(
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            verdict=verdict,
                            message=f"Breaking contract change in '{cf.provider_alias}' ({cf.endpoint}): {cf.message}",
                            source_alias=cf.provider_alias,
                            evidence=[cf.evidence],
                        )
                    )

    incomplete_reason: str | None = None
    if snapshot.missing_or_failed_count > 0:
        incomplete_reason = (
            f"{snapshot.missing_or_failed_count} repository member(s) missing/inaccessible/failed; "
            "workspace policy cannot be certified PASS."
        )

    if has_fail:
        overall = WorkspacePolicyVerdict.FAIL
    elif incomplete_reason is not None:
        overall = WorkspacePolicyVerdict.INCONCLUSIVE
    elif has_warning:
        overall = WorkspacePolicyVerdict.WARNING
    else:
        overall = WorkspacePolicyVerdict.PASS

    return WorkspacePolicyReport(
        workspace_id=manifest.workspace_id,
        verdict=overall,
        findings=findings,
        evaluated_rules=len(manifest.policies),
        incomplete_reason=incomplete_reason,
    )
