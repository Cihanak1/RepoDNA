"""FastAPI application providing synchronous and asynchronous repository analysis and report exports."""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
import re
import subprocess
import threading
import time
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from repodna import __version__
from repodna.advisor.engine import RefactoringAdvisorEngine
from repodna.advisor.models import AdvisorCategory, RefactoringAdvisorReport
from repodna.api.agent_routes import create_agent_router
from repodna.brain.evidence import extract_evidence_snippet
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.models import (
    EvidenceLedgerResponse,
    EvidenceReference,
    EvidenceType,
    SearchResponse,
    StalenessReason,
    SymbolQueryResponse,
    SymbolTraceResult,
)
from repodna.brain.retrieval import SmartRetrievalEngine
from repodna.brain.tracer import AmbiguousSymbolError, SymbolTracer
from repodna.context.builder import AgentContextBuilder
from repodna.context.models import AgentContextResponse
from repodna.contract.loader import find_contract_file, load_contract_file
from repodna.contract.models import ArchitectureContract, ContractMode
from repodna.core.analyzer import (
    ScanCancelledError,
    ScanTimeoutError,
    run_repository_analysis,
)
from repodna.diff.snapshot import SnapshotManager
from repodna.ecosystem.contracts import build_ecosystem_handshake
from repodna.ecosystem.doctor import run_ecosystem_doctor
from repodna.git_insights.analyzer import compute_snapshot_identity
from repodna.guardian.engine import PRArchitectureGuardian
from repodna.guardian.models import GuardianReport
from repodna.history.diff import EvolutionDiffEngine
from repodna.history.engine import HistoricalSnapshotEngine
from repodna.history.evidence import HistoricalEvidenceProvider
from repodna.history.models import (
    HistoricalDiffResult,
    HistoricalSnapshot,
    TimelineResult,
)
from repodna.history.timeline import TimelineEngine
from repodna.live import (
    AlertStatus,
    LiveAlert,
    LiveAlertsResponse,
    LiveSessionCreateRequest,
    LiveSessionInfo,
    LiveTimelineResponse,
    format_sse_event,
    format_sse_heartbeat,
    get_live_session_manager,
)
from repodna.parsers.capabilities import get_full_capability_matrix
from repodna.parsers.treesitter_parser import (
    _TS_AVAILABLE,
    _init_treesitter_parsers,
    get_parser_engine_summary,
)
from repodna.passport.generator import (
    generate_repository_passport,
    generate_repository_passport_v2,
)
from repodna.passport.migrator import migrate_v1_to_v2
from repodna.passport.models import (
    RepositoryPassport,
    RepositoryPassportV2,
)
from repodna.passport.validator import validate_passport_json
from repodna.performance.cache import get_performance_cache
from repodna.performance.identity import compute_limits_fingerprint
from repodna.performance.models import CacheStatsReport
from repodna.quality import (
    FindingStatus,
    QualityIntelligenceEngine,
    QualityReport,
    compute_symbol_impact,
    export_quality_to_sarif,
)
from repodna.reports.exporter import export_analysis_to_html, export_analysis_to_json
from repodna.schemas.models import (
    AnalysisResult,
    PerformanceMetrics,
    ScanProgress,
    ScanRequest,
    ScanStatus,
    SourceType,
)
from repodna.security.validators import (
    SecurityValidationError,
    safe_read_evidence_file,
    validate_and_resolve_evidence_path,
    validate_local_directory,
)

logger = logging.getLogger("repodna.api")

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})
_SESSION_COOKIE_NAME = "repodna_ui_session"
_BROWSER_UI_SESSION_SECRET: str = __import__("secrets").token_urlsafe(32)
_PUBLIC_PATHS = frozenset({"/", "/api/health", "/api/ecosystem/handshake", "/favicon.ico"})


def _get_active_api_token() -> str | None:
    """Returns the active per-launch session token if local API authentication is enabled."""
    tok = os.environ.get("REPODNA_API_TOKEN", "").strip()
    return tok if tok else None


def _is_testserver_allowed() -> bool:
    """Allows Starlette/FastAPI TestClient 'testserver' Host only under pytest or explicit test flag."""
    return (
        "PYTEST_CURRENT_TEST" in os.environ
        or os.environ.get("REPODNA_ALLOW_TESTSERVER_HOST") == "1"
    )


def _extract_host_without_port(host_header: str) -> str:
    cleaned = host_header.strip().lower()
    if cleaned.startswith("["):
        end = cleaned.find("]")
        return cleaned[: end + 1] if end != -1 else cleaned
    return cleaned.split(":", 1)[0]


def _extract_origin_host_port(origin_header: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(origin_header.strip())
    if not parsed.scheme or not parsed.hostname:
        return ""
    host = parsed.hostname.lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if parsed.port is not None:
        return f"{host}:{parsed.port}"
    default_port = 443 if parsed.scheme.lower() == "https" else 80
    return f"{host}:{default_port}"


def _normalize_host_port(host_header: str, scheme: str = "http") -> str:
    cleaned = host_header.strip().lower()
    if not cleaned:
        return ""
    if cleaned.startswith("["):
        end = cleaned.find("]")
        if end == -1:
            return ""
        rest = cleaned[end + 1 :]
        if rest.startswith(":"):
            return cleaned
        default_port = 443 if scheme == "https" else 80
        return f"{cleaned}:{default_port}"
    if ":" in cleaned:
        return cleaned
    default_port = 443 if scheme == "https" else 80
    return f"{cleaned}:{default_port}"


@asynccontextmanager
async def _app_lifespan(_app: FastAPI) -> AsyncIterator[None]:
    mgr = get_live_session_manager()
    mgr.set_snapshot_published_hook(_store_result)
    try:
        yield
    finally:
        mgr.shutdown_all(timeout_per_session=3.0)


app = FastAPI(
    title="RepoDNA API",
    description="Developer Repository Intelligence Platform — Static AST Dependency Graph, Live Architecture Engine & Explainable Health API.",
    version=__version__,
    lifespan=_app_lifespan,
)


@app.exception_handler(SecurityValidationError)
def security_validation_error_handler(
    request: Request, exc: SecurityValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"code": exc.code, "message": exc.message},
    )


@app.middleware("http")
async def loopback_security_middleware(request: Request, call_next: Any) -> Response:
    """
    Protect local-first API against DNS rebinding, cross-port localhost CSRF, and unauthenticated access.

    1. Host validation (SEC-14): Rejects missing Host headers and non-loopback Host headers.
       'testserver' is accepted only under pytest or explicit REPODNA_ALLOW_TESTSERVER_HOST=1.
    2. Exact-origin validation (SEC-05): Cross-port localhost browser origins are blocked unless
       exact same-origin with the server Host or explicitly listed in REPODNA_ALLOWED_ORIGINS.
    3. Per-launch session authentication (SEC-05): When REPODNA_API_TOKEN is set (default for
       `repodna start` and VS Code managed backends), all non-public `/api/*` routes require
       either `Authorization: Bearer <token>`, `X-RepoDNA-Token: <token>`, or the same-origin
       HttpOnly SameSite=Strict session cookie set on `/`.
    """
    import hmac

    host_hdr = request.headers.get("host", "").strip()
    if not host_hdr:
        return JSONResponse(
            status_code=403,
            content={
                "code": "FORBIDDEN_HOST",
                "message": "Missing Host header rejected by loopback security policy.",
            },
        )

    host_name = _extract_host_without_port(host_hdr)
    allowed_hosts = _LOOPBACK_HOSTS | ({"testserver"} if _is_testserver_allowed() else set())
    if host_name not in allowed_hosts:
        return JSONResponse(
            status_code=403,
            content={
                "code": "FORBIDDEN_HOST",
                "message": "Untrusted Host header rejected by loopback security policy.",
            },
        )

    origin_hdr = request.headers.get("origin")
    if origin_hdr:
        extra_raw = os.environ.get("REPODNA_ALLOWED_ORIGINS", "")
        extra_allowed = {o.strip().rstrip("/") for o in extra_raw.split(",") if o.strip()}
        if host_name == "testserver" and _is_testserver_allowed():
            extra_allowed |= {"http://127.0.0.1:5173", "http://localhost:5173"}
        req_host_port = _normalize_host_port(host_hdr, request.url.scheme)
        origin_host_port = _extract_origin_host_port(origin_hdr)
        is_same_origin = bool(origin_host_port and req_host_port and origin_host_port == req_host_port)
        if not is_same_origin and origin_hdr.strip().rstrip("/") not in extra_allowed:
            return JSONResponse(
                status_code=403,
                content={
                    "code": "FORBIDDEN_ORIGIN",
                    "message": "Cross-origin requests from untrusted or cross-port origins are blocked.",
                },
            )

    active_token = _get_active_api_token()
    path = request.url.path
    is_public = (
        path in _PUBLIC_PATHS
        or path.startswith("/assets/")
        or request.method == "OPTIONS"
    )
    if active_token and not is_public and path.startswith("/api/"):
        authed = False
        provided: str | None = None
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            provided = auth_hdr[7:].strip()
        if not provided:
            provided = request.headers.get("x-repodna-token", "").strip() or None
        if provided and hmac.compare_digest(provided, active_token):
            authed = True
        if not authed:
            cookie_val = request.cookies.get(_SESSION_COOKIE_NAME)
            sec_fetch_site = request.headers.get("sec-fetch-site", "").lower()
            # Browser UI session cookie is distinct from REPODNA_API_TOKEN (never exposes Bearer/HMAC key)
            # and is accepted only for same-origin browser requests (never cross-site).
            if (
                cookie_val
                and hmac.compare_digest(cookie_val, _BROWSER_UI_SESSION_SECRET)
                and sec_fetch_site in ("same-origin", "")
            ):
                authed = True
        if not authed:
            return JSONResponse(
                status_code=401,
                content={
                    "code": "UNAUTHORIZED",
                    "message": "Missing or invalid local API session token.",
                },
            )

    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        o.strip().rstrip("/")
        for o in os.environ.get("REPODNA_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Last-Event-ID", "Accept", "Cache-Control", "Authorization", "X-RepoDNA-Token"],
)

# In-memory bounded job & result store
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="repodna_worker")
_LOCK = threading.Lock()
_JOBS: dict[str, ScanProgress] = {}
_CANCEL_FLAGS: dict[str, threading.Event] = {}
_ACTIVE_JOB_COALESCE: dict[tuple[str, str, str, str, bool, str], str] = {}
_JOB_RESULTS: dict[str, AnalysisResult] = {}
_RESULTS_BY_ID: dict[str, AnalysisResult] = {}
_INDEXERS_BY_ID: dict[str, SymbolIndexer] = {}
_INDEXER_CACHE: dict[str, tuple[SymbolIndexer, str]] = {}
_MAX_STORED_RESULTS = 100


def _store_result(result: AnalysisResult, job_id: str | None = None) -> None:
    with _LOCK:
        if len(_RESULTS_BY_ID) >= _MAX_STORED_RESULTS:
            oldest_key = next(iter(_RESULTS_BY_ID))
            _RESULTS_BY_ID.pop(oldest_key, None)
            _INDEXERS_BY_ID.pop(oldest_key, None)
            _INDEXER_CACHE.pop(oldest_key, None)
        _RESULTS_BY_ID[result.analysis_id] = result
        if job_id:
            _JOB_RESULTS[job_id] = result


