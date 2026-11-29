"""Evidence-backed Hybrid Task Localization Engine for RepoDNA v0.11.0.

Combines:
- Exact file path & stack trace reference matching
- Exact & qualified AST symbol matching (outweighing comment matches)
- Identifier-aware BM25 lexical scoring
- Bounded Personalized PageRank / multi-hop graph propagation (verified vs candidate edges)
- Entrypoint, static test relationship, architecture contract, quality finding, and live signals
- Honest abstention when no grounded repository signal matches the task
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from repodna.agent.models import (
    AgentEvidenceReference,
    AgentTask,
    ContextCandidate,
    EvidenceValidationStatus,
    FreshnessMetadata,
    RankExplanation,
    TaskIntent,
    TaskLocalization,
)
from repodna.agent.ranking import (
    BM25Index,
    compute_bounded_graph_relevance,
    expand_task_terms,
    score_symbol_match,
)
from repodna.agent.safety import sanitize_untrusted_text
from repodna.agent.task import normalize_turkish_fold, split_code_tokens
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.retrieval import EXTENDED_GENERIC_WORDS, SYNONYM_MAP
from repodna.intelligence.service import RepositoryIntelligenceService
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult, FileNode


class TaskLocalizationEngine:
    """Deterministic, explainable, evidence-backed task localization engine."""

    def __init__(
        self,
        analysis: AnalysisResult,
        indexer: SymbolIndexer,
        repo_id: str,
        snapshot_id: str,
        quality_report: QualityReport | None = None,
        live_changed_files: list[str] | None = None,
        live_session_active: bool = False,
        pending_live_analysis: bool = False,
        core_freshness: str = "fresh",
        quality_freshness: str = "not_evaluated",
    ) -> None:
        self.analysis = analysis
        self.indexer = indexer
        self.repo_id = repo_id
        self.snapshot_id = snapshot_id
        self.quality_report = quality_report
        self.live_changed_files = {
            f.replace("\\", "/").lstrip("./") for f in (live_changed_files or [])
        }
        self.live_session_active = live_session_active
        self.pending_live_analysis = pending_live_analysis
        self.core_freshness = core_freshness
        self.quality_freshness = quality_freshness

        self._files_by_id: dict[str, FileNode] = {f.id: f for f in analysis.files}
        self._bm25 = BM25Index.build(self._files_by_id, self.indexer)
        self._repo_vocab: set[str] = set(self._bm25.doc_freq.keys())
        for fid in self._files_by_id:
            self._repo_vocab.add(normalize_turkish_fold(fid))
            self._repo_vocab.add(normalize_turkish_fold(Path(fid).stem))

        # Index static test relationships from QualityReport if available
        self._tests_by_prod: dict[str, list[str]] = defaultdict(list)
        self._prod_by_test: dict[str, list[str]] = defaultdict(list)
        self._quality_by_file: dict[str, list[str]] = defaultdict(list)
        if quality_report is not None:
            for entry in quality_report.test_mapping.entries:
                if entry.production_file and entry.mapped_test_files:
                    for tf in entry.mapped_test_files:
                        if tf not in self._tests_by_prod[entry.production_file]:
                            self._tests_by_prod[entry.production_file].append(tf)
                        if entry.production_file not in self._prod_by_test[tf]:
                            self._prod_by_test[tf].append(entry.production_file)
            for finding in quality_report.findings:
                if finding.file_path:
                    self._quality_by_file[finding.file_path].append(finding.finding_id)

        # Index architecture findings by file
        self._arch_findings_by_file: dict[str, list[str]] = defaultdict(list)
        for arch_f in analysis.health_report.findings:
            for mod_id in arch_f.affected_files:
                self._arch_findings_by_file[mod_id].append(arch_f.rule_id)

    def _build_freshness(self) -> FreshnessMetadata:
        return FreshnessMetadata(
            repo_id=self.repo_id,
            repository=self.analysis.repo_name,
            snapshot_id=self.snapshot_id,
            revision=self.indexer.revision or "WORKING_TREE",
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )

    def _should_abstain(self, task: AgentTask, literal_terms: list[str]) -> str | None:
        """Determines whether the task clearly refers to concepts outside repository scope."""
        if task.explicit_file_paths or task.stack_trace_refs:
            return None
        if not literal_terms and not task.symbol_names:
            return "Task contains no actionable identifiers, paths, or search terms."

        # Check specific domain anchors (>= 4 chars, not generic structural words, and not the repo's own name)
        repo_name_tokens = set(split_code_tokens(self.analysis.repo_name))
        anchors = [
            t
            for t in literal_terms
            if len(t) >= 4 and t not in EXTENDED_GENERIC_WORDS and t not in repo_name_tokens
        ]
        if not anchors:
            return None

        matched = [
            a
            for a in anchors
            if a in self._repo_vocab
            or any(syn in self._repo_vocab for syn in SYNONYM_MAP.get(a, set()))
            or any(v.startswith(a) or a in v for v in self._repo_vocab if len(v) >= 4)
        ]
        # Abstain if zero anchors match OR if many alien domain terms dominate with only 1 weak overlap
        if not matched or (len(anchors) >= 4 and len(matched) / len(anchors) < 0.25):
            return (
                f"Insufficient repository signal for task domain anchors ({', '.join(anchors[:5])}). "
                "Abstaining honestly rather than returning unrelated hubs."
            )
        return None

    def localize(self, task: AgentTask) -> TaskLocalization:
        """Runs deterministic hybrid localization and returns ranked, evidence-backed candidates."""
        freshness = self._build_freshness()
        service = RepositoryIntelligenceService(self.analysis)
        cov = service.get_analysis_coverage()
        coverage_summary: dict[str, Any] = {
            "confidence": cov.confidence,
            "ast_loc_coverage_pct": cov.ast_loc_coverage_pct,
            "ast_file_coverage_pct": cov.ast_file_coverage_pct,
            "supported_languages": cov.supported_languages,
            "partial_static_languages": cov.partial_static_languages,
            "unsupported_languages": cov.unsupported_languages,
        }
        limitations: list[str] = []
        if cov.partial_static_languages:
            limitations.append(
                f"Partial static analysis only for languages: {', '.join(cov.partial_static_languages)}."
            )
        if cov.unsupported_languages:
            limitations.append(
                f"Unsupported languages (file stats only, no AST symbols): {', '.join(cov.unsupported_languages)}."
            )
        if self.pending_live_analysis:
            limitations.append(
                "Live architecture analysis is currently pending; localization reflects the last committed snapshot."
            )
        if self.quality_freshness == "stale":
            limitations.append(
                "Quality findings are stale relative to core architecture snapshot."
            )

        literal_terms, expanded_terms = expand_task_terms(task)
        abstention_reason = self._should_abstain(task, literal_terms)
        if abstention_reason is not None:
            return TaskLocalization(
                task=task,
                freshness=freshness,
                abstained=True,
                abstention_reason=abstention_reason,
                total_files_evaluated=len(self._files_by_id),
                candidates=[],
                evidence=[],
                coverage_summary=coverage_summary,
                limitations=limitations,
            )

        # Pre-filter files by constraints (languages, path_prefixes, exclude_paths)
        req_langs = {normalize_turkish_fold(lg) for lg in task.constraints.languages}
        req_prefixes = [p.replace("\\", "/").strip("/") for p in task.constraints.path_prefixes]
        excl_prefixes = [p.replace("\\", "/").strip("/") for p in task.constraints.exclude_paths]

        all_file_ids = sorted(set(self._files_by_id.keys()) | set(self.indexer._symbols_by_file.keys()))
        filtered_ids: list[str] = []
        for fid in all_file_ids:
            norm_fid = fid.replace("\\", "/").lstrip("/")
            if req_prefixes and not any(
                norm_fid == p or norm_fid.startswith(p + "/") for p in req_prefixes
            ):
                continue
            if excl_prefixes and any(
                norm_fid == p or norm_fid.startswith(p + "/") for p in excl_prefixes
            ):
                continue
            node = self._files_by_id.get(fid)
            if req_langs and node:
                flang = normalize_turkish_fold(node.language)
                # Keep if language matches or if file was explicitly named in task
                if not any(rl in flang or flang in rl for rl in req_langs):
                    if norm_fid not in task.explicit_file_paths:
                        continue
            filtered_ids.append(fid)

        # Stage 1: Direct per-file lexical + BM25 + exact path + AST symbol scoring
        direct_scores: dict[str, float] = {}
        stage1_data: dict[str, dict[str, Any]] = {}

        explicit_path_set = {p.replace("\\", "/").lstrip("./").lower() for p in task.explicit_file_paths}
        stack_file_set = {
            ref.rsplit(":", 1)[0].replace("\\", "/").lstrip("./").lower()
            for ref in task.stack_trace_refs
        }

        for fid in filtered_ids:
            node = self._files_by_id.get(fid)
            fid_low = fid.replace("\\", "/").lower()
            fid_name = Path(fid_low).name
            fid_tokens = set(split_code_tokens(fid))
            symbols = self.indexer.find_by_file(fid)

            exact_path_score = 0.0
            structural_evidence: list[str] = []
            matched_terms: list[str] = []

            # Exact path / stack trace match
            if fid_low in explicit_path_set or any(
                fid_low.endswith("/" + ep) or fid_name == ep for ep in explicit_path_set
            ):
                exact_path_score += 55.0
                structural_evidence.append(f"Explicitly referenced file path: {fid}")
            if fid_low in stack_file_set or any(
                fid_low.endswith("/" + sf) or fid_name == sf for sf in stack_file_set
            ):
                exact_path_score += 45.0
                structural_evidence.append(f"Referenced in stack trace: {fid}")

            # Path token overlap
            lexical_score = 0.0
            for t in literal_terms:
                if t in fid_tokens:
                    lexical_score += 7.0
                    matched_terms.append(t)
                elif len(t) >= 4 and t in fid_low:
                    lexical_score += 3.5
                    matched_terms.append(t)
            for syn in expanded_terms - set(literal_terms):
                if syn in fid_tokens:
                    lexical_score += 2.5

            # BM25 lexical score over path + AST symbol identifiers
            bm25_raw = self._bm25.score(fid, list(expanded_terms))
            bm25_score = min(30.0, round(bm25_raw * 3.2, 3))

            # AST symbol matching
            exact_symbol_score = 0.0
            matched_syms = []
            for sym in symbols:
                s_score, s_reasons = score_symbol_match(sym, task, literal_terms)
                if s_score > 0:
                    matched_syms.append((s_score, sym, s_reasons))
            matched_syms.sort(key=lambda item: (-item[0], item[1].line_start, item[1].name))
            if matched_syms:
                # Top symbol contributes full score; additional symbols add diminishing returns
                exact_symbol_score = round(
                    matched_syms[0][0] + sum(ms[0] * 0.2 for ms in matched_syms[1:4]),
                    3,
                )
                for _, _sym, reasons in matched_syms[:3]:
                    structural_evidence.extend(reasons[:1])

            # Entrypoint, test, contract, quality, and live boosts (only if file has some base relevance or task intent specifically requests it)
            base_signal = exact_path_score + lexical_score + bm25_score + exact_symbol_score

            entrypoint_boost = 0.0
            if node and node.fan_in == 0 and node.fan_out > 0 and base_signal > 0:
                entrypoint_boost = 2.0

            test_boost = 0.0
            related_tests = self._tests_by_prod.get(fid, [])
            if task.constraints.include_tests and task.intent == TaskIntent.TESTING:
                if fid in self._prod_by_test and base_signal > 0:
                    test_boost = 6.0
                    structural_evidence.append("Static test file matching task scope")
                elif related_tests and base_signal > 0:
                    test_boost = 4.0
                    structural_evidence.append(f"Mapped static tests: {len(related_tests)}")

            contract_boost = 0.0
            arch_rules = self._arch_findings_by_file.get(fid, [])
            if arch_rules and (
                task.intent == TaskIntent.ARCHITECTURE_REVIEW or base_signal > 0
            ):
                contract_boost = 5.0 if task.intent == TaskIntent.ARCHITECTURE_REVIEW else 2.0
                structural_evidence.append(f"Architecture findings: {', '.join(sorted(set(arch_rules))[:3])}")

            quality_boost = 0.0
            q_findings = self._quality_by_file.get(fid, [])
            if task.constraints.include_quality_findings and q_findings and base_signal > 0:
                if task.intent in (TaskIntent.REFACTOR, TaskIntent.PERFORMANCE, TaskIntent.SECURITY_REVIEW, TaskIntent.BUG_FIX):
                    quality_boost = min(5.0, 1.5 * len(q_findings))
                    structural_evidence.append(f"Quality findings present: {len(q_findings)}")

            live_boost = 0.0
            if task.constraints.include_live_signals and fid in self.live_changed_files and base_signal > 0:
                live_boost = 5.5
                structural_evidence.append("Recently modified in active working tree")

            # Hub damping: if a hub only matched weak generic terms (no exact path or exact symbol), dampen it
            hub_damping = 0.0
            if node and node.is_hub and exact_path_score == 0 and exact_symbol_score < 15.0 and base_signal > 0:
                hub_damping = round(min(6.0, base_signal * 0.25), 3)

            total_stage1 = max(
                0.0,
                round(
                    base_signal
                    + entrypoint_boost
                    + test_boost
                    + contract_boost
                    + quality_boost
                    + live_boost
                    - hub_damping,
                    3,
                ),
            )
            if total_stage1 > 0:
                direct_scores[fid] = total_stage1
                stage1_data[fid] = {
                    "exact_path_score": exact_path_score,
                    "lexical_score": round(lexical_score, 3),
                    "bm25_score": bm25_score,
                    "exact_symbol_score": exact_symbol_score,
                    "entrypoint_boost": entrypoint_boost,
                    "test_boost": test_boost,
                    "contract_boost": contract_boost,
                    "quality_boost": quality_boost,
                    "live_boost": live_boost,
                    "hub_damping": hub_damping,
                    "matched_terms": sorted(set(matched_terms)),
                    "matched_syms": [sym for _, sym, _ in matched_syms[:6]],
                    "structural_evidence": structural_evidence,
                    "related_tests": related_tests[:8],
                    "quality_findings": q_findings[:8],
                }

        # Stage 2: Bounded Personalized PageRank / multi-hop graph propagation
        graph_res = compute_bounded_graph_relevance(
            seed_scores=direct_scores,
            analysis=self.analysis,
            indexer=self.indexer,
            max_hops=task.constraints.max_graph_hops,
        )

        # Merge stage 1 and graph propagation candidates
        candidate_fids = sorted(set(direct_scores.keys()) | set(graph_res.scores.keys()))
        scored_rows: list[tuple[float, int, int, str, ContextCandidate]] = []
        evidence_by_id: dict[str, AgentEvidenceReference] = {}

        for fid in candidate_fids:
            node = self._files_by_id.get(fid)
            s1 = stage1_data.get(fid)
            g_score = graph_res.scores.get(fid, 0.0)
            v_boost = graph_res.verified_boosts.get(fid, 0.0)
            c_boost = graph_res.candidate_boosts.get(fid, 0.0)

            base_s = direct_scores.get(fid, 0.0)
            total_score = round(base_s + g_score, 3)
            if total_score < 2.0:
                continue

            matched_syms_list: list[Any] = s1["matched_syms"] if s1 else []
            structural_ev = list(s1["structural_evidence"]) if s1 else []
            if g_score > 0:
                structural_ev.append(
                    f"Bounded graph proximity (+{g_score:.2f}; verified={v_boost:.2f}, candidate={c_boost:.2f})"
                )

            # Confidence tier
            if (s1 and (s1["exact_path_score"] > 0 or s1["exact_symbol_score"] >= 30.0)) or total_score >= 40.0:
                conf = "high"
            elif total_score >= 15.0:
                conf = "medium"
            else:
                conf = "low"

            # Attach verified evidence references from SymbolIndexer / EvidenceLedger
            cand_ev_ids: list[str] = []
            for m_sym in matched_syms_list[:4]:
                if m_sym.evidence_id:
                    ev_obj = self.indexer.ledger.get_by_id(m_sym.evidence_id)
                    if ev_obj is not None:
                        cand_ev_ids.append(ev_obj.evidence_id)
                        if ev_obj.evidence_id not in evidence_by_id:
                            safe_snip, _, _ = sanitize_untrusted_text(ev_obj.code_snippet or "")
                            evidence_by_id[ev_obj.evidence_id] = AgentEvidenceReference(
                                evidence_id=ev_obj.evidence_id,
                                repo_id=self.repo_id,
                                snapshot_id=self.snapshot_id,
                                revision=ev_obj.repository_revision,
                                file_path=ev_obj.file_path,
                                line_start=ev_obj.line_start,
                                line_end=ev_obj.line_end,
                                evidence_type=ev_obj.evidence_type.value,
                                symbol_name=ev_obj.symbol_name,
                                content_hash=ev_obj.content_hash or "",
                                snippet=safe_snip,
                                capability_level=ev_obj.support_level.value,
                                status=(
                                    EvidenceValidationStatus.STALE
                                    if ev_obj.is_stale
                                    else EvidenceValidationStatus.VERIFIED
                                ),
                                staleness_reason=ev_obj.staleness_reason.value,
                                confidence_reason=ev_obj.confidence_reason,
                            )

            explanation = RankExplanation(
                relevance_score=total_score,
                lexical_score=s1["lexical_score"] if s1 else 0.0,
                bm25_score=s1["bm25_score"] if s1 else 0.0,
                exact_path_score=s1["exact_path_score"] if s1 else 0.0,
                exact_symbol_score=s1["exact_symbol_score"] if s1 else 0.0,
                graph_proximity_score=g_score,
                verified_edge_boost=v_boost,
                candidate_edge_boost=c_boost,
                entrypoint_boost=s1["entrypoint_boost"] if s1 else 0.0,
                test_relevance_boost=s1["test_boost"] if s1 else 0.0,
                contract_relevance_boost=s1["contract_boost"] if s1 else 0.0,
                quality_relevance_boost=s1["quality_boost"] if s1 else 0.0,
                live_change_boost=s1["live_boost"] if s1 else 0.0,
                hub_damping_applied=s1["hub_damping"] if s1 else 0.0,
                matched_task_terms=s1["matched_terms"] if s1 else [],
                matched_symbols=[m_sym.name for m_sym in matched_syms_list],
                structural_evidence=structural_ev[:6],
                confidence=conf,
                explanation_summary="; ".join(structural_ev[:3]) or "Lexical/BM25 relevance match",
            )

            cand = ContextCandidate(
                file_id=fid,
                language=node.language if node else "",
                lines_code=node.lines_code if node else 0,
                fan_in=node.fan_in if node else 0,
                fan_out=node.fan_out if node else 0,
                instability=node.instability if node else 0.0,
                is_hub=node.is_hub if node else False,
                in_cycle=node.in_cycle if node else False,
                rank=1,  # Assigned after deterministic sort
                score=total_score,
                explanation=explanation,
                matched_symbol_ids=[m_sym.id for m_sym in matched_syms_list],
                matched_symbol_names=[m_sym.name for m_sym in matched_syms_list],
                matched_symbol_signatures=[
                    (m_sym.signature or f"{m_sym.kind.value} {m_sym.name}") for m_sym in matched_syms_list
                ],
                related_tests=s1["related_tests"] if s1 else self._tests_by_prod.get(fid, [])[:8],
                quality_finding_ids=s1["quality_findings"] if s1 else self._quality_by_file.get(fid, [])[:8],
                evidence_ids=cand_ev_ids,
            )

            has_exact = 1 if (s1 and (s1["exact_path_score"] > 0 or s1["exact_symbol_score"] >= 30.0)) else 0
            scored_rows.append((total_score, has_exact, len(cand_ev_ids), fid, cand))

        # Deterministic sort: score desc, exact match desc, verified evidence count desc, file_id asc
        scored_rows.sort(key=lambda r: (-r[0], -r[1], -r[2], r[3]))

        limit = task.constraints.max_candidates
        top_candidates: list[ContextCandidate] = []
        used_evidence_ids: set[str] = set()
        for idx, (_, _, _, _, cand) in enumerate(scored_rows[:limit], 1):
            cand.rank = idx
            top_candidates.append(cand)
            used_evidence_ids.update(cand.evidence_ids)

        if not top_candidates:
            return TaskLocalization(
                task=task,
                freshness=freshness,
                abstained=True,
                abstention_reason="No candidates met the minimum grounded relevance threshold.",
                total_files_evaluated=len(filtered_ids),
                graph_nodes_visited=graph_res.nodes_visited,
                graph_hops_used=graph_res.hops_used,
                candidates=[],
                evidence=[],
                coverage_summary=coverage_summary,
                limitations=limitations,
            )

        selected_evidence = [
            evidence_by_id[eid] for eid in sorted(used_evidence_ids) if eid in evidence_by_id
        ]

        return TaskLocalization(
            task=task,
            freshness=freshness,
            abstained=False,
            total_files_evaluated=len(filtered_ids),
            graph_nodes_visited=graph_res.nodes_visited,
            graph_hops_used=graph_res.hops_used,
            candidates=top_candidates,
            evidence=selected_evidence,
            coverage_summary=coverage_summary,
            limitations=limitations,
        )
