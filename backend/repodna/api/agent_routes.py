"""Typed FastAPI router for RepoDNA v0.11.0 AI Agent Intelligence endpoints.

Delegates every operation to the canonical AgentIntelligenceService so MCP, CLI,
and REST share a single implementation and identical security boundaries.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from repodna.agent.models import (
    MAX_EXPANSION_LINES,
    MAX_TOKEN_BUDGET,
    MIN_TOKEN_BUDGET,
    ChangeIntent,
    ChangeOperationType,
    ContextDeltaRequest,
    ContextExpansionRequest,
    ExpansionTargetType,
    RepositoryMapMode,
    TaskConstraints,
)
from repodna.agent.service import AgentIntelligenceService
from repodna.agent.telemetry import get_agent_telemetry
from repodna.brain.indexer import SymbolIndexer
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult


class AgentContextAPIRequest(BaseModel):
    task: str = Field(..., min_length=1, max_length=12_000)
    token_budget: int = Field(default=2048, ge=MIN_TOKEN_BUDGET, le=MAX_TOKEN_BUDGET)
    target_model: str = "generic"
    tokenizer: str = "auto"
    profile: str = "balanced"
    offset: int = Field(default=0, ge=0)
    include_quality: bool = True
    constraints: TaskConstraints | None = None
    delta: ContextDeltaRequest | None = None


class AgentMapAPIRequest(BaseModel):
    mode: RepositoryMapMode = RepositoryMapMode.OVERVIEW
    task: str | None = None
    focus_symbol: str | None = None
    token_budget: int = Field(default=2048, ge=MIN_TOKEN_BUDGET, le=MAX_TOKEN_BUDGET)
    target_model: str = "generic"
    tokenizer: str = "auto"
    max_modules: int = Field(default=25, ge=1, le=100)


class AgentExpandAPIRequest(BaseModel):
    target_type: ExpansionTargetType
    target_id: str = Field(..., min_length=1)
    snapshot_id: str | None = None
    cursor: str | None = None
    token_budget: int = Field(default=1024, ge=MIN_TOKEN_BUDGET, le=MAX_TOKEN_BUDGET)
    max_lines: int = Field(default=80, ge=1, le=MAX_EXPANSION_LINES)
    tokenizer: str = "auto"


class AgentPreflightAPIRequest(BaseModel):
    task_id: str | None = None
    intended_files: list[str] = Field(default_factory=list)
    intended_symbols: list[str] = Field(default_factory=list)
    operation_type: ChangeOperationType = ChangeOperationType.MODIFY
    proposed_dependency_edges: list[tuple[str, str]] = Field(default_factory=list)
    expected_behavior: str = ""
    constraints: list[str] = Field(default_factory=list)


class AgentInspectPatchAPIRequest(BaseModel):
    patch_text: str = Field(..., min_length=1)


class AgentPostflightAPIRequest(BaseModel):
    base_analysis_id: str | None = None
    intended_files: list[str] = Field(default_factory=list)
    stale_evidence_ids: list[str] = Field(default_factory=list)


def create_agent_router(
    get_indexer_fn: Callable[[str], tuple[SymbolIndexer, AnalysisResult]],
    get_quality_fn: Callable[[str], tuple[QualityReport, SymbolIndexer, AnalysisResult]],
) -> APIRouter:
    """Creates a typed APIRouter bound to the host app's analysis/indexer lookup functions."""
    router = APIRouter(tags=["agent-intelligence"])
    # Bounded in-memory baseline snapshot registry keyed by analysis_id (max 32 entries)
    _preflight_baselines: dict[str, tuple[str, AnalysisResult, SymbolIndexer, QualityReport | None]] = {}

    def _build_service(analysis_id: str, include_quality: bool = True) -> AgentIntelligenceService:
        q_report: QualityReport | None = None
        if include_quality:
            try:
                q_report, indexer, analysis = get_quality_fn(analysis_id)
            except HTTPException:
                raise
            except Exception:
                indexer, analysis = get_indexer_fn(analysis_id)
        else:
            indexer, analysis = get_indexer_fn(analysis_id)

        repo_root: Path | None = None
        if indexer.root_path and Path(indexer.root_path).exists():
            repo_root = Path(indexer.root_path)
        return AgentIntelligenceService(
            analysis=analysis,
            indexer=indexer,
            repo_root=repo_root,
            quality_report=q_report,
        )

    @router.post("/api/analyses/{analysis_id}/agent/context")
    def agent_task_context(analysis_id: str, body: AgentContextAPIRequest) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=body.include_quality)
        if body.delta is not None:
            delta_resp = svc.build_delta_context(
                task_text=body.task,
                delta_req=body.delta,
                token_budget=body.token_budget,
                target_model=body.target_model,
                tokenizer_pref=body.tokenizer,
                profile=body.profile,
            )
            return delta_resp.model_dump(mode="json")
        pack = svc.build_task_context(
            task_text=body.task,
            token_budget=body.token_budget,
            target_model=body.target_model,
            tokenizer_pref=body.tokenizer,
            profile=body.profile,
            offset=body.offset,
            constraints=body.constraints,
        )
        return pack.model_dump(mode="json")

    @router.post("/api/analyses/{analysis_id}/agent/map")
    def agent_repository_map(analysis_id: str, body: AgentMapAPIRequest) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=True)
        rmap = svc.compile_repository_map(
            mode=body.mode,
            task_text=body.task,
            focus_symbol=body.focus_symbol,
            token_budget=body.token_budget,
            target_model=body.target_model,
            tokenizer_pref=body.tokenizer,
            max_modules=body.max_modules,
        )
        return rmap.model_dump(mode="json")

    @router.post("/api/analyses/{analysis_id}/agent/expand")
    def agent_expand_context(analysis_id: str, body: AgentExpandAPIRequest) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=True)
        req = ContextExpansionRequest(
            target_type=body.target_type,
            target_id=body.target_id,
            snapshot_id=body.snapshot_id,
            cursor=body.cursor,
            token_budget=body.token_budget,
            max_lines=body.max_lines,
            tokenizer=body.tokenizer,
        )
        return svc.expand_context(req).model_dump(mode="json")

    @router.post("/api/analyses/{analysis_id}/agent/preflight")
    def agent_change_preflight(analysis_id: str, body: AgentPreflightAPIRequest) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=True)
        if len(_preflight_baselines) >= 32:
            oldest_key = next(iter(_preflight_baselines))
            _preflight_baselines.pop(oldest_key, None)
        _preflight_baselines[svc.repo_id] = (
            svc.snapshot_id,
            svc.analysis,
            svc.indexer,
            svc.quality_report,
        )
        intent = ChangeIntent(
            task_id=body.task_id,
            intended_files=body.intended_files,
            intended_symbols=body.intended_symbols,
            operation_type=body.operation_type,
            proposed_dependency_edges=body.proposed_dependency_edges,
            expected_behavior=body.expected_behavior,
            constraints=body.constraints,
        )
        return svc.evaluate_preflight(intent).model_dump(mode="json")

    @router.post("/api/analyses/{analysis_id}/agent/inspect-patch")
    def agent_inspect_patch(analysis_id: str, body: AgentInspectPatchAPIRequest) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=False)
        return svc.inspect_patch(body.patch_text).model_dump(mode="json")

    @router.post("/api/analyses/{analysis_id}/agent/postflight")
    def agent_change_postflight(analysis_id: str, body: AgentPostflightAPIRequest) -> dict[str, Any]:
        after_svc = _build_service(analysis_id, include_quality=True)
        before_snap_id: str | None = None
        before_analysis: AnalysisResult | None = None
        before_indexer: SymbolIndexer | None = None
        before_quality: QualityReport | None = None

        if body.base_analysis_id:
            before_svc = _build_service(body.base_analysis_id, include_quality=True)
            before_snap_id = before_svc.snapshot_id
            before_analysis = before_svc.analysis
            before_indexer = before_svc.indexer
            before_quality = before_svc.quality_report
        elif after_svc.repo_id in _preflight_baselines:
            before_snap_id, before_analysis, before_indexer, before_quality = _preflight_baselines[
                after_svc.repo_id
            ]

        intent = ChangeIntent(intended_files=body.intended_files) if body.intended_files else None
        res = after_svc.evaluate_postflight(
            before_analysis=before_analysis,
            before_snapshot_id=before_snap_id,
            before_indexer=before_indexer,
            before_quality=before_quality,
            change_intent=intent,
            stale_evidence_ids=body.stale_evidence_ids,
        )
        return res.model_dump(mode="json")

    @router.get("/api/analyses/{analysis_id}/agent/evidence/{evidence_id}")
    def agent_verify_evidence(
        analysis_id: str,
        evidence_id: str,
        expected_snapshot_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        svc = _build_service(analysis_id, include_quality=False)
        return svc.verify_evidence(
            evidence_id=evidence_id,
            expected_snapshot_id=expected_snapshot_id,
        ).model_dump(mode="json")

    @router.get("/api/agent/diagnostics")
    def agent_diagnostics(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return get_agent_telemetry().summary(limit_recent=limit).model_dump(mode="json")

    @router.get("/api/agent/capabilities")
    def agent_capabilities() -> dict[str, Any]:
        return AgentIntelligenceService.get_capabilities().model_dump(mode="json")

    return router
