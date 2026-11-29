"""Explainable Technical Debt Synthesis (weighted signal index, zero fake time estimates)."""

from __future__ import annotations

from collections import defaultdict

from repodna.quality.models import (
    FindingCategory,
    FindingStatus,
    QualityConfidence,
    QualityFinding,
    TechnicalDebtItem,
    TechnicalDebtSummary,
)

_WEIGHTS = {
    FindingCategory.COMPLEXITY: 2.0,
    FindingCategory.DUPLICATION: 1.5,
    FindingCategory.UNUSED_CODE: 1.0,
    FindingCategory.COUPLING: 1.5,
    FindingCategory.TEST_GAP: 1.0,
    FindingCategory.SECURITY_SIGNAL: 2.5,
    FindingCategory.COVERAGE: 0.0,
}


def compute_technical_debt(
    *,
    findings: list[QualityFinding],
    supported_files_count: int,
    total_files_count: int,
    lang_by_file: dict[str, str],
) -> TechnicalDebtSummary:
    """Aggregate active quality findings into transparent, per-file weighted technical debt hotspots."""
    active = [f for f in findings if f.status == FindingStatus.ACTIVE]
    by_file: dict[str, list[QualityFinding]] = defaultdict(list)
    for f in active:
        by_file[f.file_path].append(f)

    hotspots: list[TechnicalDebtItem] = []
    total_index = 0.0
    for fp, items in by_file.items():
        score = round(sum(_WEIGHTS.get(it.category, 1.0) for it in items), 2)
        if score <= 0.0:
            continue
        total_index += score
        cats = sorted({it.category.value for it in items})
        hotspots.append(
            TechnicalDebtItem(
                file_path=fp,
                language=lang_by_file.get(fp, items[0].language),
                debt_index=score,
                contributing_signals=cats,
                finding_ids=[it.finding_id for it in items[:25]],
                suggested_action=items[0].suggested_action,
            )
        )

    hotspots.sort(key=lambda h: (-h.debt_index, h.file_path))
    cov_pct = round((supported_files_count / max(1, total_files_count)) * 100.0, 1)
    conf = (
        QualityConfidence.HIGH
        if cov_pct >= 80.0
        else QualityConfidence.MEDIUM
        if cov_pct >= 50.0
        else QualityConfidence.LOW
    )
    return TechnicalDebtSummary(
        total_debt_index=round(total_index, 2),
        coverage_pct=cov_pct,
        confidence=conf,
        hotspots=hotspots[:50],
    )
