"""Snapshot-Backed Change Postflight Verification Engine for RepoDNA v0.11.0.

Compares a verified BEFORE snapshot against an AFTER snapshot after edits are made:
- Computes actual changed files, changed symbols, added/removed dependency edges,
  new/resolved circular dependencies, architecture contract regressions, quality regressions,
  resolved quality findings, test relationship changes, coverage delta, and intent-vs-actual scope.
- Returns INCONCLUSIVE honestly if the before snapshot is missing or unavailable.
- Verdict PASS strictly means static architectural/quality checks passed; it NEVER implies
  repository unit tests passed or runtime behavior is proven correct.
- Never attributes file edits to a specific human or agent automatically.
"""

from __future__ import annotations

from typing import Any

from repodna.agent.models import (
    ChangeIntent,
    FreshnessMetadata,
    PostflightVerdict,
    VerificationResult,
)
from repodna.brain.indexer import SymbolIndexer
from repodna.intelligence.service import RepositoryIntelligenceService
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult


def _extract_edges(analysis: AnalysisResult) -> set[tuple[str, str]]:
    edges: set[tuple[str, str]] = set()
    for f in analysis.files:
        for imp in f.imports_internal:
            edges.add((f.id, imp))
    return edges


def _extract_cycle_keys(analysis: AnalysisResult) -> dict[tuple[str, ...], list[str]]:
    out: dict[tuple[str, ...], list[str]] = {}
    for cyc in analysis.cycles:
        key = tuple(sorted(cyc.nodes))
        out[key] = sorted(cyc.nodes)
    return out


def _extract_symbol_signatures(indexer: SymbolIndexer | None) -> dict[tuple[str, str, str], str]:
    if indexer is None:
        return {}
    out: dict[tuple[str, str, str], str] = {}
    for fid, syms in indexer._symbols_by_file.items():
        for s in syms:
            out[(fid, s.name, s.kind.value)] = s.signature or f"{s.line_start}:{s.line_end}"
    return out