def _complete_job_atomically(job_id: str, result: AnalysisResult) -> None:
    """
    Atomically persist the analysis result in `_JOB_RESULTS` / `_RESULTS_BY_ID` AND
    transition `_JOBS[job_id]` to `ScanStatus.COMPLETED` under a single `_LOCK` acquisition.
    This guarantees that no reader can ever observe `status == COMPLETED` before `_JOB_RESULTS[job_id]` exists.
    """
    with _LOCK:
        if len(_RESULTS_BY_ID) >= _MAX_STORED_RESULTS:
            oldest_key = next(iter(_RESULTS_BY_ID))
            _RESULTS_BY_ID.pop(oldest_key, None)
            _INDEXERS_BY_ID.pop(oldest_key, None)
            _INDEXER_CACHE.pop(oldest_key, None)
        _RESULTS_BY_ID[result.analysis_id] = result
        _JOB_RESULTS[job_id] = result
        curr = _JOBS.get(job_id)
        if curr and curr.status not in (ScanStatus.CANCELLED, ScanStatus.FAILED):
            perf = result.performance
            _JOBS[job_id] = curr.model_copy(
                update={
                    "status": ScanStatus.COMPLETED,
                    "phase_message": "Analysis complete.",
                    "progress_percent": 100.0,
                    "files_discovered": result.total_files,
                    "files_processed": result.total_files,
                    "current_phase": "completed",
                    "reused_files": perf.reused_files if perf else 0,
                    "reparsed_files": perf.reparsed_files if perf else result.total_files,
                    "cache_status": perf.cache_status if perf else None,
                    "elapsed_ms": result.duration_ms,
                    "workers_used": perf.workers_used if perf else 1,
                    "analysis_mode": perf.analysis_mode_executed if perf else None,
                    "updated_at": datetime.now(UTC),
                }
            )


def _get_or_create_indexer_for_analysis(analysis_id: str) -> tuple[SymbolIndexer, AnalysisResult]:
    """Retrieves or builds the SymbolIndexer for an existing AnalysisResult with cache integrity and revision provenance."""
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "ANALYSIS_NOT_FOUND",
                "message": f"Analysis '{analysis_id}' not found.",
            },
        )

    is_demo = (
        getattr(res, "is_demo", False)
        or res.source_type == SourceType.DEMO
        or res.target_display in ("RepoDNA-Demo", "demo")
        or analysis_id.startswith("demo-")
    )

    if is_demo:
        root = Path(".")
        snapshot_id = res.git_insights.snapshot_identity or "demo:v0.5.0"
        res.git_insights.verification_status = "SYNTHETIC_DEMO"
        res.git_insights.snapshot_identity = snapshot_id
    else:
        target_path = Path(res.target_display)
        if not target_path.exists() or not target_path.is_dir():
            raise HTTPException(
                status_code=410,
                detail={
                    "code": "ANALYSIS_SOURCE_UNAVAILABLE",
                    "message": f"Source directory '{res.target_display}' is no longer available on disk.",
                },
            )
        root = target_path.resolve()

        # Check git provenance if git repo
        if (root / ".git").exists() or res.git_insights.is_git_repo:
            env = os.environ.copy()
            env["GIT_TERMINAL_PROMPT"] = "0"
            env["GIT_OPTIONAL_LOCKS"] = "0"

            def _git_cmd(args: list[str]) -> str | None:
                try:
                    proc = subprocess.run(
                        [
                            "git",
                            "--no-optional-locks",
                            "-c",
                            "core.quotepath=false",
                            "-C",
                            str(root),
                            *args,
                        ],
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=env,
                        timeout=5.0,
                        check=False,
                    )
                    return proc.stdout.strip() if proc.returncode == 0 else None
                except Exception:
                    return None

            curr_sha = _git_cmd(["rev-parse", "HEAD"])
            if (
                curr_sha
                and len(curr_sha) == 40
                and all(c in "0123456789abcdefABCDEF" for c in curr_sha)
            ):
                res.git_insights.commit_sha = curr_sha.lower()

            status_raw = _git_cmd(["status", "--porcelain"])
            dirty_lines = [line for line in (status_raw or "").splitlines() if line.strip()]
            res.git_insights.is_dirty = len(dirty_lines) > 0
            res.git_insights.dirty_files_count = len(dirty_lines)

            if res.git_insights.commit_sha:
                res.git_insights.verification_status = (
                    "VERIFIED_DIRTY" if res.git_insights.is_dirty else "VERIFIED_CLEAN"
                )
            else:
                res.git_insights.verification_status = "UNVERIFIED_NON_GIT"

            snapshot_id = compute_snapshot_identity(
                repo_root=root,
                commit_sha=res.git_insights.commit_sha,
                status_raw=status_raw,
                files=res.files if hasattr(res, "files") else None,
            )
        else:
            res.git_insights.commit_sha = None
            res.git_insights.is_dirty = False
            res.git_insights.dirty_files_count = 0
            res.git_insights.verification_status = "UNVERIFIED_NON_GIT"
            snapshot_id = compute_snapshot_identity(
                repo_root=root,
                commit_sha=None,
                status_raw=None,
                files=res.files if hasattr(res, "files") else None,
            )

        res.git_insights.snapshot_identity = snapshot_id

    # Check cache freshness
    with _LOCK:
        cached = _INDEXER_CACHE.get(analysis_id)
        if cached is not None:
            cached_indexer, cached_snapshot = cached
            if cached_snapshot == snapshot_id:
                return cached_indexer, res
            # Working tree / commit changed: invalidate stale cache
            _INDEXER_CACHE.pop(analysis_id, None)
            _INDEXERS_BY_ID.pop(analysis_id, None)

    indexer = SymbolIndexer(root_path=root, revision=snapshot_id, analysis=res)
    indexer.index_all()

    with _LOCK:
        _INDEXERS_BY_ID[analysis_id] = indexer
        _INDEXER_CACHE[analysis_id] = (indexer, snapshot_id)

    return indexer, res


class DirectoryEntryItem(BaseModel):
    name: str
    path: str
    is_git_repo: bool


class DirectoryBrowseResponse(BaseModel):
    current_path: str
    parent_path: str | None
    directories: list[DirectoryEntryItem]


@app.get("/api/health")
def get_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "parsers": get_parser_engine_summary(),
        "default_workspace": str(Path.cwd().resolve()),
    }


@app.post("/api/scan", response_model=AnalysisResult)
def scan_repository_sync(request: ScanRequest) -> AnalysisResult:
    """Run an immediate repository scan and return the full AnalysisResult."""
    try:
        result = run_repository_analysis(request)
        _store_result(result)
        return result
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except ScanTimeoutError as exc:
        raise HTTPException(
            status_code=408,
            detail={"code": "SCAN_TIMEOUT", "message": str(exc)},
        ) from exc
    except ScanCancelledError as exc:
        raise HTTPException(
            status_code=499,
            detail={"code": "SCAN_CANCELLED", "message": str(exc)},
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error during repository scan")
        raise HTTPException(
            status_code=500,
            detail={"code": "INTERNAL_SCAN_ERROR", "message": f"Analysis failed: {exc}"},
        ) from exc


@app.post("/api/jobs", response_model=ScanProgress, status_code=202)
def start_scan_job(request: ScanRequest) -> ScanProgress:
    """Launch an asynchronous repository analysis job with progress & cancellation support."""
    # Pre-validate target immediately so security errors return 400 synchronously
    try:
        if request.source_type.value == "local":
            validate_local_directory(request.target)
        elif request.source_type.value == "github":
            from repodna.security.validators import validate_git_branch, validate_github_url

            validate_github_url(request.target)
            validate_git_branch(request.branch)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    # Deduplicate identical in-flight requests to prevent duplicate work and concurrent cache races
    norm_target = request.target.strip()
    if request.source_type.value == "local":
        try:
            norm_target = str(Path(norm_target).resolve())
        except OSError:
            pass
    coalesce_key = (
        request.source_type.value,
        norm_target,
        request.branch or "",
        request.analysis_mode,
        bool(request.use_cache),
        compute_limits_fingerprint(request.limits),
    )

    with _LOCK:
        existing_id = _ACTIVE_JOB_COALESCE.get(coalesce_key)
        if existing_id:
            existing_job = _JOBS.get(existing_id)
            existing_cancel = _CANCEL_FLAGS.get(existing_id)
            if (
                existing_job is not None
                and existing_job.status
                not in (ScanStatus.COMPLETED, ScanStatus.CANCELLED, ScanStatus.FAILED)
                and (existing_cancel is None or not existing_cancel.is_set())
            ):
                return existing_job.model_copy()

    job_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    start_mono = time.monotonic()
    progress = ScanProgress(
        job_id=job_id,
        status=ScanStatus.QUEUED,
        phase_message="Job queued for analysis...",
        progress_percent=2.0,
        started_at=now,
        updated_at=now,
        current_phase="queued",
        analysis_mode=request.analysis_mode,
        workers_used=request.workers or 1,
    )
    cancel_event = threading.Event()

    with _LOCK:
        _JOBS[job_id] = progress
        _CANCEL_FLAGS[job_id] = cancel_event
        _ACTIVE_JOB_COALESCE[coalesce_key] = job_id

    def update_progress(
        status: ScanStatus,
        msg: str,
        pct: float,
        discovered: int,
        processed: int,
    ) -> None:
        # Never allow an intermediate progress callback to publish a terminal state before `_complete_job_atomically`
        non_terminal_status = (
            ScanStatus.EVALUATING_RULES
            if status in (ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.CANCELLED)
            else status
        )
        bounded_pct = min(99.0, max(0.0, pct))
        elapsed = max(1, int((time.monotonic() - start_mono) * 1000))
        with _LOCK:
            curr = _JOBS.get(job_id)
            if curr and curr.status not in (
                ScanStatus.COMPLETED,
                ScanStatus.CANCELLED,
                ScanStatus.FAILED,
            ):
                _JOBS[job_id] = curr.model_copy(
                    update={
                        "status": non_terminal_status,
                        "phase_message": msg,
                        "progress_percent": bounded_pct,
                        "files_discovered": discovered,
                        "files_processed": processed,
                        "current_phase": non_terminal_status.value,
                        "elapsed_ms": elapsed,
                        "updated_at": datetime.now(UTC),
                    }
                )

    def update_perf_progress(info: dict[str, Any]) -> None:
        with _LOCK:
            curr = _JOBS.get(job_id)
            if curr and curr.status not in (
                ScanStatus.COMPLETED,
                ScanStatus.CANCELLED,
                ScanStatus.FAILED,
            ):
                updates: dict[str, Any] = {"updated_at": datetime.now(UTC)}
                for field_name in (
                    "current_phase",
                    "reused_files",
                    "reparsed_files",
                    "cache_status",
                    "elapsed_ms",
                    "workers_used",
                    "analysis_mode",
                ):
                    if field_name in info and info[field_name] is not None:
                        updates[field_name] = info[field_name]
                _JOBS[job_id] = curr.model_copy(update=updates)

    def _release_coalesce() -> None:
        with _LOCK:
            if _ACTIVE_JOB_COALESCE.get(coalesce_key) == job_id:
                _ACTIVE_JOB_COALESCE.pop(coalesce_key, None)

    def worker() -> None:
        try:
            call_kwargs: dict[str, Any] = {
                "request": request,
                "on_progress": update_progress,
                "is_cancelled": cancel_event.is_set,
            }
            if "on_perf_progress" in inspect.signature(run_repository_analysis).parameters:
                call_kwargs["on_perf_progress"] = update_perf_progress
            res = run_repository_analysis(**call_kwargs)
            _complete_job_atomically(job_id=job_id, result=res)
        except ScanCancelledError as exc:
            with _LOCK:
                curr = _JOBS.get(job_id)
                if curr:
                    _JOBS[job_id] = curr.model_copy(
                        update={
                            "status": ScanStatus.CANCELLED,
                            "phase_message": str(exc),
                            "current_phase": "cancelled",
                            "elapsed_ms": max(1, int((time.monotonic() - start_mono) * 1000)),
                            "error_code": "SCAN_CANCELLED",
                            "error_message": str(exc),
                            "updated_at": datetime.now(UTC),
                        }
                    )
        except SecurityValidationError as exc:
            with _LOCK:
                curr = _JOBS.get(job_id)
                if curr:
                    _JOBS[job_id] = curr.model_copy(
                        update={
                            "status": ScanStatus.FAILED,
                            "phase_message": exc.message,
                            "current_phase": "failed",
                            "elapsed_ms": max(1, int((time.monotonic() - start_mono) * 1000)),
                            "error_code": exc.code,
                            "error_message": exc.message,
                            "updated_at": datetime.now(UTC),
                        }
                    )
        except ScanTimeoutError as exc:
            with _LOCK:
                curr = _JOBS.get(job_id)
                if curr:
                    _JOBS[job_id] = curr.model_copy(
                        update={
                            "status": ScanStatus.FAILED,
                            "phase_message": str(exc),
                            "current_phase": "failed",
                            "elapsed_ms": max(1, int((time.monotonic() - start_mono) * 1000)),
                            "error_code": "SCAN_TIMEOUT",
                            "error_message": str(exc),
                            "updated_at": datetime.now(UTC),
                        }
                    )
        except Exception as exc:
            logger.exception("Background job %s failed", job_id)
            with _LOCK:
                curr = _JOBS.get(job_id)
                if curr:
                    _JOBS[job_id] = curr.model_copy(
                        update={
                            "status": ScanStatus.FAILED,
                            "phase_message": f"Unexpected error: {exc}",
                            "current_phase": "failed",
                            "elapsed_ms": max(1, int((time.monotonic() - start_mono) * 1000)),
                            "error_code": "INTERNAL_SCAN_ERROR",
                            "error_message": str(exc),
                            "updated_at": datetime.now(UTC),
                        }
                    )
        finally:
            _release_coalesce()

    _EXECUTOR.submit(worker)
    return progress


@app.get("/api/jobs/{job_id}", response_model=ScanProgress)
def get_scan_job_progress(job_id: str) -> ScanProgress:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job:
            raise HTTPException(
                status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "Scan job not found."}
            )
        return job.model_copy()


