"""Deterministic, token-aware Repository Map Compiler for RepoDNA v0.11.0.

Inspired by Aider RepoMap and SCIP while strictly adhering to RepoDNA's zero-execution,
evidence-backed static analysis model:
- Prioritizes public/exported signatures, source ranges, and evidence references.
- Never dumps raw full source-code bodies into default repository maps.
- Explicitly discloses partial/unsupported language coverage limitations.
"""

from __future__ import annotations

import json
from collections import defaultdict

from repodna.agent.localization import TaskLocalizationEngine
from repodna.agent.models import (
    AgentEvidenceReference,
    EvidenceValidationStatus,
    FreshnessMetadata,
    RepositoryMap,
    RepositoryMapMode,
    RepositoryMapModule,
    RepositoryMapSymbol,
    TaskLocalization,
)
from repodna.agent.safety import build_trust_boundary, sanitize_untrusted_text
from repodna.agent.task import parse_agent_task
from repodna.agent.token_budget import (
    TokenCounter,
    build_context_budget,
    clamp_token_budget,
    effective_packing_budget,
)
from repodna.brain.indexer import SymbolIndexer
from repodna.intelligence.service import RepositoryIntelligenceService
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult, FileNode


class RepositoryMapCompiler:
    """Compiles deterministic, bounded, token-aware repository maps."""

    def __init__(
        self,
        analysis: AnalysisResult,
        indexer: SymbolIndexer,
        repo_id: str,
        snapshot_id: str,
        quality_report: QualityReport | None = None,
        live_changed_files: list[str] | None = None,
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
        self.live_changed_files = [
            f.replace("\\", "/").lstrip("./") for f in (live_changed_files or [])
        ]
        self.core_freshness = core_freshness
        self.quality_freshness = quality_freshness
        self.live_session_active = live_session_active
        self.pending_live_analysis = pending_live_analysis
        self._files_by_id: dict[str, FileNode] = {f.id: f for f in analysis.files}

    def compile(
        self,
        mode: RepositoryMapMode = RepositoryMapMode.OVERVIEW,
        task_text: str | None = None,
        focus_symbol: str | None = None,
        token_budget: int = 2048,
        target_model: str = "generic",
        tokenizer_pref: str = "auto",
        max_modules: int = 25,
        max_symbols_per_module: int = 8,
    ) -> RepositoryMap:
        """Compiles a bounded RepositoryMap honoring the requested token budget."""
        clamped_budget = clamp_token_budget(token_budget)
        eff_budget, _, _ = effective_packing_budget(clamped_budget, target_model, tokenizer_pref)

        service = RepositoryIntelligenceService(self.analysis)
        cov = service.get_analysis_coverage()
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

        # Build test & quality lookup maps
        tests_by_prod: dict[str, list[str]] = defaultdict(list)
        quality_by_file: dict[str, list[str]] = defaultdict(list)
        if self.quality_report is not None:
            for entry in self.quality_report.test_mapping.entries:
                for tf in entry.mapped_test_files:
                    if tf not in tests_by_prod[entry.production_file]:
                        tests_by_prod[entry.production_file].append(tf)
            for finding in self.quality_report.findings:
                if finding.file_path:
                    quality_by_file[finding.file_path].append(
                        f"{finding.rule_id}:{finding.severity.value}"
                    )

        # Identify entrypoints (fan_in == 0 and fan_out > 0) and architectural boundaries
        entrypoints = sorted(
            f.id for f in self.analysis.files if f.fan_in == 0 and f.fan_out > 0
        )[:15]
        arch_boundaries: list[str] = []
        if self.analysis.cycles:
            arch_boundaries.append(
                f"Detected {len(self.analysis.cycles)} circular dependency SCC(s)."
            )
        for arch_finding in self.analysis.health_report.findings[:6]:
            arch_boundaries.append(f"[{arch_finding.rule_id}] {arch_finding.title}")

        # Determine module ranking according to map mode
        relevance_by_file: dict[str, float] = {}
        localization: TaskLocalization | None = None
        if mode == RepositoryMapMode.TASK_FOCUSED and task_text:
            parsed = parse_agent_task(task_text)
            loc_engine = TaskLocalizationEngine(
                analysis=self.analysis,
                indexer=self.indexer,
                repo_id=self.repo_id,
                snapshot_id=self.snapshot_id,
                quality_report=self.quality_report,
                live_changed_files=self.live_changed_files,
                live_session_active=self.live_session_active,
                pending_live_analysis=self.pending_live_analysis,
                core_freshness=self.core_freshness,
                quality_freshness=self.quality_freshness,
            )
            localization = loc_engine.localize(parsed)
            for cand in localization.candidates:
                relevance_by_file[cand.file_id] = cand.score
        elif mode == RepositoryMapMode.SYMBOL_FOCUSED and focus_symbol:
            low_sym = focus_symbol.strip().lower()
            for fid, syms in self.indexer._symbols_by_file.items():
                for sym in syms:
                    if sym.name.lower() == low_sym:
                        relevance_by_file[fid] = max(relevance_by_file.get(fid, 0.0), 50.0)
                    elif low_sym in sym.name.lower():
                        relevance_by_file[fid] = max(relevance_by_file.get(fid, 0.0), 20.0)
        elif mode == RepositoryMapMode.ARCHITECTURE_FOCUSED:
            for f in self.analysis.files:
                score = (15.0 if f.in_cycle else 0.0) + (10.0 if f.is_hub else 0.0) + f.fan_in * 1.5
                relevance_by_file[f.id] = score
        elif mode == RepositoryMapMode.TEST_FOCUSED:
            for f in self.analysis.files:
                if tests_by_prod.get(f.id):
                    relevance_by_file[f.id] = 20.0 + len(tests_by_prod[f.id]) * 3.0
                elif "test" in f.id.lower():
                    relevance_by_file[f.id] = 15.0
        elif mode == RepositoryMapMode.CHANGE_FOCUSED:
            live_set = set(self.live_changed_files)
            for f in self.analysis.files:
                if f.id in live_set:
                    relevance_by_file[f.id] = 60.0
                elif any(imp in live_set for imp in f.imports_internal) or any(
                    dep in live_set for dep in f.imported_by
                ):
                    relevance_by_file[f.id] = 25.0

        # Order candidate modules deterministically
        ordered_files = sorted(
            self.analysis.files,
            key=lambda f: (
                -relevance_by_file.get(f.id, 0.0),
                -int(f.is_hub),
                -f.fan_in,
                -f.lines_code,
                f.id,
            ),
        )

        coverage_limitations: list[str] = []
        if cov.partial_static_languages:
            coverage_limitations.append(
                f"Partial static resolution only: {', '.join(cov.partial_static_languages)}."
            )
        if cov.unsupported_languages:
            coverage_limitations.append(
                f"Unsupported AST languages (stats only): {', '.join(cov.unsupported_languages)}."
            )
        if self.pending_live_analysis:
            coverage_limitations.append(
                "Pending live analysis detected; map reflects the latest committed snapshot."
            )
        coverage_limitations.append(
            "Repository map provides static AST signatures and ranges; it does not prove complete compiler semantic resolution."
        )

        redacted_count = 0
        injection_signals: list[str] = []
        all_candidates_count = min(len(ordered_files), max_modules)

        # Build module candidates (signatures only, never raw bodies)
        candidate_modules: list[RepositoryMapModule] = []
        evidence_map: dict[str, AgentEvidenceReference] = {}

        for f in ordered_files[:all_candidates_count]:
            syms = self.indexer.find_by_file(f.id)
            # Prioritize exported / public symbols, then classes/functions
            sorted_syms = sorted(
                syms,
                key=lambda s: (-int(s.is_exported), s.line_start, s.name),
            )[:max_symbols_per_module]

            map_syms: list[RepositoryMapSymbol] = []
            for s in sorted_syms:
                raw_sig = s.signature or f"{s.kind.value} {s.name}"
                safe_sig, sec_c, inj_s = sanitize_untrusted_text(raw_sig)
                redacted_count += sec_c
                injection_signals.extend(inj_s)
                map_syms.append(
                    RepositoryMapSymbol(
                        symbol_id=s.id,
                        name=s.name,
                        qualified_name=s.qualified_name or s.name,
                        kind=s.kind.value,
                        signature=safe_sig[:180],
                        line_start=s.line_start,
                        line_end=s.line_end,
                        evidence_id=s.evidence_id,
                    )
                )
                if s.evidence_id and s.evidence_id not in evidence_map:
                    ev = self.indexer.ledger.get_by_id(s.evidence_id)
                    if ev is not None:
                        safe_snip, ev_sec, ev_inj = sanitize_untrusted_text(ev.code_snippet or "")
                        redacted_count += ev_sec
                        injection_signals.extend(ev_inj)
                        evidence_map[s.evidence_id] = AgentEvidenceReference(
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
                            redacted=ev_sec > 0,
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

            layer = f.id.split("/")[0] if "/" in f.id else "root"
            candidate_modules.append(
                RepositoryMapModule(
                    file_id=f.id,
                    language=f.language,
                    lines_code=f.lines_code,
                    fan_in=f.fan_in,
                    fan_out=f.fan_out,
                    is_entrypoint=f.id in entrypoints,
                    is_hub=f.is_hub,
                    in_cycle=f.in_cycle,
                    layer=layer,
                    relevance_score=round(relevance_by_file.get(f.id, 0.0), 3),
                    exported_symbols=map_syms,
                    key_dependencies=sorted(f.imports_internal)[:6],
                    related_tests=tests_by_prod.get(f.id, [])[:4],
                    quality_signals=sorted(set(quality_by_file.get(f.id, [])))[:4],
                )
            )

        trust = build_trust_boundary(redacted_count, injection_signals)

        # Measure minimal envelope tokens (0 modules)
        min_envelope_payload = json.dumps(
            {
                "mode": mode.value,
                "repository": self.analysis.repo_name,
                "snapshot_id": self.snapshot_id,
                "supported_languages": cov.supported_languages,
                "entrypoints": entrypoints[:5],
                "coverage_limitations": coverage_limitations,
            },
            sort_keys=True,
        )
        req_min_budget = TokenCounter.count(
            min_envelope_payload, target_model=target_model, tokenizer_pref=tokenizer_pref
        ).tokens

        # Greedy packing of modules within eff_budget
        packed_modules: list[RepositoryMapModule] = []
        omitted_modules = 0
        running_tokens = req_min_budget
        for mod in candidate_modules:
            mod_json = mod.model_dump_json()
            mod_tokens = TokenCounter.count(
                mod_json, target_model=target_model, tokenizer_pref=tokenizer_pref
            ).tokens
            if running_tokens + mod_tokens <= eff_budget:
                packed_modules.append(mod)
                running_tokens += mod_tokens
            else:
                omitted_modules += 1

        used_ev_ids = {
            s.evidence_id
            for m in packed_modules
            for s in m.exported_symbols
            if s.evidence_id
        }
        packed_evidence = [
            evidence_map[eid] for eid in sorted(used_ev_ids) if eid in evidence_map
        ][:30]

        omitted_sections: list[str] = []
        if omitted_modules > 0:
            omitted_sections.append("additional_modules")

        # Final payload serialization verification
        serialized_core = json.dumps(
            {
                "mode": mode.value,
                "freshness": freshness.model_dump(mode="json"),
                "supported_languages": cov.supported_languages,
                "entrypoints": entrypoints,
                "architectural_boundaries": arch_boundaries,
                "modules": [m.model_dump(mode="json") for m in packed_modules],
                "coverage_limitations": coverage_limitations,
            },
            sort_keys=True,
        )
        # If final serialized payload exceeds clamped_budget, trim modules until compliant or empty
        while packed_modules:
            chk = TokenCounter.count(
                serialized_core, target_model=target_model, tokenizer_pref=tokenizer_pref
            ).tokens
            if chk <= clamped_budget:
                break
            packed_modules.pop()
            omitted_modules += 1
            if "additional_modules" not in omitted_sections:
                omitted_sections.append("additional_modules")
            serialized_core = json.dumps(
                {
                    "mode": mode.value,
                    "freshness": freshness.model_dump(mode="json"),
                    "supported_languages": cov.supported_languages,
                    "entrypoints": entrypoints,
                    "architectural_boundaries": arch_boundaries,
                    "modules": [m.model_dump(mode="json") for m in packed_modules],
                    "coverage_limitations": coverage_limitations,
                },
                sort_keys=True,
            )

        budget = build_context_budget(
            serialized_payload=serialized_core,
            requested_budget=clamped_budget,
            required_minimum_budget=req_min_budget,
            target_model=target_model,
            tokenizer_pref=tokenizer_pref,
            omitted_sections=omitted_sections,
            omitted_candidates=omitted_modules,
            total_candidates=all_candidates_count,
        )

        return RepositoryMap(
            mode=mode,
            freshness=freshness,
            supported_languages=cov.supported_languages,
            partial_static_languages=cov.partial_static_languages,
            unsupported_languages=cov.unsupported_languages,
            entrypoints=entrypoints,
            architectural_boundaries=arch_boundaries,
            modules=packed_modules,
            evidence=packed_evidence,
            budget=budget,
            coverage_limitations=coverage_limitations,
            trust_boundary=trust,
        )