class ChangePostflightEngine:
    """Deterministic before/after snapshot postflight verifier."""

    def verify(
        self,
        repo_id: str,
        after_analysis: AnalysisResult,
        after_snapshot_id: str,
        before_analysis: AnalysisResult | None = None,
        before_snapshot_id: str | None = None,
        before_indexer: SymbolIndexer | None = None,
        after_indexer: SymbolIndexer | None = None,
        before_quality: QualityReport | None = None,
        after_quality: QualityReport | None = None,
        change_intent: ChangeIntent | None = None,
        stale_evidence_ids: list[str] | None = None,
        revision: str = "WORKING_TREE",
        core_freshness: str = "fresh",
        quality_freshness: str = "not_evaluated",
    ) -> VerificationResult:
        """Evaluates before vs after snapshots and produces a typed VerificationResult."""
        freshness = FreshnessMetadata(
            repo_id=repo_id,
            repository=after_analysis.repo_name,
            snapshot_id=after_snapshot_id,
            revision=revision,
            core_freshness=core_freshness,
            quality_freshness=quality_freshness,
        )

        limitations: list[str] = [
            "RepoDNA postflight verification is static only; it does not execute repository tests or confirm runtime behavior.",
            "File changes are observed from repository snapshots without attributing authorship to any person or agent.",
        ]

        if before_analysis is None or not before_snapshot_id:
            limitations.append(
                "Before-snapshot is missing or evicted; cannot compute verified before/after architectural delta."
            )
            return VerificationResult(
                verdict=PostflightVerdict.INCONCLUSIVE,
                repo_id=repo_id,
                before_snapshot_id=before_snapshot_id,
                after_snapshot_id=after_snapshot_id,
                freshness=freshness,
                stale_evidence_ids=sorted(set(stale_evidence_ids or [])),
                limitations=limitations,
            )

        # 1. File-level changes (added, removed, or LOC/imports changed)
        before_files = {f.id: f for f in before_analysis.files}
        after_files = {f.id: f for f in after_analysis.files}
        all_fids = sorted(set(before_files.keys()) | set(after_files.keys()))
        actual_changed_files: list[str] = []
        for fid in all_fids:
            bf = before_files.get(fid)
            af = after_files.get(fid)
            if bf is None or af is None:
                actual_changed_files.append(fid)
            elif (
                bf.lines_code != af.lines_code
                or sorted(bf.imports_internal) != sorted(af.imports_internal)
                or bf.fan_in != af.fan_in
                or bf.fan_out != af.fan_out
            ):
                actual_changed_files.append(fid)

        # 2. Symbol-level changes
        b_syms = _extract_symbol_signatures(before_indexer)
        a_syms = _extract_symbol_signatures(after_indexer)
        changed_symbols: list[str] = []
        for key in sorted(set(b_syms.keys()) | set(a_syms.keys())):
            if b_syms.get(key) != a_syms.get(key):
                changed_symbols.append(f"{key[0]}::{key[1]} ({key[2]})")
                if key[0] not in actual_changed_files:
                    actual_changed_files.append(key[0])
        actual_changed_files = sorted(set(actual_changed_files))

        # 3. Dependency edge delta
        b_edges = _extract_edges(before_analysis)
        a_edges = _extract_edges(after_analysis)
        added_edges = sorted(a_edges - b_edges)
        removed_edges = sorted(b_edges - a_edges)

        # 4. Circular dependency delta
        b_cycles = _extract_cycle_keys(before_analysis)
        a_cycles = _extract_cycle_keys(after_analysis)
        new_cycles = [a_cycles[k] for k in sorted(set(a_cycles.keys()) - set(b_cycles.keys()))]
        resolved_cycles = [b_cycles[k] for k in sorted(set(b_cycles.keys()) - set(a_cycles.keys()))]

        # 5. Architecture / contract finding regressions
        b_finding_keys = {
            (f.rule_id, tuple(sorted(f.affected_files))) for f in before_analysis.health_report.findings
        }
        contract_regressions: list[dict[str, Any]] = []
        for arch_f in after_analysis.health_report.findings:
            arch_key = (arch_f.rule_id, tuple(sorted(arch_f.affected_files)))
            if arch_key not in b_finding_keys:
                contract_regressions.append(
                    {
                        "rule_id": arch_f.rule_id,
                        "severity": arch_f.severity.value,
                        "title": arch_f.title,
                        "affected_files": arch_f.affected_files[:10],
                    }
                )

        # 6. Quality finding delta (with coverage-loss guard!)
        b_cov = RepositoryIntelligenceService(before_analysis).get_analysis_coverage()
        a_cov = RepositoryIntelligenceService(after_analysis).get_analysis_coverage()
        coverage_delta: dict[str, Any] = {
            "before_ast_loc_coverage_pct": b_cov.ast_loc_coverage_pct,
            "after_ast_loc_coverage_pct": a_cov.ast_loc_coverage_pct,
            "delta_ast_loc_coverage_pct": round(
                a_cov.ast_loc_coverage_pct - b_cov.ast_loc_coverage_pct, 2
            ),
            "coverage_dropped": a_cov.ast_loc_coverage_pct < b_cov.ast_loc_coverage_pct - 0.5,
        }

        quality_regressions: list[dict[str, Any]] = []
        resolved_quality: list[dict[str, Any]] = []
        test_rel_changes: list[str] = []

        if before_quality is not None and after_quality is not None:
            b_q = {
                (f.rule_id, f.file_path, f.symbol_name): f for f in before_quality.findings
            }
            a_q = {
                (f.rule_id, f.file_path, f.symbol_name): f for f in after_quality.findings
            }
            for k in sorted(set(a_q.keys()) - set(b_q.keys()), key=lambda x: str(x)):
                qf = a_q[k]
                quality_regressions.append(
                    {
                        "finding_id": qf.finding_id,
                        "rule_id": qf.rule_id,
                        "severity": qf.severity.value,
                        "file_path": qf.file_path,
                        "explanation": qf.explanation,
                    }
                )
            # Rule 5 from previous releases: coverage loss is NEVER finding resolution!
            if not coverage_delta["coverage_dropped"]:
                for k in sorted(set(b_q.keys()) - set(a_q.keys()), key=lambda x: str(x)):
                    qf = b_q[k]
                    resolved_quality.append(
                        {
                            "finding_id": qf.finding_id,
                            "rule_id": qf.rule_id,
                            "file_path": qf.file_path,
                            "explanation": qf.explanation,
                        }
                    )
            else:
                limitations.append(
                    "AST coverage dropped between snapshots; missing quality findings are NOT marked as resolved."
                )

            # Static test relationship changes
            b_tests = {e.production_file: set(e.mapped_test_files) for e in before_quality.test_mapping.entries}
            a_tests = {e.production_file: set(e.mapped_test_files) for e in after_quality.test_mapping.entries}
            for pf in sorted(set(b_tests.keys()) | set(a_tests.keys())):
                if b_tests.get(pf, set()) != a_tests.get(pf, set()):
                    test_rel_changes.append(
                        f"{pf}: tests {len(b_tests.get(pf, set()))} -> {len(a_tests.get(pf, set()))}"
                    )

        # 7. Intent vs actual scope comparison
        unexpected_modules: list[str] = []
        intent_vs_actual: dict[str, Any] = {}
        if change_intent is not None:
            intended_set = {f.replace("\\", "/").lstrip("./") for f in change_intent.intended_files}
            actual_set = set(actual_changed_files)
            unexpected_modules = sorted(actual_set - intended_set)
            untouched_intended = sorted(intended_set - actual_set)
            intent_vs_actual = {
                "intended_files": sorted(intended_set),
                "actual_changed_files": sorted(actual_set),
                "unexpected_changed_files": unexpected_modules,
                "untouched_intended_files": untouched_intended,
                "scope_match": len(unexpected_modules) == 0 and len(untouched_intended) == 0,
            }

        # 8. Verdict calculation (consistent with PR Architecture Guardian)
        has_critical_regression = bool(new_cycles) or any(
            r.get("severity", "").lower() in ("critical", "high", "error")
            for r in contract_regressions
        ) or any(
            q.get("severity", "").lower() in ("critical", "high", "error")
            for q in quality_regressions
        )
        has_warning = bool(contract_regressions) or bool(quality_regressions) or bool(unexpected_modules) or bool(coverage_delta["coverage_dropped"])

        if has_critical_regression:
            verdict = PostflightVerdict.FAIL
        elif coverage_delta["coverage_dropped"]:
            verdict = PostflightVerdict.WARNING
        elif has_warning:
            verdict = PostflightVerdict.WARNING
        else:
            verdict = PostflightVerdict.PASS

        return VerificationResult(
            verdict=verdict,
            repo_id=repo_id,
            before_snapshot_id=before_snapshot_id,
            after_snapshot_id=after_snapshot_id,
            freshness=freshness,
            actual_changed_files=actual_changed_files[:100],
            actual_changed_symbols=changed_symbols[:100],
            added_dependency_edges=added_edges[:100],
            removed_dependency_edges=removed_edges[:100],
            new_cycles=new_cycles[:20],
            resolved_cycles=resolved_cycles[:20],
            contract_regressions=contract_regressions[:30],
            quality_regressions=quality_regressions[:30],
            resolved_quality_findings=resolved_quality[:30],
            test_relationship_changes=test_rel_changes[:30],
            coverage_delta=coverage_delta,
            unexpected_affected_modules=unexpected_modules[:50],
            intent_vs_actual=intent_vs_actual,
            stale_evidence_ids=sorted(set(stale_evidence_ids or [])),
            limitations=limitations,
        )