@app.post("/api/jobs/{job_id}/cancel", response_model=ScanProgress)
def cancel_scan_job(job_id: str) -> ScanProgress:
    with _LOCK:
        job = _JOBS.get(job_id)
        cancel_ev = _CANCEL_FLAGS.get(job_id)
        if not job or not cancel_ev:
            raise HTTPException(
                status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "Scan job not found."}
            )
        cancel_ev.set()
        if job.status not in (ScanStatus.COMPLETED, ScanStatus.FAILED):
            job = job.model_copy(
                update={
                    "status": ScanStatus.CANCELLED,
                    "phase_message": "Cancellation requested by user.",
                    "error_code": "SCAN_CANCELLED",
                    "error_message": "Scan cancelled by user.",
                    "updated_at": datetime.now(UTC),
                }
            )
            _JOBS[job_id] = job
        return job.model_copy()


@app.get("/api/jobs/{job_id}/result", response_model=AnalysisResult)
def get_scan_job_result(job_id: str) -> AnalysisResult:
    with _LOCK:
        job = _JOBS.get(job_id)
        res = _JOB_RESULTS.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "Scan job not found."}
        )
    if job.status != ScanStatus.COMPLETED or not res:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "RESULT_NOT_READY",
                "message": f"Job is currently in status '{job.status.value}'.",
                "status": job.status.value,
                "current_phase": job.current_phase,
                "progress_percent": job.progress_percent,
                "elapsed_ms": job.elapsed_ms,
            },
        )
    return res


@app.get("/api/analyses/{analysis_id}/export/json")
def export_json_endpoint(analysis_id: str) -> Response:
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404, detail={"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."}
        )
    payload = export_analysis_to_json(res, indent=2)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in res.repo_name)
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="repodna-{safe_name}.json"'},
    )


@app.get("/api/analyses/{analysis_id}/export/html")
def export_html_endpoint(analysis_id: str) -> HTMLResponse:
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404, detail={"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."}
        )
    html_doc = export_analysis_to_html(res)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in res.repo_name)
    return HTMLResponse(
        content=html_doc,
        headers={"Content-Disposition": f'attachment; filename="repodna-{safe_name}.html"'},
    )


@app.get("/api/fs/browse", response_model=DirectoryBrowseResponse)
def browse_local_directories(
    path: str | None = Query(
        default=None, description="Directory path to list subdirectories for selection."
    ),
) -> DirectoryBrowseResponse:
    """
    Safe directory-only browser used strictly when the user opens the folder selector modal.
    Does not scan or read any files.
    """
    target_str = path.strip() if path and path.strip() else str(Path.cwd().resolve())
    try:
        resolved = validate_local_directory(target_str)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc

    parent_path: str | None = None
    if resolved.parent != resolved and resolved.parent.parent != resolved.parent:
        parent_path = str(resolved.parent)

    dirs: list[DirectoryEntryItem] = []
    try:
        for entry in sorted(resolved.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            try:
                if entry.is_dir():
                    is_git = (entry / ".git").exists()
                    dirs.append(
                        DirectoryEntryItem(
                            name=entry.name,
                            path=str(entry.resolve()),
                            is_git_repo=is_git,
                        )
                    )
            except OSError:
                continue
    except OSError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "DIRECTORY_READ_ERROR", "message": f"Cannot list directory: {exc}"},
        ) from exc

    return DirectoryBrowseResponse(
        current_path=str(resolved),
        parent_path=parent_path,
        directories=dirs[:100],
    )


class GuardianAssessRequest(BaseModel):
    target: str = "."
    base_ref: str = "HEAD~1"
    head_ref: str = "HEAD"
    mode: str | None = None


@app.get("/api/analyses/{analysis_id}/passport", response_model=RepositoryPassport)
def get_analysis_passport(
    analysis_id: str,
    max_modules: int = Query(default=150, ge=10, le=2000),
) -> RepositoryPassport:
    """Returns the portable Repository Passport manifest for an existing analysis."""
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404, detail={"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."}
        )

    contract = None
    target_path = Path(res.target_display)
    if target_path.exists() and target_path.is_dir():
        c_file = find_contract_file(target_path)
        if c_file:
            try:
                contract = load_contract_file(c_file)
            except Exception:
                pass

    return generate_repository_passport(
        analysis=res,
        git_revision=res.git_insights.default_branch or "HEAD",
        contract=contract,
        max_modules=max_modules,
    )


@app.get("/api/contract", response_model=ArchitectureContract)
def get_architecture_contract(
    path: str = Query(
        default=".", description="Target repository path to locate .repodna/architecture.yml"
    ),
) -> ArchitectureContract:
    """Returns the parsed ArchitectureContract if .repodna/architecture.yml exists."""
    try:
        resolved = validate_local_directory(path)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc

    c_file = find_contract_file(resolved)
    if not c_file:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "CONTRACT_NOT_FOUND",
                "message": "No architecture contract found in repository.",
            },
        )

    try:
        return load_contract_file(c_file)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "CONTRACT_INVALID", "message": f"Failed to parse contract: {exc}"},
        ) from exc


@app.post("/api/guardian/assess", response_model=GuardianReport)
def assess_architecture_guardian(request: GuardianAssessRequest) -> GuardianReport:
    """Evaluates architectural drift and contract policies between two Git revisions."""
    try:
        resolved = validate_local_directory(request.target)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc

    try:
        snap_mgr = SnapshotManager(resolved)
        base_analysis, base_sha, base_is_wt = snap_mgr.create_snapshot(request.base_ref)
        head_analysis, head_sha, head_is_wt = snap_mgr.create_snapshot(request.head_ref)
        git_renames = snap_mgr.find_git_renames(request.base_ref, request.head_ref)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=400, detail={"code": "GIT_SNAPSHOT_ERROR", "message": str(exc)}
        ) from exc

    contract = None
    c_file = find_contract_file(resolved)
    if c_file and c_file.exists():
        try:
            contract = load_contract_file(c_file)
        except Exception:
            pass

    mode_override = ContractMode(request.mode) if request.mode else None
    guardian = PRArchitectureGuardian(contract=contract, mode_override=mode_override)
    return guardian.assess(
        base_analysis=base_analysis,
        head_analysis=head_analysis,
        base_ref=request.base_ref,
        head_ref=request.head_ref,
        base_commit_sha=base_sha,
        head_commit_sha=head_sha,
        base_is_working_tree=base_is_wt,
        head_is_working_tree=head_is_wt,
        git_renames=git_renames,
    )


# -----------------------------------------------------------------------------
# Repository Brain & Code Intelligence Endpoints (Phase 3)
# -----------------------------------------------------------------------------


class BrainSearchRequest(BaseModel):
    query: str
    limit: int = 15
    kind: str | None = None
    path_filter: str | None = None
    language: str | None = None


class BrainContextRequest(BaseModel):
    mode: str = "compact"
    query: str | None = None
    target_files: list[str] | None = None
    max_tokens: int | None = 2000
    max_chars: int | None = None
    page: int = 0
    page_size: int = 15
    minimal_contract: bool = False


class PassportValidateRequest(BaseModel):
    manifest_json: str


class PassportMigrateRequest(BaseModel):
    manifest_json: str


@app.post("/api/analyses/{analysis_id}/brain/search", response_model=SearchResponse)
def search_repository_brain(analysis_id: str, request: BrainSearchRequest) -> SearchResponse:
    """Performs deterministic, explainable code and architectural location discovery."""
    indexer, analysis = _get_or_create_indexer_for_analysis(analysis_id)
    engine = SmartRetrievalEngine(indexer=indexer, analysis=analysis)
    return engine.search(
        query=request.query,
        limit=request.limit,
        kind=request.kind,
        language=request.language,
        path_filter=request.path_filter,
    )


@app.get("/api/analyses/{analysis_id}/brain/symbols", response_model=SymbolQueryResponse)
def list_or_query_symbols(
    analysis_id: str,
    name: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    language: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    container: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
) -> SymbolQueryResponse:
    """Searches or filters symbol definitions across the repository."""
    indexer, _ = _get_or_create_indexer_for_analysis(analysis_id)
    if name:
        syms = indexer.find_by_name(
            name=name, kind=kind, file_path=file_path, container=container, exact=False
        )
        return SymbolQueryResponse(
            total_symbols=len(syms),
            symbols=syms[:limit],
            summary_text=f"Found {len(syms)} symbol(s) matching '{name}'.",
            filter_criteria={
                "name": name,
                "kind": kind,
                "file_path": file_path,
                "container": container,
                "limit": limit,
            },
        )
    return indexer.list_symbols(
        kind=kind, language=language, file_path=file_path, container=container, limit=limit
    )


@app.get(
    "/api/analyses/{analysis_id}/brain/symbols/{symbol_id}/trace", response_model=SymbolTraceResult
)
def trace_repository_symbol(analysis_id: str, symbol_id: str) -> SymbolTraceResult:
    """Traces callers, callees, imports, container hierarchy, and downstream blast radius for a symbol."""
    indexer, analysis = _get_or_create_indexer_for_analysis(analysis_id)
    tracer = SymbolTracer(indexer=indexer, analysis=analysis)
    try:
        return tracer.trace_symbol(symbol_id=symbol_id, allow_ambiguous=True)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "SYMBOL_NOT_FOUND", "message": str(exc)},
        ) from exc
    except AmbiguousSymbolError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "AMBIGUOUS_SYMBOL", "message": str(exc)},
        ) from exc


