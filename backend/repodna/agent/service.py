"""Unified Shared Agent Intelligence Service Layer for RepoDNA v0.11.0.

MCP, CLI, and REST API all delegate to this single service layer to guarantee canonical
behavior, identical security boundaries, and zero duplicate engine logic.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from repodna import __version__
from repodna.agent.context import ContextCompiler
from repodna.agent.deltas import build_delta_pack
from repodna.agent.evidence import verify_agent_evidence
from repodna.agent.expansion import ProgressiveContextExpander
from repodna.agent.localization import TaskLocalizationEngine
from repodna.agent.models import (
    MAX_AGENT_SESSIONS,
    MAX_AGENT_SESSIONS_BYTES,
    MAX_CONTEXT_CANDIDATES,
    MAX_EXPANSION_LINES,
    MAX_GRAPH_HOPS,
    MAX_GRAPH_NODES,
    MAX_PATCH_BYTES,
    MAX_RESPONSE_BYTES,
    MAX_TASK_TEXT_CHARS,
    MAX_TOKEN_BUDGET,
    AgentCapabilitiesReport,
    AgentTelemetryEvent,
    AgentTelemetrySummary,
    ChangeIntent,
    ContextDeltaRequest,
    ContextDeltaResponse,
    ContextExpansionRequest,
    ContextExpansionResponse,
    ContextPack,
    EvidenceValidationStatus,
    EvidenceVerificationResult,
    ImpactPlan,
    PatchInspectionReport,
    RepositoryMap,
    RepositoryMapMode,
    TaskConstraints,
    TaskLocalization,
    VerificationResult,
)
from repodna.agent.patch import inspect_unified_diff
from repodna.agent.postflight import ChangePostflightEngine
from repodna.agent.preflight import ChangePreflightEngine
from repodna.agent.repo_map import RepositoryMapCompiler
from repodna.agent.safety import sha256_short
from repodna.agent.sessions import AgentSessionStore
from repodna.agent.task import parse_agent_task
from repodna.agent.telemetry import AgentTelemetryCollector, get_agent_telemetry
from repodna.agent.token_budget import TokenCounter
from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.live import LiveStatePersistence
from repodna.performance.identity import compute_repo_identity
from repodna.quality import QualityIntelligenceEngine, QualityReport
from repodna.schemas.models import AnalysisResult, ScanRequest, SourceType


def compute_snapshot_id(analysis: AnalysisResult, revision: str = "WORKING_TREE") -> str:
    """Computes a canonical content-based snapshot identity across CLI, REST, and MCP."""
    _ = revision  # Kept in signature for compatibility; identity is canonical working-tree structure
    parts = [
        analysis.repo_name,
        str(len(analysis.files)),
        str(len(analysis.edges)),
        str(len(analysis.cycles)),
    ]
    for f in sorted(analysis.files, key=lambda x: x.id)[:200]:
        parts.append(f"{f.id}:{f.lines_code}:{f.fan_in}:{f.fan_out}")
    return f"snap_{sha256_short('|'.join(parts), 14)}"


def read_live_signals_readonly(repo_root: Path | None) -> tuple[list[str], bool, bool, str, str]:
    """Reads live architecture signals strictly read-only without starting any watcher.

    Returns (changed_files, live_session_active, pending_live_analysis, core_freshness, quality_freshness).
    """
    if repo_root is None:
        return [], False, False, "fresh", "not_evaluated"
    try:
        repo_id = compute_repo_identity(repo_root)
        persistence = LiveStatePersistence()
        state = persistence.read_latest_workspace_session(repo_id)
        if state is None:
            return [], False, False, "fresh", "not_evaluated"
        changed_unique: list[str] = []
        history_entries = persistence.read_workspace_history(repo_id, limit=10)
        for ev in history_entries:
            for f in getattr(ev, "changed_files", []) or []:
                if f not in changed_unique:
                    changed_unique.append(f)
        changed_unique = changed_unique[:30]
        status_val = str(getattr(state, "status", "idle")).lower()
        session_active = status_val in ("watching", "analyzing", "degraded", "active")
        pending = status_val == "analyzing"
        core_fresh = "stale" if pending else "fresh"
        q_fresh = str(getattr(state, "quality_freshness", "not_evaluated") or "not_evaluated")
        return changed_unique, session_active, pending, core_fresh, q_fresh
    except Exception:
        return [], False, False, "fresh", "not_evaluated"


class AgentIntelligenceService:
    """Canonical service layer orchestrating all RepoDNA v0.11.0 AI Agent Intelligence workflows."""

    def __init__(
        self,
        analysis: AnalysisResult,
        indexer: SymbolIndexer,
        repo_root: Path | None = None,
        repo_id: str | None = None,
        snapshot_id: str | None = None,
        quality_report: QualityReport | None = None,
        telemetry: AgentTelemetryCollector | None = None,
        session_store: AgentSessionStore | None = None,
    ) -> None:
        self.analysis = analysis
        self.indexer = indexer
        self.repo_root = repo_root.resolve() if repo_root else None
        if repo_id:
            self.repo_id = repo_id
        elif self.repo_root is not None:
            try:
                self.repo_id = compute_repo_identity(self.repo_root)
            except Exception:
                self.repo_id = f"repo_{sha256_short(str(self.repo_root), 12)}"
        else:
            self.repo_id = f"repo_{sha256_short(analysis.repo_name, 12)}"
        self.snapshot_id = snapshot_id or compute_snapshot_id(
            analysis, revision=indexer.revision or "WORKING_TREE"
        )
        self.quality_report = quality_report
        self.telemetry = telemetry or get_agent_telemetry()
        self.session_store = session_store

        (
            self.live_changed_files,
            self.live_session_active,
            self.pending_live_analysis,
            self.core_freshness,
            live_q_fresh,
        ) = read_live_signals_readonly(self.repo_root)
        if self.quality_report is not None:
            self.quality_freshness = "fresh" if live_q_fresh != "stale" else "stale"
        else:
            self.quality_freshness = live_q_fresh

    @classmethod
    def from_target(
        cls,
        target: str | Path,
        include_quality: bool = False,
        use_cache: bool = True,
        telemetry: AgentTelemetryCollector | None = None,
    ) -> AgentIntelligenceService:
        """Creates an AgentIntelligenceService directly from a local repository path or 'demo'."""
        target_str = str(target).strip()
        if target_str.lower() == "demo":
            req = ScanRequest(source_type=SourceType.DEMO, target="demo")
            analysis = run_repository_analysis(req)
            indexer = SymbolIndexer(root_path=Path.cwd(), revision="DEMO", analysis=analysis, use_cache=False)
            return cls(analysis=analysis, indexer=indexer, repo_root=None, telemetry=telemetry)

        repo_path = Path(target_str).resolve()
        req = ScanRequest(source_type=SourceType.LOCAL, target=str(repo_path))
        analysis = run_repository_analysis(req)
        indexer = SymbolIndexer(root_path=repo_path, revision="WORKING_TREE", analysis=analysis, use_cache=use_cache)
        indexer.index_all()

        q_report: QualityReport | None = None
        if include_quality:
            try:
                q_engine = QualityIntelligenceEngine()
                q_report = q_engine.analyze(
                    root_path=repo_path,
                    analysis=analysis,
                    indexer=indexer,
                    use_cache=use_cache,
                )
            except Exception:
                q_report = None

        return cls(
            analysis=analysis,
            indexer=indexer,
            repo_root=repo_path,
            quality_report=q_report,
            telemetry=telemetry,
        )

    def localize_task(
        self,
        task_text: str,
        constraints: TaskConstraints | None = None,
    ) -> TaskLocalization:
        t0 = time.perf_counter()
        task = parse_agent_task(task_text, constraints=constraints)
        engine = TaskLocalizationEngine(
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
        res = engine.localize(task)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="localize_task",
                repo_id=self.repo_id,
                latency_ms=elapsed_ms,
                retrieval_latency_ms=elapsed_ms,
                candidate_count=len(res.candidates),
            )
        )
        return res

    def build_task_context(
        self,
        task_text: str,
        token_budget: int = 2048,
        target_model: str = "generic",
        tokenizer_pref: str = "auto",
        profile: str = "balanced",
        offset: int = 0,
        constraints: TaskConstraints | None = None,
    ) -> ContextPack:
        t0 = time.perf_counter()
        task = parse_agent_task(task_text, constraints=constraints)
        t_ret0 = time.perf_counter()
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
        localization = loc_engine.localize(task)
        ret_ms = round((time.perf_counter() - t_ret0) * 1000.0, 2)

        t_comp0 = time.perf_counter()
        compiler = ContextCompiler(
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
        pack = compiler.compile(
            task=task,
            token_budget=token_budget,
            target_model=target_model,
            tokenizer_pref=tokenizer_pref,
            profile=profile,
            offset=offset,
            localization=localization,
        )
        comp_ms = round((time.perf_counter() - t_comp0) * 1000.0, 2)
        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="task_context",
                repo_id=self.repo_id,
                latency_ms=total_ms,
                retrieval_latency_ms=ret_ms,
                compilation_latency_ms=comp_ms,
                response_bytes=pack.budget.payload_bytes,
                counted_tokens=pack.budget.counted_tokens,
                tokenizer_name=pack.budget.tokenizer_name,
                exact_or_estimated=pack.budget.exact_or_estimated,
                candidate_count=len(localization.candidates),
                selected_blocks=len(pack.blocks),
                omitted_blocks=len(pack.manifest.omitted_block_ids),
            )
        )
        return pack

    def build_delta_context(
        self,
        task_text: str,
        delta_req: ContextDeltaRequest,
        token_budget: int = 2048,
        target_model: str = "generic",
        tokenizer_pref: str = "auto",
        profile: str = "balanced",
    ) -> ContextDeltaResponse:
        t0 = time.perf_counter()
        full_pack = self.build_task_context(
            task_text=task_text,
            token_budget=token_budget,
            target_model=target_model,
            tokenizer_pref=tokenizer_pref,
            profile=profile,
        )
        delta = build_delta_pack(
            full_pack=full_pack,
            delta_req=delta_req,
            target_model=target_model,
            tokenizer_pref=tokenizer_pref,
        )
        dedup_ratio = (
            round(delta.repeated_context_bytes_avoided / max(1, delta.full_response_bytes), 3)
            if delta.full_response_bytes > 0
            else 0.0
        )
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="delta_context",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                response_bytes=delta.delta_response_bytes,
                counted_tokens=delta.delta_counted_tokens,
                tokenizer_name=delta.budget.tokenizer_name,
                exact_or_estimated=delta.budget.exact_or_estimated,
                dedup_ratio=dedup_ratio,
            )
        )
        return delta

    def compile_repository_map(
        self,
        mode: RepositoryMapMode = RepositoryMapMode.OVERVIEW,
        task_text: str | None = None,
        focus_symbol: str | None = None,
        token_budget: int = 2048,
        target_model: str = "generic",
        tokenizer_pref: str = "auto",
        max_modules: int = 25,
    ) -> RepositoryMap:
        t0 = time.perf_counter()
        compiler = RepositoryMapCompiler(
            analysis=self.analysis,
            indexer=self.indexer,
            repo_id=self.repo_id,
            snapshot_id=self.snapshot_id,
            quality_report=self.quality_report,
            live_changed_files=self.live_changed_files,
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )
        rmap = compiler.compile(
            mode=mode,
            task_text=task_text,
            focus_symbol=focus_symbol,
            token_budget=token_budget,
            target_model=target_model,
            tokenizer_pref=tokenizer_pref,
            max_modules=max_modules,
        )
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="repository_map",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                response_bytes=rmap.budget.payload_bytes,
                counted_tokens=rmap.budget.counted_tokens,
                tokenizer_name=rmap.budget.tokenizer_name,
                exact_or_estimated=rmap.budget.exact_or_estimated,
                selected_blocks=len(rmap.modules),
                omitted_blocks=rmap.budget.omitted_candidates,
            )
        )
        return rmap

    def expand_context(self, req: ContextExpansionRequest) -> ContextExpansionResponse:
        t0 = time.perf_counter()
        expander = ProgressiveContextExpander(
            repo_root=self.repo_root,
            analysis=self.analysis,
            indexer=self.indexer,
            repo_id=self.repo_id,
            snapshot_id=self.snapshot_id,
            quality_report=self.quality_report,
            live_changed_files=self.live_changed_files,
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )
        resp = expander.expand(req)
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="expand_context",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                response_bytes=resp.budget.payload_bytes,
                counted_tokens=resp.budget.counted_tokens,
                tokenizer_name=resp.budget.tokenizer_name,
                exact_or_estimated=resp.budget.exact_or_estimated,
                stale_evidence_rejected=1 if resp.status == "stale" else 0,
            )
        )
        return resp

    def evaluate_preflight(self, intent: ChangeIntent) -> ImpactPlan:
        t0 = time.perf_counter()
        engine = ChangePreflightEngine(
            analysis=self.analysis,
            indexer=self.indexer,
            repo_id=self.repo_id,
            snapshot_id=self.snapshot_id,
            quality_report=self.quality_report,
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
            live_session_active=self.live_session_active,
            pending_live_analysis=self.pending_live_analysis,
        )
        plan = engine.evaluate(intent)
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="change_preflight",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                candidate_count=len(plan.directly_affected_modules) + len(plan.transitively_affected_modules),
            )
        )
        return plan

    def inspect_patch(self, patch_text: str) -> PatchInspectionReport:
        t0 = time.perf_counter()
        report = inspect_unified_diff(
            patch_text=patch_text,
            analysis=self.analysis,
            repo_id=self.repo_id,
            snapshot_id=self.snapshot_id,
            repo_root=self.repo_root,
            revision=self.indexer.revision or "WORKING_TREE",
        )
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="inspect_patch",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                response_bytes=report.patch_bytes,
            )
        )
        return report

    def evaluate_postflight(
        self,
        before_analysis: AnalysisResult | None = None,
        before_snapshot_id: str | None = None,
        before_indexer: SymbolIndexer | None = None,
        before_quality: QualityReport | None = None,
        change_intent: ChangeIntent | None = None,
        stale_evidence_ids: list[str] | None = None,
    ) -> VerificationResult:
        t0 = time.perf_counter()
        engine = ChangePostflightEngine()
        res = engine.verify(
            repo_id=self.repo_id,
            after_analysis=self.analysis,
            after_snapshot_id=self.snapshot_id,
            before_analysis=before_analysis,
            before_snapshot_id=before_snapshot_id,
            before_indexer=before_indexer,
            after_indexer=self.indexer,
            before_quality=before_quality,
            after_quality=self.quality_report,
            change_intent=change_intent,
            stale_evidence_ids=stale_evidence_ids,
            revision=self.indexer.revision or "WORKING_TREE",
            core_freshness=self.core_freshness,
            quality_freshness=self.quality_freshness,
        )
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="change_postflight",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                verdict=res.verdict.value,
            )
        )
        return res

    def verify_evidence(
        self,
        evidence_id: str,
        expected_snapshot_id: str | None = None,
    ) -> EvidenceVerificationResult:
        t0 = time.perf_counter()
        res = verify_agent_evidence(
            evidence_id=evidence_id,
            indexer=self.indexer,
            repo_id=self.repo_id,
            repository_name=self.analysis.repo_name,
            snapshot_id=self.snapshot_id,
            repo_root=self.repo_root,
            expected_snapshot_id=expected_snapshot_id,
        )
        self.telemetry.record(
            AgentTelemetryEvent(
                operation="verify_evidence",
                repo_id=self.repo_id,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                evidence_validated=1,
                stale_evidence_rejected=1 if res.status == EvidenceValidationStatus.STALE else 0,
            )
        )
        return res

    def get_diagnostics(self) -> AgentTelemetrySummary:
        return self.telemetry.summary()

    @staticmethod
    def get_capabilities(
        active_tool_profile: str = "full",
        mcp_sdk_version: str = "unknown",
        mcp_protocol_version: str = "2024-11-05",
    ) -> AgentCapabilitiesReport:
        exact_encs = TokenCounter.available_exact_encodings()
        return AgentCapabilitiesReport(
            repodna_version=__version__,
            read_only=True,
            local_first=True,
            zero_execution=True,
            llm_required=False,
            mcp_sdk_version=mcp_sdk_version,
            mcp_protocol_version=mcp_protocol_version,
            active_tool_profile=active_tool_profile,
            tokenizer_available=f"tiktoken:{exact_encs[0]}" if exact_encs else "heuristic_code_v1",
            tokenizer_exact_for_encodings=exact_encs,
            supported_languages=[
                "Python",
                "JavaScript",
                "TypeScript",
                "Go",
                "Rust",
                "C#",
                "Java",
                "C",
                "C++",
            ],
            resource_limits={
                "max_task_text_chars": MAX_TASK_TEXT_CHARS,
                "max_context_candidates": MAX_CONTEXT_CANDIDATES,
                "max_graph_hops": MAX_GRAPH_HOPS,
                "max_graph_nodes": MAX_GRAPH_NODES,
                "max_token_budget": MAX_TOKEN_BUDGET,
                "max_patch_bytes": MAX_PATCH_BYTES,
                "max_expansion_lines": MAX_EXPANSION_LINES,
                "max_response_bytes": MAX_RESPONSE_BYTES,
                "max_agent_sessions": MAX_AGENT_SESSIONS,
                "max_agent_sessions_bytes": MAX_AGENT_SESSIONS_BYTES,
            },
            limitations=[
                "Task intent classification uses deterministic heuristics, not LLM semantic understanding.",
                "Token counts are exact only for locally available matching encodings; otherwise estimated with 10% safety margin.",
                "Static analysis does not execute repository tests, build scripts, or prove runtime behavior.",
                "Prompt-injection sanitization is defense-in-depth; repository data must always be treated as untrusted.",
            ],
        )


def _unused_helper(_: Any = None) -> None:
    return None
