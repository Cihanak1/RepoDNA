"""Configurable Code Quality Rule Engine with line-movement-resistant finding identities."""

from __future__ import annotations

from repodna.parsers.capabilities import CapabilityLevel
from repodna.quality.config import get_rule_config
from repodna.quality.models import (
    DuplicateAnalysisSummary,
    FindingCategory,
    FindingStatus,
    QualityConfidence,
    QualityConfig,
    QualityFinding,
    SecuritySignal,
    SymbolComplexityMetric,
    TestMappingSummary,
    TestRelationshipKind,
    UnusedCodeCandidate,
)
from repodna.schemas.models import AnalysisResult, SeverityLevel


def _find_suppression(
    cfg: QualityConfig, rule_id: str, file_path: str, symbol_name: str | None
) -> str | None:
    norm = file_path.replace("\\", "/")
    for sup in cfg.suppressions:
        if sup.rule_id != rule_id:
            continue
        if sup.file_path.replace("\\", "/") != norm:
            continue
        if sup.symbol_name is None or sup.symbol_name == symbol_name:
            return sup.reason
    return None


def _is_excluded_path(cfg: QualityConfig, file_path: str) -> bool:
    norm = file_path.replace("\\", "/")
    for pat in cfg.exclude_paths:
        cleaned = pat.replace("\\", "/").strip("/")
        if cleaned and (norm == cleaned or norm.startswith(cleaned + "/") or cleaned in norm):
            return True
    return False


