"""Symbol-level before/after Change Impact Analyzer with coverage-loss honesty."""

from __future__ import annotations

from repodna.brain.models import SymbolDefinition
from repodna.quality.models import (
    FindingStatus,
    QualityFinding,
    SymbolComplexityMetric,
    SymbolImpactChangeKind,
    SymbolImpactItem,
    SymbolImpactReport,
)


def compute_symbol_impact(
    *,
    before_symbols: list[SymbolDefinition],
    after_symbols: list[SymbolDefinition],
    before_complexity: list[SymbolComplexityMetric] | None = None,
    after_complexity: list[SymbolComplexityMetric] | None = None,
    before_findings: list[QualityFinding] | None = None,
    after_findings: list[QualityFinding] | None = None,
    before_snapshot_identity: str | None = None,
    after_snapshot_identity: str | None = None,
    coverage_loss_detected: bool = False,
) -> SymbolImpactReport:
    """
    Compare symbol inventories, complexity metrics, and quality findings between two snapshots.
    - Removed symbols are evaluated using `before_symbols` incoming verified/candidate references.
    - Never marks findings as resolved when `coverage_loss_detected=True`.
    """
    def _sym_key(s: SymbolDefinition) -> str:
        return f"{s.file_path}|{s.qualified_name or s.name}|{s.kind.value}"

    b_map = {_sym_key(s): s for s in before_symbols}
    a_map = {_sym_key(s): s for s in after_symbols}
    b_cc = {f"{c.file_path}|{c.qualified_name or c.symbol_name}": c.cyclomatic_complexity for c in (before_complexity or [])}
    a_cc = {f"{c.file_path}|{c.qualified_name or c.symbol_name}": c.cyclomatic_complexity for c in (after_complexity or [])}

    items: list[SymbolImpactItem] = []

    # Removed symbols (impact computed strictly from BEFORE snapshot references!)
    for key, bsym in sorted(b_map.items()):
        if key not in a_map:
            ver_files = sorted({r.file_path for r in bsym.verified_references if r.file_path != bsym.file_path})
            cand_files = sorted({r.file_path for r in bsym.candidate_references if r.file_path != bsym.file_path})
            is_breaking = bool(ver_files) or bsym.is_exported
            reason = (
                f"Removed symbol was referenced by {len(ver_files)} verified caller file(s)."
                if ver_files
                else "Removed exported/public symbol (potential breaking change for external consumers)."
                if bsym.is_exported
                else None
            )
            items.append(
                SymbolImpactItem(
                    symbol_name=bsym.name,
                    qualified_name=bsym.qualified_name,
                    file_path=bsym.file_path,
                    language=bsym.language,
                    change_kind=SymbolImpactChangeKind.REMOVED,
                    is_potential_breaking=is_breaking,
                    breaking_reason=reason,
                    verified_impacted_files=ver_files[:20],
                    candidate_impacted_files=cand_files[:20],
                    before_evidence_id=bsym.evidence_id,
                    explanation=f"Symbol '{bsym.qualified_name or bsym.name}' was removed from '{bsym.file_path}'.",
                )
            )

    # Added symbols
    for key, asym in sorted(a_map.items()):
        if key not in b_map:
            items.append(
                SymbolImpactItem(
                    symbol_name=asym.name,
                    qualified_name=asym.qualified_name,
                    file_path=asym.file_path,
                    language=asym.language,
                    change_kind=SymbolImpactChangeKind.ADDED,
                    after_evidence_id=asym.evidence_id,
                    explanation=f"Added {asym.kind.value} '{asym.qualified_name or asym.name}' in '{asym.file_path}'.",
                )
            )

    # Modified symbols (signature, visibility, complexity)
    for key in sorted(set(b_map) & set(a_map)):
        bsym = b_map[key]
        asym = a_map[key]
        ver_files = sorted({r.file_path for r in asym.verified_references if r.file_path != asym.file_path})
        cand_files = sorted({r.file_path for r in asym.candidate_references if r.file_path != asym.file_path})

        if bsym.visibility != asym.visibility:
            narrowed = bsym.is_exported and not asym.is_exported
            items.append(
                SymbolImpactItem(
                    symbol_name=asym.name,
                    qualified_name=asym.qualified_name,
                    file_path=asym.file_path,
                    language=asym.language,
                    change_kind=SymbolImpactChangeKind.VISIBILITY_CHANGED,
                    is_potential_breaking=narrowed,
                    breaking_reason="Symbol visibility narrowed from exported to non-exported." if narrowed else None,
                    verified_impacted_files=ver_files[:20],
                    candidate_impacted_files=cand_files[:20],
                    before_evidence_id=bsym.evidence_id,
                    after_evidence_id=asym.evidence_id,
                    explanation=f"Visibility changed from '{bsym.visibility}' to '{asym.visibility}'.",
                )
            )
        elif (bsym.signature or "").strip() != (asym.signature or "").strip():
            items.append(
                SymbolImpactItem(
                    symbol_name=asym.name,
                    qualified_name=asym.qualified_name,
                    file_path=asym.file_path,
                    language=asym.language,
                    change_kind=SymbolImpactChangeKind.SIGNATURE_CHANGED,
                    is_potential_breaking=bool(ver_files) or asym.is_exported,
                    breaking_reason="Declaration signature changed on exported or referenced symbol." if (ver_files or asym.is_exported) else None,
                    verified_impacted_files=ver_files[:20],
                    candidate_impacted_files=cand_files[:20],
                    before_evidence_id=bsym.evidence_id,
                    after_evidence_id=asym.evidence_id,
                    explanation=f"Signature changed on '{asym.qualified_name or asym.name}'.",
                )
            )

        cc_k = f"{asym.file_path}|{asym.qualified_name or asym.name}"
        cb, ca = b_cc.get(cc_k), a_cc.get(cc_k)
        if cb is not None and ca is not None and cb != ca:
            items.append(
                SymbolImpactItem(
                    symbol_name=asym.name,
                    qualified_name=asym.qualified_name,
                    file_path=asym.file_path,
                    language=asym.language,
                    change_kind=SymbolImpactChangeKind.COMPLEXITY_CHANGED,
                    complexity_before=cb,
                    complexity_after=ca,
                    before_evidence_id=bsym.evidence_id,
                    after_evidence_id=asym.evidence_id,
                    explanation=f"Cyclomatic complexity changed from {cb} to {ca} ({ca - cb:+d}).",
                )
            )

    # Quality finding regressions & resolutions (guarded against coverage loss!)
    if before_findings is not None and after_findings is not None:
        bf_active = {f.finding_id: f for f in before_findings if f.status == FindingStatus.ACTIVE}
        af_active = {f.finding_id: f for f in after_findings if f.status == FindingStatus.ACTIVE}
        for fid, nf in sorted(af_active.items()):
            if fid not in bf_active:
                items.append(
                    SymbolImpactItem(
                        symbol_name=nf.symbol_name or nf.rule_id,
                        file_path=nf.file_path,
                        language=nf.language,
                        change_kind=SymbolImpactChangeKind.QUALITY_REGRESSION,
                        explanation=f"New {nf.rule_id} finding: {nf.explanation}",
                    )
                )
        for fid, of in sorted(bf_active.items()):
            if fid not in af_active:
                kind = (
                    SymbolImpactChangeKind.UNKNOWN_COVERAGE_LOSS
                    if coverage_loss_detected
                    else SymbolImpactChangeKind.QUALITY_RESOLVED
                )
                items.append(
                    SymbolImpactItem(
                        symbol_name=of.symbol_name or of.rule_id,
                        file_path=of.file_path,
                        language=of.language,
                        change_kind=kind,
                        explanation=(
                            f"Previous {of.rule_id} finding cannot be confirmed resolved due to coverage loss."
                            if coverage_loss_detected
                            else f"Resolved {of.rule_id} finding in '{of.file_path}'."
                        ),
                    )
                )

    breaking_cnt = sum(1 for it in items if it.is_potential_breaking)
    summary = (
        f"Symbol impact: {len(items)} change(s) detected"
        + (f", {breaking_cnt} potential breaking change(s)." if breaking_cnt else ".")
        + (" Coverage loss detected; missing findings marked unknown." if coverage_loss_detected else "")
    )
    return SymbolImpactReport(
        before_snapshot_identity=before_snapshot_identity,
        after_snapshot_identity=after_snapshot_identity,
        total_changes=len(items),
        potential_breaking_count=breaking_cnt,
        coverage_loss_detected=coverage_loss_detected,
        items=items[:200],
        summary_text=summary,
    )
