"""Read-Only Change Preflight Engine for RepoDNA v0.11.0.

Evaluates an explicit ChangeIntent BEFORE edits are made:
- Computes directly and transitively affected modules (bounded BFS).
- Separates verified impacted symbols from candidate impacted symbols.
- Identifies related static tests, existing architectural/quality risks, and boundaries.
- Evaluates hypothetical risks (e.g., hypothetical cycles from proposed dependency edges)
  STRICTLY labeled `is_hypothetical=True` and NEVER persisted as actual repository cycles.
- Never mutates source code and never executes shell commands.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

from repodna.agent.models import (
    MAX_GRAPH_HOPS,
    AgentEvidenceReference,
    ChangeIntent,
    EvidenceValidationStatus,
    FreshnessMetadata,
    HypotheticalRisk,
    ImpactPlan,
)
from repodna.agent.safety import build_trust_boundary, sanitize_untrusted_text, sha256_short
from repodna.brain.indexer import SymbolIndexer
from repodna.intelligence.service import RepositoryIntelligenceService
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult


class ChangePreflightEngine:
    """Deterministic, read-only preflight impact analyzer."""

    def __init__(
        self,
        analysis: AnalysisResult,
        indexer: SymbolIndexer,
        repo_id: str,
        snapshot_id: str,
        quality_report: QualityReport | None = None,
        core_freshness: str = "fresh",
        quality_freshness: str = "not_evaluated",
        live_session_active: bool = False,
        pending_live_analysis: bool = False,
    ) -> None:
        self.analysis = analysis
        self.indexer = indexer
        self.repo_id = repo_id
        self.snapshot_id = snapshot_id
        self.quality_report = quality_report
        self.core_freshness = core_freshness
        self.quality_freshness = quality_freshness
        self.live_session_active = live_session_active
        self.pending_live_analysis = pending_live_analysis
        self._files_by_id = {f.id: f for f in analysis.files}

    def _detect_hypothetical_cycle(
        self,
        src: str,
        dst: str,
    ) -> list[str] | None:
        """Checks if adding directed edge src -> dst would close a path from dst back to src."""
        if src == dst:
            return [src, dst]
        q: deque[list[str]] = deque([[dst]])
        seen: set[str] = {dst}
        while q:
            path = q.popleft()
            if len(path) > 8:
                continue
            curr = path[-1]
            if curr == src:
                return [*path, dst]
            node = self._files_by_id.get(curr)
            if node:
                for nxt in sorted(node.imports_internal):
                    if nxt not in seen:
                        seen.add(nxt)
                        q.append([*path, nxt])
        return None

    def evaluate(self, intent: ChangeIntent) -> ImpactPlan:
        """Evaluates ChangeIntent and produces a bounded, evidence-backed ImpactPlan."""
        freshness = FreshnessMetadata(
            repo_id=self.repo_id,
            repository=self.analysis.repo_name,
            snapshot_id=self.snapshot_id,
            revision=self.indexer.revision or "WORKING_TREE",
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )

        service = RepositoryIntelligenceService(self.analysis)
        cov = service.get_analysis_coverage()
        limitations: list[str] = []
        if cov.partial_static_languages:
            limitations.append(f"Partial static analysis only for: {', '.join(cov.partial_static_languages)}.")
        if cov.unsupported_languages:
            limitations.append(f"Unsupported AST languages: {', '.join(cov.unsupported_languages)}.")
        limitations.append(
            "Preflight analysis is static and hypothetical; it does not prove runtime behavior or execute tests."
        )

        intended_files = [
            f.replace("\\", "/").lstrip("./")
            for f in intent.intended_files
            if f.strip()
        ]
        # Resolve symbols to files as well
        target_symbol_objs = []
        for sym_q in intent.intended_symbols:
            s_obj = self.indexer._symbols_by_id.get(sym_q)
            if s_obj is None:
                matches = self.indexer._symbols_by_name_lower.get(sym_q.lower(), [])
                target_symbol_objs.extend(matches[:3])
            else:
                target_symbol_objs.append(s_obj)
        for s_obj in target_symbol_objs:
            if s_obj.file_path not in intended_files:
                intended_files.append(s_obj.file_path)

        valid_intended = [f for f in intended_files if f in self._files_by_id]
        missing_intended = [f for f in intended_files if f not in self._files_by_id]
        for mf in missing_intended:
            limitations.append(f"Intended file '{mf}' does not currently exist in snapshot '{self.snapshot_id}'.")

        # Direct dependents (1-hop imported_by) & transitive dependents (up to MAX_GRAPH_HOPS)
        direct_set: set[str] = set()
        for f in valid_intended:
            node = self._files_by_id[f]
            direct_set.update(node.imported_by)
        direct_set -= set(valid_intended)

        transitive_set: set[str] = set()
        queue: deque[tuple[str, int]] = deque((d, 1) for d in sorted(direct_set))
        visited: set[str] = set(valid_intended) | set(direct_set)
        while queue:
            curr, depth = queue.popleft()
            if depth >= MAX_GRAPH_HOPS:
                continue
            curr_node = self._files_by_id.get(curr)
            if curr_node:
                for dep in sorted(curr_node.imported_by):
                    if dep not in visited:
                        visited.add(dep)
                        transitive_set.add(dep)
                        queue.append((dep, depth + 1))

        # Verified vs candidate impacted symbols
        verified_impacted: list[dict[str, Any]] = []
        candidate_impacted: list[dict[str, Any]] = []
        evidence_map: dict[str, AgentEvidenceReference] = {}
        redacted_count = 0
        injection_signals: list[str] = []

        target_sym_names = {s.name for s in target_symbol_objs}
        for f in valid_intended:
            for s in self.indexer.find_by_file(f):
                target_sym_names.add(s.name)
                if s.evidence_id and s.evidence_id not in evidence_map:
                    ev = self.indexer.ledger.get_by_id(s.evidence_id)
                    if ev is not None:
                        safe_snip, sc, inj = sanitize_untrusted_text(ev.code_snippet or "")
                        redacted_count += sc
                        injection_signals.extend(inj)
                        evidence_map[ev.evidence_id] = AgentEvidenceReference(
                            evidence_id=ev.evidence_id,
                            repo_id=self.repo_id,
                            snapshot_id=self.snapshot_id,
                            revision=ev.repository_revision,
                            file_path=ev.file_path,
                            line_start=ev.line_start,
                            line_end=ev.line_end,
                            evidence_type=ev.evidence_type.value,
                            symbol_name=ev.symbol_name,
                            content_hash=ev.content_hash or "",
                            redacted=sc > 0,
                            snippet=safe_snip[:240],
                            capability_level=ev.support_level.value,
                            status=(
                                EvidenceValidationStatus.STALE
                                if ev.is_stale
                                else EvidenceValidationStatus.VERIFIED
                            ),
                            staleness_reason=ev.staleness_reason.value,
                            confidence_reason=ev.confidence_reason,
                        )

        affected_scope = set(valid_intended) | direct_set
        for fid in sorted(affected_scope):
            for sym in self.indexer.find_by_file(fid):
                for vr in sym.verified_references:
                    if vr.target_file_path in valid_intended or vr.symbol_name in target_sym_names:
                        verified_impacted.append(
                            {
                                "caller_file": fid,
                                "caller_symbol": sym.name,
                                "target_symbol": vr.symbol_name,
                                "target_file": vr.target_file_path,
                                "line": vr.line,
                                "verified": True,
                            }
                        )
                for cr in sym.candidate_references:
                    if cr.target_file_path in valid_intended or cr.symbol_name in target_sym_names:
                        candidate_impacted.append(
                            {
                                "caller_file": fid,
                                "caller_symbol": sym.name,
                                "target_symbol": cr.symbol_name,
                                "target_file": cr.target_file_path,
                                "line": cr.line,
                                "verified": False,
                            }
                        )

        # Related static tests & existing quality findings
        related_tests: set[str] = set()
        existing_quality: list[dict[str, Any]] = []
        if self.quality_report is not None:
            for entry in self.quality_report.test_mapping.entries:
                if entry.production_file in affected_scope:
                    related_tests.update(entry.mapped_test_files)
            for qf in self.quality_report.findings:
                if qf.file_path in affected_scope:
                    existing_quality.append(
                        {
                            "finding_id": qf.finding_id,
                            "rule_id": qf.rule_id,
                            "severity": qf.severity.value,
                            "file_path": qf.file_path,
                            "explanation": qf.explanation,
                        }
                    )

        # Current architectural risks & boundaries
        current_arch_risks: list[dict[str, Any]] = []
        boundaries: list[str] = []
        layers_touched = sorted({f.split("/")[0] if "/" in f else "root" for f in valid_intended})
        if layers_touched:
            boundaries.append(f"Intended edit touches top-level layer(s): {', '.join(layers_touched)}")
        for af in self.analysis.health_report.findings:
            overlap = sorted(set(af.affected_files) & affected_scope)
            if overlap:
                current_arch_risks.append(
                    {
                        "rule_id": af.rule_id,
                        "severity": af.severity.value,
                        "title": af.title,
                        "affected_files": overlap[:6],
                    }
                )

        # Hypothetical risks (STRICTLY labeled is_hypothetical=True)
        hypothetical_risks: list[HypotheticalRisk] = []
        for f in valid_intended:
            node = self._files_by_id[f]
            if node.is_hub:
                hypothetical_risks.append(
                    HypotheticalRisk(
                        risk_id=f"hyp_hub_{sha256_short(f, 8)}",
                        category="high_fan_in_hub_modification",
                        severity="warning",
                        is_hypothetical=True,
                        description=(
                            f"Hypothetical blast-radius risk: '{f}' is an architectural hub "
                            f"(fan_in={node.fan_in}). Interface changes may affect {len(node.imported_by)} direct dependents."
                        ),
                        involved_modules=[f, *sorted(node.imported_by)[:5]],
                    )
                )
            if node.in_cycle:
                hypothetical_risks.append(
                    HypotheticalRisk(
                        risk_id=f"hyp_cyc_{sha256_short(f, 8)}",
                        category="existing_cycle_participant",
                        severity="warning",
                        is_hypothetical=True,
                        description=(
                            f"Hypothetical coupling risk: '{f}' participates in an existing circular dependency SCC."
                        ),
                        involved_modules=[f],
                    )
                )

        # Hypothetical cycle detection for explicitly proposed new dependency edges
        for src_raw, dst_raw in intent.proposed_dependency_edges:
            src = src_raw.replace("\\", "/").lstrip("./")
            dst = dst_raw.replace("\\", "/").lstrip("./")
            if src in self._files_by_id and dst in self._files_by_id:
                cycle_path = self._detect_hypothetical_cycle(src, dst)
                if cycle_path is not None:
                    hypothetical_risks.append(
                        HypotheticalRisk(
                            risk_id=f"hyp_new_cycle_{sha256_short(f'{src}->{dst}', 8)}",
                            category="hypothetical_circular_dependency",
                            severity="high",
                            is_hypothetical=True,
                            description=(
                                f"Hypothetical circular dependency risk (NOT yet an actual cycle): "
                                f"adding edge '{src} -> {dst}' would close cycle {' -> '.join(cycle_path)}."
                            ),
                            involved_modules=sorted(set(cycle_path)),
                        )
                    )

        # Suggested verification targets
        verification_targets = sorted(related_tests)[:10]
        if not verification_targets:
            verification_targets = [
                f"Review direct dependents: {', '.join(sorted(direct_set)[:5])}"
            ] if direct_set else ["Run project test suite via authorized development workflow after edits."]

        # Deduplicate direct/transitive lists
        _ = defaultdict(list)
        return ImpactPlan(
            intent=intent,
            freshness=freshness,
            relevant_architectural_boundaries=boundaries,
            directly_affected_modules=sorted(direct_set)[:50],
            transitively_affected_modules=sorted(transitive_set)[:50],
            verified_impacted_symbols=verified_impacted[:40],
            candidate_impacted_symbols=candidate_impacted[:30],
            related_tests=sorted(related_tests)[:20],
            existing_quality_findings=existing_quality[:20],
            current_architectural_risks=current_arch_risks[:20],
            hypothetical_risks=hypothetical_risks[:20],
            suggested_verification_targets=verification_targets,
            evidence=list(evidence_map.values())[:25],
            coverage_limitations=limitations,
            trust_boundary=build_trust_boundary(redacted_count, injection_signals),
        )