def evaluate_quality_rules(
    *,
    analysis: AnalysisResult,
    config: QualityConfig,
    ruleset_fingerprint: str,
    complexity_metrics: list[SymbolComplexityMetric],
    duplicates: DuplicateAnalysisSummary,
    unused_candidates: list[UnusedCodeCandidate],
    test_mapping: TestMappingSummary,
    security_signals: list[SecuritySignal],
) -> list[QualityFinding]:
    """Evaluate all enabled quality rules and produce deterministic, deduplicated findings."""
    snap_id = analysis.performance.snapshot_identity if analysis.performance else None
    findings: list[QualityFinding] = []

    def _add(finding: QualityFinding) -> None:
        if _is_excluded_path(config, finding.file_path):
            return
        sup_reason = _find_suppression(config, finding.rule_id, finding.file_path, finding.symbol_name)
        if sup_reason is not None:
            finding = finding.model_copy(
                update={"status": FindingStatus.SUPPRESSED, "suppression_reason": sup_reason}
            )
        findings.append(finding)

    # QUAL-001..004: Complexity & Size Metrics
    r1 = get_rule_config(config, "QUAL-001")
    r2 = get_rule_config(config, "QUAL-002")
    r3 = get_rule_config(config, "QUAL-003")
    r4 = get_rule_config(config, "QUAL-004")

    max_cc = r1.max_cyclomatic if r1.max_cyclomatic is not None else 15
    max_nest = r2.max_nesting_depth if r2.max_nesting_depth is not None else 4
    max_len = r3.max_function_length if r3.max_function_length is not None else 80
    max_params = r4.max_parameters if r4.max_parameters is not None else 6

    for cm in complexity_metrics:
        if cm.capability == CapabilityLevel.UNSUPPORTED:
            continue
        sym_key = cm.qualified_name or cm.symbol_name
        ev_ids = [cm.evidence_id] if cm.evidence_id else []

        if r1.enabled and cm.cyclomatic_complexity is not None and cm.cyclomatic_complexity > max_cc:
            sev = r1.severity or (SeverityLevel.CRITICAL if cm.cyclomatic_complexity >= max_cc * 2 else SeverityLevel.WARNING)
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-001", file_path=cm.file_path, symbol_key=sym_key
                    ),
                    rule_id="QUAL-001",
                    category=FindingCategory.COMPLEXITY,
                    severity=sev,
                    confidence=QualityConfidence.HIGH if not cm.has_syntax_error else QualityConfidence.LOW,
                    language=cm.language,
                    symbol_id=cm.symbol_id,
                    symbol_name=cm.symbol_name,
                    file_path=cm.file_path,
                    line_start=cm.line_start,
                    line_end=cm.line_end,
                    evidence_ids=ev_ids,
                    explanation=(
                        f"'{sym_key}' has cyclomatic complexity {cm.cyclomatic_complexity} "
                        f"(threshold: {max_cc}; nesting-weighted: {cm.nesting_weighted_complexity})."
                    ),
                    metric_values={
                        "cyclomatic_complexity": cm.cyclomatic_complexity,
                        "nesting_weighted_complexity": cm.nesting_weighted_complexity,
                        "threshold": max_cc,
                    },
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status=cm.capability.value,
                    suggested_action="Extract cohesive helper functions or simplify branch conditions.",
                )
            )

        if r2.enabled and cm.max_nesting_depth is not None and cm.max_nesting_depth > max_nest:
            sev = r2.severity or SeverityLevel.WARNING
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-002", file_path=cm.file_path, symbol_key=sym_key
                    ),
                    rule_id="QUAL-002",
                    category=FindingCategory.COMPLEXITY,
                    severity=sev,
                    confidence=QualityConfidence.HIGH if not cm.has_syntax_error else QualityConfidence.LOW,
                    language=cm.language,
                    symbol_id=cm.symbol_id,
                    symbol_name=cm.symbol_name,
                    file_path=cm.file_path,
                    line_start=cm.line_start,
                    line_end=cm.line_end,
                    evidence_ids=ev_ids,
                    explanation=f"'{sym_key}' reaches control-flow nesting depth {cm.max_nesting_depth} (threshold: {max_nest}).",
                    metric_values={"max_nesting_depth": cm.max_nesting_depth, "threshold": max_nest},
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status=cm.capability.value,
                    suggested_action="Use guard clauses / early returns or extract nested blocks.",
                )
            )

        if r3.enabled and cm.function_length > max_len:
            sev = r3.severity or SeverityLevel.WARNING
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-003", file_path=cm.file_path, symbol_key=sym_key
                    ),
                    rule_id="QUAL-003",
                    category=FindingCategory.COMPLEXITY,
                    severity=sev,
                    confidence=QualityConfidence.HIGH,
                    language=cm.language,
                    symbol_id=cm.symbol_id,
                    symbol_name=cm.symbol_name,
                    file_path=cm.file_path,
                    line_start=cm.line_start,
                    line_end=cm.line_end,
                    evidence_ids=ev_ids,
                    explanation=f"'{sym_key}' spans {cm.function_length} lines (logical SLOC: {cm.logical_sloc}, threshold: {max_len}).",
                    metric_values={"function_length": cm.function_length, "logical_sloc": cm.logical_sloc, "threshold": max_len},
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status=cm.capability.value,
                    suggested_action="Decompose into smaller single-responsibility functions.",
                )
            )

        if r4.enabled and cm.parameter_count is not None and cm.parameter_count > max_params:
            sev = r4.severity or SeverityLevel.INFO
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-004", file_path=cm.file_path, symbol_key=sym_key
                    ),
                    rule_id="QUAL-004",
                    category=FindingCategory.COMPLEXITY,
                    severity=sev,
                    confidence=QualityConfidence.HIGH,
                    language=cm.language,
                    symbol_id=cm.symbol_id,
                    symbol_name=cm.symbol_name,
                    file_path=cm.file_path,
                    line_start=cm.line_start,
                    line_end=cm.line_end,
                    evidence_ids=ev_ids,
                    explanation=f"'{sym_key}' declares {cm.parameter_count} parameters (threshold: {max_params}).",
                    metric_values={"parameter_count": cm.parameter_count, "threshold": max_params},
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status=cm.capability.value,
                    suggested_action="Group related parameters into a typed options/request object.",
                )
            )

    # QUAL-005: Duplicate Code Groups
    r5 = get_rule_config(config, "QUAL-005")
    if r5.enabled:
        for grp in duplicates.groups:
            if not grp.locations:
                continue
            first = grp.locations[0]
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-005",
                        file_path=first.file_path,
                        symbol_key=grp.clone_group_id,
                    ),
                    rule_id="QUAL-005",
                    category=FindingCategory.DUPLICATION,
                    severity=r5.severity or SeverityLevel.WARNING,
                    confidence=grp.confidence,
                    language=grp.language,
                    symbol_name=grp.clone_group_id,
                    file_path=first.file_path,
                    line_start=first.line_start,
                    line_end=first.line_end,
                    explanation=grp.explanation,
                    metric_values={
                        "clone_type": grp.clone_type.value,
                        "token_count": grp.token_count,
                        "occurrence_count": grp.occurrence_count,
                    },
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status="partial" if duplicates.incomplete_coverage else "supported",
                    suggested_action="Review duplicate blocks and extract shared helper if business intent is identical.",
                )
            )

    # QUAL-006: Unused Code Candidates
    r6 = get_rule_config(config, "QUAL-006")
    if r6.enabled:
        for uc in unused_candidates:
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-006",
                        file_path=uc.file_path,
                        symbol_key=uc.qualified_name or uc.symbol_name,
                    ),
                    rule_id="QUAL-006",
                    category=FindingCategory.UNUSED_CODE,
                    severity=r6.severity or SeverityLevel.INFO,
                    confidence=uc.confidence,
                    language=uc.language,
                    symbol_id=uc.symbol_id,
                    symbol_name=uc.symbol_name,
                    file_path=uc.file_path,
                    line_start=uc.line_start,
                    line_end=uc.line_end,
                    evidence_ids=[uc.evidence_id] if uc.evidence_id else [],
                    explanation=uc.explanation,
                    metric_values={"incoming_references": uc.incoming_reference_count, "category": uc.category.value},
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status="partial",
                    suggested_action="Verify no dynamic/reflection callers exist before removing or deprecating.",
                )
            )

    # QUAL-007: High Coupling Module Hotspot
    r7 = get_rule_config(config, "QUAL-007")
    if r7.enabled:
        for fnode in analysis.files:
            if fnode.fan_out >= 8:
                _add(
                    QualityFinding(
                        finding_id=QualityFinding.compute_stable_id(
                            rule_id="QUAL-007", file_path=fnode.id, symbol_key="module"
                        ),
                        rule_id="QUAL-007",
                        category=FindingCategory.COUPLING,
                        severity=r7.severity or SeverityLevel.WARNING,
                        confidence=QualityConfidence.HIGH,
                        language=fnode.language,
                        file_path=fnode.id,
                        line_start=1,
                        line_end=max(1, fnode.lines_total),
                        explanation=f"Module '{fnode.id}' has high efferent coupling (fan_out={fnode.fan_out}, instability={fnode.instability:.2f}).",
                        metric_values={"fan_out": fnode.fan_out, "fan_in": fnode.fan_in, "instability": fnode.instability},
                        snapshot_identity=snap_id,
                        ruleset_fingerprint=ruleset_fingerprint,
                        coverage_status="supported",
                        suggested_action="Introduce a facade or split responsibilities to reduce outgoing dependencies.",
                    )
                )

    # QUAL-008: Test Mapping Gap (only when test files exist in repo and module is substantive)
    r8 = get_rule_config(config, "QUAL-008")
    if r8.enabled and test_mapping.total_test_files > 0:
        loc_by_file = {f.id: f.lines_code for f in analysis.files}
        for entry in test_mapping.entries:
            if (
                entry.relationship_kind == TestRelationshipKind.NO_OBSERVED_RELATIONSHIP
                and loc_by_file.get(entry.production_file, 0) >= 40
            ):
                _add(
                    QualityFinding(
                        finding_id=QualityFinding.compute_stable_id(
                            rule_id="QUAL-008", file_path=entry.production_file, symbol_key="test_map"
                        ),
                        rule_id="QUAL-008",
                        category=FindingCategory.TEST_GAP,
                        severity=r8.severity or SeverityLevel.INFO,
                        confidence=QualityConfidence.LOW,
                        language=entry.language,
                        file_path=entry.production_file,
                        line_start=1,
                        line_end=max(1, loc_by_file.get(entry.production_file, 1)),
                        explanation=(
                            f"No static test import, reference, or naming match observed for '{entry.production_file}' "
                            "(static mapping only; runtime coverage is not measured)."
                        ),
                        metric_values={"lines_code": loc_by_file.get(entry.production_file, 0)},
                        snapshot_identity=snap_id,
                        ruleset_fingerprint=ruleset_fingerprint,
                        coverage_status="partial",
                        suggested_action="Verify whether integration tests cover this module or add targeted unit tests.",
                    )
                )

    # QUAL-009: Bounded Security Signals
    r9 = get_rule_config(config, "QUAL-009")
    if r9.enabled:
        for sig in security_signals:
            _add(
                QualityFinding(
                    finding_id=QualityFinding.compute_stable_id(
                        rule_id="QUAL-009",
                        file_path=sig.file_path,
                        symbol_key=sig.symbol_name or sig.rule_id,
                        discriminator=f"{sig.category.value}:{sig.line_start}",
                    ),
                    rule_id="QUAL-009",
                    category=FindingCategory.SECURITY_SIGNAL,
                    severity=r9.severity or sig.severity,
                    confidence=sig.confidence,
                    language=sig.language,
                    symbol_name=sig.symbol_name,
                    file_path=sig.file_path,
                    line_start=sig.line_start,
                    line_end=sig.line_end,
                    explanation=f"{sig.explanation} ({sig.cwe_id or 'AST signal'})",
                    metric_values={"cwe_id": sig.cwe_id, "signal_category": sig.category.value},
                    snapshot_identity=snap_id,
                    ruleset_fingerprint=ruleset_fingerprint,
                    coverage_status="partial",
                    suggested_action="Review manually with dataflow context; structural AST match alone does not confirm exploitability.",
                )
            )

    # Sort deterministically by severity -> file -> line -> rule
    sev_rank = {SeverityLevel.CRITICAL: 0, SeverityLevel.WARNING: 1, SeverityLevel.INFO: 2}
    findings.sort(key=lambda f: (sev_rank.get(f.severity, 3), f.file_path, f.line_start, f.rule_id, f.finding_id))
    return findings
