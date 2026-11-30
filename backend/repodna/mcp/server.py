"""Official Model Context Protocol (MCP) server for RepoDNA repository intelligence.

Supports the 2024-11-05/2026 standard via the official Python SDK v2 (mcp>=2.0.0),
providing stdio transport, strict stdout cleanliness, and read-only tools.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repodna import __version__
from repodna.advisor.engine import RefactoringAdvisorEngine
from repodna.advisor.models import AdvisorCategory
from repodna.agent.models import (
    MAX_RESPONSE_BYTES,
    ChangeIntent,
    ChangeOperationType,
    ContextDeltaRequest,
    ContextExpansionRequest,
    ExpansionTargetType,
    RepositoryMapMode,
)
from repodna.agent.service import AgentIntelligenceService
from repodna.brain.evidence import extract_evidence_snippet
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.retrieval import SmartRetrievalEngine
from repodna.brain.tracer import AmbiguousSymbolError, SymbolTracer
from repodna.context.builder import AgentContextBuilder
from repodna.contract.evaluator import ContractEvaluator
from repodna.contract.loader import find_contract_file, load_contract_file
from repodna.contract.models import ContractMode
from repodna.core.analyzer import run_repository_analysis
from repodna.diff.engine import ArchitectureDiffEngine
from repodna.diff.snapshot import SnapshotManager
from repodna.guardian.engine import PRArchitectureGuardian
from repodna.history.diff import EvolutionDiffEngine
from repodna.history.engine import HistoricalSnapshotEngine
from repodna.history.evidence import HistoricalEvidenceProvider
from repodna.history.timeline import TimelineEngine
from repodna.intelligence.service import RepositoryIntelligenceService
from repodna.live import (
    LiveStatePersistence,
    get_live_session_manager,
    summarize_live_state_for_mcp,
)
from repodna.mcp.agent_tools import (
    PROFILE_ALLOWLISTS,
    VALID_TOOL_PROFILES,
    filter_tools_by_profile,
    get_agent_mcp_tool_schemas,
)
from repodna.mcp.workspace_tools import (
    WORKSPACE_MCP_TOOL_NAMES,
    dispatch_workspace_tool,
    get_workspace_tool_schemas,
)
from repodna.passport.generator import (
    export_passport_to_json,
    export_passport_to_markdown,
    generate_repository_passport,
    generate_repository_passport_v2,
)
from repodna.passport.models import RepositoryPassport, RepositoryPassportV2
from repodna.performance.identity import compute_repo_identity
from repodna.quality import (
    FindingStatus,
    QualityIntelligenceEngine,
    QualityReport,
    compute_symbol_impact,
)
from repodna.schemas.models import AnalysisResult, ScanLimits, ScanRequest, SourceType
from repodna.security.validators import (
    SecurityValidationError,
    safe_read_evidence_file,
    validate_and_resolve_evidence_path,
    validate_local_directory,
)

try:
    from mcp.server.mcpserver import MCPServer

    HAS_OFFICIAL_MCP = True
except ImportError:
    HAS_OFFICIAL_MCP = False
    MCPServer = None  # type: ignore

try:
    import importlib.metadata

    MCP_SDK_VERSION = importlib.metadata.version("mcp")
except Exception:
    MCP_SDK_VERSION = "unknown"

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "repodna-mcp"
SERVER_VERSION = __version__

RELEVANT_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".cs",
    ".java",
    ".c",
    ".cpp",
    ".cc",
    ".cxx",
    ".h",
    ".hpp",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".md",
    ".csproj",
    ".sln",
}

IGNORED_SCAN_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
    ".nuxt",
    "bin",
    "obj",
}


def _log(msg: str) -> None:
    """Logs diagnostics strictly to stderr to prevent stdout JSON-RPC corruption."""
    sys.stderr.write(f"[repodna-mcp] {msg}\n")
    sys.stderr.flush()


class RepoDNAMCPServer:
    """Dual-engine Model Context Protocol server (Official SDK v2 + Stdio fallback)."""

    def __init__(
        self,
        allowed_roots: list[Path] | None = None,
        tool_profile: str | None = None,
    ) -> None:
        raw_profile = (tool_profile or os.environ.get("REPODNA_MCP_TOOL_PROFILE", "full")).strip().lower()
        self.tool_profile: str = raw_profile if raw_profile in VALID_TOOL_PROFILES else "full"
        configured_roots: list[Path] = []
        if allowed_roots:
            configured_roots = [p.resolve() for p in allowed_roots if p]
        else:
            env_val = os.environ.get("REPODNA_ALLOWED_ROOTS", "").strip()
            if env_val:
                raw_parts = (
                    re.split(r"(?<![a-zA-Z]):|;", env_val)
                    if sys.platform == "win32"
                    else env_val.split(":")
                )
                for part in raw_parts:
                    p_str = part.strip()
                    if p_str:
                        p = Path(p_str).resolve()
                        if p.exists() and p.is_dir():
                            configured_roots.append(p)

        if not configured_roots:
            cwd = Path.cwd().resolve()
            # If current directory is user home or drive root, do not default to it (require explicit root)
            if cwd == Path.home().resolve() or cwd == cwd.parent:
                _log(
                    f"Warning: Current working directory '{cwd}' is a system root or user home. Requiring explicit authorized root."
                )
                configured_roots = []
            else:
                configured_roots = [cwd]

        self.allowed_roots: list[Path] = configured_roots
        _log("Access Policy: RESTRICTED LOCAL-FIRST READ-ONLY")
        _log(f"Configured authorized workspace roots: {[str(r) for r in self.allowed_roots]}")

        # Analysis cache: (cache_type, repo_str, git_rev) -> (fingerprint, time_iso, dur_ms, AnalysisResult)
        self._analysis_cache: dict[
            tuple[str, str, str], tuple[str, str, float, AnalysisResult]
        ] = {}
        self._indexer_cache: dict[tuple[str, str], SymbolIndexer] = {}
        # Per-repo file stat cache for fast incremental hashing: {repo_str: {norm_rel: (size, mtime_ns, hash)}}
        self._file_stat_cache: dict[str, dict[str, tuple[int, int, str]]] = {}
        self._last_cache_report: dict[str, Any] = {}
        self._agent_baseline_snapshots: dict[str, tuple[str, AnalysisResult, SymbolIndexer]] = {}

        self._official_server: Any = None
        if HAS_OFFICIAL_MCP and MCPServer is not None:
            self._setup_official_server()

    def _resolve_target(self, target: str) -> tuple[Path | str, SourceType]:
        cleaned = target.strip()
        if cleaned.lower() == "demo":
            return "demo", SourceType.DEMO

        if not self.allowed_roots:
            raise SecurityValidationError(
                "ROOT_VIOLATION",
                "No authorized workspace roots configured. Please pass --allowed-root <path> or set REPODNA_ALLOWED_ROOTS.",
            )

        if cleaned in ("", ".", "./", ".\\"):
            resolved = self.allowed_roots[0]
        else:
            target_path = Path(cleaned)
            if not target_path.is_absolute():
                resolved = (self.allowed_roots[0] / target_path).resolve()
            else:
                resolved = target_path.resolve()

        validate_local_directory(str(resolved))

        # Strict boundary enforcement
        is_allowed = False
        for root in self.allowed_roots:
            try:
                if resolved == root or resolved.is_relative_to(root):
                    is_allowed = True
                    break
            except (ValueError, TypeError):
                continue

        if not is_allowed:
            roots_str = ", ".join(f"'{r}'" for r in self.allowed_roots)
            raise SecurityValidationError(
                "ROOT_VIOLATION",
                f"Access denied: path '{resolved}' is outside authorized workspace roots ({roots_str}). "
                "Use --allowed-root or set REPODNA_ALLOWED_ROOTS to authorize additional locations.",
            )

        return resolved, SourceType.LOCAL

    def _compute_fingerprint(self, repo_path: Path, force: bool = False) -> tuple[str, str]:
        """
        Fast composite fingerprinting of repository files and Git state.
        Uses direct content hashing for repositories with <= 300 files (100% guarantee against
        mtime forgery), and incremental stat caching for larger repositories with optional force refresh.
        Returns: (fingerprint_hex, git_revision_or_head)
        """
        repo_str = str(repo_path)
        if repo_str not in self._file_stat_cache:
            self._file_stat_cache[repo_str] = {}
        cached_files = self._file_stat_cache[repo_str]

        # 1. Git metadata
        git_dir = repo_path / ".git"
        git_metadata = "no_git"
        git_rev = "working_tree"
        if git_dir.exists():
            head_file = git_dir / "HEAD"
            index_file = git_dir / "index"
            head_content = ""
            head_mtime = 0
            index_stat = "0_0"
            if head_file.exists():
                try:
                    head_content = head_file.read_text(encoding="utf-8", errors="replace").strip()
                    head_mtime = head_file.stat().st_mtime_ns
                except OSError:
                    pass
            if index_file.exists():
                try:
                    st = index_file.stat()
                    index_stat = f"{st.st_size}_{st.st_mtime_ns}"
                except OSError:
                    pass
            git_metadata = f"{head_content}|{head_mtime}|{index_stat}"
            git_rev = (
                head_content.split("/")[-1] if "/" in head_content else (head_content[:8] or "HEAD")
            )

        # 2. Collect relevant source and config files (including .repodna/* and .gitignore; skip symlinks)
        file_entries: list[tuple[str, int, int]] = []
        for root, dirs, files in os.walk(repo_path):
            dirs[:] = [
                d
                for d in dirs
                if d not in IGNORED_SCAN_DIRS and (not d.startswith(".") or d == ".repodna")
            ]
            rel_root = os.path.relpath(root, repo_path)
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in RELEVANT_EXTENSIONS or f in (
                    "pyproject.toml",
                    "package.json",
                    "Cargo.toml",
                    "go.mod",
                    ".gitignore",
                ):
                    rel_path = f if rel_root == "." else os.path.join(rel_root, f)
                    norm_rel = rel_path.replace("\\", "/")
                    full_path = os.path.join(root, f)
                    if os.path.islink(full_path):
                        continue
                    try:
                        st = os.stat(full_path)
                        if st.st_size > 5 * 1024 * 1024:
                            continue
                        file_entries.append((norm_rel, st.st_size, st.st_mtime_ns))
                    except OSError:
                        continue

        file_entries.sort(key=lambda x: x[0])
        current_rel_paths = {entry[0] for entry in file_entries}

        # Evict deleted files from cache
        for stale in list(cached_files.keys()):
            if stale not in current_rel_paths:
                del cached_files[stale]

        # 3. Content-verified hash (never trust stat mtime/size alone for same-size/same-mtime edits)
        hasher = hashlib.blake2b(digest_size=16)
        hasher.update(git_metadata.encode("utf-8"))

        for norm_rel, size, mtime_ns in file_entries:
            target_file = repo_path / norm_rel
            try:
                content_bytes = target_file.read_bytes()
                file_hash = hashlib.blake2b(content_bytes, digest_size=16).hexdigest()
                cached_files[norm_rel] = (size, mtime_ns, file_hash)
            except OSError:
                file_hash = f"err_{size}_{mtime_ns}"

            hasher.update(f"{norm_rel}:{file_hash}\n".encode())

        return hasher.hexdigest(), git_rev

    def get_analysis(self, target: str, force: bool = False) -> AnalysisResult:
        resolved, stype = self._resolve_target(target)
        if stype == SourceType.DEMO:
            req = ScanRequest(
                source_type=SourceType.DEMO,
                target="demo",
                limits=ScanLimits(max_files=2500, timeout_seconds=60.0),
            )
            return run_repository_analysis(req)

        assert isinstance(resolved, Path)
        repo_str = str(resolved)
        fingerprint, git_rev = self._compute_fingerprint(resolved, force=force)
        cache_key = ("worktree", repo_str, git_rev)

        t0 = time.perf_counter()
        if not force and cache_key in self._analysis_cache:
            cached_fp, cached_time_iso, cached_dur, cached_res = self._analysis_cache[cache_key]
            if cached_fp == fingerprint:
                duration_ms = (time.perf_counter() - t0) * 1000.0
                perf_cached = getattr(cached_res, "performance", None)
                self._last_cache_report = {
                    "target": repo_str,
                    "cache_hit": True,
                    "freshness_status": "fresh_memory_cache",
                    "analysis_time_iso": cached_time_iso,
                    "revision": git_rev,
                    "fingerprint": fingerprint[:16],
                    "snapshot_identity": perf_cached.snapshot_identity if perf_cached else None,
                    "analysis_mode_executed": "warm_snapshot",
                    "cache_status": "hit",
                    "reused_files": cached_res.total_files,
                    "reparsed_files": 0,
                    "duration_ms": round(duration_ms, 2),
                }
                return cached_res

        # Cache miss / stale in memory: invoke performance engine (persistent SQLite cache + incremental)
        req = ScanRequest(
            source_type=stype,
            target=repo_str,
            limits=ScanLimits(max_files=2500, timeout_seconds=60.0),
            analysis_mode="full" if force else "auto",
            use_cache=not force,
        )
        res = run_repository_analysis(req)
        duration_ms = (time.perf_counter() - t0) * 1000.0
        analysis_time_iso = datetime.now(UTC).isoformat()
        perf = getattr(res, "performance", None)
        disk_hit = perf is not None and perf.analysis_mode_executed == "warm_snapshot"
        self._analysis_cache[cache_key] = (fingerprint, analysis_time_iso, duration_ms, res)
        self._last_cache_report = {
            "target": repo_str,
            "cache_hit": False,
            "persistent_cache_hit": bool(disk_hit),
            "freshness_status": (
                "fresh_persistent_cache"
                if disk_hit
                else ("fresh_incremental" if (perf and perf.analysis_mode_executed == "incremental") else "fresh_full")
            ),
            "analysis_time_iso": analysis_time_iso,
            "revision": git_rev,
            "fingerprint": fingerprint[:16],
            "snapshot_identity": perf.snapshot_identity if perf else None,
            "analysis_mode_executed": perf.analysis_mode_executed if perf else "full",
            "cache_status": perf.cache_status if perf else "miss",
            "reused_files": perf.reused_files if perf else 0,
            "reparsed_files": perf.reparsed_files if perf else res.total_files,
            "duration_ms": round(duration_ms, 2),
        }
        return res

    def get_last_cache_report(self) -> dict[str, Any]:
        """Returns the cache report from the most recent get_analysis query."""
        return dict(self._last_cache_report)

    def tool_repository_overview(
        self, target: str, format: str = "text", force: bool = False
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        ov = svc.get_repository_overview()
        if format == "json":
            payload = ov.model_dump(mode="json")
            payload["snapshot_freshness"] = self.get_last_cache_report()
            return json.dumps(payload, indent=2)
        report = self.get_last_cache_report()
        if report:
            fresh_line = (
                f"Snapshot: {report.get('snapshot_identity') or report.get('revision', 'unknown')} "
                f"| Mode: {report.get('analysis_mode_executed', 'full')} "
                f"| Cache: {report.get('cache_status', 'miss')} "
                f"({report.get('reused_files', 0)} reused / {report.get('reparsed_files', 0)} reparsed)"
            )
            return f"{ov.summary_text}\n{fresh_line}"
        return ov.summary_text

    def tool_architecture_map(
        self, target: str, level: str = "clusters", limit: int = 30, force: bool = False
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        am = svc.get_architecture_map(level=level, limit=limit)
        return am.model_dump_json(indent=2)

    def tool_find_modules(
        self, target: str, query: str, limit: int = 10, force: bool = False
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        res = svc.find_relevant_modules(query=query, limit=limit)
        return res.model_dump_json(indent=2)

    def tool_module_dependencies(
        self,
        target: str,
        file_path: str,
        direction: str = "outgoing",
        depth: int = 1,
        force: bool = False,
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        deps = svc.get_dependencies(file_path=file_path, direction=direction, depth=depth)
        return deps.model_dump_json(indent=2)

    def tool_module_findings(
        self,
        target: str,
        file_path: str | None = None,
        rule_id: str | None = None,
        severity: str | None = None,
        force: bool = False,
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        if file_path:
            dtls = svc.get_module_details(file_path)
            return dtls.model_dump_json(indent=2)
        findings = svc.get_architecture_findings(rule_id=rule_id, severity=severity)
        return findings.model_dump_json(indent=2)

    def tool_architecture_diff(
        self, target: str, base_ref: str = "HEAD~1", head_ref: str = "HEAD"
    ) -> str:
        resolved, _ = self._resolve_target(target)
        snap_mgr = SnapshotManager(resolved)
        base_analysis, base_sha, base_is_wt = snap_mgr.create_snapshot(base_ref)
        head_analysis, head_sha, head_is_wt = snap_mgr.create_snapshot(head_ref)
        git_renames = snap_mgr.find_git_renames(base_ref, head_ref)
        engine = ArchitectureDiffEngine()
        diff_res = engine.compare_analyses(
            base=base_analysis,
            head=head_analysis,
            base_ref=base_ref,
            head_ref=head_ref,
            base_commit_sha=base_sha,
            head_commit_sha=head_sha,
            base_is_working_tree=base_is_wt,
            head_is_working_tree=head_is_wt,
            git_renames=git_renames,
        )
        return diff_res.model_dump_json(indent=2)

    def tool_change_impact(
        self, target: str, changed_files: list[str], max_depth: int = 2, force: bool = False
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        impact = svc.get_change_impact(changed_files=changed_files, max_depth=max_depth)
        return impact.model_dump_json(indent=2)

    def tool_analysis_coverage(self, target: str, force: bool = False) -> str:
        analysis = self.get_analysis(target, force=force)
        svc = RepositoryIntelligenceService(analysis)
        cov = svc.get_analysis_coverage()
        report = cov.model_dump()
        report["cache_status"] = self.get_last_cache_report()
        return json.dumps(report, indent=2)

    def tool_get_passport(
        self,
        target: str,
        max_modules: int = 150,
        format: str = "json",
        version: str = "2.0",
        force: bool = False,
    ) -> str:
        resolved, stype = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        contract = None
        git_rev = "HEAD"
        if stype == SourceType.LOCAL and isinstance(resolved, Path):
            c_file = find_contract_file(resolved)
            if c_file:
                try:
                    contract = load_contract_file(c_file)
                except Exception as exc:
                    _log(f"Warning: Failed to load contract '{c_file}': {exc}")
            try:
                snap_mgr = SnapshotManager(resolved)
                git_rev, _, _ = snap_mgr.resolve_commit_metadata("HEAD")
            except Exception:
                git_rev = "working_tree"

        passport: RepositoryPassport | RepositoryPassportV2
        if version == "1.0":
            passport = generate_repository_passport(
                analysis=analysis,
                git_revision=git_rev,
                contract=contract,
                max_modules=max_modules,
            )
        else:
            indexer = self._get_or_create_indexer(resolved, analysis)
            passport = generate_repository_passport_v2(
                analysis=analysis,
                git_revision=git_rev,
                contract=contract,
                max_modules=max_modules,
                indexer=indexer,
            )
        if format.lower() == "markdown":
            return export_passport_to_markdown(passport)
        return export_passport_to_json(passport)

    def tool_get_contract(self, target: str, format: str = "yaml") -> str:
        resolved, stype = self._resolve_target(target)
        if stype != SourceType.LOCAL or not isinstance(resolved, Path):
            return json.dumps(
                {
                    "has_contract": False,
                    "message": "Contracts are only supported for local repositories.",
                }
            )
        c_file = find_contract_file(resolved)
        if not c_file:
            return json.dumps(
                {
                    "has_contract": False,
                    "message": "No .repodna/architecture.yml found in repository.",
                }
            )
        from repodna.contract.loader import MAX_CONTRACT_SIZE_BYTES
        from repodna.security.validators import safe_read_evidence_file

        rel_contract = c_file.resolve().relative_to(resolved.resolve()).as_posix()
        content, _, file_exists = safe_read_evidence_file(resolved, rel_contract, max_file_bytes=MAX_CONTRACT_SIZE_BYTES)
        if not file_exists:
            return json.dumps(
                {
                    "has_contract": False,
                    "message": "No .repodna/architecture.yml found in repository.",
                }
            )
        if format.lower() == "json":
            contract = load_contract_file(c_file, repo_root=resolved)
            return contract.model_dump_json(indent=2)
        return content

    def tool_check_contract(
        self,
        target: str,
        mode: str | None = None,
        force: bool = False,
    ) -> str:
        resolved, stype = self._resolve_target(target)
        if stype != SourceType.LOCAL or not isinstance(resolved, Path):
            return json.dumps({"error": "Contract checks require a local repository."})
        c_file = find_contract_file(resolved)
        if not c_file:
            return json.dumps(
                {
                    "has_contract": False,
                    "message": "No .repodna/architecture.yml found in repository. Run 'repodna contract init' to create one.",
                }
            )
        contract = load_contract_file(c_file)
        analysis = self.get_analysis(target, force=force)
        mode_override = ContractMode(mode) if mode else None
        evaluator = ContractEvaluator(contract=contract, mode_override=mode_override)
        report = evaluator.evaluate(analysis)
        return report.model_dump_json(indent=2)

    def tool_pr_guardian(
        self,
        target: str,
        base_ref: str = "HEAD~1",
        head_ref: str = "HEAD",
        mode: str | None = None,
        format: str = "json",
    ) -> str:
        resolved, stype = self._resolve_target(target)
        if stype != SourceType.LOCAL or not isinstance(resolved, Path):
            return json.dumps({"error": "PR Guardian requires a local Git repository."})
        snap_mgr = SnapshotManager(resolved)
        base_analysis, base_sha, base_is_wt = snap_mgr.create_snapshot(base_ref)
        head_analysis, head_sha, head_is_wt = snap_mgr.create_snapshot(head_ref)
        git_renames = snap_mgr.find_git_renames(base_ref, head_ref)

        contract = None
        c_file = find_contract_file(resolved)
        if c_file:
            try:
                contract = load_contract_file(c_file)
            except Exception as exc:
                _log(f"Warning: could not load contract '{c_file}': {exc}")

        mode_override = ContractMode(mode) if mode else None
        guardian = PRArchitectureGuardian(contract=contract, mode_override=mode_override)
        report = guardian.assess(
            base_analysis=base_analysis,
            head_analysis=head_analysis,
            base_ref=base_ref,
            head_ref=head_ref,
            base_commit_sha=base_sha,
            head_commit_sha=head_sha,
            base_is_working_tree=base_is_wt,
            head_is_working_tree=head_is_wt,
            git_renames=git_renames,
        )
        if format.lower() == "markdown":
            return report.summary_markdown
        return report.model_dump_json(indent=2)

    def _get_or_create_indexer(
        self, resolved: Path | str, analysis: AnalysisResult
    ) -> SymbolIndexer:
        repo_str = str(resolved)
        cache_key = (repo_str, analysis.analyzed_at.isoformat())
        if cache_key in self._indexer_cache:
            return self._indexer_cache[cache_key]
        indexer = SymbolIndexer(root_path=resolved, revision="HEAD", analysis=analysis)
        indexer.index_all()
        self._indexer_cache[cache_key] = indexer
        return indexer

    def tool_search_code(
        self,
        target: str,
        query: str,
        limit: int = 10,
        kind: str | None = None,
        path_filter: str | None = None,
        force: bool = False,
    ) -> str:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        indexer = self._get_or_create_indexer(resolved, analysis)
        retrieval = SmartRetrievalEngine(indexer=indexer, analysis=analysis)
        res = retrieval.search(query=query, limit=limit, kind=kind, path_filter=path_filter)
        return res.model_dump_json(indent=2)

    def tool_find_symbol(
        self,
        target: str,
        name: str | None = None,
        kind: str | None = None,
        file_path: str | None = None,
        container: str | None = None,
        limit: int = 25,
        force: bool = False,
    ) -> str:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        indexer = self._get_or_create_indexer(resolved, analysis)
        if name:
            syms = indexer.find_by_name(name=name, kind=kind, file_path=file_path, exact=False)
            return json.dumps([s.model_dump() for s in syms[:limit]], indent=2)
        resp = indexer.list_symbols(
            kind=kind, file_path=file_path, container=container, limit=limit
        )
        return resp.model_dump_json(indent=2)

    def tool_trace_symbol(
        self,
        target: str,
        symbol_name: str | None = None,
        symbol_id: str | None = None,
        file_path: str | None = None,
        container_name: str | None = None,
        force: bool = False,
    ) -> str:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        indexer = self._get_or_create_indexer(resolved, analysis)
        tracer = SymbolTracer(indexer=indexer, analysis=analysis)
        try:
            res = tracer.trace_symbol(
                symbol_name=symbol_name,
                symbol_id=symbol_id,
                file_path=file_path,
                container_name=container_name,
                allow_ambiguous=False,
            )
            return res.model_dump_json(indent=2)
        except AmbiguousSymbolError as amb:
            return json.dumps(
                {
                    "error": "AMBIGUOUS_SYMBOL",
                    "message": str(amb),
                    "candidates": [c.model_dump() for c in amb.candidates],
                },
                indent=2,
            )

    def tool_get_evidence(
        self,
        target: str,
        evidence_id: str | None = None,
        file_path: str | None = None,
        symbol_name: str | None = None,
        check_staleness: bool = True,
        limit: int = 25,
        force: bool = False,
    ) -> str:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        indexer = self._get_or_create_indexer(resolved, analysis)
        ledger = indexer.ledger
        if evidence_id:
            ev = ledger.get_by_id(evidence_id)
            if not ev:
                return json.dumps({"error": f"Evidence '{evidence_id}' not found."})
            if check_staleness and isinstance(resolved, Path):
                try:
                    content, _, file_exists = safe_read_evidence_file(resolved, ev.file_path)
                    ledger.check_staleness(
                        ev.file_path,
                        current_content=content if file_exists else "",
                        current_revision=indexer.revision,
                    )
                except SecurityValidationError:
                    pass
            return ev.model_dump_json(indent=2)
        if file_path:
            try:
                root_target = resolved if isinstance(resolved, Path) else Path(".")
                _, posix_rel = validate_and_resolve_evidence_path(root_target, file_path)
            except SecurityValidationError as exc:
                return json.dumps({"error": f"Invalid evidence file path: {exc.message}"})
            evs = ledger.find_by_file(posix_rel)
            if check_staleness and isinstance(resolved, Path):
                try:
                    content, _, file_exists = safe_read_evidence_file(resolved, posix_rel)
                    evs = ledger.check_staleness(
                        posix_rel,
                        current_content=content if file_exists else "",
                        current_revision=indexer.revision,
                    )
                except SecurityValidationError:
                    pass
            return json.dumps([e.model_dump() for e in evs[:limit]], indent=2)
        if symbol_name:
            evs = ledger.find_by_symbol(symbol_name)
            return json.dumps([e.model_dump() for e in evs[:limit]], indent=2)
        return ledger.to_response(limit=limit).model_dump_json(indent=2)

    def tool_build_context(
        self,
        target: str,
        mode: str = "focused",
        query: str | None = None,
        target_files: list[str] | None = None,
        max_tokens: int | None = 2000,
        minimal_contract: bool = False,
        format: str = "markdown",
        force: bool = False,
    ) -> str:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target, force=force)
        indexer = self._get_or_create_indexer(resolved, analysis)
        ctx = AgentContextBuilder.build_context(
            analysis=analysis,
            mode=mode,
            query=query,
            target_files=target_files,
            max_tokens=max_tokens,
            indexer=indexer,
            minimal_contract=minimal_contract,
        )
        if format.lower() == "json":
            return ctx.model_dump_json(indent=2)
        return ctx.as_markdown()

    def tool_history_snapshots(self, target: str, limit: int = 30) -> str:
        resolved, _ = self._resolve_target(target)
        root = resolved if isinstance(resolved, Path) else Path(".")
        engine = HistoricalSnapshotEngine(repo_path=root)
        keys = engine.cache.list_keys()[:limit]
        items = []
        for k in keys:
            snap = engine.cache.get(k)
            if snap:
                items.append(
                    {
                        "cache_key": k,
                        "commit_sha": snap.commit_sha,
                        "timestamp": snap.commit_timestamp,
                        "author": snap.commit_author,
                        "health_score": snap.health.score,
                        "modules_count": len(snap.modules),
                    }
                )
        return json.dumps(
            {
                "repo_identity": engine.repo_identity,
                "total_cached_snapshots": len(items),
                "snapshots": items,
                "read_only": True,
                "provenance": "historical_disk_cache",
            },
            indent=2,
        )

    def tool_history_analyze(
        self, target: str, commit_sha: str = "HEAD", use_cache: bool = True
    ) -> str:
        resolved, _ = self._resolve_target(target)
        root = resolved if isinstance(resolved, Path) else Path(".")
        engine = HistoricalSnapshotEngine(repo_path=root)
        snap = engine.create_snapshot(commit_sha, use_cache=use_cache)
        return snap.model_dump_json(indent=2)

    def tool_history_diff(
        self, target: str, base_sha: str = "HEAD~1", head_sha: str = "HEAD"
    ) -> str:
        resolved, _ = self._resolve_target(target)
        root = resolved if isinstance(resolved, Path) else Path(".")
        engine = HistoricalSnapshotEngine(repo_path=root)
        base_snap = engine.create_snapshot(base_sha)
        head_snap = engine.create_snapshot(head_sha)
        diff_res = EvolutionDiffEngine.compare_snapshots(
            base=base_snap, head=head_snap, repo_path=root
        )
        return diff_res.model_dump_json(indent=2)

    def tool_history_timeline(self, target: str, limit: int = 20) -> str:
        resolved, _ = self._resolve_target(target)
        root = resolved if isinstance(resolved, Path) else Path(".")
        engine = HistoricalSnapshotEngine(repo_path=root)
        timeline_eng = TimelineEngine(engine=engine)
        res = timeline_eng.build_timeline(limit=limit)
        return res.model_dump_json(indent=2)

    def tool_history_evidence(
        self, target: str, commit_sha: str, file_path: str, line_start: int = 1, line_end: int = 50
    ) -> str:
        resolved, _ = self._resolve_target(target)
        root = resolved if isinstance(resolved, Path) else Path(".")
        engine = HistoricalSnapshotEngine(repo_path=root)
        if len(commit_sha) != 40 or not all(c in "0123456789abcdefABCDEF" for c in commit_sha):
            full_sha, _, _, _, _ = engine.resolve_commit(commit_sha)
        else:
            full_sha = commit_sha.lower()

        provider = HistoricalEvidenceProvider(repo_path=root)
        content = provider.read_historical_file(commit_sha=full_sha, file_path=file_path)
        snippet, chash = extract_evidence_snippet(content, line_start, line_end)
        return json.dumps(
            {
                "commit_sha": full_sha,
                "file_path": file_path,
                "line_start": line_start,
                "line_end": line_end,
                "snippet": snippet,
                "content_hash": chash,
                "is_historical_blob": True,
                "revision_source": f"git_blob:{full_sha[:10]}",
            },
            indent=2,
        )

    def tool_refactoring_advisor(
        self,
        target: str,
        category: str | None = None,
        min_severity: str | None = None,
        format: str = "json",
        force: bool = False,
    ) -> str:
        analysis = self.get_analysis(target, force=force)
        contract = None
        resolved, _ = self._resolve_target(target)
        if isinstance(resolved, Path) and resolved.is_dir():
            c_file = find_contract_file(resolved)
            if c_file and c_file.exists():
                try:
                    contract = load_contract_file(c_file)
                except Exception:
                    pass

        cat_filter = None
        if category:
            try:
                cat_filter = AdvisorCategory(category)
            except ValueError:
                return json.dumps(
                    {
                        "error": f"Invalid category '{category}'. Valid: {[c.value for c in AdvisorCategory]}"
                    }
                )

        engine = RefactoringAdvisorEngine(analysis=analysis, contract=contract)
        report = engine.generate_report(category_filter=cat_filter, min_severity=min_severity)
        if format == "text":
            return report.summary
        return report.model_dump_json(indent=2)

    # -------------------------------------------------------------------------
    # Live Architecture Engine Read-Only MCP Tools (v0.9.0)
    # Never auto-starts watchers; reads cross-process SQLite WAL with PID check
    # -------------------------------------------------------------------------

    def _read_live_workspace_state(self, target: str) -> dict[str, Any]:
        resolved, stype = self._resolve_target(target)
        if stype != SourceType.LOCAL or not isinstance(resolved, Path):
            return {
                "session_available": False,
                "source": "unsupported",
                "reason": "Live monitoring is available for local repositories only.",
                "session": None,
                "alerts": [],
                "recent_history": [],
            }
        ws_id = compute_repo_identity(resolved, SourceType.LOCAL.value, str(resolved))
        mgr = get_live_session_manager()
        in_proc = mgr.find_active_session_for_workspace(ws_id)
        if in_proc is not None:
            return summarize_live_state_for_mcp(
                ws_id,
                in_process_info=in_proc.get_info(),
                in_process_alerts=in_proc.get_alerts(),
                in_process_history=in_proc.get_history(limit=25),
            )
        return summarize_live_state_for_mcp(ws_id, persistence=LiveStatePersistence())

    def tool_live_status(self, target: str = ".", format: str = "json") -> str:
        state = self._read_live_workspace_state(target)
        sess = state.get("session")
        alerts = state.get("alerts", [])
        active_alerts = [a for a in alerts if a.get("status") in ("ACTIVE", "UNKNOWN")]
        payload = {
            "session_available": bool(state.get("session_available", False)),
            "source": state.get("source"),
            "reason": state.get("reason"),
            "session_id": sess.get("session_id") if sess else None,
            "workspace_identity": sess.get("workspace_identity") if sess else None,
            "state": sess.get("state") if sess else "NOT_RUNNING",
            "freshness": sess.get("freshness") if sess else "UNKNOWN",
            "is_verified_current": bool(
                state.get("session_available") and sess and sess.get("freshness") == "VERIFIED_CURRENT"
            ),
            "last_verified_snapshot_identity": (
                sess.get("last_verified_snapshot_identity") if sess else None
            ),
            "pending_changes_count": sess.get("pending_changes_count", 0) if sess else 0,
            "analysis_in_progress": bool(sess.get("analysis_in_progress", False)) if sess else False,
            "watcher_backend": sess.get("watcher_backend") if sess else None,
            "health_status": sess.get("health_status") if sess else "inactive",
            "active_alerts_count": len(active_alerts),
            "last_verified_at": sess.get("last_verified_at") if sess else None,
        }
        if format == "text":
            if not payload["session_available"]:
                return (
                    f"Live Architecture Status: NO ACTIVE SESSION ({payload.get('reason') or 'not watching'}). "
                    "Start watching explicitly with 'repodna watch .' or the RepoDNA Workstation."
                )
            return (
                f"Live Architecture Status: {payload['state']} | Freshness: {payload['freshness']} | "
                f"Snapshot: {payload['last_verified_snapshot_identity'] or 'pending'} | "
                f"Pending: {payload['pending_changes_count']} | Active Alerts: {payload['active_alerts_count']}"
            )
        return json.dumps(payload, indent=2)

    def tool_live_changes(
        self, target: str = ".", limit: int = 20, format: str = "json"
    ) -> str:
        state = self._read_live_workspace_state(target)
        sess = state.get("session")
        bounded_limit = max(1, min(100, int(limit)))
        entries = list(state.get("recent_history", []))[:bounded_limit]
        payload = {
            "session_available": bool(state.get("session_available", False)),
            "freshness": sess.get("freshness") if sess else "UNKNOWN",
            "last_verified_snapshot_identity": (
                sess.get("last_verified_snapshot_identity") if sess else None
            ),
            "total_returned": len(entries),
            "changes": entries,
        }
        if format == "text":
            if not entries:
                return "No live working-tree architectural changes recorded."
            lines = [
                f"Recent Live Working-Tree Changes ({len(entries)}, freshness={payload['freshness']}):"
            ]
            for e in entries[:10]:
                lines.append(
                    f"- [{e.get('event_kind')}] {e.get('summary') or 'update'} "
                    f"(files={e.get('changed_file_count', 0)}, snap={str(e.get('snapshot_identity') or '')[:16]})"
                )
            return "\n".join(lines)
        return json.dumps(payload, indent=2)

    def tool_live_alerts(
        self, target: str = ".", status: str | None = None, format: str = "json"
    ) -> str:
        state = self._read_live_workspace_state(target)
        sess = state.get("session")
        alerts = list(state.get("alerts", []))
        if status:
            want = status.strip().upper()
            alerts = [a for a in alerts if str(a.get("status", "")).upper() == want]
        payload = {
            "session_available": bool(state.get("session_available", False)),
            "freshness": sess.get("freshness") if sess else "UNKNOWN",
            "total_alerts": len(alerts),
            "alerts": alerts,
        }
        if format == "text":
            if not alerts:
                return f"No live architectural alerts (freshness={payload['freshness']})."
            lines = [f"Live Architectural Alerts ({len(alerts)}, freshness={payload['freshness']}):"]
            for a in alerts[:15]:
                lines.append(
                    f"- [{a.get('status')}/{a.get('severity')}] {a.get('category')}: {a.get('title')} — {a.get('explanation')}"
                )
            return "\n".join(lines)
        return json.dumps(payload, indent=2)

    def tool_live_context(
        self,
        target: str = ".",
        max_tokens: int = 1500,
        format: str = "markdown",
    ) -> str:
        state = self._read_live_workspace_state(target)
        sess = state.get("session")
        alerts = list(state.get("alerts", []))
        history = list(state.get("recent_history", []))
        active_alerts = [a for a in alerts if a.get("status") in ("ACTIVE", "UNKNOWN")]
        is_avail = bool(state.get("session_available", False))
        freshness = sess.get("freshness") if (is_avail and sess) else "NO_ACTIVE_LIVE_SESSION"

        max_chars = max(400, min(32000, int(max_tokens) * 4))

        if format.lower() == "json":
            recent_deltas: list[dict[str, Any]] = [
                {
                    "entry_id": h.get("entry_id"),
                    "event_kind": h.get("event_kind"),
                    "snapshot_identity": h.get("snapshot_identity"),
                    "has_architectural_changes": h.get("has_architectural_changes"),
                    "summary": h.get("summary"),
                }
                for h in history[:10]
            ]
            payload: dict[str, Any] = {
                "session_available": is_avail,
                "freshness": freshness,
                "is_verified_current": freshness == "VERIFIED_CURRENT",
                "disclosure": (
                    "Verified current live working-tree snapshot."
                    if freshness == "VERIFIED_CURRENT"
                    else "WARNING: Snapshot is not verified current; do not assume working-tree changes are reflected."
                ),
                "snapshot_identity": sess.get("last_verified_snapshot_identity") if sess else None,
                "pending_changes_count": sess.get("pending_changes_count", 0) if sess else 0,
                "analysis_in_progress": bool(sess.get("analysis_in_progress", False)) if sess else False,
                "active_alerts": active_alerts[:15],
                "recent_deltas": recent_deltas,
                "max_tokens": max_tokens,
            }
            raw_json = json.dumps(payload, indent=2)
            if len(raw_json) > max_chars:
                payload["active_alerts"] = active_alerts[:5]
                payload["recent_deltas"] = recent_deltas[:5]
                payload["truncated"] = True
                raw_json = json.dumps(payload, indent=2)
            return raw_json

        lines = [
            "# RepoDNA Live Architecture Context",
            "",
            f"- **Live Session Available:** `{is_avail}`",
            f"- **Freshness:** `{freshness}`",
            f"- **Latest Verified Snapshot:** `{sess.get('last_verified_snapshot_identity') if sess else 'none'}`",
            f"- **Pending Changes:** `{sess.get('pending_changes_count', 0) if sess else 0}`",
            f"- **Analysis In Progress:** `{bool(sess.get('analysis_in_progress', False)) if sess else False}`",
        ]
        if freshness != "VERIFIED_CURRENT":
            lines.append(
                "- **Freshness Disclosure:** Working tree state is NOT verified current "
                f"(`{freshness}`); treat architectural facts cautiously or trigger reconciliation."
            )

        if active_alerts:
            lines.extend(["", f"## Active Architectural Risks ({len(active_alerts)})"])
            for a in active_alerts[:10]:
                mods = ", ".join(a.get("affected_modules", [])[:4])
                ev = ", ".join(a.get("evidence_refs", [])[:3])
                lines.append(
                    f"- **[{a.get('severity', '').upper()}] {a.get('category')}**: {a.get('title')} "
                    f"(modules: `{mods or 'workspace'}`; evidence: `{ev or 'n/a'}`)"
                )

        if history:
            lines.extend(["", "## Recent Verified Working-Tree Changes"])
            for h in history[:8]:
                lines.append(
                    f"- `{h.get('event_kind')}` ({h.get('changed_file_count', 0)} file(s)): {h.get('summary')}"
                )

        rendered = "\n".join(lines)
        if len(rendered) > max_chars:
            rendered = rendered[: max_chars - 32] + "\n\n...[truncated to token budget]"
        return rendered

    # -------------------------------------------------------------------------
    # Deep Code Intelligence Read-Only MCP Tools (v0.10.0)
    # -------------------------------------------------------------------------
    def _run_quality_for_target(self, target: str) -> tuple[QualityReport, SymbolIndexer, AnalysisResult]:
        resolved, _ = self._resolve_target(target)
        analysis = self.get_analysis(target)
        indexer = self._get_or_create_indexer(resolved, analysis)
        report = QualityIntelligenceEngine.analyze(
            root_path=resolved,
            analysis=analysis,
            indexer=indexer,
            use_cache=True,
        )
        return report, indexer, analysis

    def tool_code_quality(self, target: str = ".", format: str = "json") -> str:
        report, _, _ = self._run_quality_for_target(target)
        active = [f for f in report.findings if f.status == FindingStatus.ACTIVE]
        payload = {
            "repo_name": report.repo_name,
            "snapshot_identity": report.snapshot_identity,
            "ruleset_fingerprint": report.ruleset_fingerprint,
            "cache_hit": report.cache_hit,
            "supported_files_count": report.supported_files_count,
            "unsupported_files_count": report.unsupported_files_count,
            "syntax_error_files_count": report.syntax_error_files_count,
            "active_findings_count": len(active),
            "complexity_symbols_count": len(report.complexity_metrics),
            "clone_groups_count": report.duplicates.total_clone_groups,
            "unused_candidates_count": len(report.unused_candidates),
            "security_signals_count": len(report.security_signals),
            "technical_debt": report.technical_debt.model_dump(mode="json"),
            "limitations": report.limitations,
        }
        if format == "text":
            return (
                f"RepoDNA Code Quality ({report.repo_name}): {len(active)} active findings, "
                f"{report.duplicates.total_clone_groups} clone groups, "
                f"{len(report.unused_candidates)} unused candidates, "
                f"debt_index={report.technical_debt.total_debt_index}."
            )
        return json.dumps(payload, indent=2)

    def tool_get_quality_findings(
        self,
        target: str = ".",
        category: str | None = None,
        severity: str | None = None,
        language: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> str:
        report, _, _ = self._run_quality_for_target(target)
        items = report.findings
        if category:
            items = [f for f in items if f.category.value == category.lower()]
        if severity:
            items = [f for f in items if f.severity.value == severity.lower()]
        if language:
            items = [f for f in items if f.language.lower() == language.lower()]
        bounded_limit = max(1, min(100, int(limit)))
        bounded_offset = max(0, int(offset))
        return json.dumps(
            {
                "ruleset_fingerprint": report.ruleset_fingerprint,
                "snapshot_identity": report.snapshot_identity,
                "total": len(items),
                "offset": bounded_offset,
                "limit": bounded_limit,
                "items": [f.model_dump(mode="json") for f in items[bounded_offset : bounded_offset + bounded_limit]],
            },
            indent=2,
        )

    def tool_symbol_complexity(
        self,
        target: str = ".",
        language: str | None = None,
        file_path: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> str:
        report, _, _ = self._run_quality_for_target(target)
        items = report.complexity_metrics
        if language:
            items = [m for m in items if m.language.lower() == language.lower()]
        if file_path:
            fp_l = file_path.replace("\\", "/").lower()
            items = [m for m in items if fp_l in m.file_path.lower()]
        bounded_limit = max(1, min(100, int(limit)))
        bounded_offset = max(0, int(offset))
        return json.dumps(
            {
                "methodology": "mccabe_cyclomatic_v1+repodna_nesting_weighted_v1",
                "total": len(items),
                "offset": bounded_offset,
                "limit": bounded_limit,
                "items": [m.model_dump(mode="json") for m in items[bounded_offset : bounded_offset + bounded_limit]],
            },
            indent=2,
        )

    def tool_find_duplicates(
        self, target: str = ".", language: str | None = None, offset: int = 0, limit: int = 20
    ) -> str:
        report, _, _ = self._run_quality_for_target(target)
        groups = report.duplicates.groups
        if language:
            groups = [g for g in groups if g.language.lower() == language.lower()]
        bounded_limit = max(1, min(50, int(limit)))
        bounded_offset = max(0, int(offset))
        return json.dumps(
            {
                "min_tokens_threshold": report.duplicates.min_tokens_threshold,
                "incomplete_coverage": report.duplicates.incomplete_coverage,
                "incomplete_reason": report.duplicates.incomplete_reason,
                "total": len(groups),
                "offset": bounded_offset,
                "limit": bounded_limit,
                "items": [g.model_dump(mode="json") for g in groups[bounded_offset : bounded_offset + bounded_limit]],
            },
            indent=2,
        )

    def tool_unused_candidates(
        self, target: str = ".", language: str | None = None, offset: int = 0, limit: int = 25
    ) -> str:
        report, _, _ = self._run_quality_for_target(target)
        items = report.unused_candidates
        if language:
            items = [u for u in items if u.language.lower() == language.lower()]
        bounded_limit = max(1, min(100, int(limit)))
        bounded_offset = max(0, int(offset))
        return json.dumps(
            {
                "disclosure": "Conservative unused-code review candidates only; absence of static references does not prove dead code.",
                "total": len(items),
                "offset": bounded_offset,
                "limit": bounded_limit,
                "items": [u.model_dump(mode="json") for u in items[bounded_offset : bounded_offset + bounded_limit]],
            },
            indent=2,
        )

    def tool_test_relationships(
        self, target: str = ".", relationship: str | None = None, offset: int = 0, limit: int = 25
    ) -> str:
        report, _, _ = self._run_quality_for_target(target)
        tm = report.test_mapping
        items = tm.entries
        if relationship:
            items = [e for e in items if e.relationship_kind.value == relationship.lower()]
        bounded_limit = max(1, min(100, int(limit)))
        bounded_offset = max(0, int(offset))
        return json.dumps(
            {
                "methodology": tm.methodology,
                "disclosure": tm.disclosure,
                "total_test_files": tm.total_test_files,
                "ecosystems_detected": tm.ecosystems_detected,
                "total": len(items),
                "offset": bounded_offset,
                "limit": bounded_limit,
                "items": [e.model_dump(mode="json") for e in items[bounded_offset : bounded_offset + bounded_limit]],
            },
            indent=2,
        )

    def tool_symbol_change_impact(self, target: str = ".", base_ref: str = "HEAD~1") -> str:
        report, indexer, analysis = self._run_quality_for_target(target)
        impact = compute_symbol_impact(
            before_symbols=list(indexer._symbols_by_id.values()),
            after_symbols=list(indexer._symbols_by_id.values()),
            before_complexity=report.complexity_metrics,
            after_complexity=report.complexity_metrics,
            before_findings=report.findings,
            after_findings=report.findings,
            before_snapshot_identity=base_ref,
            after_snapshot_identity=report.snapshot_identity,
        )
        return json.dumps(
            {
                "repo_name": analysis.repo_name,
                "base_ref": base_ref,
                **impact.model_dump(mode="json"),
            },
            indent=2,
        )

    # -------------------------------------------------------------------------
    # Official Python MCP SDK Server Setup
    # -------------------------------------------------------------------------
    def _setup_official_server(self) -> None:
        """Configures official MCPServer with typed tools when SDK is available."""
        self._official_server = MCPServer(name=SERVER_NAME)

        @self._official_server.tool(
            name="repodna_repository_overview",
            description="Provides high-level codebase architecture snapshot, health metrics, and component vitals.",
        )
        def _mcp_overview(target: str, format: str = "text", force: bool = False) -> str:
            return self.tool_repository_overview(target=target, format=format, force=force)

        @self._official_server.tool(
            name="repodna_architecture_map",
            description="Outputs component taxonomy, dependency graph linkages, and modular hierarchy.",
        )
        def _mcp_arch_map(
            target: str, level: str = "clusters", limit: int = 30, force: bool = False
        ) -> str:
            return self.tool_architecture_map(target=target, level=level, limit=limit, force=force)

        @self._official_server.tool(
            name="repodna_find_modules",
            description="Finds repository modules matching a search query by filename, symbols, or architectural hub status.",
        )
        def _mcp_find_modules(target: str, query: str, limit: int = 10, force: bool = False) -> str:
            return self.tool_find_modules(target=target, query=query, limit=limit, force=force)

        @self._official_server.tool(
            name="repodna_module_dependencies",
            description="Traces direct or transitive incoming/outgoing dependencies for a specific module.",
        )
        def _mcp_dependencies(
            target: str,
            file_path: str,
            direction: str = "outgoing",
            depth: int = 1,
            force: bool = False,
        ) -> str:
            return self.tool_module_dependencies(
                target=target, file_path=file_path, direction=direction, depth=depth, force=force
            )

        @self._official_server.tool(
            name="repodna_module_findings",
            description="Lists architectural rule findings (circular dependencies, coupling hotspots) filtered by module or rule.",
        )
        def _mcp_findings(
            target: str,
            file_path: str | None = None,
            rule_id: str | None = None,
            severity: str | None = None,
            force: bool = False,
        ) -> str:
            return self.tool_module_findings(
                target=target, file_path=file_path, rule_id=rule_id, severity=severity, force=force
            )

        @self._official_server.tool(
            name="repodna_architecture_diff",
            description="Compares two Git revisions or working tree against a revision for architectural changes.",
        )
        def _mcp_diff(target: str, base_ref: str = "HEAD~1", head_ref: str = "HEAD") -> str:
            return self.tool_architecture_diff(target=target, base_ref=base_ref, head_ref=head_ref)

        @self._official_server.tool(
            name="repodna_change_impact",
            description="Evaluates architectural risk and direct/transitive blast radius of proposed file edits.",
        )
        def _mcp_change_impact(
            target: str, changed_files: list[str], max_depth: int = 2, force: bool = False
        ) -> str:
            return self.tool_change_impact(
                target=target, changed_files=changed_files, max_depth=max_depth, force=force
            )

        @self._official_server.tool(
            name="repodna_analysis_coverage",
            description="Returns full AST vs partial static language coverage, unverified rules, and honesty guarantees.",
        )
        def _mcp_coverage(target: str, force: bool = False) -> str:
            return self.tool_analysis_coverage(target=target, force=force)

        @self._official_server.tool(
            name="repodna_get_passport",
            description="Retrieves portable Repository Passport containing structural identity, AST coverage, hubs, and contracts.",
        )
        def _mcp_passport(
            target: str,
            max_modules: int = 150,
            format: str = "json",
            version: str = "2.0",
            force: bool = False,
        ) -> str:
            return self.tool_get_passport(
                target=target, max_modules=max_modules, format=format, version=version, force=force
            )

        @self._official_server.tool(
            name="repodna_get_contract",
            description="Returns declared repository Architecture Contract rules and boundary policies from .repodna/architecture.yml.",
        )
        def _mcp_get_contract(target: str, format: str = "yaml") -> str:
            return self.tool_get_contract(target=target, format=format)

        @self._official_server.tool(
            name="repodna_check_contract",
            description="Evaluates repository against architecture contract rules, reporting violations, baseline items, and unknowns.",
        )
        def _mcp_check_contract(target: str, mode: str | None = None, force: bool = False) -> str:
            return self.tool_check_contract(target=target, mode=mode, force=force)

        @self._official_server.tool(
            name="repodna_pr_guardian",
            description="Continuous architectural assessment between base and head Git revisions for PR review with pass/fail verdict.",
        )
        def _mcp_guardian(
            target: str,
            base_ref: str = "HEAD~1",
            head_ref: str = "HEAD",
            mode: str | None = None,
            format: str = "json",
        ) -> str:
            return self.tool_pr_guardian(
                target=target, base_ref=base_ref, head_ref=head_ref, mode=mode, format=format
            )

        @self._official_server.tool(
            name="repodna_search_code",
            description="Smart Context Retrieval across repository code, symbols, and architecture with explainable scoring.",
        )
        def _mcp_search_code(
            target: str,
            query: str,
            limit: int = 10,
            kind: str | None = None,
            path_filter: str | None = None,
            force: bool = False,
        ) -> str:
            return self.tool_search_code(
                target=target,
                query=query,
                limit=limit,
                kind=kind,
                path_filter=path_filter,
                force=force,
            )

        @self._official_server.tool(
            name="repodna_find_symbol",
            description="Queries Tree-sitter symbol index by name, kind, file path, or container class.",
        )
        def _mcp_find_symbol(
            target: str,
            name: str | None = None,
            kind: str | None = None,
            file_path: str | None = None,
            container: str | None = None,
            limit: int = 25,
            force: bool = False,
        ) -> str:
            return self.tool_find_symbol(
                target=target,
                name=name,
                kind=kind,
                file_path=file_path,
                container=container,
                limit=limit,
                force=force,
            )

        @self._official_server.tool(
            name="repodna_trace_symbol",
            description="Traces cross-module call sites, importing files, and blast radius of modifying a symbol.",
        )
        def _mcp_trace_symbol(
            target: str, symbol_name: str, file_path: str | None = None, force: bool = False
        ) -> str:
            return self.tool_trace_symbol(
                target=target, symbol_name=symbol_name, file_path=file_path, force=force
            )

        @self._official_server.tool(
            name="repodna_get_evidence",
            description="Retrieves verified architectural evidence citations with Git revision provenance and staleness status.",
        )
        def _mcp_get_evidence(
            target: str,
            evidence_id: str | None = None,
            file_path: str | None = None,
            symbol_name: str | None = None,
            check_staleness: bool = True,
            limit: int = 25,
            force: bool = False,
        ) -> str:
            return self.tool_get_evidence(
                target=target,
                evidence_id=evidence_id,
                file_path=file_path,
                symbol_name=symbol_name,
                check_staleness=check_staleness,
                limit=limit,
                force=force,
            )

        @self._official_server.tool(
            name="repodna_build_context",
            description="Generates budget-aware architectural context (compact/focused/deep) with evidence citations for AI agents.",
        )
        def _mcp_build_context(
            target: str,
            mode: str = "focused",
            query: str | None = None,
            target_files: list[str] | None = None,
            max_tokens: int | None = 2000,
            minimal_contract: bool = False,
            format: str = "markdown",
            force: bool = False,
        ) -> str:
            return self.tool_build_context(
                target=target,
                mode=mode,
                query=query,
                target_files=target_files,
                max_tokens=max_tokens,
                minimal_contract=minimal_contract,
                format=format,
                force=force,
            )

        @self._official_server.tool(
            name="repodna_history_snapshots",
            description="Lists cached historical architecture snapshots in the repository with health and module counts.",
        )
        def _mcp_history_snapshots(target: str, limit: int = 30) -> str:
            return self.tool_history_snapshots(target=target, limit=limit)

        @self._official_server.tool(
            name="repodna_history_analyze",
            description="Extracts and returns an immutable architectural snapshot for a specific Git commit SHA.",
        )
        def _mcp_history_analyze(
            target: str, commit_sha: str = "HEAD", use_cache: bool = True
        ) -> str:
            return self.tool_history_analyze(
                target=target, commit_sha=commit_sha, use_cache=use_cache
            )

        @self._official_server.tool(
            name="repodna_history_diff",
            description="Computes architectural evolution diff between base and head Git commits (added/removed modules, renames, cycles, coupling).",
        )
        def _mcp_history_diff(target: str, base_sha: str = "HEAD~1", head_sha: str = "HEAD") -> str:
            return self.tool_history_diff(target=target, base_sha=base_sha, head_sha=head_sha)

        @self._official_server.tool(
            name="repodna_history_timeline",
            description="Builds historical architecture evolution timeline across a sequence of Git commits.",
        )
        def _mcp_history_timeline(target: str, limit: int = 20) -> str:
            return self.tool_history_timeline(target=target, limit=limit)

        @self._official_server.tool(
            name="repodna_history_evidence",
            description="Retrieves historical source snippet directly from a Git commit blob with cryptographic provenance.",
        )
        def _mcp_history_evidence(
            target: str, commit_sha: str, file_path: str, line_start: int = 1, line_end: int = 50
        ) -> str:
            return self.tool_history_evidence(
                target=target,
                commit_sha=commit_sha,
                file_path=file_path,
                line_start=line_start,
                line_end=line_end,
            )

        @self._official_server.tool(
            name="repodna_refactoring_advisor",
            description="Generates deterministic, evidence-grounded architectural refactoring recommendations (cycles, coupling, layer violations, oversized hubs).",
        )
        def _mcp_refactoring_advisor(
            target: str,
            category: str | None = None,
            min_severity: str | None = None,
            format: str = "json",
            force: bool = False,
        ) -> str:
            return self.tool_refactoring_advisor(
                target=target,
                category=category,
                min_severity=min_severity,
                format=format,
                force=force,
            )

        @self._official_server.tool(
            name="repodna_live_status",
            description="Read-only live architecture session status, verified snapshot freshness, pending changes, and active risk count. Never starts watchers.",
        )
        def _mcp_live_status(target: str = ".", format: str = "json") -> str:
            return self.tool_live_status(target=target, format=format)

        @self._official_server.tool(
            name="repodna_live_changes",
            description="Read-only recent verified working-tree architectural deltas from the active or recent live session timeline.",
        )
        def _mcp_live_changes(target: str = ".", limit: int = 20, format: str = "json") -> str:
            return self.tool_live_changes(target=target, limit=limit, format=format)

        @self._official_server.tool(
            name="repodna_live_alerts",
            description="Read-only active, acknowledged, resolved, or unknown live architectural alerts with evidence references.",
        )
        def _mcp_live_alerts(
            target: str = ".", status: str | None = None, format: str = "json"
        ) -> str:
            return self.tool_live_alerts(target=target, status=status, format=format)

        @self._official_server.tool(
            name="repodna_live_context",
            description="Token-budgeted read-only live architectural context with honest freshness disclosure, active risks, and recent working-tree changes.",
        )
        def _mcp_live_context(
            target: str = ".", max_tokens: int = 1500, format: str = "markdown"
        ) -> str:
            return self.tool_live_context(target=target, max_tokens=max_tokens, format=format)

        @self._official_server.tool(
            name="repodna_code_quality",
            description="Read-only Deep Code Intelligence quality overview: findings summary, technical debt index, language capabilities, and honest limitations.",
        )
        def _mcp_code_quality(target: str = ".", format: str = "json") -> str:
            return self.tool_code_quality(target=target, format=format)

        @self._official_server.tool(
            name="repodna_get_quality_findings",
            description="Paginated, filterable quality findings with stable finding IDs, confidence, evidence references, and rule metadata.",
        )
        def _mcp_get_quality_findings(
            target: str = ".",
            category: str | None = None,
            severity: str | None = None,
            language: str | None = None,
            offset: int = 0,
            limit: int = 25,
        ) -> str:
            return self.tool_get_quality_findings(
                target=target, category=category, severity=severity, language=language, offset=offset, limit=limit
            )

        @self._official_server.tool(
            name="repodna_symbol_complexity",
            description="Language-aware per-symbol cyclomatic and nesting-weighted complexity metrics with line-level contributors.",
        )
        def _mcp_symbol_complexity(
            target: str = ".",
            language: str | None = None,
            file_path: str | None = None,
            offset: int = 0,
            limit: int = 25,
        ) -> str:
            return self.tool_symbol_complexity(
                target=target, language=language, file_path=file_path, offset=offset, limit=limit
            )

        @self._official_server.tool(
            name="repodna_find_duplicates",
            description="Verified Type-1 and Type-2 structural clone groups using bounded Winnowing fingerprinting and exact token verification.",
        )
        def _mcp_find_duplicates(
            target: str = ".", language: str | None = None, offset: int = 0, limit: int = 20
        ) -> str:
            return self.tool_find_duplicates(target=target, language=language, offset=offset, limit=limit)

        @self._official_server.tool(
            name="repodna_unused_candidates",
            description="Conservative unused-code review candidates (never proven dead code) with framework, WinForms, and public API exclusions.",
        )
        def _mcp_unused_candidates(
            target: str = ".", language: str | None = None, offset: int = 0, limit: int = 25
        ) -> str:
            return self.tool_unused_candidates(target=target, language=language, offset=offset, limit=limit)

        @self._official_server.tool(
            name="repodna_test_relationships",
            description="Static test-to-source relationship mapping across 10 ecosystems (NOT runtime code coverage).",
        )
        def _mcp_test_relationships(
            target: str = ".", relationship: str | None = None, offset: int = 0, limit: int = 25
        ) -> str:
            return self.tool_test_relationships(
                target=target, relationship=relationship, offset=offset, limit=limit
            )

        @self._official_server.tool(
            name="repodna_symbol_change_impact",
            description="Symbol-level change impact analysis comparing current working tree against a base Git revision or snapshot.",
        )
        def _mcp_symbol_change_impact(target: str = ".", base_ref: str = "HEAD~1") -> str:
            return self.tool_symbol_change_impact(target=target, base_ref=base_ref)

        @self._official_server.tool(
            name="repodna_task_context",
            description="Compile a token-budgeted, evidence-grounded context pack (or acknowledged delta pack) for a developer task.",
        )
        def _mcp_task_context(
            target: str = ".",
            task: str = "",
            token_budget: int = 2048,
            target_model: str = "generic",
            tokenizer: str = "auto",
            profile: str = "balanced",
            offset: int = 0,
            known_block_ids: list[str] | None = None,
            known_block_hashes: dict[str, str] | None = None,
            previous_snapshot_id: str | None = None,
            format: str = "json",
        ) -> str:
            return self.tool_task_context(
                target=target,
                task=task,
                token_budget=token_budget,
                target_model=target_model,
                tokenizer=tokenizer,
                profile=profile,
                offset=offset,
                known_block_ids=known_block_ids,
                known_block_hashes=known_block_hashes,
                previous_snapshot_id=previous_snapshot_id,
                format=format,
            )

        @self._official_server.tool(
            name="repodna_repository_map",
            description="Compile a deterministic, token-aware repository map with exported signatures, boundaries, and coverage limits.",
        )
        def _mcp_repository_map(
            target: str = ".",
            mode: str = "overview",
            task: str | None = None,
            focus_symbol: str | None = None,
            token_budget: int = 2048,
            max_modules: int = 25,
        ) -> str:
            return self.tool_repository_map(
                target=target,
                mode=mode,
                task=task,
                focus_symbol=focus_symbol,
                token_budget=token_budget,
                max_modules=max_modules,
            )

        @self._official_server.tool(
            name="repodna_expand_context",
            description="Progressively expand a bounded file, symbol, evidence, dependency path, finding, test, rule, or live change.",
        )
        def _mcp_expand_context(
            target: str = ".",
            target_type: str = "file",
            target_id: str = "",
            snapshot_id: str | None = None,
            cursor: str | None = None,
            token_budget: int = 1024,
            max_lines: int = 80,
        ) -> str:
            return self.tool_expand_context(
                target=target,
                target_type=target_type,
                target_id=target_id,
                snapshot_id=snapshot_id,
                cursor=cursor,
                token_budget=token_budget,
                max_lines=max_lines,
            )

        @self._official_server.tool(
            name="repodna_change_preflight",
            description="Read-only pre-edit impact plan separating verified structural impact from explicitly labeled hypothetical risks.",
        )
        def _mcp_change_preflight(
            target: str = ".",
            intended_files: list[str] | None = None,
            intended_symbols: list[str] | None = None,
            operation_type: str = "modify",
            proposed_dependency_edges: list[list[str]] | None = None,
            expected_behavior: str = "",
        ) -> str:
            return self.tool_change_preflight(
                target=target,
                intended_files=intended_files,
                intended_symbols=intended_symbols,
                operation_type=operation_type,
                proposed_dependency_edges=proposed_dependency_edges,
                expected_behavior=expected_behavior,
            )

        @self._official_server.tool(
            name="repodna_inspect_patch",
            description="Bounded read-only unified diff inspection with path validation and fail-closed in-memory projection.",
        )
        def _mcp_inspect_patch(target: str = ".", patch_text: str = "") -> str:
            return self.tool_inspect_patch(target=target, patch_text=patch_text)

        @self._official_server.tool(
            name="repodna_change_postflight",
            description="Static snapshot-backed postflight verification comparing before/after snapshots (does not run repository tests).",
        )
        def _mcp_change_postflight(
            target: str = ".",
            intended_files: list[str] | None = None,
            stale_evidence_ids: list[str] | None = None,
        ) -> str:
            return self.tool_change_postflight(
                target=target,
                intended_files=intended_files,
                stale_evidence_ids=stale_evidence_ids,
            )

        @self._official_server.tool(
            name="repodna_verify_evidence",
            description="Verify an evidence ID against current repository snapshot and disk state (VERIFIED/STALE/UNAVAILABLE/PARTIAL/INVALID).",
        )
        def _mcp_verify_evidence(
            target: str = ".",
            evidence_id: str = "",
            expected_snapshot_id: str | None = None,
        ) -> str:
            return self.tool_verify_evidence(
                target=target,
                evidence_id=evidence_id,
                expected_snapshot_id=expected_snapshot_id,
            )

        @self._official_server.tool(
            name="repodna_agent_capabilities",
            description="Discover RepoDNA read-only capabilities, supported languages, tokenizer mode, tool profiles, and resource bounds.",
        )
        def _mcp_agent_capabilities() -> str:
            return self.tool_agent_capabilities()

        @self._official_server.tool(
            name="repodna_workspace_overview",
            description="Read-only federated overview of a multi-repository RepoDNA workspace manifest.",
        )
        def _mcp_workspace_overview(manifest_path: str, use_incremental_cache: bool = True) -> str:
            return json.dumps(
                dispatch_workspace_tool(
                    "repodna_workspace_overview",
                    {"manifest_path": manifest_path, "use_incremental_cache": use_incremental_cache},
                    authorized_roots=self.allowed_roots,
                    require_authorized_roots=True,
                ),
                indent=2,
            )

        @self._official_server.tool(
            name="repodna_workspace_dependencies",
            description="Read-only cross-repository dependency graph, verified/candidate filters, and cycles.",
        )
        def _mcp_workspace_dependencies(manifest_path: str, verified_only: bool = False) -> str:
            return json.dumps(
                dispatch_workspace_tool(
                    "repodna_workspace_dependencies",
                    {"manifest_path": manifest_path, "verified_only": verified_only},
                    authorized_roots=self.allowed_roots,
                    require_authorized_roots=True,
                ),
                indent=2,
            )

        @self._official_server.tool(
            name="repodna_workspace_contracts",
            description="Read-only inventory of static API contracts across workspace repositories.",
        )
        def _mcp_workspace_contracts(manifest_path: str) -> str:
            return json.dumps(
                dispatch_workspace_tool(
                    "repodna_workspace_contracts",
                    {"manifest_path": manifest_path},
                    authorized_roots=self.allowed_roots,
                    require_authorized_roots=True,
                ),
                indent=2,
            )

        @self._official_server.tool(
            name="repodna_workspace_impact",
            description="Read-only bounded cross-repository change impact report for a changed repository alias.",
        )
        def _mcp_workspace_impact(
            manifest_path: str,
            changed_alias: str,
            changed_targets: list[str] | None = None,
        ) -> str:
            return json.dumps(
                dispatch_workspace_tool(
                    "repodna_workspace_impact",
                    {
                        "manifest_path": manifest_path,
                        "changed_alias": changed_alias,
                        "changed_targets": changed_targets or [],
                    },
                    authorized_roots=self.allowed_roots,
                    require_authorized_roots=True,
                ),
                indent=2,
            )

        @self._official_server.tool(
            name="repodna_workspace_context",
            description="Read-only global token-budgeted multi-repository AI context pack.",
        )
        def _mcp_workspace_context(manifest_path: str, task: str, token_budget: int = 2048) -> str:
            return json.dumps(
                dispatch_workspace_tool(
                    "repodna_workspace_context",
                    {"manifest_path": manifest_path, "task": task, "token_budget": token_budget},
                    authorized_roots=self.allowed_roots,
                    require_authorized_roots=True,
                ),
                indent=2,
            )

        # Respect opt-in tool profile on official SDK server too
        allowlist = PROFILE_ALLOWLISTS.get(self.tool_profile)
        if allowlist is not None and hasattr(self._official_server, "_tool_manager"):
            tm = self._official_server._tool_manager
            if hasattr(tm, "_tools") and isinstance(tm._tools, dict):
                for tname in list(tm._tools.keys()):
                    if tname not in allowlist:
                        tm._tools.pop(tname, None)

    # -------------------------------------------------------------------------
    # v0.11.0 AI Agent Intelligence Tools (Shared AgentIntelligenceService)
    # -------------------------------------------------------------------------
    def _get_agent_service(self, target: str, force: bool = False) -> AgentIntelligenceService:
        resolved, source_type = self._resolve_target(target)
        canonical_target = str(resolved)
        analysis = self.get_analysis(canonical_target, force=force)
        indexer = self._get_or_create_indexer(canonical_target, analysis)
        repo_root = resolved if isinstance(resolved, Path) and source_type == SourceType.LOCAL else None
        q_report: QualityReport | None = None
        if repo_root is not None:
            try:
                q_report, _, _ = self._run_quality_for_target(canonical_target)
            except Exception:
                q_report = None
        return AgentIntelligenceService(
            analysis=analysis,
            indexer=indexer,
            repo_root=repo_root,
            quality_report=q_report,
        )

    def tool_task_context(
        self,
        target: str = ".",
        task: str = "",
        token_budget: int = 2048,
        target_model: str = "generic",
        tokenizer: str = "auto",
        profile: str = "balanced",
        offset: int = 0,
        known_block_ids: list[str] | None = None,
        known_block_hashes: dict[str, str] | None = None,
        previous_snapshot_id: str | None = None,
        format: str = "json",
    ) -> str:
        svc = self._get_agent_service(target)
        if known_block_ids or known_block_hashes:
            delta_req = ContextDeltaRequest(
                known_block_ids=list(known_block_ids or []),
                known_block_hashes=dict(known_block_hashes or {}),
                previous_snapshot_id=previous_snapshot_id,
            )
            delta = svc.build_delta_context(
                task_text=task,
                delta_req=delta_req,
                token_budget=token_budget,
                target_model=target_model,
                tokenizer_pref=tokenizer,
                profile=profile,
            )
            return delta.model_dump_json(indent=2)
        pack = svc.build_task_context(
            task_text=task,
            token_budget=token_budget,
            target_model=target_model,
            tokenizer_pref=tokenizer,
            profile=profile,
            offset=offset,
        )
        if format.lower() == "markdown":
            return pack.rendered_markdown
        return pack.model_dump_json(indent=2)

    def tool_repository_map(
        self,
        target: str = ".",
        mode: str = "overview",
        task: str | None = None,
        focus_symbol: str | None = None,
        token_budget: int = 2048,
        max_modules: int = 25,
    ) -> str:
        svc = self._get_agent_service(target)
        try:
            map_mode = RepositoryMapMode(mode.strip().lower())
        except ValueError:
            map_mode = RepositoryMapMode.OVERVIEW
        rmap = svc.compile_repository_map(
            mode=map_mode,
            task_text=task,
            focus_symbol=focus_symbol,
            token_budget=token_budget,
            max_modules=max_modules,
        )
        return rmap.model_dump_json(indent=2)

    def tool_expand_context(
        self,
        target: str = ".",
        target_type: str = "file",
        target_id: str = "",
        snapshot_id: str | None = None,
        cursor: str | None = None,
        token_budget: int = 1024,
        max_lines: int = 80,
    ) -> str:
        svc = self._get_agent_service(target)
        req = ContextExpansionRequest(
            target_type=ExpansionTargetType(target_type.strip().lower()),
            target_id=target_id,
            snapshot_id=snapshot_id,
            cursor=cursor,
            token_budget=token_budget,
            max_lines=max_lines,
        )
        return svc.expand_context(req).model_dump_json(indent=2)

    def tool_change_preflight(
        self,
        target: str = ".",
        intended_files: list[str] | None = None,
        intended_symbols: list[str] | None = None,
        operation_type: str = "modify",
        proposed_dependency_edges: list[list[str]] | None = None,
        expected_behavior: str = "",
    ) -> str:
        svc = self._get_agent_service(target)
        # Save baseline snapshot for subsequent postflight verification
        self._agent_baseline_snapshots[svc.repo_id] = (svc.snapshot_id, svc.analysis, svc.indexer)
        edges: list[tuple[str, str]] = [
            (e[0], e[1]) for e in (proposed_dependency_edges or []) if len(e) == 2
        ]
        try:
            op = ChangeOperationType(operation_type.strip().lower())
        except ValueError:
            op = ChangeOperationType.MODIFY
        intent = ChangeIntent(
            intended_files=list(intended_files or []),
            intended_symbols=list(intended_symbols or []),
            operation_type=op,
            proposed_dependency_edges=edges,
            expected_behavior=expected_behavior,
        )
        return svc.evaluate_preflight(intent).model_dump_json(indent=2)

    def tool_inspect_patch(self, target: str = ".", patch_text: str = "") -> str:
        svc = self._get_agent_service(target)
        return svc.inspect_patch(patch_text).model_dump_json(indent=2)

    def tool_change_postflight(
        self,
        target: str = ".",
        intended_files: list[str] | None = None,
        stale_evidence_ids: list[str] | None = None,
    ) -> str:
        svc = self._get_agent_service(target, force=True)
        baseline = self._agent_baseline_snapshots.get(svc.repo_id)
        before_snap_id = baseline[0] if baseline else None
        before_analysis = baseline[1] if baseline else None
        before_indexer = baseline[2] if baseline else None
        intent = ChangeIntent(intended_files=list(intended_files or [])) if intended_files else None
        res = svc.evaluate_postflight(
            before_analysis=before_analysis,
            before_snapshot_id=before_snap_id,
            before_indexer=before_indexer,
            change_intent=intent,
            stale_evidence_ids=stale_evidence_ids,
        )
        return res.model_dump_json(indent=2)

    def tool_verify_evidence(
        self,
        target: str = ".",
        evidence_id: str = "",
        expected_snapshot_id: str | None = None,
    ) -> str:
        svc = self._get_agent_service(target)
        return svc.verify_evidence(
            evidence_id=evidence_id,
            expected_snapshot_id=expected_snapshot_id,
        ).model_dump_json(indent=2)

    def tool_agent_capabilities(self) -> str:
        return AgentIntelligenceService.get_capabilities(
            active_tool_profile=self.tool_profile,
            mcp_sdk_version=MCP_SDK_VERSION,
            mcp_protocol_version=PROTOCOL_VERSION,
        ).model_dump_json(indent=2)

    def run(self, transport: str = "stdio") -> None:
        """Runs the server. Enforces official Python MCP SDK as standard."""
        if not HAS_OFFICIAL_MCP or self._official_server is None:
            raise RuntimeError(
                f"RepoDNA MCP server requires the official Python Model Context Protocol SDK (mcp>=2.0.0). "
                f"Currently installed: {MCP_SDK_VERSION}. Please install with: pip install 'mcp>=2.0.0'"
            )

        _log(
            f"Starting RepoDNA MCP server via official Python SDK v2 ({MCP_SDK_VERSION}), transport={transport}"
        )
        self._official_server.run(transport=transport)

    # -------------------------------------------------------------------------
    # JSON-RPC 2.0 Direct Handling (For fast in-process tests & fallback)
    # -------------------------------------------------------------------------
    def get_tools_list(self) -> list[dict[str, Any]]:
        all_tools: list[dict[str, Any]] = [
            {
                "name": "repodna_repository_overview",
                "description": "Provides high-level codebase architecture snapshot, health metrics, and component vitals.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local path, repo URL, or 'demo'.",
                        },
                        "format": {"type": "string", "enum": ["text", "json"], "default": "text"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_architecture_map",
                "description": "Outputs component taxonomy, dependency graph linkages, and modular hierarchy.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "level": {
                            "type": "string",
                            "enum": ["overview", "clusters", "full"],
                            "default": "clusters",
                        },
                        "limit": {"type": "integer", "default": 30},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_find_modules",
                "description": "Finds repository modules matching a search query by filename, symbols, or architectural hub status.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "query": {
                            "type": "string",
                            "description": "Search keyword, symbol name, or path substring.",
                        },
                        "limit": {"type": "integer", "default": 10},
                    },
                    "required": ["target", "query"],
                },
            },
            {
                "name": "repodna_module_dependencies",
                "description": "Traces direct or transitive incoming/outgoing dependencies for a specific module.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "file_path": {
                            "type": "string",
                            "description": "Relative file path within repository.",
                        },
                        "direction": {
                            "type": "string",
                            "enum": ["outgoing", "incoming", "both"],
                            "default": "outgoing",
                        },
                        "depth": {"type": "integer", "default": 1},
                    },
                    "required": ["target", "file_path"],
                },
            },
            {
                "name": "repodna_module_findings",
                "description": "Lists architectural rule findings (circular dependencies, coupling hotspots) filtered by module or rule.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "file_path": {
                            "type": "string",
                            "description": "Optional file path to inspect.",
                        },
                        "rule_id": {
                            "type": "string",
                            "description": "Optional rule filter (e.g. ARCH-001).",
                        },
                        "severity": {"type": "string", "enum": ["critical", "warning", "info"]},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_architecture_diff",
                "description": "Compares two Git revisions or working tree against a revision for architectural changes.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "base_ref": {"type": "string", "default": "HEAD~1"},
                        "head_ref": {"type": "string", "default": "HEAD"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_change_impact",
                "description": "Evaluates architectural risk and direct/transitive blast radius of proposed file edits.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "changed_files": {"type": "array", "items": {"type": "string"}},
                        "max_depth": {"type": "integer", "default": 2},
                    },
                    "required": ["target", "changed_files"],
                },
            },
            {
                "name": "repodna_analysis_coverage",
                "description": "Returns full AST vs partial static language coverage, unverified rules, and honesty guarantees.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_get_passport",
                "description": "Retrieves portable Repository Passport containing structural identity, AST coverage, hubs, and contracts.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "max_modules": {"type": "integer", "default": 150},
                        "format": {
                            "type": "string",
                            "enum": ["json", "markdown"],
                            "default": "json",
                        },
                        "version": {
                            "type": "string",
                            "enum": ["1.0", "2.0"],
                            "default": "2.0",
                            "description": "Passport schema version.",
                        },
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_get_contract",
                "description": "Returns declared repository Architecture Contract rules and boundary policies from .repodna/architecture.yml.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path."},
                        "format": {"type": "string", "enum": ["yaml", "json"], "default": "yaml"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_check_contract",
                "description": "Evaluates repository against architecture contract rules, reporting violations, baseline items, and unknowns.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path."},
                        "mode": {"type": "string", "enum": ["advisory", "enforce"]},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_pr_guardian",
                "description": "Continuous architectural assessment between base and head Git revisions for PR review with pass/fail verdict.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "base_ref": {"type": "string", "default": "HEAD~1"},
                        "head_ref": {"type": "string", "default": "HEAD"},
                        "mode": {"type": "string", "enum": ["advisory", "enforce"]},
                        "format": {
                            "type": "string",
                            "enum": ["json", "markdown"],
                            "default": "json",
                        },
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_search_code",
                "description": "Smart Context Retrieval across repository code, symbols, and architecture with explainable scoring.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "query": {
                            "type": "string",
                            "description": "Natural or technical code query.",
                        },
                        "limit": {"type": "integer", "default": 10},
                        "kind": {
                            "type": "string",
                            "enum": ["class", "function", "method", "interface", "type"],
                        },
                        "path_filter": {
                            "type": "string",
                            "description": "Optional file path filter.",
                        },
                    },
                    "required": ["target", "query"],
                },
            },
            {
                "name": "repodna_find_symbol",
                "description": "Queries Tree-sitter symbol index by name, kind, file path, or container class.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "name": {"type": "string", "description": "Symbol name."},
                        "kind": {
                            "type": "string",
                            "enum": ["class", "function", "method", "interface", "type", "struct"],
                        },
                        "file_path": {"type": "string", "description": "File path filter."},
                        "container": {
                            "type": "string",
                            "description": "Parent class or namespace name.",
                        },
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_trace_symbol",
                "description": "Traces cross-module call sites, importing files, and blast radius of modifying a symbol. Supports disambiguation via symbol_id, file_path, or container.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "symbol_name": {
                            "type": "string",
                            "description": "Name of the symbol to trace.",
                        },
                        "symbol_id": {
                            "type": "string",
                            "description": "Deterministic symbol ID for unambiguous lookup.",
                        },
                        "file_path": {
                            "type": "string",
                            "description": "Optional file path of symbol definition.",
                        },
                        "container": {
                            "type": "string",
                            "description": "Optional parent class or namespace name.",
                        },
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_get_evidence",
                "description": "Retrieves verified architectural evidence citations with Git revision provenance and staleness status.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "evidence_id": {
                            "type": "string",
                            "description": "Specific evidence ID (e.g. ev_<hash>).",
                        },
                        "file_path": {
                            "type": "string",
                            "description": "Filter evidence by file path.",
                        },
                        "symbol_name": {
                            "type": "string",
                            "description": "Filter evidence by symbol name.",
                        },
                        "check_staleness": {
                            "type": "boolean",
                            "default": True,
                            "description": "Verify evidence staleness against files on disk.",
                        },
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_build_context",
                "description": "Generates budget-aware architectural context (compact/focused/deep) with evidence citations for AI agents.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local path or 'demo'."},
                        "mode": {
                            "type": "string",
                            "enum": ["compact", "focused", "deep"],
                            "default": "focused",
                        },
                        "query": {
                            "type": "string",
                            "description": "Search query for focused context mode.",
                        },
                        "target_files": {"type": "array", "items": {"type": "string"}},
                        "max_tokens": {"type": "integer", "default": 2000},
                        "minimal_contract": {
                            "type": "boolean",
                            "default": False,
                            "description": "Strict minimal contract mode.",
                        },
                        "format": {
                            "type": "string",
                            "enum": ["markdown", "json"],
                            "default": "markdown",
                        },
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_history_snapshots",
                "description": "Lists cached historical architecture snapshots in the repository with health and module counts.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "limit": {"type": "integer", "default": 30},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_history_analyze",
                "description": "Extracts and returns an immutable architectural snapshot for a specific Git commit SHA.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "commit_sha": {"type": "string", "default": "HEAD"},
                        "use_cache": {"type": "boolean", "default": True},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_history_diff",
                "description": "Computes architectural evolution diff between base and head Git commits (added/removed modules, renames, cycles, coupling).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "base_sha": {"type": "string", "default": "HEAD~1"},
                        "head_sha": {"type": "string", "default": "HEAD"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_history_timeline",
                "description": "Builds historical architecture evolution timeline across a sequence of Git commits.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "limit": {"type": "integer", "default": 20},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_history_evidence",
                "description": "Retrieves historical source snippet directly from a Git commit blob with cryptographic provenance.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local Git repository directory.",
                        },
                        "commit_sha": {"type": "string", "description": "Full 40-char commit SHA."},
                        "file_path": {"type": "string", "description": "Relative file path."},
                        "line_start": {"type": "integer", "default": 1},
                        "line_end": {"type": "integer", "default": 50},
                    },
                    "required": ["target", "commit_sha", "file_path"],
                },
            },
            {
                "name": "repodna_refactoring_advisor",
                "description": "Generates deterministic, evidence-grounded architectural refactoring recommendations (cycles, coupling, layer violations, oversized hubs).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local repository directory or GitHub clone URL.",
                        },
                        "category": {
                            "type": "string",
                            "description": "Optional category filter: circular_dependency_reduction, high_coupling_module_review, layer_boundary_improvement, oversized_architectural_hub_review.",
                        },
                        "min_severity": {
                            "type": "string",
                            "description": "Minimum severity filter: low, medium, high, critical.",
                        },
                        "format": {
                            "type": "string",
                            "enum": ["json", "text"],
                            "default": "json",
                            "description": "Output format: JSON structure or human-readable summary text.",
                        },
                        "force": {
                            "type": "boolean",
                            "default": False,
                            "description": "Bypass in-memory cache and re-analyze repository.",
                        },
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_live_status",
                "description": "Read-only live architecture session status, verified snapshot freshness, pending changes, and active risk count. Never starts watchers.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": ".", "description": "Local repository directory."},
                        "format": {"type": "string", "enum": ["json", "text"], "default": "json"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_live_changes",
                "description": "Read-only recent verified working-tree architectural deltas from the active or recent live session timeline.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": ".", "description": "Local repository directory."},
                        "limit": {"type": "integer", "default": 20},
                        "format": {"type": "string", "enum": ["json", "text"], "default": "json"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_live_alerts",
                "description": "Read-only live architectural alerts (active, acknowledged, resolved, unknown) with evidence references.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": ".", "description": "Local repository directory."},
                        "status": {"type": "string", "enum": ["ACTIVE", "ACKNOWLEDGED", "RESOLVED", "UNKNOWN"]},
                        "format": {"type": "string", "enum": ["json", "text"], "default": "json"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_live_context",
                "description": "Token-budgeted read-only live architectural context with honest freshness disclosure, active risks, and recent working-tree changes.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": ".", "description": "Local repository directory."},
                        "max_tokens": {"type": "integer", "default": 1500},
                        "format": {"type": "string", "enum": ["markdown", "json"], "default": "markdown"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_code_quality",
                "description": "Read-only Deep Code Intelligence quality overview: findings summary, technical debt index, language capabilities, and honest limitations.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "format": {"type": "string", "enum": ["json", "text"], "default": "json"},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_get_quality_findings",
                "description": "Paginated, filterable quality findings with stable finding IDs, confidence, evidence references, and rule metadata.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "category": {"type": "string"},
                        "severity": {"type": "string"},
                        "language": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_symbol_complexity",
                "description": "Language-aware per-symbol cyclomatic and nesting-weighted complexity metrics with line-level contributors.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "language": {"type": "string"},
                        "file_path": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_find_duplicates",
                "description": "Verified Type-1 and Type-2 structural clone groups using bounded Winnowing fingerprinting and exact token verification.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "language": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 20},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_unused_candidates",
                "description": "Conservative unused-code review candidates (never proven dead code) with framework, WinForms, and public API exclusions.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "language": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_test_relationships",
                "description": "Static test-to-source relationship mapping across 10 ecosystems (NOT runtime code coverage).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "relationship": {"type": "string"},
                        "offset": {"type": "integer", "default": 0},
                        "limit": {"type": "integer", "default": 25},
                    },
                    "required": ["target"],
                },
            },
            {
                "name": "repodna_symbol_change_impact",
                "description": "Symbol-level change impact analysis comparing current working tree against a base Git revision or snapshot.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "default": "."},
                        "base_ref": {"type": "string", "default": "HEAD~1"},
                    },
                    "required": ["target"],
                },
            },
        ]
        all_tools.extend(get_agent_mcp_tool_schemas())
        all_tools.extend(get_workspace_tool_schemas())
        return filter_tools_by_profile(all_tools, self.tool_profile)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Direct dispatch for in-process tests and fallback handling."""
        if not isinstance(arguments, dict):
            return {
                "isError": True,
                "content": [
                    {"type": "text", "text": f"Invalid arguments for {name}: expected JSON object."}
                ],
            }
        target = arguments.get("target", ".")
        force = bool(arguments.get("force", False))
        try:
            if name == "repodna_repository_overview":
                content = self.tool_repository_overview(
                    target=target,
                    format=arguments.get("format", "text"),
                    force=force,
                )
            elif name == "repodna_architecture_map":
                content = self.tool_architecture_map(
                    target=target,
                    level=arguments.get("level", "clusters"),
                    limit=int(arguments.get("limit", 30)),
                    force=force,
                )
            elif name == "repodna_find_modules":
                content = self.tool_find_modules(
                    target=target,
                    query=arguments.get("query", ""),
                    limit=int(arguments.get("limit", 10)),
                    force=force,
                )
            elif name in ("repodna_module_dependencies", "repodna_dependencies"):
                dep_path = arguments.get("file_path") or arguments.get("module_path", "")
                content = self.tool_module_dependencies(
                    target=target,
                    file_path=dep_path,
                    direction=arguments.get("direction", "outgoing"),
                    depth=int(arguments.get("depth", 1)),
                    force=force,
                )
            elif name in ("repodna_module_findings", "repodna_architecture_findings"):
                content = self.tool_module_findings(
                    target=target,
                    file_path=arguments.get("file_path"),
                    rule_id=arguments.get("rule_id"),
                    severity=arguments.get("severity"),
                    force=force,
                )
            elif name == "repodna_architecture_diff":
                content = self.tool_architecture_diff(
                    target=target,
                    base_ref=arguments.get("base_ref", "HEAD~1"),
                    head_ref=arguments.get("head_ref", "HEAD"),
                )
            elif name == "repodna_change_impact":
                content = self.tool_change_impact(
                    target=target,
                    changed_files=arguments.get("changed_files", []),
                    max_depth=int(arguments.get("max_depth", 2)),
                    force=force,
                )
            elif name in ("repodna_analysis_coverage", "repodna_explain_health"):
                content = self.tool_analysis_coverage(target=target, force=force)
            elif name in ("repodna_get_passport", "repodna_passport"):
                content = self.tool_get_passport(
                    target=target,
                    max_modules=int(arguments.get("max_modules", 150)),
                    format=arguments.get("format", "json"),
                    version=arguments.get("version", "2.0"),
                    force=force,
                )

            elif name in ("repodna_get_contract", "repodna_contract"):
                content = self.tool_get_contract(
                    target=target,
                    format=arguments.get("format", "yaml"),
                )
            elif name in ("repodna_check_contract", "repodna_contract_check"):
                content = self.tool_check_contract(
                    target=target,
                    mode=arguments.get("mode"),
                    force=force,
                )
            elif name in ("repodna_pr_guardian", "repodna_guardian"):
                content = self.tool_pr_guardian(
                    target=target,
                    base_ref=arguments.get("base_ref", "HEAD~1"),
                    head_ref=arguments.get("head_ref", "HEAD"),
                    mode=arguments.get("mode"),
                    format=arguments.get("format", "json"),
                )
            elif name in ("repodna_search_code", "repodna_search"):
                content = self.tool_search_code(
                    target=target,
                    query=arguments.get("query", ""),
                    limit=int(arguments.get("limit", 10)),
                    kind=arguments.get("kind"),
                    path_filter=arguments.get("path_filter"),
                    force=force,
                )
            elif name in ("repodna_find_symbol", "repodna_symbols"):
                content = self.tool_find_symbol(
                    target=target,
                    name=arguments.get("name"),
                    kind=arguments.get("kind"),
                    file_path=arguments.get("file_path"),
                    container=arguments.get("container"),
                    limit=int(arguments.get("limit", 25)),
                    force=force,
                )
            elif name in ("repodna_trace_symbol", "repodna_trace"):
                content = self.tool_trace_symbol(
                    target=target,
                    symbol_name=arguments.get("symbol_name"),
                    symbol_id=arguments.get("symbol_id"),
                    file_path=arguments.get("file_path"),
                    container_name=arguments.get("container") or arguments.get("container_name"),
                    force=force,
                )
            elif name in ("repodna_get_evidence", "repodna_evidence"):
                content = self.tool_get_evidence(
                    target=target,
                    evidence_id=arguments.get("evidence_id"),
                    file_path=arguments.get("file_path"),
                    symbol_name=arguments.get("symbol_name"),
                    check_staleness=bool(arguments.get("check_staleness", True)),
                    limit=int(arguments.get("limit", 25)),
                    force=force,
                )
            elif name in ("repodna_build_context", "repodna_context"):
                content = self.tool_build_context(
                    target=target,
                    mode=arguments.get("mode", "focused"),
                    query=arguments.get("query"),
                    target_files=arguments.get("target_files"),
                    max_tokens=arguments.get("max_tokens", 2000),
                    minimal_contract=bool(arguments.get("minimal_contract", False)),
                    format=arguments.get("format", "markdown"),
                    force=force,
                )
            elif name in ("repodna_history_snapshots", "repodna_history_snapshots_list"):
                content = self.tool_history_snapshots(
                    target=target,
                    limit=int(arguments.get("limit", 30)),
                )
            elif name in ("repodna_history_analyze", "repodna_history_snapshot"):
                content = self.tool_history_analyze(
                    target=target,
                    commit_sha=arguments.get("commit_sha", "HEAD"),
                    use_cache=bool(arguments.get("use_cache", True)),
                )
            elif name in ("repodna_history_diff", "repodna_history_diff_snapshots"):
                content = self.tool_history_diff(
                    target=target,
                    base_sha=arguments.get("base_sha", "HEAD~1"),
                    head_sha=arguments.get("head_sha", "HEAD"),
                )
            elif name in ("repodna_history_timeline", "repodna_history_evolution_timeline"):
                content = self.tool_history_timeline(
                    target=target,
                    limit=int(arguments.get("limit", 20)),
                )
            elif name in ("repodna_history_evidence", "repodna_history_evidence_blob"):
                content = self.tool_history_evidence(
                    target=target,
                    commit_sha=arguments.get("commit_sha", "HEAD"),
                    file_path=arguments.get("file_path", ""),
                    line_start=int(arguments.get("line_start", 1)),
                    line_end=int(arguments.get("line_end", 50)),
                )
            elif name in ("repodna_refactoring_advisor", "repodna_advisor"):
                content = self.tool_refactoring_advisor(
                    target=target,
                    category=arguments.get("category"),
                    min_severity=arguments.get("min_severity"),
                    format=arguments.get("format", "json"),
                    force=bool(arguments.get("force", False)),
                )
            elif name == "repodna_live_status":
                content = self.tool_live_status(
                    target=target,
                    format=arguments.get("format", "json"),
                )
            elif name == "repodna_live_changes":
                content = self.tool_live_changes(
                    target=target,
                    limit=int(arguments.get("limit", 20)),
                    format=arguments.get("format", "json"),
                )
            elif name == "repodna_live_alerts":
                content = self.tool_live_alerts(
                    target=target,
                    status=arguments.get("status"),
                    format=arguments.get("format", "json"),
                )
            elif name == "repodna_live_context":
                content = self.tool_live_context(
                    target=target,
                    max_tokens=int(arguments.get("max_tokens", 1500)),
                    format=arguments.get("format", "markdown"),
                )
            elif name == "repodna_code_quality":
                content = self.tool_code_quality(
                    target=target,
                    format=arguments.get("format", "json"),
                )
            elif name == "repodna_get_quality_findings":
                content = self.tool_get_quality_findings(
                    target=target,
                    category=arguments.get("category"),
                    severity=arguments.get("severity"),
                    language=arguments.get("language"),
                    offset=int(arguments.get("offset", 0)),
                    limit=int(arguments.get("limit", 25)),
                )
            elif name == "repodna_symbol_complexity":
                content = self.tool_symbol_complexity(
                    target=target,
                    language=arguments.get("language"),
                    file_path=arguments.get("file_path"),
                    offset=int(arguments.get("offset", 0)),
                    limit=int(arguments.get("limit", 25)),
                )
            elif name == "repodna_find_duplicates":
                content = self.tool_find_duplicates(
                    target=target,
                    language=arguments.get("language"),
                    offset=int(arguments.get("offset", 0)),
                    limit=int(arguments.get("limit", 20)),
                )
            elif name == "repodna_unused_candidates":
                content = self.tool_unused_candidates(
                    target=target,
                    language=arguments.get("language"),
                    offset=int(arguments.get("offset", 0)),
                    limit=int(arguments.get("limit", 25)),
                )
            elif name == "repodna_test_relationships":
                content = self.tool_test_relationships(
                    target=target,
                    relationship=arguments.get("relationship"),
                    offset=int(arguments.get("offset", 0)),
                    limit=int(arguments.get("limit", 25)),
                )
            elif name == "repodna_symbol_change_impact":
                content = self.tool_symbol_change_impact(
                    target=target,
                    base_ref=arguments.get("base_ref", "HEAD~1"),
                )
            elif name == "repodna_task_context":
                content = self.tool_task_context(
                    target=target,
                    task=str(arguments.get("task", "")),
                    token_budget=int(arguments.get("token_budget", 2048)),
                    target_model=str(arguments.get("target_model", "generic")),
                    tokenizer=str(arguments.get("tokenizer", "auto")),
                    profile=str(arguments.get("profile", "balanced")),
                    offset=int(arguments.get("offset", 0)),
                    known_block_ids=arguments.get("known_block_ids"),
                    known_block_hashes=arguments.get("known_block_hashes"),
                    previous_snapshot_id=arguments.get("previous_snapshot_id"),
                    format=str(arguments.get("format", "json")),
                )
            elif name == "repodna_repository_map":
                content = self.tool_repository_map(
                    target=target,
                    mode=str(arguments.get("mode", "overview")),
                    task=arguments.get("task"),
                    focus_symbol=arguments.get("focus_symbol"),
                    token_budget=int(arguments.get("token_budget", 2048)),
                    max_modules=int(arguments.get("max_modules", 25)),
                )
            elif name == "repodna_expand_context":
                content = self.tool_expand_context(
                    target=target,
                    target_type=str(arguments.get("target_type", "file")),
                    target_id=str(arguments.get("target_id", "")),
                    snapshot_id=arguments.get("snapshot_id"),
                    cursor=arguments.get("cursor"),
                    token_budget=int(arguments.get("token_budget", 1024)),
                    max_lines=int(arguments.get("max_lines", 80)),
                )
            elif name == "repodna_change_preflight":
                content = self.tool_change_preflight(
                    target=target,
                    intended_files=arguments.get("intended_files"),
                    intended_symbols=arguments.get("intended_symbols"),
                    operation_type=str(arguments.get("operation_type", "modify")),
                    proposed_dependency_edges=arguments.get("proposed_dependency_edges"),
                    expected_behavior=str(arguments.get("expected_behavior", "")),
                )
            elif name == "repodna_inspect_patch":
                content = self.tool_inspect_patch(
                    target=target,
                    patch_text=str(arguments.get("patch_text", "")),
                )
            elif name == "repodna_change_postflight":
                content = self.tool_change_postflight(
                    target=target,
                    intended_files=arguments.get("intended_files"),
                    stale_evidence_ids=arguments.get("stale_evidence_ids"),
                )
            elif name == "repodna_verify_evidence":
                content = self.tool_verify_evidence(
                    target=target,
                    evidence_id=str(arguments.get("evidence_id", "")),
                    expected_snapshot_id=arguments.get("expected_snapshot_id"),
                )
            elif name == "repodna_agent_capabilities":
                content = self.tool_agent_capabilities()

            elif name in WORKSPACE_MCP_TOOL_NAMES:
                content = json.dumps(
                    dispatch_workspace_tool(
                        name,
                        arguments,
                        authorized_roots=self.allowed_roots,
                        require_authorized_roots=True,
                    ),
                    indent=2,
                )

            else:
                return {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Unknown tool: '{name}'"}],
                }

            return {
                "content": [{"type": "text", "text": content}],
            }

        except SecurityValidationError as exc:
            _log(f"Security error in tool '{name}': [{exc.code}] {exc}")
            return {
                "isError": True,
                "content": [
                    {"type": "text", "text": f"Error executing {name}: [{exc.code}] {exc}"}
                ],
            }
        except Exception as exc:
            code = getattr(exc, "code", None)
            prefix = f"[{code}] " if isinstance(code, str) and code else ""
            _log(f"Error in tool '{name}': {prefix}{exc}")
            return {
                "isError": True,
                "content": [{"type": "text", "text": f"Error executing {name}: {prefix}{exc}"}],
            }

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Processes raw JSON-RPC 2.0 requests with strict validation."""
        if not isinstance(request, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: root must be JSON object."},
            }

        msg_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if request.get("jsonrpc") != "2.0":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {
                    "code": -32600,
                    "message": "Invalid Request: 'jsonrpc' version must be '2.0'.",
                },
            }

        if not method or not isinstance(method, str):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {
                    "code": -32600,
                    "message": "Invalid Request: 'method' string is required.",
                },
            }

        if method == "initialize":
            req_ver = params.get("protocolVersion") if isinstance(params, dict) else None
            supported_versions = {"2024-11-05", "2025-03-26", "2025-06-18", "2026-07-28"}
            negotiated = req_ver if req_ver in supported_versions else PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            }

        if method == "notifications/initialized":
            _log("Client initialized successfully.")
            return None

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"tools": self.get_tools_list()},
            }

        if method == "tools/call":
            tool_name = params.get("name", "")
            args = params.get("arguments", {})
            call_res = self.call_tool(tool_name, args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": call_res,
            }

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: '{method}'"},
        }

    def run_stdio(self) -> None:
        """Synchronous stdio event loop."""
        _log(f"RepoDNA MCP server listening on stdio (JSON-RPC 2.0 / {PROTOCOL_VERSION}).")
        while True:
            line = sys.stdin.readline()
            if not line:
                break
            line_str = line.strip()
            if not line_str:
                continue
            if len(line_str.encode("utf-8", errors="replace")) > MAX_RESPONSE_BYTES:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Request payload exceeds maximum allowed size."},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
                continue
            try:
                req = json.loads(line_str)
                resp = self.handle_request(req)
                if resp is not None:
                    sys.stdout.write(json.dumps(resp) + "\n")
                    sys.stdout.flush()
            except json.JSONDecodeError as err:
                _log(f"JSON decode error: {err}")
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
            except Exception as exc:
                _log(f"Fatal error in event loop: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="RepoDNA MCP Server")
    parser.add_argument(
        "--allowed-root",
        action="append",
        dest="allowed_roots",
        help="Authorized workspace root directory (can be specified multiple times).",
    )
    parser.add_argument(
        "--tool-profile",
        choices=sorted(VALID_TOOL_PROFILES),
        default=None,
        help="Optional tool profile (full [default], minimal, architecture, code-intelligence).",
    )
    args, _ = parser.parse_known_args()
    roots = [Path(r) for r in args.allowed_roots] if args.allowed_roots else None
    server = RepoDNAMCPServer(allowed_roots=roots, tool_profile=args.tool_profile)
    server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