@app.get("/api/analyses/{analysis_id}/brain/evidence", response_model=EvidenceLedgerResponse)
def get_evidence_ledger(
    analysis_id: str,
    evidence_id: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    symbol_name: str | None = Query(default=None),
    evidence_type: str | None = Query(default=None),
    check_staleness: bool = Query(default=True),
    limit: int = Query(default=50, ge=1, le=500),
) -> EvidenceLedgerResponse:
    """Queries evidence citations with optional staleness detection against current files on disk."""
    indexer, _ = _get_or_create_indexer_for_analysis(analysis_id)
    ledger = indexer.ledger

    if evidence_id:
        ev = ledger.get_by_id(evidence_id)
        if not ev:
            return EvidenceLedgerResponse(
                total_evidence=0,
                stale_count=0,
                evidence_items=[],
                summary_text=f"Evidence citation '{evidence_id}' not found.",
            )
        if check_staleness:
            try:
                content, _, file_exists = safe_read_evidence_file(indexer.root_path, ev.file_path)
                ledger.check_staleness(
                    ev.file_path,
                    current_content=content if file_exists else "",
                    current_revision=indexer.revision,
                )
            except SecurityValidationError:
                ev.is_stale = True
                ev.staleness_reason = StalenessReason.FILE_DELETED
                ev.staleness_details = "Evidence file path cannot be safely accessed or verified."
        return EvidenceLedgerResponse(
            total_evidence=1,
            stale_count=1 if ev.is_stale else 0,
            evidence_items=[ev],
            summary_text=f"Evidence citation '{evidence_id}' retrieved.",
        )

    if file_path:
        _, posix_rel = validate_and_resolve_evidence_path(indexer.root_path, file_path)
        evs = ledger.find_by_file(posix_rel)
        if check_staleness:
            content, _, file_exists = safe_read_evidence_file(indexer.root_path, posix_rel)
            evs = ledger.check_staleness(
                posix_rel,
                current_content=content if file_exists else "",
                current_revision=indexer.revision,
            )
        stale_c = sum(1 for e in evs if e.is_stale)
        return EvidenceLedgerResponse(
            total_evidence=len(evs),
            stale_count=stale_c,
            evidence_items=evs[:limit],
            summary_text=f"Found {len(evs)} evidence citation(s) for file '{posix_rel}'.",
        )

    if symbol_name:
        evs = ledger.find_by_symbol(symbol_name)
        stale_c = sum(1 for e in evs if e.is_stale)
        return EvidenceLedgerResponse(
            total_evidence=len(evs),
            stale_count=stale_c,
            evidence_items=evs[:limit],
            summary_text=f"Found {len(evs)} evidence citation(s) for symbol '{symbol_name}'.",
        )

    if evidence_type:
        try:
            ev_type_enum = EvidenceType(evidence_type.lower())
            evs = ledger.find_by_type(ev_type_enum)
            stale_c = sum(1 for e in evs if e.is_stale)
            return EvidenceLedgerResponse(
                total_evidence=len(evs),
                stale_count=stale_c,
                evidence_items=evs[:limit],
                summary_text=f"Found {len(evs)} evidence citation(s) of type '{evidence_type}'.",
            )
        except Exception:
            pass

    return ledger.to_response(limit=limit)


@app.get(
    "/api/analyses/{analysis_id}/brain/evidence/{evidence_id}", response_model=EvidenceReference
)
def get_single_evidence(
    analysis_id: str,
    evidence_id: str,
    check_staleness: bool = Query(default=True),
) -> EvidenceReference:
    """Retrieves a single verified architectural evidence reference with staleness check."""
    indexer, _ = _get_or_create_indexer_for_analysis(analysis_id)
    ev = indexer.ledger.get_by_id(evidence_id)
    if not ev:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "EVIDENCE_NOT_FOUND",
                "message": f"Evidence citation '{evidence_id}' not found.",
            },
        )
    if check_staleness:
        try:
            content, _, file_exists = safe_read_evidence_file(indexer.root_path, ev.file_path)
            indexer.ledger.check_staleness(
                ev.file_path,
                current_content=content if file_exists else "",
                current_revision=indexer.revision,
            )
        except SecurityValidationError:
            ev.is_stale = True
            ev.staleness_reason = StalenessReason.FILE_DELETED
            ev.staleness_details = "Evidence file path cannot be safely accessed or verified."
    return ev


@app.post("/api/analyses/{analysis_id}/brain/context", response_model=AgentContextResponse)
def build_agent_context(analysis_id: str, request: BrainContextRequest) -> AgentContextResponse:
    """Builds controlled, token-budgeted architectural context for AI agents with true vs estimated token disclosure."""
    indexer, analysis = _get_or_create_indexer_for_analysis(analysis_id)
    return AgentContextBuilder.build_context(
        analysis=analysis,
        mode=request.mode,
        query=request.query,
        target_files=request.target_files,
        max_tokens=request.max_tokens,
        max_chars=request.max_chars,
        page=request.page,
        page_size=request.page_size,
        revision=indexer.revision,
        indexer=indexer,
        minimal_contract=request.minimal_contract,
    )


@app.get("/api/analyses/{analysis_id}/passport/v2", response_model=RepositoryPassportV2)
def get_analysis_passport_v2(
    analysis_id: str,
    max_modules: int = Query(default=150, ge=10, le=2000),
) -> RepositoryPassportV2:
    """Returns the portable Repository Passport v2 manifest with symbol summaries and major module roles."""
    indexer, res = _get_or_create_indexer_for_analysis(analysis_id)
    contract = None
    target_path = Path(res.target_display)
    if target_path.exists() and target_path.is_dir():
        c_file = find_contract_file(target_path)
        if c_file:
            try:
                contract = load_contract_file(c_file)
            except Exception:
                pass

    return generate_repository_passport_v2(
        analysis=res,
        git_revision=indexer.revision,
        contract=contract,
        max_modules=max_modules,
        indexer=indexer,
    )


@app.post("/api/passport/validate")
def validate_passport_manifest(request: PassportValidateRequest) -> dict[str, Any]:
    """Validates passport JSON manifest against v1 or v2 schema and privacy guardrails."""
    try:
        passport = validate_passport_json(request.manifest_json)
        return {
            "valid": True,
            "schema_version": passport.schema_version,
            "repo_name": passport.repo_name,
            "git_revision": passport.git_revision,
            "primary_languages": [lg.language for lg in passport.primary_languages],
            "violations": [],
        }
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "PASSPORT_INVALID", "message": str(exc)},
        ) from exc


@app.post("/api/passport/migrate", response_model=RepositoryPassportV2)
def migrate_passport_manifest(request: PassportMigrateRequest) -> RepositoryPassportV2:
    """Migrates a v1.0 Repository Passport into a schema-compliant v2.0 manifest."""
    try:
        import json

        data = json.loads(request.manifest_json)
        return migrate_v1_to_v2(data)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "PASSPORT_MIGRATION_ERROR",
                "message": f"Failed to migrate passport manifest: {exc}",
            },
        ) from exc


# =============================================================================
# Architecture Refactoring Advisor Endpoints (v0.7.0)
# =============================================================================


@app.get("/api/analyses/{analysis_id}/advisor", response_model=RefactoringAdvisorReport)
def get_analysis_refactoring_advisor(
    analysis_id: str,
    category: str | None = Query(default=None, description="Filter by advisor category"),
    min_severity: str | None = Query(
        default=None, description="Filter by minimum severity (low, medium, high, critical)"
    ),
) -> RefactoringAdvisorReport:
    """Returns deterministic architectural refactoring recommendations grounded in dependency graphs and contracts."""
    _indexer, res = _get_or_create_indexer_for_analysis(analysis_id)
    contract = None
    target_path = Path(res.target_display)
    if target_path.exists() and target_path.is_dir():
        c_file = find_contract_file(target_path)
        if c_file:
            try:
                contract = load_contract_file(c_file)
            except Exception:
                pass

    cat_filter: AdvisorCategory | None = None
    if category:
        try:
            cat_filter = AdvisorCategory(category)
        except ValueError as exc:
            valid_cats = [c.value for c in AdvisorCategory]
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "INVALID_ADVISOR_CATEGORY",
                    "message": f"Category '{category}' is invalid. Expected one of: {valid_cats}",
                },
            ) from exc

    if min_severity and min_severity not in ("low", "medium", "high", "critical"):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_MIN_SEVERITY",
                "message": f"Minimum severity '{min_severity}' is invalid. Expected low, medium, high, or critical.",
            },
        )

    engine = RefactoringAdvisorEngine(analysis=res, contract=contract)
    return engine.generate_report(category_filter=cat_filter, min_severity=min_severity)


# =============================================================================
# Historical Architecture Snapshot, Timeline, Diff & Job Endpoints
# =============================================================================


class HistoricalCommitItem(BaseModel):
    sha: str
    short_sha: str
    author: str
    timestamp: str
    subject: str
    is_cached: bool = False


class HistoricalCommitsResponse(BaseModel):
    total_commits: int
    commits: list[HistoricalCommitItem]
    is_shallow: bool = False


class HistoricalSnapshotRequest(BaseModel):
    commit_sha: str
    use_cache: bool = True


class HistoricalDiffRequest(BaseModel):
    base_commit_sha: str
    head_commit_sha: str


class HistoricalTimelineRequest(BaseModel):
    limit: int = 30
    commits: list[str] | None = None


class HistoricalEvidenceBlobResponse(BaseModel):
    evidence_id: str
    commit_sha: str
    file_path: str
    line_start: int
    line_end: int
    snippet: str
    content_hash: str
    is_provenance_valid: bool = True
    revision_source: str = "git_blob"


class HistoryJobAction(StrEnum):
    SNAPSHOT = "snapshot"
    DIFF = "diff"
    TIMELINE = "timeline"


class HistoryJobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class HistoryJobRequest(BaseModel):
    action: HistoryJobAction
    commit_sha: str | None = None
    base_commit_sha: str | None = None
    head_commit_sha: str | None = None
    limit: int = 30
    commits: list[str] | None = None


class HistoryJobProgress(BaseModel):
    job_id: str
    analysis_id: str
    action: HistoryJobAction
    status: HistoryJobStatus
    progress_pct: int = 0
    current_step: str = ""
    error_message: str | None = None
    created_at: str
    completed_at: str | None = None


_HIST_JOBS: dict[str, HistoryJobProgress] = {}
_HIST_CANCEL_FLAGS: dict[str, threading.Event] = {}
_HIST_JOB_RESULTS: dict[str, Any] = {}


def _get_history_engine_for_analysis(
    analysis_id: str,
) -> tuple[HistoricalSnapshotEngine, AnalysisResult, Path]:
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "ANALYSIS_NOT_FOUND",
                "message": f"Analysis '{analysis_id}' not found.",
            },
        )

    is_demo = (
        getattr(res, "is_demo", False)
        or res.source_type == SourceType.DEMO
        or res.target_display in ("RepoDNA-Demo", "demo")
        or analysis_id.startswith("demo-")
    )
    if is_demo:
        root = Path(".").resolve()
    else:
        root = Path(res.target_display).resolve()

    if not root.exists() or not root.is_dir():
        raise HTTPException(
            status_code=410,
            detail={
                "code": "ANALYSIS_SOURCE_UNAVAILABLE",
                "message": f"Source directory '{root}' is no longer available on disk.",
            },
        )
    if not (root / ".git").exists():
        raise HTTPException(
            status_code=400,
            detail={
                "code": "NOT_A_GIT_REPOSITORY",
                "message": f"Target directory '{root}' is not a valid Git repository.",
            },
        )

    engine = HistoricalSnapshotEngine(repo_path=root)
    return engine, res, root


