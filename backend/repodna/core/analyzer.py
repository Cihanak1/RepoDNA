"""Core repository intelligence orchestrator with limits, timeout, cancellation, and progress hooks."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repodna.git_insights.analyzer import analyze_git_history
from repodna.graph.engine import build_dependency_graph
from repodna.parsers.base import ParsedFileData, RawImportStatement
from repodna.parsers.resolver import (
    ImportResolver,
    parse_go_mod_module,
    parse_tsconfig_aliases,
)
from repodna.parsers.treesitter_parser import get_parser_engine_summary
from repodna.performance.cache import PersistentPerformanceCache, get_performance_cache
from repodna.performance.identity import (
    CACHE_SCHEMA_VERSION,
    collect_workspace_config_hashes,
    compute_file_artifact_key,
    compute_limits_fingerprint,
    compute_manifest_snapshot_identity,
    compute_repo_identity,
    compute_resolver_config_fingerprint,
    compute_snapshot_cache_key,
    get_parser_and_grammar_fingerprint,
)
from repodna.performance.incremental import decide_execution_plan
from repodna.performance.models import (
    AnalysisMode,
    CachedFileArtifact,
    CachedRawImport,
    CacheStatus,
    FallbackReason,
    FileFingerprint,
    SnapshotManifest,
)
from repodna.performance.parallel import (
    get_current_peak_memory_mb,
    parse_files_bounded,
    read_and_hash_files_parallel,
    resolve_worker_count,
)
from repodna.rules.health import evaluate_architecture_health
from repodna.schemas.models import (
    AnalysisResult,
    FileNode,
    GitCommitSummary,
    GitHotspot,
    GitInsights,
    LanguageBreakdownItem,
    LanguageSupportLevel,
    PerformanceMetrics,
    ScanLimits,
    ScanRequest,
    ScanStatus,
    SkippedItem,
    SourceType,
    SymbolItem,
    TransparencyReport,
    UnresolvedReference,
)
from repodna.security.validators import (
    SENSITIVE_FILENAMES,
    is_safe_subpath,
    validate_local_directory,
)
from repodna.storage.workspace import clone_github_repo_safely

ProgressCallback = Callable[[ScanStatus, str, float, int, int], None]
PerfProgressCallback = Callable[[dict[str, Any]], None]

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "out",
    "coverage",
    ".next",
    ".nuxt",
    "target",
    "vendor",
    ".idea",
    ".vscode",
    "playwright-report",
    "test-results",
    ".repodna_tmp",
    "fixtures",
    "results",
}

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".wasm",
    ".pyc",
    ".pyo",
    ".pyd",
    ".class",
    ".jar",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp3",
    ".mp4",
    ".webm",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".lockb",
    ".tsbuildinfo",
}

IGNORED_LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "cargo.lock",
    "uv.lock",
    "composer.lock",
    "gemfile.lock",
}


class ScanCancelledError(RuntimeError):
    """Raised when a scan is cancelled by the user."""


class ScanTimeoutError(TimeoutError):
    """Raised when a scan exceeds its configured timeout_seconds."""


def _fast_git_state(root_path: Path) -> tuple[str | None, str]:
    """
    Single read-only Git check capturing HEAD commit SHA, active branch name, and dirty
    porcelain status via `git --no-optional-locks status --porcelain=v2 --branch`.

    Returns (head_commit_sha_or_none, deterministic_git_state_fingerprint).
    Guarantees warm snapshot invalidation on:
    - New commits (including empty commits or commits touching ignored files)
    - Branch switches even when both branches point to the identical commit SHA
    - Detached HEAD transitions
    - Working-tree dirty / staged / untracked status changes
    """
    if not (root_path / ".git").exists():
        return None, "nogit"

    import hashlib

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        proc = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(root_path), "status", "--porcelain=v2", "--branch"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=3.0,
            env=env,
            check=False,
        )
        if proc.returncode == 0:
            head_sha: str | None = None
            branch_head = ""
            status_lines: list[str] = []
            for raw_line in proc.stdout.splitlines():
                if raw_line.startswith("# branch.oid "):
                    cand = raw_line[len("# branch.oid ") :].strip()
                    if len(cand) == 40 and all(c in "0123456789abcdefABCDEF" for c in cand):
                        head_sha = cand.lower()
                elif raw_line.startswith("# branch.head "):
                    branch_head = raw_line[len("# branch.head ") :].strip()
                elif not raw_line.startswith("#"):
                    status_lines.append(raw_line)
            digest_src = f"oid={head_sha or 'unborn'}|head={branch_head}|" + "\n".join(status_lines)
            state_fp = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:20]
            return head_sha, state_fp
    except Exception:
        pass
    return None, "git_err"


def _artifact_to_parsed_data(art: CachedFileArtifact) -> ParsedFileData:
    return ParsedFileData(
        language=art.language,
        support_level=art.support_level,
        lines_total=art.lines_total,
        lines_code=art.lines_code,
        lines_comment=art.lines_comment,
        lines_blank=art.lines_blank,
        raw_imports=[
            RawImportStatement(
                module_specifier=imp.module_specifier,
                imported_names=list(imp.imported_names),
                line=imp.line,
                is_relative=imp.is_relative,
                relative_level=imp.relative_level,
                is_dynamic=imp.is_dynamic,
            )
            for imp in art.raw_imports
        ],
        symbols=list(art.symbols),
        parser_used=art.parser_used,
    )


def _parsed_data_to_artifact(
    content_sha256: str,
    pdata: ParsedFileData,
    secret_warnings: list[str],
) -> CachedFileArtifact:
    return CachedFileArtifact(
        schema_version=CACHE_SCHEMA_VERSION,
        content_sha256=content_sha256,
        language=pdata.language,
        support_level=pdata.support_level,
        lines_total=pdata.lines_total,
        lines_code=pdata.lines_code,
        lines_comment=pdata.lines_comment,
        lines_blank=pdata.lines_blank,
        raw_imports=[
            CachedRawImport(
                module_specifier=imp.module_specifier,
                imported_names=list(imp.imported_names),
                line=imp.line,
                is_relative=imp.is_relative,
                relative_level=imp.relative_level,
                is_dynamic=imp.is_dynamic,
            )
            for imp in pdata.raw_imports
        ],
        symbols=list(pdata.symbols),
        parser_used=pdata.parser_used,
        secret_warnings=list(secret_warnings),
    )


def run_repository_analysis(
    request: ScanRequest,
    on_progress: ProgressCallback | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    cache: PersistentPerformanceCache | None = None,
    on_perf_progress: PerfProgressCallback | None = None,
) -> AnalysisResult:
    """Execute end-to-end static architectural analysis on a local directory, GitHub URL, or demo dataset."""
    start_monotonic = time.monotonic()

    def notify(status: ScanStatus, msg: str, pct: float, disc: int = 0, proc: int = 0) -> None:
        if on_progress:
            # Progress callbacks must never report a terminal status prematurely before results are stored
            safe_status = (
                ScanStatus.EVALUATING_RULES
                if status in (ScanStatus.COMPLETED, ScanStatus.FAILED, ScanStatus.CANCELLED)
                else status
            )
            safe_pct = min(99.0, max(0.0, pct))
            on_progress(safe_status, msg, safe_pct, disc, proc)

    def notify_perf(info: dict[str, Any]) -> None:
        if on_perf_progress:
            info["elapsed_ms"] = max(1, int((time.monotonic() - start_monotonic) * 1000))
            on_perf_progress(info)

    if request.source_type == SourceType.DEMO or request.target.strip().lower() == "demo":
        notify(ScanStatus.EVALUATING_RULES, "Loading labeled Demo Repository dataset...", 95.0, 7, 7)
        return build_labeled_demo_analysis()

    mode_req = AnalysisMode(getattr(request, "analysis_mode", "auto"))
    use_cache = bool(getattr(request, "use_cache", True))
    workers = getattr(request, "workers", None)
    active_cache = cache if cache is not None else (get_performance_cache() if use_cache else None)

    if request.source_type == SourceType.GITHUB:
        notify(ScanStatus.CLONING, f"Validating and cloning GitHub repository {request.target}...", 8.0, 0, 0)
        with clone_github_repo_safely(
            request.target,
            branch=request.branch,
            timeout_seconds=min(request.limits.timeout_seconds, 60.0),
            is_cancelled=is_cancelled,
        ) as (cloned_path, repo_display_name, canonical_url):
            return _analyze_directory_internal(
                root_path=cloned_path,
                repo_name=repo_display_name,
                source_type=SourceType.GITHUB,
                target_display=canonical_url,
                limits=request.limits,
                start_monotonic=start_monotonic,
                notify=notify,
                is_cancelled=is_cancelled,
                analysis_mode=mode_req,
                use_cache=use_cache,
                workers=workers,
                cache=active_cache,
                notify_perf=notify_perf,
            )

    resolved_root = validate_local_directory(request.target)
    repo_name = resolved_root.name or str(resolved_root)
    return _analyze_directory_internal(
        root_path=resolved_root,
        repo_name=repo_name,
        source_type=SourceType.LOCAL,
        target_display=str(resolved_root),
        limits=request.limits,
        start_monotonic=start_monotonic,
        notify=notify,
        is_cancelled=is_cancelled,
        analysis_mode=mode_req,
        use_cache=use_cache,
        workers=workers,
        cache=active_cache,
        notify_perf=notify_perf,
    )


def _check_abort(
    start_monotonic: float,
    limits: ScanLimits,
    is_cancelled: Callable[[], bool] | None,
) -> None:
    if is_cancelled and is_cancelled():
        raise ScanCancelledError("Analysis cancelled by user request.")
    elapsed = time.monotonic() - start_monotonic
    if elapsed > limits.timeout_seconds:
        raise ScanTimeoutError(
            f"Analysis exceeded configured timeout limit of {limits.timeout_seconds:.1f}s."
        )


def _decode_source_bytes(raw_bytes: bytes) -> tuple[str | None, str]:
    """
    Decode source file bytes supporting UTF-8, UTF-8-BOM, and UTF-16 (LE/BE) BOMs,
    while rejecting true binary files containing null bytes.

    Returns:
        (decoded_text_or_none_if_binary, encoding_used)
    """
    if not raw_bytes:
        return ("", "utf-8")

    # Check UTF-16 BOMs before checking for null bytes (UTF-16 ASCII chars contain 0x00)
    if raw_bytes.startswith(b"\xff\xfe") or raw_bytes.startswith(b"\xfe\xff"):
        try:
            return (raw_bytes.decode("utf-16"), "utf-16")
        except UnicodeDecodeError:
            return (None, "binary")

    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        if b"\x00" in raw_bytes[:4096]:
            return (None, "binary")
        return (raw_bytes[3:].decode("utf-8", errors="replace"), "utf-8-sig")

    if b"\x00" in raw_bytes[:4096]:
        return (None, "binary")

    return (raw_bytes.decode("utf-8", errors="replace"), "utf-8")


def _analyze_directory_internal(
    root_path: Path,
    repo_name: str,
    source_type: SourceType,
    target_display: str,
    limits: ScanLimits,
    start_monotonic: float,
    notify: Callable[[ScanStatus, str, float, int, int], None],
    is_cancelled: Callable[[], bool] | None,
    analysis_mode: AnalysisMode = AnalysisMode.AUTO,
    use_cache: bool = True,
    workers: int | None = None,
    cache: PersistentPerformanceCache | None = None,
    notify_perf: Callable[[dict[str, Any]], None] | None = None,
) -> AnalysisResult:
    phase_timings_ms: dict[str, float] = {}
    t_disc_start = time.perf_counter()
    notify(ScanStatus.DISCOVERING, f"Discovering files in {repo_name}...", 15.0, 0, 0)
    if notify_perf:
        notify_perf({"current_phase": "discovering", "analysis_mode": analysis_mode.value})

    discovered_files: list[tuple[Path, str, int]] = []
    skipped_items: list[SkippedItem] = []
    truncated = False
    truncation_reason: str | None = None
    cumulative_bytes = 0

    # Walk directory deterministically without following symlinks
    stack: list[Path] = [root_path]
    while stack:
        _check_abort(start_monotonic, limits, is_cancelled)
        current_dir = stack.pop()
        try:
            entries = sorted(os.scandir(current_dir), key=lambda e: e.name.lower())
        except OSError as exc:
            rel_err = current_dir.relative_to(root_path).as_posix() if current_dir != root_path else "."
            skipped_items.append(SkippedItem(path=rel_err, reason="permission_or_io_error", detail=str(exc)))
            continue

        subdirs_to_visit: list[Path] = []
        for entry in entries:
            _check_abort(start_monotonic, limits, is_cancelled)
            entry_path = Path(entry.path)
            try:
                rel_posix = entry_path.relative_to(root_path).as_posix()
            except ValueError:
                continue

            # Fast symlink check via DirEntry; full resolve check on directories to block NTFS junctions
            try:
                if entry.is_symlink():
                    skipped_items.append(
                        SkippedItem(
                            path=rel_posix,
                            reason="symlink_blocked",
                            detail="Symbolic links and external junctions are blocked for security.",
                        )
                    )
                    continue
                is_dir = entry.is_dir(follow_symlinks=False)
                if is_dir and not is_safe_subpath(root_path, entry_path):
                    skipped_items.append(
                        SkippedItem(
                            path=rel_posix,
                            reason="symlink_blocked",
                            detail="Directory junction outside repository root blocked.",
                        )
                    )
                    continue
            except OSError:
                continue

            if is_dir:
                if (
                    entry.name in IGNORED_DIRS
                    or entry.name.endswith(".egg-info")
                    or (entry.name.startswith(".") and entry.name not in {".github"})
                ):
                    continue
                subdirs_to_visit.append(entry_path)
            elif entry.is_file(follow_symlinks=False):
                if entry.name.lower() in IGNORED_LOCKFILES:
                    skipped_items.append(
                        SkippedItem(
                            path=rel_posix,
                            reason="lockfile_skipped",
                            detail=f"Skipped generated dependency lockfile '{entry.name}'.",
                        )
                    )
                    continue
                ext = entry_path.suffix.lower()
                if ext in BINARY_EXTENSIONS:
                    skipped_items.append(
                        SkippedItem(
                            path=rel_posix,
                            reason="binary_file",
                            detail=f"Skipped binary/media extension '{ext}'.",
                        )
                    )
                    continue

                try:
                    fsize = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue

                if fsize > limits.max_file_size_bytes:
                    skipped_items.append(
                        SkippedItem(
                            path=rel_posix,
                            reason="file_size_limit",
                            detail=f"File size ({fsize:,} B) exceeds max_file_size_bytes ({limits.max_file_size_bytes:,} B).",
                        )
                    )
                    continue

                if len(discovered_files) >= limits.max_files:
                    truncated = True
                    truncation_reason = f"Reached max_files limit ({limits.max_files:,} files)."
                    break

                if cumulative_bytes + fsize > limits.max_total_size_bytes:
                    truncated = True
                    truncation_reason = f"Reached max_total_size_bytes limit ({limits.max_total_size_bytes:,} B)."
                    break

                cumulative_bytes += fsize
                discovered_files.append((entry_path, rel_posix, fsize))

        if truncated:
            break

        for d in reversed(subdirs_to_visit):
            stack.append(d)

    phase_timings_ms["discovery"] = round((time.perf_counter() - t_disc_start) * 1000.0, 2)
    total_discovered = len(discovered_files)
    notify(
        ScanStatus.PARSING,
        f"Reading and fingerprinting {total_discovered} files...",
        24.0,
        total_discovered,
        0,
    )

    # Phase 2: Parallel File Read, Decode & SHA-256 Content Hashing
    t_io_start = time.perf_counter()
    try:
        read_results, io_workers_used = read_and_hash_files_parallel(
            discovered_files=discovered_files,
            max_file_size_bytes=limits.max_file_size_bytes,
            requested_workers=workers,
            is_cancelled=is_cancelled,
        )
    except InterruptedError as exc:
        raise ScanCancelledError(str(exc)) from exc
    _check_abort(start_monotonic, limits, is_cancelled)

    valid_files_meta: list[tuple[Path, str, int, str, str, str]] = []  # (abs, rel_id, fsize, content, enc, sha256)
    file_fingerprints: dict[str, FileFingerprint] = {}
    all_file_ids: set[str] = set()
    tsconfig_aliases: dict[str, list[str]] = {}
    go_modules: dict[str, str] = {}

    for (abs_path, rel_id, fsize), (_, decoded_content, enc, content_sha, _, read_err) in zip(
        discovered_files, read_results, strict=True
    ):
        if read_err is not None:
            skipped_items.append(SkippedItem(path=rel_id, reason="read_error", detail=read_err))
            continue
        if decoded_content is None:
            skipped_items.append(
                SkippedItem(path=rel_id, reason="binary_file", detail="Detected binary null bytes in file header.")
            )
            continue

        fname = abs_path.name
        lower_fname = fname.lower()
        parent_dir = str(Path(rel_id).parent.as_posix())
        if parent_dir == ".":
            parent_dir = ""

        if lower_fname in ("tsconfig.json", "jsconfig.json", "tsconfig.base.json"):
            extracted_aliases = parse_tsconfig_aliases(parent_dir, decoded_content)
            for k, v in extracted_aliases.items():
                tsconfig_aliases.setdefault(k, []).extend(x for x in v if x not in tsconfig_aliases.get(k, []))
        elif lower_fname == "go.mod":
            go_mod_info = parse_go_mod_module(parent_dir, decoded_content)
            if go_mod_info:
                go_modules[go_mod_info[0]] = go_mod_info[1]

        is_sens = lower_fname in SENSITIVE_FILENAMES
        all_file_ids.add(rel_id)
        valid_files_meta.append((abs_path, rel_id, fsize, decoded_content, enc, content_sha))
        file_fingerprints[rel_id] = FileFingerprint(
            rel_path=rel_id,
            content_sha256=content_sha,
            size_bytes=fsize,
            encoding=enc,
            is_sensitive=is_sens,
        )

    phase_timings_ms["io_and_hash"] = round((time.perf_counter() - t_io_start) * 1000.0, 2)

    # Phase 3: Snapshot Identity, Exact Warm Hit Check, and Execution Plan
    t_plan_start = time.perf_counter()
    parser_fp = get_parser_and_grammar_fingerprint()
    limits_fp = compute_limits_fingerprint(limits)
    workspace_config_hashes = collect_workspace_config_hashes(root_path)
    resolver_fp = compute_resolver_config_fingerprint(
        tsconfig_aliases,
        go_modules,
        workspace_config_hashes=workspace_config_hashes,
    )
    repo_identity = compute_repo_identity(root_path, source_type.value, target_display)
    git_head_sha, git_state_fp = _fast_git_state(root_path)
    snapshot_identity = compute_manifest_snapshot_identity(
        repo_identity=repo_identity,
        git_commit_sha=git_head_sha,
        file_fingerprints=file_fingerprints,
        limits_fp=limits_fp,
        resolver_fp=resolver_fp,
        git_state_fp=git_state_fp,
    )
    snapshot_cache_key = compute_snapshot_cache_key(
        repo_identity=repo_identity,
        snapshot_identity=snapshot_identity,
        limits_fp=limits_fp,
        parser_fp=parser_fp,
        resolver_fp=resolver_fp,
    )

    exact_manifest: SnapshotManifest | None = None
    exact_result: AnalysisResult | None = None
    exact_corrupted = False
    previous_manifest: SnapshotManifest | None = None
    prior_corrupted = False

    if use_cache and cache is not None and source_type == SourceType.LOCAL and analysis_mode != AnalysisMode.FULL:
        exact_manifest, exact_result, exact_corrupted = cache.get_exact_snapshot(snapshot_cache_key)
        if exact_result is None:
            previous_manifest, _, prior_corrupted = cache.get_latest_repo_snapshot(repo_identity, limits_fp)

    plan = decide_execution_plan(
        mode_requested=analysis_mode,
        use_cache=use_cache and cache is not None,
        source_type_value=source_type.value,
        exact_snapshot_hit=exact_result is not None,
        previous_manifest=previous_manifest,
        current_files=file_fingerprints,
        limits_fp=limits_fp,
        prior_cache_corrupted=exact_corrupted or prior_corrupted,
        resolver_fp=resolver_fp,
    )
    phase_timings_ms["plan_and_lookup"] = round((time.perf_counter() - t_plan_start) * 1000.0, 2)

    workers_requested_eff = resolve_worker_count(workers, len(valid_files_meta))

    # Fast path: Exact content-verified warm snapshot hit!
    if plan.mode_executed == "warm_snapshot" and exact_result is not None and exact_manifest is not None:
        duration_ms = max(1, int((time.monotonic() - start_monotonic) * 1000))
        warm_perf = PerformanceMetrics(
            analysis_mode_requested=analysis_mode.value,
            analysis_mode_executed="warm_snapshot",
            cache_status=CacheStatus.HIT.value,
            fallback_reason=None,
            fallback_detail=None,
            snapshot_identity=snapshot_identity,
            previous_snapshot_identity=exact_manifest.snapshot_identity,
            total_files=exact_result.total_files,
            reused_files=exact_result.total_files,
            reparsed_files=0,
            added_files=0,
            modified_files=0,
            deleted_files=0,
            renamed_files=0,
            affected_closure_files=0,
            cache_hits=exact_result.total_files,
            cache_misses=0,
            cache_hit_ratio=1.0,
            workers_requested=workers_requested_eff,
            workers_used=io_workers_used,
            parallel_mode="thread_pool" if io_workers_used > 1 else "sequential",
            phase_timings_ms=phase_timings_ms,
            peak_memory_mb=get_current_peak_memory_mb(),
        )
        if notify_perf:
            notify_perf(
                {
                    "current_phase": "warm_snapshot_hit",
                    "reused_files": exact_result.total_files,
                    "reparsed_files": 0,
                    "cache_status": CacheStatus.HIT.value,
                    "workers_used": io_workers_used,
                    "analysis_mode": "warm_snapshot",
                }
            )
        notify(
            ScanStatus.EVALUATING_RULES,
            f"Loaded verified warm snapshot ({exact_result.total_files} files reused from cache)...",
            98.0,
            exact_result.total_files,
            exact_result.total_files,
        )
        return exact_result.model_copy(
            update={
                "analysis_id": str(uuid.uuid4()),
                "analyzed_at": datetime.now(UTC),
                "duration_ms": duration_ms,
                "performance": warm_perf,
            }
        )

    # Phase 4: Layer-1 Content-Addressable File Parse Cache Lookup + Bounded Parallel Parsing
    t_parse_start = time.perf_counter()
    artifact_keys_by_rel: dict[str, str] = {}
    for abs_path, rel_id, _fsize, _content, _enc, content_sha in valid_files_meta:
        fname = abs_path.name
        ext = abs_path.suffix.lower()
        is_sens = fname.lower() in SENSITIVE_FILENAMES
        is_test = "test" in rel_id.lower()
        artifact_keys_by_rel[rel_id] = compute_file_artifact_key(
            content_sha256=content_sha,
            filename=fname,
            extension=ext,
            is_sensitive=is_sens,
            is_test_path=is_test,
            parser_fp=parser_fp,
        )

    cached_artifacts_by_key: dict[str, CachedFileArtifact] = {}
    corrupted_file_artifacts = 0
    if plan.reuse_file_cache and cache is not None and artifact_keys_by_rel:
        cached_artifacts_by_key, corrupted_file_artifacts = cache.get_file_artifacts_many(
            artifact_keys_by_rel.values()
        )

    parsed_map: dict[str, ParsedFileData] = {}
    secret_warnings_map: dict[str, list[str]] = {}
    items_to_parse: list[tuple[str, str, str, str]] = []
    reused_count = 0

    for abs_path, rel_id, _fsize, content, _enc, _sha in valid_files_meta:
        akey = artifact_keys_by_rel[rel_id]
        cached_art = cached_artifacts_by_key.get(akey)
        if cached_art is not None:
            parsed_map[rel_id] = _artifact_to_parsed_data(cached_art)
            secret_warnings_map[rel_id] = list(cached_art.secret_warnings)
            reused_count += 1
        else:
            items_to_parse.append((rel_id, abs_path.name, abs_path.suffix.lower(), content))

    reparsed_count = len(items_to_parse)
    notify(
        ScanStatus.PARSING,
        f"Parsing {reparsed_count} file(s) ({reused_count} reused from cache)...",
        32.0,
        len(valid_files_meta),
        reused_count,
    )
    if notify_perf:
        notify_perf(
            {
                "current_phase": "parsing",
                "reused_files": reused_count,
                "reparsed_files": reparsed_count,
                "cache_status": (
                    CacheStatus.BYPASSED.value
                    if not use_cache
                    else CacheStatus.RECOVERED.value
                    if (exact_corrupted or prior_corrupted or corrupted_file_artifacts > 0)
                    else CacheStatus.PARTIAL.value
                    if reused_count > 0
                    else CacheStatus.MISS.value
                ),
                "analysis_mode": plan.mode_executed,
            }
        )

    def _on_parse_progress(done_cnt: int) -> None:
        total_v = max(1, len(valid_files_meta))
        processed_now = reused_count + done_cnt
        pct = 32.0 + (processed_now / total_v) * 33.0
        notify(
            ScanStatus.PARSING,
            f"Parsed {done_cnt}/{reparsed_count} modified/uncached files ({reused_count} cached)...",
            round(pct, 1),
            total_v,
            processed_now,
        )

    try:
        freshly_parsed, parse_workers_used, parallel_mode = parse_files_bounded(
            items_to_parse=items_to_parse,
            requested_workers=workers,
            is_cancelled=is_cancelled,
            on_batch_done=_on_parse_progress,
        )
    except InterruptedError as exc:
        raise ScanCancelledError(str(exc)) from exc
    _check_abort(start_monotonic, limits, is_cancelled)

    new_artifacts_to_store: dict[str, CachedFileArtifact] = {}
    sha_by_rel = {rel_id: sha for _, rel_id, _, _, _, sha in valid_files_meta}
    for rel_id, (pdata, swarns) in freshly_parsed.items():
        parsed_map[rel_id] = pdata
        secret_warnings_map[rel_id] = swarns
        if use_cache and cache is not None:
            new_artifacts_to_store[artifact_keys_by_rel[rel_id]] = _parsed_data_to_artifact(
                content_sha256=sha_by_rel[rel_id],
                pdata=pdata,
                secret_warnings=swarns,
            )

    if new_artifacts_to_store and use_cache and cache is not None:
        cache.put_file_artifacts_many(new_artifacts_to_store)

    file_nodes: list[FileNode] = []
    for abs_path, rel_id, fsize, _content, _enc, _sha in valid_files_meta:
        fname = abs_path.name
        ext = abs_path.suffix.lower()
        parent_dir = str(Path(rel_id).parent.as_posix())
        if parent_dir == ".":
            parent_dir = ""
        pdata = parsed_map[rel_id]
        file_nodes.append(
            FileNode(
                id=rel_id,
                name=fname,
                directory=parent_dir,
                extension=ext,
                language=pdata.language,
                support_level=pdata.support_level,
                size_bytes=fsize,
                lines_total=pdata.lines_total,
                lines_code=pdata.lines_code,
                lines_comment=pdata.lines_comment,
                lines_blank=pdata.lines_blank,
                symbols=pdata.symbols,
                secret_warnings=secret_warnings_map.get(rel_id, []),
            )
        )

    phase_timings_ms["parse_and_cache"] = round((time.perf_counter() - t_parse_start) * 1000.0, 2)

    _check_abort(start_monotonic, limits, is_cancelled)
    t_graph_start = time.perf_counter()
    notify(
        ScanStatus.BUILDING_GRAPH,
        "Resolving module imports and computing Tarjan SCC dependency graph...",
        70.0,
        len(file_nodes),
        len(file_nodes),
    )

    resolver = ImportResolver(
        all_file_ids=all_file_ids,
        tsconfig_aliases=tsconfig_aliases,
        go_modules=go_modules,
    )
    raw_edges: list[tuple[str, str, list[str], int]] = []
    unresolved_internal_count = 0
    dynamic_imports_count = 0
    files_with_unresolved_internal: list[str] = []

    for fnode in file_nodes:
        pdata = parsed_map[fnode.id]
        if not pdata.raw_imports:
            continue
        resolved_pairs, ext_pkgs, unres_list = resolver.resolve_for_file(
            source_file_id=fnode.id,
            language=fnode.language,
            raw_imports=pdata.raw_imports,
        )
        fnode.imports_external = ext_pkgs
        fnode.unresolved_imports = unres_list
        has_unres_internal = False
        for u in unres_list:
            if u.reason == "dynamic_import":
                dynamic_imports_count += 1
            else:
                unresolved_internal_count += 1
                has_unres_internal = True
        if has_unres_internal:
            files_with_unresolved_internal.append(fnode.id)

        for target_id, raw_imp in resolved_pairs:
            raw_edges.append((fnode.id, target_id, raw_imp.imported_names, raw_imp.line))

    edges, cycles, graph_metrics = build_dependency_graph(file_nodes, raw_edges)
    phase_timings_ms["resolve_and_graph"] = round((time.perf_counter() - t_graph_start) * 1000.0, 2)

    _check_abort(start_monotonic, limits, is_cancelled)
    t_git_start = time.perf_counter()
    notify(
        ScanStatus.ANALYZING_GIT,
        "Inspecting Git commit history and file churn hotspots...",
        82.0,
        len(file_nodes),
        len(file_nodes),
    )
    git_insights = analyze_git_history(
        repo_root=root_path,
        files=file_nodes,
        timeout_seconds=min(15.0, limits.timeout_seconds * 0.3),
    )
    phase_timings_ms["git_insights"] = round((time.perf_counter() - t_git_start) * 1000.0, 2)

    _check_abort(start_monotonic, limits, is_cancelled)
    t_rules_start = time.perf_counter()
    notify(
        ScanStatus.EVALUATING_RULES,
        "Evaluating rule-based Architecture Health Report...",
        92.0,
        len(file_nodes),
        len(file_nodes),
    )
    health_report = evaluate_architecture_health(file_nodes, edges, cycles, graph_metrics)
    phase_timings_ms["health_rules"] = round((time.perf_counter() - t_rules_start) * 1000.0, 2)

    lang_agg: dict[str, dict[str, int | LanguageSupportLevel]] = defaultdict(
        lambda: {
            "support_level": LanguageSupportLevel.UNSUPPORTED,
            "file_count": 0,
            "lines_code": 0,
            "lines_total": 0,
            "size_bytes": 0,
        }
    )
    total_loc = sum(f.lines_code for f in file_nodes)
    total_lines_all = sum(f.lines_total for f in file_nodes)
    total_size = sum(f.size_bytes for f in file_nodes)

    supported_langs: set[str] = set()
    partial_static_langs: set[str] = set()
    partial_static_files_count = 0
    unsupported_langs: set[str] = set()
    unsupported_files_count = 0

    for f in file_nodes:
        item = lang_agg[f.language]
        item["support_level"] = f.support_level
        item["file_count"] = int(item["file_count"]) + 1
        item["lines_code"] = int(item["lines_code"]) + f.lines_code
        item["lines_total"] = int(item["lines_total"]) + f.lines_total
        item["size_bytes"] = int(item["size_bytes"]) + f.size_bytes

        if f.support_level == LanguageSupportLevel.UNSUPPORTED:
            unsupported_langs.add(f.language)
            unsupported_files_count += 1
        elif f.support_level == LanguageSupportLevel.PARTIAL_STATIC:
            partial_static_langs.add(f.language)
            partial_static_files_count += 1
        else:
            supported_langs.add(f.language)

    languages_list: list[LanguageBreakdownItem] = []
    for lang_name, stats in sorted(
        lang_agg.items(),
        key=lambda kv: (-int(kv[1]["lines_code"]), kv[0]),
    ):
        loc_val = int(stats["lines_code"])
        pct_val = round((loc_val / total_loc) * 100.0, 1) if total_loc > 0 else 0.0
        languages_list.append(
            LanguageBreakdownItem(
                language=lang_name,
                support_level=stats["support_level"],  # type: ignore[arg-type]
                file_count=int(stats["file_count"]),
                lines_code=loc_val,
                lines_total=int(stats["lines_total"]),
                size_bytes=int(stats["size_bytes"]),
                percentage_of_code=pct_val,
            )
        )

    total_files_count = len(file_nodes)
    full_ast_files_count = sum(1 for f in file_nodes if f.support_level == LanguageSupportLevel.FULL_AST)
    full_ast_loc_count = sum(f.lines_code for f in file_nodes if f.support_level == LanguageSupportLevel.FULL_AST)
    partial_static_loc_count = sum(
        f.lines_code for f in file_nodes if f.support_level == LanguageSupportLevel.PARTIAL_STATIC
    )
    unsupported_loc_count = sum(
        f.lines_code for f in file_nodes if f.support_level == LanguageSupportLevel.UNSUPPORTED
    )

    transparency = TransparencyReport(
        supported_languages_detected=sorted(supported_langs),
        partial_static_languages_detected=sorted(partial_static_langs),
        partial_static_files_count=partial_static_files_count,
        unsupported_languages_detected=sorted(unsupported_langs),
        unsupported_files_count=unsupported_files_count,
        ast_file_coverage_pct=round(full_ast_files_count / total_files_count * 100.0, 1)
        if total_files_count > 0
        else 0.0,
        ast_loc_coverage_pct=round(full_ast_loc_count / total_loc * 100.0, 1) if total_loc > 0 else 0.0,
        partial_static_file_coverage_pct=round(partial_static_files_count / total_files_count * 100.0, 1)
        if total_files_count > 0
        else 0.0,
        partial_static_loc_coverage_pct=round(partial_static_loc_count / total_loc * 100.0, 1)
        if total_loc > 0
        else 0.0,
        unsupported_file_coverage_pct=round(unsupported_files_count / total_files_count * 100.0, 1)
        if total_files_count > 0
        else 0.0,
        unsupported_loc_coverage_pct=round(unsupported_loc_count / total_loc * 100.0, 1) if total_loc > 0 else 0.0,
        analysis_confidence=health_report.confidence,
        dependency_graph_evaluated=health_report.dependency_graph_evaluated,
        unresolved_internal_imports_count=unresolved_internal_count,
        dynamic_imports_count=dynamic_imports_count,
        skipped_files=skipped_items[:100],
        truncated_by_limits=truncated,
        truncation_reason=truncation_reason,
        parser_engine_info=get_parser_engine_summary(),
    )

    duration_ms = max(1, int((time.monotonic() - start_monotonic) * 1000))
    total_checked = reused_count + reparsed_count
    hit_ratio = round(reused_count / total_checked, 4) if total_checked > 0 else 0.0
    if not use_cache:
        final_cache_status = CacheStatus.BYPASSED.value
    elif exact_corrupted or prior_corrupted or corrupted_file_artifacts > 0:
        final_cache_status = CacheStatus.RECOVERED.value
    elif reused_count == total_checked and total_checked > 0:
        final_cache_status = CacheStatus.HIT.value
    elif reused_count > 0:
        final_cache_status = CacheStatus.PARTIAL.value
    else:
        final_cache_status = CacheStatus.MISS.value

    effective_workers = max(io_workers_used, parse_workers_used)
    effective_parallel_mode = (
        parallel_mode
        if parallel_mode == "process_pool"
        else ("thread_pool" if io_workers_used > 1 else "sequential")
    )

    delta_obj = plan.delta
    perf_metrics = PerformanceMetrics(
        analysis_mode_requested=analysis_mode.value,
        analysis_mode_executed=plan.mode_executed,
        cache_status=final_cache_status,
        fallback_reason=(
            plan.fallback_reason.value if plan.fallback_reason != FallbackReason.NONE else None
        ),
        fallback_detail=plan.fallback_detail,
        snapshot_identity=snapshot_identity,
        previous_snapshot_identity=previous_manifest.snapshot_identity if previous_manifest else None,
        total_files=len(file_nodes),
        reused_files=reused_count,
        reparsed_files=reparsed_count,
        added_files=len(delta_obj.added) if delta_obj else 0,
        modified_files=len(delta_obj.modified) if delta_obj else 0,
        deleted_files=len(delta_obj.deleted) if delta_obj else 0,
        renamed_files=len(delta_obj.renamed) if delta_obj else 0,
        affected_closure_files=len(delta_obj.affected_closure) if delta_obj else 0,
        cache_hits=reused_count,
        cache_misses=reparsed_count,
        cache_hit_ratio=hit_ratio,
        workers_requested=workers_requested_eff,
        workers_used=effective_workers,
        parallel_mode=effective_parallel_mode,
        phase_timings_ms=phase_timings_ms,
        peak_memory_mb=get_current_peak_memory_mb(),
    )

    if notify_perf:
        notify_perf(
            {
                "current_phase": "finalizing",
                "reused_files": reused_count,
                "reparsed_files": reparsed_count,
                "cache_status": final_cache_status,
                "workers_used": effective_workers,
                "analysis_mode": plan.mode_executed,
            }
        )

    notify(
        ScanStatus.EVALUATING_RULES,
        "Finalizing architecture intelligence report...",
        98.0,
        len(file_nodes),
        len(file_nodes),
    )

    result = AnalysisResult(
        analysis_id=str(uuid.uuid4()),
        repo_name=repo_name,
        source_type=source_type,
        target_display=target_display,
        is_demo=False,
        analyzed_at=datetime.now(UTC),
        duration_ms=duration_ms,
        total_files=len(file_nodes),
        total_lines_code=total_loc,
        total_lines_all=total_lines_all,
        total_size_bytes=total_size,
        languages=languages_list,
        files=file_nodes,
        edges=edges,
        cycles=cycles,
        graph_metrics=graph_metrics,
        health_report=health_report,
        git_insights=git_insights,
        transparency=transparency,
        performance=perf_metrics,
    )

    # Phase 6: Atomic Layer-2 Snapshot Publication (only on non-cancelled complete local analysis)
    if use_cache and cache is not None and source_type == SourceType.LOCAL:
        _check_abort(start_monotonic, limits, is_cancelled)
        rev_deps: dict[str, list[str]] = defaultdict(list)
        for edge in edges:
            rev_deps[edge.target].append(edge.source)
        manifest = SnapshotManifest(
            schema_version=CACHE_SCHEMA_VERSION,
            repo_identity=repo_identity,
            snapshot_identity=snapshot_identity,
            git_commit_sha=git_head_sha,
            limits_fingerprint=limits_fp,
            resolver_config_fingerprint=resolver_fp,
            tsconfig_aliases=tsconfig_aliases,
            go_modules=go_modules,
            files=file_fingerprints,
            reverse_deps={k: sorted(set(v)) for k, v in rev_deps.items()},
            files_with_unresolved_imports=sorted(set(files_with_unresolved_internal)),
        )
        cache.put_repo_snapshot(
            snapshot_key=snapshot_cache_key,
            repo_label=repo_name,
            manifest=manifest,
            result=result,
        )

    return result


def build_labeled_demo_analysis() -> AnalysisResult:
    """
    Construct an explicitly labeled Demo dataset (`is_demo=True`, `source_type=SourceType.DEMO`)
    showcasing a multi-language architecture with a realistic circular dependency and git churn.
    """
    demo_files: list[FileNode] = [
        FileNode(
            id="src/api/router.py",
            name="router.py",
            directory="src/api",
            extension=".py",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=4820,
            lines_total=145,
            lines_code=118,
            lines_comment=12,
            lines_blank=15,
            imports_external=["fastapi", "pydantic"],
            symbols=[
                SymbolItem(name="create_api_router", kind="function", line=18),
                SymbolItem(name="OrderEndpoint", kind="class", line=52),
            ],
            git_commits=19,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-05",
        ),
        FileNode(
            id="src/services/order_service.py",
            name="order_service.py",
            directory="src/services",
            extension=".py",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=18400,
            lines_total=540,
            lines_code=475,
            lines_comment=25,
            lines_blank=40,
            imports_external=["sqlalchemy", "structlog"],
            symbols=[
                SymbolItem(name="OrderService", kind="class", line=24),
                SymbolItem(name="reconcile_invoice", kind="function", line=310),
            ],
            git_commits=34,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-06",
        ),
        FileNode(
            id="src/services/payment_gateway.py",
            name="payment_gateway.py",
            directory="src/services",
            extension=".py",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=9200,
            lines_total=260,
            lines_code=215,
            lines_comment=20,
            lines_blank=25,
            imports_external=["httpx"],
            unresolved_imports=[
                UnresolvedReference(
                    source_file="src/services/payment_gateway.py",
                    raw_import="import_module(provider_plugin_name)",
                    line=142,
                    reason="dynamic_import",
                )
            ],
            symbols=[
                SymbolItem(name="PaymentGateway", kind="class", line=19),
                SymbolItem(name="authorize_charge", kind="function", line=88),
            ],
            git_commits=27,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-04",
        ),
        FileNode(
            id="src/domain/models.py",
            name="models.py",
            directory="src/domain",
            extension=".py",
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=6100,
            lines_total=190,
            lines_code=160,
            lines_comment=10,
            lines_blank=20,
            imports_external=["pydantic"],
            symbols=[
                SymbolItem(name="Order", kind="class", line=14),
                SymbolItem(name="PaymentReceipt", kind="class", line=78),
            ],
            git_commits=14,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-01",
        ),
        FileNode(
            id="src/ui/CheckoutPanel.tsx",
            name="CheckoutPanel.tsx",
            directory="src/ui",
            extension=".tsx",
            language="TypeScript (TSX)",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=7300,
            lines_total=210,
            lines_code=180,
            lines_comment=10,
            lines_blank=20,
            imports_external=["react"],
            symbols=[SymbolItem(name="CheckoutPanel", kind="function", line=22)],
            git_commits=12,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-05",
        ),
        FileNode(
            id="src/ui/apiClient.ts",
            name="apiClient.ts",
            directory="src/ui",
            extension=".ts",
            language="TypeScript",
            support_level=LanguageSupportLevel.FULL_AST,
            size_bytes=3400,
            lines_total=98,
            lines_code=82,
            lines_comment=6,
            lines_blank=10,
            imports_external=[],
            symbols=[SymbolItem(name="submitOrder", kind="function", line=15)],
            git_commits=8,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-11-02",
        ),
        FileNode(
            id="scripts/legacy_migration.rb",
            name="legacy_migration.rb",
            directory="scripts",
            extension=".rb",
            language="Ruby",
            support_level=LanguageSupportLevel.UNSUPPORTED,
            size_bytes=1950,
            lines_total=64,
            lines_code=50,
            lines_comment=6,
            lines_blank=8,
            git_commits=2,
            git_last_author="Cihan Akalın",
            git_last_modified="2026-10-19",
        ),
    ]

    raw_edges = [
        ("src/api/router.py", "src/services/order_service.py", ["OrderService"], 10),
        ("src/api/router.py", "src/domain/models.py", ["Order"], 11),
        ("src/services/order_service.py", "src/services/payment_gateway.py", ["PaymentGateway"], 14),
        ("src/services/payment_gateway.py", "src/services/order_service.py", ["reconcile_invoice"], 18),
        ("src/services/order_service.py", "src/domain/models.py", ["Order", "PaymentReceipt"], 12),
        ("src/services/payment_gateway.py", "src/domain/models.py", ["PaymentReceipt"], 9),
        ("src/ui/CheckoutPanel.tsx", "src/ui/apiClient.ts", ["submitOrder"], 6),
    ]

    edges, cycles, graph_metrics = build_dependency_graph(demo_files, raw_edges)
    health_report = evaluate_architecture_health(demo_files, edges, cycles, graph_metrics)

    total_loc = sum(f.lines_code for f in demo_files)
    total_lines_all = sum(f.lines_total for f in demo_files)
    total_size = sum(f.size_bytes for f in demo_files)

    languages = [
        LanguageBreakdownItem(
            language="Python",
            support_level=LanguageSupportLevel.FULL_AST,
            file_count=4,
            lines_code=968,
            lines_total=1135,
            size_bytes=38520,
            percentage_of_code=round(968 / total_loc * 100, 1),
        ),
        LanguageBreakdownItem(
            language="TypeScript (TSX)",
            support_level=LanguageSupportLevel.FULL_AST,
            file_count=1,
            lines_code=180,
            lines_total=210,
            size_bytes=7300,
            percentage_of_code=round(180 / total_loc * 100, 1),
        ),
        LanguageBreakdownItem(
            language="TypeScript",
            support_level=LanguageSupportLevel.FULL_AST,
            file_count=1,
            lines_code=82,
            lines_total=98,
            size_bytes=3400,
            percentage_of_code=round(82 / total_loc * 100, 1),
        ),
        LanguageBreakdownItem(
            language="Ruby",
            support_level=LanguageSupportLevel.UNSUPPORTED,
            file_count=1,
            lines_code=50,
            lines_total=64,
            size_bytes=1950,
            percentage_of_code=round(50 / total_loc * 100, 1),
        ),
    ]

    git_insights = GitInsights(
        is_git_repo=True,
        default_branch="main",
        commit_sha="a84f29c0123456789abcdef0123456789abcdef0",
        is_dirty=False,
        dirty_files_count=0,
        verification_status="SYNTHETIC_DEMO",
        snapshot_identity="demo:v0.5.0",
        source_type="demo",
        total_commits_scanned=42,
        unique_contributors=3,
        first_commit_date="2026-09-12",
        latest_commit_date="2026-11-06",
        recent_commits=[
            GitCommitSummary(
                sha="a84f29c",
                author="Cihan Akalın",
                date="2026-11-06",
                subject="feat(orders): add idempotent invoice reconciliation hook",
            ),
            GitCommitSummary(
                sha="71e0b12",
                author="Cihan Akalın",
                date="2026-11-05",
                subject="fix(gateway): handle retry timeout on payment authorization",
            ),
        ],
        hotspots=[
            GitHotspot(
                path="src/services/order_service.py",
                commits=34,
                authors_count=2,
                lines_code=475,
                churn_risk_score=91.0,
            ),
            GitHotspot(
                path="src/services/payment_gateway.py",
                commits=27,
                authors_count=2,
                lines_code=215,
                churn_risk_score=63.0,
            ),
        ],
        bus_factor_estimate=1,
        note="Explicitly labeled Demo Mode dataset. Select a local folder or GitHub URL above to run live analysis.",
    )

    transparency = TransparencyReport(
        supported_languages_detected=["Python", "TypeScript", "TypeScript (TSX)"],
        unsupported_languages_detected=["Ruby"],
        unsupported_files_count=1,
        ast_file_coverage_pct=health_report.ast_file_coverage_pct,
        ast_loc_coverage_pct=health_report.ast_loc_coverage_pct,
        partial_static_file_coverage_pct=0.0,
        partial_static_loc_coverage_pct=0.0,
        unsupported_file_coverage_pct=round(1 / len(demo_files) * 100.0, 1),
        unsupported_loc_coverage_pct=round(50 / total_loc * 100.0, 1),
        analysis_confidence=health_report.confidence,
        dependency_graph_evaluated=health_report.dependency_graph_evaluated,
        unresolved_internal_imports_count=0,
        dynamic_imports_count=1,
        skipped_files=[],
        truncated_by_limits=False,
        parser_engine_info=get_parser_engine_summary(),
    )

    return AnalysisResult(
        analysis_id="demo-showcase-001",
        repo_name="acme-commerce-platform (DEMO MODE)",
        source_type=SourceType.DEMO,
        target_display="demo://acme-commerce-platform",
        is_demo=True,
        analyzed_at=datetime.now(UTC),
        duration_ms=18,
        total_files=len(demo_files),
        total_lines_code=total_loc,
        total_lines_all=total_lines_all,
        total_size_bytes=total_size,
        languages=languages,
        files=demo_files,
        edges=edges,
        cycles=cycles,
        graph_metrics=graph_metrics,
        health_report=health_report,
        git_insights=git_insights,
        transparency=transparency,
    )