def _run_history_job(
    job_id: str,
    action: HistoryJobAction,
    engine: HistoricalSnapshotEngine,
    root: Path,
    req: HistoryJobRequest,
    cancel_ev: threading.Event,
) -> None:
    try:
        with _LOCK:
            _HIST_JOBS[job_id].status = HistoryJobStatus.RUNNING
            _HIST_JOBS[job_id].progress_pct = 10
            _HIST_JOBS[job_id].current_step = f"Starting {action.value} analysis"

        if cancel_ev.is_set():
            with _LOCK:
                _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()
            return

        result_payload: Any = None

        if action == HistoryJobAction.SNAPSHOT:
            if not req.commit_sha:
                raise ValueError("commit_sha is required for snapshot job")
            with _LOCK:
                _HIST_JOBS[job_id].progress_pct = 40
                _HIST_JOBS[job_id].current_step = f"Extracting commit {req.commit_sha[:10]}"
            snap = engine.create_snapshot(req.commit_sha, use_cache=True)
            if cancel_ev.is_set():
                with _LOCK:
                    _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                    _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()
                return
            result_payload = snap

        elif action == HistoryJobAction.DIFF:
            if not req.base_commit_sha or not req.head_commit_sha:
                raise ValueError("base_commit_sha and head_commit_sha are required for diff job")
            with _LOCK:
                _HIST_JOBS[job_id].progress_pct = 30
                _HIST_JOBS[job_id].current_step = f"Extracting base {req.base_commit_sha[:10]}"
            base_snap = engine.create_snapshot(req.base_commit_sha)
            if cancel_ev.is_set():
                with _LOCK:
                    _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                    _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()
                return
            with _LOCK:
                _HIST_JOBS[job_id].progress_pct = 60
                _HIST_JOBS[job_id].current_step = f"Extracting head {req.head_commit_sha[:10]}"
            head_snap = engine.create_snapshot(req.head_commit_sha)
            with _LOCK:
                _HIST_JOBS[job_id].progress_pct = 80
                _HIST_JOBS[job_id].current_step = "Computing architectural evolution diff"
            diff_res = EvolutionDiffEngine.compare_snapshots(
                base=base_snap, head=head_snap, repo_path=root
            )
            result_payload = diff_res

        elif action == HistoryJobAction.TIMELINE:
            if cancel_ev.is_set():
                with _LOCK:
                    _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                    _HIST_JOBS[job_id].current_step = "Cancelled by user request."
                    _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()
                return
            with _LOCK:
                _HIST_JOBS[job_id].progress_pct = 25
                _HIST_JOBS[job_id].current_step = "Analyzing commit progression timeline"
            timeline_eng = TimelineEngine(engine=engine)
            timeline_res = timeline_eng.build_timeline(
                commits=req.commits, limit=req.limit, cancel_event=cancel_ev
            )
            result_payload = timeline_res

        else:
            raise ValueError(f"Unknown action: {action}")

        if cancel_ev.is_set():
            with _LOCK:
                _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                _HIST_JOBS[job_id].current_step = "Cancelled by user request."
                _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()
            return

        with _LOCK:
            _HIST_JOB_RESULTS[job_id] = result_payload
            _HIST_JOBS[job_id].status = HistoryJobStatus.COMPLETED
            _HIST_JOBS[job_id].progress_pct = 100
            _HIST_JOBS[job_id].current_step = "Completed"
            _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()

    except Exception as exc:
        with _LOCK:
            if cancel_ev.is_set() or isinstance(exc, InterruptedError):
                _HIST_JOBS[job_id].status = HistoryJobStatus.CANCELLED
                _HIST_JOBS[job_id].current_step = "Cancelled by user request."
            else:
                _HIST_JOBS[job_id].status = HistoryJobStatus.FAILED
                _HIST_JOBS[job_id].error_message = str(exc)
            _HIST_JOBS[job_id].completed_at = datetime.now(UTC).isoformat()


@app.get("/api/analyses/{analysis_id}/history/commits", response_model=HistoricalCommitsResponse)
def get_historical_commits(
    analysis_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> HistoricalCommitsResponse:
    """Retrieves paginated list of Git commits from the analyzed repository with cache status."""
    engine, _, root = _get_history_engine_for_analysis(analysis_id)
    cmd = [
        "git",
        "-C",
        str(root),
        "log",
        f"-n{limit}",
        f"--skip={offset}",
        "--format=%H%x00%an%x00%aI%x00%s",
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            check=True,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={"code": "GIT_LOG_ERROR", "message": f"Failed to retrieve commits: {exc}"},
        ) from exc

    commits: list[HistoricalCommitItem] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\x00")
        if len(parts) >= 4:
            sha, author, ts, subj = parts[0], parts[1], parts[2], parts[3]
            key = engine.cache.generate_key(engine.repo_identity, sha)
            is_cached = engine.cache._get_entry_path(key).exists()
            commits.append(
                HistoricalCommitItem(
                    sha=sha,
                    short_sha=sha[:10],
                    author=author,
                    timestamp=ts,
                    subject=subj,
                    is_cached=is_cached,
                )
            )

    return HistoricalCommitsResponse(
        total_commits=len(commits),
        commits=commits,
        is_shallow=engine.is_shallow_repository(),
    )


@app.post("/api/analyses/{analysis_id}/history/snapshots", response_model=HistoricalSnapshot)
def create_historical_snapshot_endpoint(
    analysis_id: str,
    request: HistoricalSnapshotRequest,
) -> HistoricalSnapshot:
    """Extracts or retrieves a cached Historical Architecture Snapshot for a specific commit."""
    engine, _, _ = _get_history_engine_for_analysis(analysis_id)
    try:
        return engine.create_snapshot(request.commit_sha, use_cache=request.use_cache)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail={"code": "SNAPSHOT_ERROR", "message": str(exc)}
        ) from exc


@app.post("/api/analyses/{analysis_id}/history/diff", response_model=HistoricalDiffResult)
def create_historical_diff_endpoint(
    analysis_id: str,
    request: HistoricalDiffRequest,
) -> HistoricalDiffResult:
    """Computes architectural evolution diff between two historical snapshots."""
    engine, _, root = _get_history_engine_for_analysis(analysis_id)
    try:
        base_snap = engine.create_snapshot(request.base_commit_sha)
        head_snap = engine.create_snapshot(request.head_commit_sha)
        return EvolutionDiffEngine.compare_snapshots(base=base_snap, head=head_snap, repo_path=root)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail={"code": "DIFF_ERROR", "message": str(exc)}
        ) from exc


@app.post("/api/analyses/{analysis_id}/history/timeline", response_model=TimelineResult)
def build_historical_timeline_endpoint(
    analysis_id: str,
    request: HistoricalTimelineRequest,
) -> TimelineResult:
    """Builds architectural progression timeline across Git commits."""
    engine, _, _ = _get_history_engine_for_analysis(analysis_id)
    try:
        timeline_eng = TimelineEngine(engine=engine)
        return timeline_eng.build_timeline(commits=request.commits, limit=request.limit)
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail={"code": "TIMELINE_ERROR", "message": str(exc)}
        ) from exc


@app.get(
    "/api/analyses/{analysis_id}/history/evidence/{evidence_id}",
    response_model=HistoricalEvidenceBlobResponse,
)
def get_historical_evidence_blob(
    analysis_id: str,
    evidence_id: str,
    commit_sha: str = Query(..., description="Commit SHA where evidence was captured"),
    file_path: str = Query(..., description="Relative file path"),
    line_start: int = Query(default=1, ge=1),
    line_end: int = Query(default=50, ge=1),
) -> HistoricalEvidenceBlobResponse:
    """Reads historical source snippet from the relevant Git blob without touching active working tree."""
    engine, _, root = _get_history_engine_for_analysis(analysis_id)
    if len(commit_sha) != 40 or not all(c in "0123456789abcdefABCDEF" for c in commit_sha):
        try:
            full_sha, _, _, _, _ = engine.resolve_commit(commit_sha)
        except SecurityValidationError as exc:
            raise HTTPException(
                status_code=400, detail={"code": exc.code, "message": exc.message}
            ) from exc
    else:
        full_sha = commit_sha.lower()

    provider = HistoricalEvidenceProvider(repo_path=root)
    try:
        content = provider.read_historical_file(commit_sha=full_sha, file_path=file_path)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "HISTORICAL_FILE_NOT_FOUND",
                "message": f"File '{file_path}' not found at commit '{commit_sha}'.",
            },
        ) from exc
    except SecurityValidationError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail={"code": "EVIDENCE_READ_ERROR", "message": str(exc)}
        ) from exc

    snippet, chash = extract_evidence_snippet(content, line_start, line_end)
    return HistoricalEvidenceBlobResponse(
        evidence_id=evidence_id,
        commit_sha=full_sha,
        file_path=file_path,
        line_start=line_start,
        line_end=line_end,
        snippet=snippet,
        content_hash=chash,
        is_provenance_valid=True,
        revision_source=f"git_blob:{full_sha[:10]}",
    )


@app.post("/api/analyses/{analysis_id}/history/jobs", response_model=HistoryJobProgress)
def start_history_job_endpoint(
    analysis_id: str,
    request: HistoryJobRequest,
) -> HistoryJobProgress:
    """Starts an asynchronous background job for historical snapshot, diff, or timeline analysis."""
    engine, _, root = _get_history_engine_for_analysis(analysis_id)
    job_id = str(uuid.uuid4())
    cancel_ev = threading.Event()
    job = HistoryJobProgress(
        job_id=job_id,
        analysis_id=analysis_id,
        action=request.action,
        status=HistoryJobStatus.PENDING,
        progress_pct=0,
        current_step="Queued",
        created_at=datetime.now(UTC).isoformat(),
    )
    with _LOCK:
        _HIST_JOBS[job_id] = job
        _HIST_CANCEL_FLAGS[job_id] = cancel_ev

    _EXECUTOR.submit(_run_history_job, job_id, request.action, engine, root, request, cancel_ev)
    return job


@app.get("/api/analyses/{analysis_id}/history/jobs/{job_id}", response_model=HistoryJobProgress)
def get_history_job_status_endpoint(
    analysis_id: str,
    job_id: str,
) -> HistoryJobProgress:
    """Retrieves progress and status of an asynchronous history job."""
    with _LOCK:
        job = _HIST_JOBS.get(job_id)
        if not job or job.analysis_id != analysis_id:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "JOB_NOT_FOUND",
                    "message": f"History job '{job_id}' not found for analysis '{analysis_id}'.",
                },
            )
        return job.model_copy()


@app.post(
    "/api/analyses/{analysis_id}/history/jobs/{job_id}/cancel", response_model=HistoryJobProgress
)
def cancel_history_job_endpoint(
    analysis_id: str,
    job_id: str,
) -> HistoryJobProgress:
    """Requests cancellation of an ongoing history job."""
    with _LOCK:
        job = _HIST_JOBS.get(job_id)
        cancel_ev = _HIST_CANCEL_FLAGS.get(job_id)
        if not job or not cancel_ev or job.analysis_id != analysis_id:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "JOB_NOT_FOUND",
                    "message": f"History job '{job_id}' not found for analysis '{analysis_id}'.",
                },
            )
        # If job is already COMPLETED or FAILED, cancellation must NOT alter the status or clear results!
        if job.status == HistoryJobStatus.COMPLETED:
            return job.model_copy()
        if job.status == HistoryJobStatus.FAILED:
            return job.model_copy()

        cancel_ev.set()
        job = job.model_copy(
            update={
                "status": HistoryJobStatus.CANCELLED,
                "current_step": "Cancelled by user request.",
                "completed_at": datetime.now(UTC).isoformat(),
            }
        )
        _HIST_JOBS[job_id] = job
        return job.model_copy()


@app.get("/api/analyses/{analysis_id}/history/jobs/{job_id}/result")
def get_history_job_result_endpoint(
    analysis_id: str,
    job_id: str,
) -> Any:
    """Retrieves completed result of an asynchronous history job."""
    with _LOCK:
        job = _HIST_JOBS.get(job_id)
        res = _HIST_JOB_RESULTS.get(job_id)
    if not job or job.analysis_id != analysis_id:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "JOB_NOT_FOUND",
                "message": f"History job '{job_id}' not found for analysis '{analysis_id}'.",
            },
        )
    if job.status != HistoryJobStatus.COMPLETED or res is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "JOB_NOT_READY",
                "message": f"Job is in state '{job.status.value}'; result not available.",
            },
        )
    return res.model_dump() if hasattr(res, "model_dump") else res


# -----------------------------------------------------------------------------
# Performance Engine & Persistent Cache Management Endpoints (v0.8.0)
# -----------------------------------------------------------------------------

_SAFE_REPO_ID_RE = re.compile(r"^repo_[a-f0-9]{12,64}$")


class CacheClearRequest(BaseModel):
    repo_identity: str | None = None


@app.get("/api/cache/stats", response_model=CacheStatsReport)
def get_cache_stats_endpoint() -> CacheStatsReport:
    """Return persistent SQLite content-addressable cache usage, quota, and workspace breakdown."""
    return get_performance_cache().get_stats()


@app.post("/api/cache/clear")
def clear_cache_endpoint(request: CacheClearRequest | None = None) -> dict[str, Any]:
    """Safely clear global or workspace-scoped cache entries without touching user source files."""
    repo_id = request.repo_identity.strip() if (request and request.repo_identity) else None
    if repo_id and not _SAFE_REPO_ID_RE.match(repo_id):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_REPO_IDENTITY",
                "message": "Invalid repository cache identity format.",
            },
        )
    cache = get_performance_cache()
    result = cache.clear(repo_identity=repo_id)
    if not repo_id:
        with _LOCK:
            _INDEXER_CACHE.clear()
            _INDEXERS_BY_ID.clear()
    return result


@app.get("/api/analyses/{analysis_id}/performance")
def get_analysis_performance_endpoint(analysis_id: str) -> dict[str, Any]:
    """Return truthful performance diagnostics for a completed analysis along with cache status."""
    with _LOCK:
        res = _RESULTS_BY_ID.get(analysis_id)
    if not res:
        raise HTTPException(
            status_code=404,
            detail={"code": "ANALYSIS_NOT_FOUND", "message": "Analysis not found."},
        )
    perf = res.performance or PerformanceMetrics(
        analysis_mode_requested="auto",
        analysis_mode_executed="full",
        cache_status="miss",
        total_files=res.total_files,
        reparsed_files=res.total_files,
    )
    return {
        "analysis_id": analysis_id,
        "duration_ms": res.duration_ms,
        "performance": perf.model_dump(mode="json"),
        "cache_stats": get_performance_cache().get_stats().model_dump(mode="json"),
    }


# -----------------------------------------------------------------------------
# Live Architecture Engine REST & SSE Endpoints (v0.9.0)
# -----------------------------------------------------------------------------


@app.post("/api/live/sessions", response_model=LiveSessionInfo, status_code=201)
def create_live_session_endpoint(request: LiveSessionCreateRequest) -> LiveSessionInfo:
    """Start an opt-in local Live Architecture monitoring session."""
    mgr = get_live_session_manager()
    mgr.set_snapshot_published_hook(_store_result)
    try:
        session = mgr.create_session(request, wait_initial_seconds=0.0)
        return session.get_info()
    except SecurityValidationError as exc:
        status_code = 429 if exc.code == "MAX_LIVE_SESSIONS_REACHED" else 400
        raise HTTPException(
            status_code=status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@app.get("/api/live/sessions", response_model=list[LiveSessionInfo])
def list_live_sessions_endpoint() -> list[LiveSessionInfo]:
    """List active and recently stopped live monitoring sessions."""
    return get_live_session_manager().list_sessions()


@app.get("/api/live/sessions/{session_id}", response_model=LiveSessionInfo)
def get_live_session_endpoint(session_id: str) -> LiveSessionInfo:
    """Retrieve authoritative status, freshness, and diagnostics for a live session."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    return sess.get_info()


@app.get("/api/live/sessions/{session_id}/snapshot")
def get_live_session_snapshot_endpoint(session_id: str) -> dict[str, Any]:
    """Return the latest verified AnalysisResult for a live session along with honest freshness metadata."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    analysis, freshness, snap_id = sess.get_latest_snapshot()
    info = sess.get_info()
    if analysis is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LIVE_SNAPSHOT_NOT_READY",
                "message": f"Initial verified analysis for session '{session_id}' is still in progress.",
                "state": info.state.value,
                "freshness": freshness.value,
            },
        )
    return {
        "session_id": session_id,
        "session_generation": info.session_generation,
        "state": info.state.value,
        "freshness": freshness.value,
        "snapshot_identity": snap_id,
        "published_change_generation": info.published_change_generation,
        "latest_observed_change_generation": info.latest_observed_change_generation,
        "analysis": analysis.model_dump(mode="json"),
    }


@app.post("/api/live/sessions/{session_id}/pause", response_model=LiveSessionInfo)
def pause_live_session_endpoint(session_id: str) -> LiveSessionInfo:
    """Pause filesystem monitoring and mark session freshness as STALE."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    return sess.pause()


@app.post("/api/live/sessions/{session_id}/resume", response_model=LiveSessionInfo)
def resume_live_session_endpoint(session_id: str) -> LiveSessionInfo:
    """Resume a paused live session and trigger immediate SHA-256 reconciliation."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    return sess.resume()


@app.post("/api/live/sessions/{session_id}/reconcile", response_model=LiveSessionInfo)
def reconcile_live_session_endpoint(session_id: str) -> LiveSessionInfo:
    """Trigger an explicit authoritative content-verified workspace reconciliation."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    return sess.request_reconcile(reason="manual_api_reconcile")


@app.delete("/api/live/sessions/{session_id}", response_model=LiveSessionInfo)
def delete_live_session_endpoint(session_id: str) -> LiveSessionInfo:
    """Stop a live session and release all watcher threads, handles, and subscribers."""
    info = get_live_session_manager().stop_session(session_id)
    if info is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    return info


@app.get("/api/live/sessions/{session_id}/history", response_model=LiveTimelineResponse)
def get_live_session_history_endpoint(
    session_id: str,
    limit: int = Query(default=50, ge=1, le=500),
) -> LiveTimelineResponse:
    """Return bounded working-tree live change timeline (distinct from Git Time Machine)."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    entries = sess.get_history(limit=limit)
    total_cnt, _ = sess.history_store.stats()
    return LiveTimelineResponse(
        session_id=session_id,
        workspace_identity=sess.workspace_identity,
        total_entries=total_cnt,
        max_entries=sess.history_store.max_entries,
        entries=entries,
    )


@app.delete("/api/live/sessions/{session_id}/history")
def clear_live_session_history_endpoint(session_id: str) -> dict[str, Any]:
    """User-controlled clear of bounded working-tree live timeline entries."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    cleared = sess.clear_history()
    return {"cleared": True, "session_id": session_id, "deleted_entries": cleared}


@app.get("/api/live/sessions/{session_id}/alerts", response_model=LiveAlertsResponse)
def get_live_session_alerts_endpoint(
    session_id: str,
    status: str | None = Query(default=None),
) -> LiveAlertsResponse:
    """List deduplicated live architectural and operational alerts for a session."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    all_alerts = sess.get_alerts()
    filtered = all_alerts
    if status:
        try:
            st_enum = AlertStatus(status.upper())
            filtered = [a for a in all_alerts if a.status == st_enum]
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_ALERT_STATUS", "message": f"Invalid alert status '{status}'."},
            ) from exc

    return LiveAlertsResponse(
        session_id=session_id,
        workspace_identity=sess.workspace_identity,
        active_count=sum(1 for a in all_alerts if a.status == AlertStatus.ACTIVE),
        acknowledged_count=sum(1 for a in all_alerts if a.status == AlertStatus.ACKNOWLEDGED),
        resolved_count=sum(1 for a in all_alerts if a.status == AlertStatus.RESOLVED),
        unknown_count=sum(1 for a in all_alerts if a.status == AlertStatus.UNKNOWN),
        alerts=filtered,
    )


@app.post("/api/live/sessions/{session_id}/alerts/{alert_id}/acknowledge", response_model=LiveAlert)
def acknowledge_live_alert_endpoint(session_id: str, alert_id: str) -> LiveAlert:
    """Acknowledge a live alert without falsifying the underlying architectural issue status."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    updated = sess.acknowledge_alert(alert_id)
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_ALERT_NOT_FOUND", "message": f"Alert '{alert_id}' not found."},
        )
    return updated


@app.get("/api/live/sessions/{session_id}/events")
async def stream_live_session_events_endpoint(
    session_id: str,
    request: Request,
    last_event_id_header: str | None = Header(default=None, alias="Last-Event-ID"),
    last_event_id_query: str | None = Query(default=None, alias="last_event_id"),
    heartbeat_seconds: float = Query(default=15.0, ge=1.0, le=60.0),
) -> StreamingResponse:
    """
    Server-Sent Events (`text/event-stream`) stream for a live architecture session.

    Supports:
    - `Last-Event-ID` replay from bounded ring buffer
    - Explicit `stream_reset` event with authoritative session state on replay gap or slow-client overflow
    - Periodic `: heartbeat` comments
    - Clean per-client unsubscribe on browser disconnect without stopping the live session
    """
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )

    effective_last_id = last_event_id_header or last_event_id_query
    loop = asyncio.get_running_loop()
    sub_id, q, replayed, needs_reset, reset_reason = sess.event_bus.subscribe_async(
        loop, last_event_id=effective_last_id
    )

    async def event_generator() -> AsyncIterator[str]:
        last_sent_seq = 0
        try:
            yield "retry: 2000\n\n"
            if needs_reset:
                info_dict = sess.get_info().model_dump(mode="json")
                reset_env = sess.event_bus.build_stream_reset_envelope(
                    reason=reset_reason or "resync_required",
                    authoritative_state=info_dict,
                    snapshot_identity=info_dict.get("last_verified_snapshot_identity"),
                )
                last_sent_seq = reset_env.sequence
                yield format_sse_event(reset_env)
            else:
                for ev in replayed:
                    last_sent_seq = max(last_sent_seq, ev.sequence)
                    yield format_sse_event(ev)

            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(q.get(), timeout=heartbeat_seconds)
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield format_sse_heartbeat()
                    continue

                if item is None:
                    break
                if item.event_type.value == "stream_reset":
                    info_dict = sess.get_info().model_dump(mode="json")
                    enriched = item.model_copy(
                        update={"payload": {**item.payload, "session": info_dict}}
                    )
                    last_sent_seq = max(last_sent_seq, enriched.sequence)
                    yield format_sse_event(enriched)
                    continue
                if item.sequence <= last_sent_seq:
                    continue
                last_sent_seq = item.sequence
                yield format_sse_event(item)
        except asyncio.CancelledError:
            raise
        finally:
            sess.event_bus.unsubscribe_async(sub_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# -----------------------------------------------------------------------------
# Deep Code Intelligence Quality Endpoints (v0.10.0)
# -----------------------------------------------------------------------------

_QUALITY_REPORTS_BY_ID: dict[str, QualityReport] = {}


def _get_or_compute_quality_report(analysis_id: str, *, use_cache: bool = True) -> tuple[QualityReport, SymbolIndexer, AnalysisResult]:
    indexer, res = _get_or_create_indexer_for_analysis(analysis_id)
    cache_key = f"{analysis_id}:{indexer.revision}"
    if use_cache:
        with _LOCK:
            cached = _QUALITY_REPORTS_BY_ID.get(cache_key)
        if cached is not None:
            return cached, indexer, res

    root_p = Path(".") if getattr(res, "is_demo", False) else Path(res.target_display).resolve()
    report = QualityIntelligenceEngine.analyze(
        root_path=root_p,
        analysis=res,
        indexer=indexer,
        use_cache=use_cache,
    )
    with _LOCK:
        if len(_QUALITY_REPORTS_BY_ID) >= _MAX_STORED_RESULTS:
            _QUALITY_REPORTS_BY_ID.pop(next(iter(_QUALITY_REPORTS_BY_ID)), None)
        _QUALITY_REPORTS_BY_ID[cache_key] = report
    return report, indexer, res


@app.get("/api/capabilities")
def get_language_capabilities_endpoint() -> dict[str, Any]:
    """Return the verified, runtime-accurate language capability matrix."""
    _init_treesitter_parsers()
    return {
        "engine_version": __version__,
        "parsers": get_parser_engine_summary(),
        "capabilities": get_full_capability_matrix(available_grammars=_TS_AVAILABLE),
    }


@app.get("/api/analyses/{analysis_id}/quality")
def get_analysis_quality_endpoint(
    analysis_id: str,
    format: str = Query(default="json", pattern="^(json|sarif)$"),
    use_cache: bool = Query(default=True),
) -> Any:
    """Return bounded Deep Code Intelligence quality overview (or SARIF 2.1.0 export)."""
    report, _, _ = _get_or_compute_quality_report(analysis_id, use_cache=use_cache)
    if format == "sarif":
        return JSONResponse(content=export_quality_to_sarif(report))
    sev_counts = {"critical": 0, "warning": 0, "info": 0}
    cat_counts: dict[str, int] = {}
    for f in report.findings:
        if f.status == FindingStatus.ACTIVE:
            sev_counts[f.severity.value] = sev_counts.get(f.severity.value, 0) + 1
            cat_counts[f.category.value] = cat_counts.get(f.category.value, 0) + 1
    return {
        "schema_version": report.schema_version,
        "engine_version": report.engine_version,
        "analysis_id": report.analysis_id,
        "repo_name": report.repo_name,
        "snapshot_identity": report.snapshot_identity,
        "ruleset_fingerprint": report.ruleset_fingerprint,
        "cache_hit": report.cache_hit,
        "duration_ms": report.duration_ms,
        "supported_files_count": report.supported_files_count,
        "unsupported_files_count": report.unsupported_files_count,
        "syntax_error_files_count": report.syntax_error_files_count,
        "total_findings": len(report.findings),
        "active_findings": sum(1 for f in report.findings if f.status == FindingStatus.ACTIVE),
        "suppressed_findings": sum(1 for f in report.findings if f.status == FindingStatus.SUPPRESSED),
        "severity_distribution": sev_counts,
        "category_distribution": cat_counts,
        "complexity_hotspots": [m.model_dump(mode="json") for m in report.complexity_metrics[:10]],
        "duplicates_summary": {
            "total_clone_groups": report.duplicates.total_clone_groups,
            "total_duplicated_locations": report.duplicates.total_duplicated_locations,
            "total_duplicated_tokens": report.duplicates.total_duplicated_tokens,
            "incomplete_coverage": report.duplicates.incomplete_coverage,
            "top_groups": [g.model_dump(mode="json") for g in report.duplicates.groups[:5]],
        },
        "unused_candidates_count": len(report.unused_candidates),
        "security_signals_count": len(report.security_signals),
        "test_mapping_summary": {
            "total_test_files": report.test_mapping.total_test_files,
            "total_production_files": report.test_mapping.total_production_files,
            "direct_mapped_count": report.test_mapping.direct_mapped_count,
            "indirect_mapped_count": report.test_mapping.indirect_mapped_count,
            "naming_candidate_count": report.test_mapping.naming_candidate_count,
            "no_observed_relationship_count": report.test_mapping.no_observed_relationship_count,
            "unknown_unsupported_count": report.test_mapping.unknown_unsupported_count,
            "ecosystems_detected": report.test_mapping.ecosystems_detected,
            "disclosure": report.test_mapping.disclosure,
        },
        "technical_debt": report.technical_debt.model_dump(mode="json"),
        "language_capabilities": report.language_capabilities,
        "phase_durations_ms": report.phase_durations_ms,
        "limitations": report.limitations,
    }


@app.get("/api/analyses/{analysis_id}/findings")
def get_analysis_findings_endpoint(
    analysis_id: str,
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    confidence: str | None = Query(default=None),
    language: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return paginated, filterable unified quality findings."""
    report, _, _ = _get_or_compute_quality_report(analysis_id)
    items = report.findings
    if q:
        ql = q.strip().lower()
        items = [
            f
            for f in items
            if ql in f.file_path.lower()
            or ql in (f.symbol_name or "").lower()
            or ql in f.explanation.lower()
            or ql in f.rule_id.lower()
        ]
    if category:
        items = [f for f in items if f.category.value == category.lower()]
    if severity:
        items = [f for f in items if f.severity.value == severity.lower()]
    if confidence:
        items = [f for f in items if f.confidence.value == confidence.lower()]
    if language:
        items = [f for f in items if f.language.lower() == language.lower()]
    if file_path:
        fp_l = file_path.replace("\\", "/").lower()
        items = [f for f in items if fp_l in f.file_path.lower()]
    if rule_id:
        items = [f for f in items if f.rule_id.upper() == rule_id.upper()]
    if status:
        items = [f for f in items if f.status.value.upper() == status.upper()]

    total = len(items)
    page = items[offset : offset + limit]
    return {
        "analysis_id": analysis_id,
        "ruleset_fingerprint": report.ruleset_fingerprint,
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [f.model_dump(mode="json") for f in page],
    }


@app.get("/api/analyses/{analysis_id}/complexity")
def get_analysis_complexity_endpoint(
    analysis_id: str,
    q: str | None = Query(default=None),
    language: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    sort_by: str = Query(default="cyclomatic", pattern="^(cyclomatic|nesting|length|parameters)$"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return paginated, sortable function/method complexity metrics with contributors."""
    report, _, _ = _get_or_compute_quality_report(analysis_id)
    items = list(report.complexity_metrics)
    if q:
        ql = q.strip().lower()
        items = [m for m in items if ql in m.symbol_name.lower() or ql in m.file_path.lower()]
    if language:
        items = [m for m in items if m.language.lower() == language.lower()]
    if file_path:
        fp_l = file_path.replace("\\", "/").lower()
        items = [m for m in items if fp_l in m.file_path.lower()]

    if sort_by == "nesting":
        items.sort(key=lambda m: (-(m.max_nesting_depth or -1), -(m.cyclomatic_complexity or -1), m.file_path))
    elif sort_by == "length":
        items.sort(key=lambda m: (-m.function_length, m.file_path))
    elif sort_by == "parameters":
        items.sort(key=lambda m: (-(m.parameter_count or -1), m.file_path))
    else:
        items.sort(key=lambda m: (-(m.cyclomatic_complexity or -1), m.file_path, m.line_start))

    total = len(items)
    return {
        "analysis_id": analysis_id,
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [m.model_dump(mode="json") for m in items[offset : offset + limit]],
    }


@app.get("/api/analyses/{analysis_id}/duplicates")
def get_analysis_duplicates_endpoint(
    analysis_id: str,
    language: str | None = Query(default=None),
    clone_type: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return paginated verified Type-1/Type-2 clone groups."""
    report, _, _ = _get_or_compute_quality_report(analysis_id)
    groups = report.duplicates.groups
    if language:
        groups = [g for g in groups if g.language.lower() == language.lower()]
    if clone_type:
        groups = [g for g in groups if g.clone_type.value == clone_type.lower()]
    total = len(groups)
    return {
        "analysis_id": analysis_id,
        "total": total,
        "offset": offset,
        "limit": limit,
        "min_tokens_threshold": report.duplicates.min_tokens_threshold,
        "incomplete_coverage": report.duplicates.incomplete_coverage,
        "incomplete_reason": report.duplicates.incomplete_reason,
        "items": [g.model_dump(mode="json") for g in groups[offset : offset + limit]],
    }


@app.get("/api/analyses/{analysis_id}/unused-code")
def get_analysis_unused_code_endpoint(
    analysis_id: str,
    language: str | None = Query(default=None),
    confidence: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return paginated conservative unused-code review candidates."""
    report, _, _ = _get_or_compute_quality_report(analysis_id)
    items = report.unused_candidates
    if language:
        items = [u for u in items if u.language.lower() == language.lower()]
    if confidence:
        items = [u for u in items if u.confidence.value == confidence.lower()]
    total = len(items)
    return {
        "analysis_id": analysis_id,
        "total": total,
        "offset": offset,
        "limit": limit,
        "disclosure": "Conservative unused-code review candidates only; absence of static references does not prove dead code.",
        "items": [u.model_dump(mode="json") for u in items[offset : offset + limit]],
    }


@app.get("/api/analyses/{analysis_id}/test-map")
def get_analysis_test_map_endpoint(
    analysis_id: str,
    relationship: str | None = Query(default=None),
    language: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Return paginated static test-to-source relationships (NOT runtime coverage)."""
    report, _, _ = _get_or_compute_quality_report(analysis_id)
    tm = report.test_mapping
    entries = tm.entries
    if relationship:
        entries = [e for e in entries if e.relationship_kind.value == relationship.lower()]
    if language:
        entries = [e for e in entries if e.language.lower() == language.lower()]
    total = len(entries)
    return {
        "analysis_id": analysis_id,
        "methodology": tm.methodology,
        "disclosure": tm.disclosure,
        "total_test_files": tm.total_test_files,
        "total_production_files": tm.total_production_files,
        "ecosystems_detected": tm.ecosystems_detected,
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": [e.model_dump(mode="json") for e in entries[offset : offset + limit]],
    }


@app.get("/api/analyses/{analysis_id}/symbol-impact")
def get_analysis_symbol_impact_endpoint(
    analysis_id: str,
    base_analysis_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return symbol-level change impact between `base_analysis_id` and `analysis_id`."""
    after_rep, after_idx, after_res = _get_or_compute_quality_report(analysis_id)
    if base_analysis_id:
        before_rep, before_idx, before_res = _get_or_compute_quality_report(base_analysis_id)
        cov_loss = (
            after_res.transparency.ast_loc_coverage_pct + 15.0 < before_res.transparency.ast_loc_coverage_pct
            or (before_res.health_report.dependency_graph_evaluated and not after_res.health_report.dependency_graph_evaluated)
        )
        impact = compute_symbol_impact(
            before_symbols=list(before_idx._symbols_by_id.values()),
            after_symbols=list(after_idx._symbols_by_id.values()),
            before_complexity=before_rep.complexity_metrics,
            after_complexity=after_rep.complexity_metrics,
            before_findings=before_rep.findings,
            after_findings=after_rep.findings,
            before_snapshot_identity=before_rep.snapshot_identity,
            after_snapshot_identity=after_rep.snapshot_identity,
            coverage_loss_detected=cov_loss,
        )
    else:
        impact = compute_symbol_impact(
            before_symbols=list(after_idx._symbols_by_id.values()),
            after_symbols=list(after_idx._symbols_by_id.values()),
            before_complexity=after_rep.complexity_metrics,
            after_complexity=after_rep.complexity_metrics,
            before_findings=after_rep.findings,
            after_findings=after_rep.findings,
            before_snapshot_identity=after_rep.snapshot_identity,
            after_snapshot_identity=after_rep.snapshot_identity,
        )
    return impact.model_dump(mode="json")


@app.get("/api/live/sessions/{session_id}/quality")
def get_live_session_quality_endpoint(
    session_id: str,
    refresh: bool = Query(default=True),
) -> dict[str, Any]:
    """Return live session quality summary with independent `quality_freshness`."""
    sess = get_live_session_manager().get_session(session_id)
    if sess is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "LIVE_SESSION_NOT_FOUND", "message": f"Live session '{session_id}' not found."},
        )
    report, q_fresh = sess.get_latest_quality_report(refresh=refresh)
    info = sess.get_info()
    if not isinstance(report, QualityReport):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LIVE_QUALITY_NOT_READY",
                "message": "Initial verified snapshot is not ready for quality analysis.",
                "core_freshness": info.freshness.value,
                "quality_freshness": q_fresh.value,
            },
        )
    return {
        "session_id": session_id,
        "core_freshness": info.freshness.value,
        "quality_freshness": q_fresh.value,
        "snapshot_identity": report.snapshot_identity,
        "ruleset_fingerprint": report.ruleset_fingerprint,
        "total_findings": len(report.findings),
        "active_findings": sum(1 for f in report.findings if f.status == FindingStatus.ACTIVE),
        "clone_groups_count": report.duplicates.total_clone_groups,
        "unused_candidates_count": len(report.unused_candidates),
        "security_signals_count": len(report.security_signals),
        "analysis_id": report.analysis_id,
    }


app.include_router(
    create_agent_router(
        get_indexer_fn=_get_or_create_indexer_for_analysis,
        get_quality_fn=_get_or_compute_quality_report,
    )
)


@app.get("/api/ecosystem/handshake")
def ecosystem_handshake_endpoint(
    client_protocol: str | None = Query(default=None),
    client_nonce: str | None = Query(default=None, max_length=128),
) -> dict[str, Any]:
    """Versioned identity and capability handshake for VS Code extension, CI, and CLI clients.

    When ``REPODNA_API_TOKEN`` is active and ``client_nonce`` is supplied, computes an
    HMAC-SHA256 ``instance_proof`` proving this loopback listener possesses the spawned token
    without ever revealing the token itself.
    """
    import hashlib
    import hmac

    payload = build_ecosystem_handshake(client_protocol=client_protocol).model_dump(mode="json")
    active_token = _get_active_api_token()
    payload["auth_required"] = bool(active_token)
    if active_token and client_nonce:
        payload["instance_proof"] = hmac.new(
            active_token.encode("utf-8"),
            client_nonce.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
    else:
        payload["instance_proof"] = None
    return payload


@app.get("/api/ecosystem/doctor")
def ecosystem_doctor_endpoint(
    check_docker: bool = Query(default=False),
) -> dict[str, Any]:
    """Read-only, secret-free ecosystem diagnostics endpoint."""
    return run_ecosystem_doctor(check_docker=check_docker).model_dump(mode="json")


# ---------------------------------------------------------------------------
# v0.13.0 Multi-Repository Workspace Intelligence Endpoints
# ---------------------------------------------------------------------------

_WORKSPACE_RESULTS: dict[str, Any] = {}
_WORKSPACE_MANIFEST_PATHS: dict[str, str] = {}
_MAX_CACHED_WORKSPACES = 50


def _get_rest_workspace_authorized_roots(manifest_path: str | Path | None = None) -> list[Path]:
    """Determines authorized workspace roots for REST workspace routes (fail-closed).

    If ``REPODNA_WORKSPACE_ALLOWED_ROOTS`` is set (os.pathsep-separated), only those roots are
    authorized (empty/whitespace value yields ``[]`` -> fail-closed). Otherwise, defaults to
    strict containment within the manifest's own parent directory so manifests cannot escape
    to arbitrary filesystem locations via relative traversal or symlinks.
    """
    raw_env = os.environ.get("REPODNA_WORKSPACE_ALLOWED_ROOTS")
    if raw_env is not None:
        roots = [Path(p.strip()).resolve() for p in raw_env.split(os.pathsep) if p.strip()]
        return roots
    if manifest_path is not None:
        raw_p = Path(str(manifest_path))
        if raw_p.is_symlink():
            return []
        return [raw_p.resolve().parent]
    return []


class WorkspaceAnalyzeRequest(BaseModel):
    manifest_path: str
    use_incremental_cache: bool = True


class WorkspaceImpactRequest(BaseModel):
    manifest_path: str
    changed_alias: str
    changed_targets: list[str] = Field(default_factory=list)


class WorkspaceContextRequest(BaseModel):
    manifest_path: str
    task: str
    token_budget: int = Field(default=2048, ge=256, le=32768)


@app.post("/api/workspaces/analyze")
def workspace_analyze_endpoint(req: WorkspaceAnalyzeRequest) -> dict[str, Any]:
    """Runs bounded federated multi-repository analysis from an explicit repodna-workspace.yml."""
    from repodna.workspace.federation import get_workspace_orchestrator
    from repodna.workspace.models import WorkspaceValidationError

    try:
        auth_roots = _get_rest_workspace_authorized_roots(req.manifest_path)
        res = get_workspace_orchestrator().analyze_manifest_file(
            req.manifest_path,
            authorized_roots=auth_roots,
            require_authorized_roots=True,
            use_incremental_cache=req.use_incremental_cache,
        )
        with _LOCK:
            _WORKSPACE_RESULTS[res.workspace_id] = res
            _WORKSPACE_MANIFEST_PATHS[res.workspace_id] = str(Path(req.manifest_path).resolve())
            while len(_WORKSPACE_RESULTS) > _MAX_CACHED_WORKSPACES:
                oldest_key = next(iter(_WORKSPACE_RESULTS))
                _WORKSPACE_RESULTS.pop(oldest_key, None)
                _WORKSPACE_MANIFEST_PATHS.pop(oldest_key, None)
        return res.model_dump(mode="json")
    except WorkspaceValidationError as exc:
        status_code = 403 if exc.code == "UNAUTHORIZED_PATH" else 400
        raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": exc.message}) from exc


@app.post("/api/workspaces/impact")
def workspace_impact_endpoint(req: WorkspaceImpactRequest) -> dict[str, Any]:
    """Computes bounded cross-repository change impact for a changed repository alias."""
    from repodna.workspace.federation import get_workspace_orchestrator
    from repodna.workspace.impact import compute_workspace_impact
    from repodna.workspace.models import WorkspaceValidationError

    try:
        auth_roots = _get_rest_workspace_authorized_roots(req.manifest_path)
        res = get_workspace_orchestrator().analyze_manifest_file(
            req.manifest_path,
            authorized_roots=auth_roots,
            require_authorized_roots=True,
        )
        impact = compute_workspace_impact(
            res, changed_alias=req.changed_alias, changed_targets=req.changed_targets
        )
        return impact.model_dump(mode="json")
    except WorkspaceValidationError as exc:
        status_code = 403 if exc.code == "UNAUTHORIZED_PATH" else 400
        raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": exc.message}) from exc


@app.post("/api/workspaces/context")
def workspace_context_endpoint(req: WorkspaceContextRequest) -> dict[str, Any]:
    """Compiles a global token-budgeted multi-repository AI context pack."""
    from repodna.workspace.context import compile_workspace_context
    from repodna.workspace.federation import get_workspace_orchestrator
    from repodna.workspace.models import WorkspaceValidationError

    try:
        auth_roots = _get_rest_workspace_authorized_roots(req.manifest_path)
        res = get_workspace_orchestrator().analyze_manifest_file(
            req.manifest_path,
            authorized_roots=auth_roots,
            require_authorized_roots=True,
        )
        pack = compile_workspace_context(res, task=req.task, token_budget=req.token_budget)
        return pack.model_dump(mode="json")
    except WorkspaceValidationError as exc:
        status_code = 403 if exc.code == "UNAUTHORIZED_PATH" else 400
        raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": exc.message}) from exc


@app.get("/api/workspaces/{workspace_id}/freshness")
def workspace_freshness_endpoint(workspace_id: str) -> dict[str, Any]:
    """Read-only freshness check for a previously analyzed workspace snapshot vector."""
    from repodna.workspace.identity import check_workspace_freshness
    from repodna.workspace.manifest import validate_path_within_authorized_roots
    from repodna.workspace.models import WorkspaceValidationError

    with _LOCK:
        res = _WORKSPACE_RESULTS.get(workspace_id)
        cached_manifest_path = _WORKSPACE_MANIFEST_PATHS.get(workspace_id)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found in active session.")
    if cached_manifest_path is not None and os.environ.get("REPODNA_WORKSPACE_ALLOWED_ROOTS") is not None:
        try:
            auth_roots = _get_rest_workspace_authorized_roots(cached_manifest_path)
            validate_path_within_authorized_roots(
                Path(cached_manifest_path),
                auth_roots,
                require_authorized_roots=True,
                label="Cached workspace manifest",
            )
        except WorkspaceValidationError as exc:
            raise HTTPException(status_code=403, detail={"code": exc.code, "message": exc.message}) from exc
    status = check_workspace_freshness(res.snapshot)
    return {
        "workspace_id": workspace_id,
        "workspace_snapshot_id": res.snapshot.workspace_snapshot_id,
        "consistency_status": status.value,
    }


# ---------------------------------------------------------------------------
# Bundled Production Workstation UI Serving (v0.14.0)
# ---------------------------------------------------------------------------


def _resolve_webui_dir() -> Path | None:
    """Locates the compiled production Workstation UI directory.

    Checks the wheel-bundled `repodna/webui` directory first, then falls back
    to a local checkout's `frontend/dist` directory.
    """
    candidates = [
        Path(__file__).resolve().parent.parent / "webui",
        Path(__file__).resolve().parents[3] / "frontend" / "dist",
    ]
    for cand in candidates:
        if (cand / "index.html").is_file():
            return cand
    return None


@app.get("/", include_in_schema=False)
def serve_workstation_index(request: Request) -> Any:
    """Serves the bundled production React Workstation UI at `/`.

    Issues a distinct, per-process HttpOnly SameSite=Strict browser UI session cookie ONLY on
    direct top-level browser document navigations (`Sec-Fetch-Dest: document`, `Sec-Fetch-Mode: navigate`,
    `Sec-Fetch-Site: none|same-origin`). Never vends `REPODNA_API_TOKEN` in cookies or responses.
    """
    from fastapi.responses import FileResponse

    webui_dir = _resolve_webui_dir()
    if webui_dir is None:
        return {
            "service": "repodna-backend",
            "status": "ok",
            "message": "Production WebUI bundle not built. Run 'npm run build' in frontend/ or install an official release wheel.",
        }
    resp = FileResponse(webui_dir / "index.html", media_type="text/html; charset=utf-8")
    active_token = _get_active_api_token()
    if active_token:
        fetch_dest = request.headers.get("sec-fetch-dest", "").lower()
        fetch_mode = request.headers.get("sec-fetch-mode", "").lower()
        fetch_site = request.headers.get("sec-fetch-site", "").lower()
        if fetch_dest == "document" and fetch_mode == "navigate" and fetch_site in ("none", "same-origin"):
            resp.set_cookie(
                key=_SESSION_COOKIE_NAME,
                value=_BROWSER_UI_SESSION_SECRET,
                httponly=True,
                samesite="strict",
                path="/",
            )
    return resp


@app.get("/assets/{asset_path:path}", include_in_schema=False)
def serve_workstation_asset(asset_path: str) -> Any:
    """Serves static JS/CSS assets from the bundled WebUI directory with strict path containment."""
    from fastapi.responses import FileResponse

    webui_dir = _resolve_webui_dir()
    if webui_dir is None:
        raise HTTPException(status_code=404, detail="WebUI assets not available.")
    assets_root = (webui_dir / "assets").resolve()
    target = (assets_root / asset_path).resolve()
    try:
        target.relative_to(assets_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid asset path.") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found.")
    return FileResponse(target)
