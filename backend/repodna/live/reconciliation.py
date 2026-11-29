"""Authoritative content-verified workspace reconciliation reusing v0.8.0 snapshot identity."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from repodna.core.analyzer import (
    BINARY_EXTENSIONS,
    IGNORED_DIRS,
    IGNORED_LOCKFILES,
    _fast_git_state,
)
from repodna.parsers.resolver import parse_go_mod_module, parse_tsconfig_aliases
from repodna.performance.identity import (
    collect_workspace_config_hashes,
    compute_limits_fingerprint,
    compute_manifest_snapshot_identity,
    compute_repo_identity,
    compute_resolver_config_fingerprint,
)
from repodna.performance.models import FileFingerprint
from repodna.performance.parallel import read_and_hash_files_parallel
from repodna.schemas.models import ScanLimits, SourceType
from repodna.security.validators import SENSITIVE_FILENAMES, is_safe_subpath


@dataclass(frozen=True)
class ReconciliationResult:
    """Authoritative filesystem & Git state fingerprint computed without trusting mtime alone."""

    workspace_accessible: bool
    snapshot_identity: str | None
    repo_identity: str | None
    git_commit_sha: str | None
    git_state_fp: str
    resolver_fp: str
    file_count: int
    file_hashes: dict[str, str]
    changed_since_previous: bool
    duration_ms: float
    error_detail: str | None = None


class ReconciliationEngine:
    """
    Computes authoritative SHA-256 content manifests, workspace configuration fingerprints,
    and Git revision/branch/working-tree status using v0.8.0 identity primitives.

    Guarantees detection of:
    - Same-mtime / same-size file edits
    - Missed filesystem watcher events or OS queue overflows
    - Edits made while a session was PAUSED
    - Git branch switches, commits, detached HEAD, and worktree state changes
    - Ignore rules (.gitignore, .repodnaignore) and resolver config (tsconfig, pyproject, etc.) changes
    """

    def __init__(
        self,
        root_path: Path,
        limits: ScanLimits,
        workers: int | None = None,
    ) -> None:
        self.root_resolved = root_path.resolve(strict=False)
        self.limits = limits
        self.workers = workers

    def reconcile(
        self,
        *,
        previous_snapshot_identity: str | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ReconciliationResult:
        t0 = time.perf_counter()
        if not self.root_resolved.exists() or not self.root_resolved.is_dir():
            return ReconciliationResult(
                workspace_accessible=False,
                snapshot_identity=None,
                repo_identity=None,
                git_commit_sha=None,
                git_state_fp="inaccessible",
                resolver_fp="",
                file_count=0,
                file_hashes={},
                changed_since_previous=True,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail=f"Workspace root is no longer accessible: {self.root_resolved}",
            )

        try:
            discovered_files: list[tuple[Path, str, int]] = []
            cumulative_bytes = 0
            truncated = False

            stack: list[Path] = [self.root_resolved]
            while stack:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Reconciliation cancelled.")
                current_dir = stack.pop()
                try:
                    entries = sorted(os.scandir(current_dir), key=lambda e: e.name.lower())
                except OSError:
                    continue

                subdirs: list[Path] = []
                for entry in entries:
                    entry_path = Path(entry.path)
                    try:
                        rel_posix = entry_path.relative_to(self.root_resolved).as_posix()
                    except ValueError:
                        continue

                    try:
                        if entry.is_symlink():
                            continue
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if is_dir and not is_safe_subpath(self.root_resolved, entry_path):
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
                        subdirs.append(entry_path)
                    elif entry.is_file(follow_symlinks=False):
                        if entry.name.lower() in IGNORED_LOCKFILES:
                            continue
                        if entry_path.suffix.lower() in BINARY_EXTENSIONS:
                            continue
                        try:
                            fsize = entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            continue
                        if fsize > self.limits.max_file_size_bytes:
                            continue
                        if len(discovered_files) >= self.limits.max_files:
                            truncated = True
                            break
                        if cumulative_bytes + fsize > self.limits.max_total_size_bytes:
                            truncated = True
                            break
                        cumulative_bytes += fsize
                        discovered_files.append((entry_path, rel_posix, fsize))

                if truncated:
                    break
                for d in reversed(subdirs):
                    stack.append(d)

            read_results, _ = read_and_hash_files_parallel(
                discovered_files=discovered_files,
                max_file_size_bytes=self.limits.max_file_size_bytes,
                requested_workers=self.workers,
                is_cancelled=is_cancelled,
            )

            file_fingerprints: dict[str, FileFingerprint] = {}
            file_hashes: dict[str, str] = {}
            tsconfig_aliases: dict[str, list[str]] = {}
            go_modules: dict[str, str] = {}

            for (abs_path, rel_id, fsize), (_, decoded, enc, content_sha, _, read_err) in zip(
                discovered_files, read_results, strict=True
            ):
                if read_err is not None or decoded is None:
                    continue
                lower_fname = abs_path.name.lower()
                parent_dir = str(Path(rel_id).parent.as_posix())
                if parent_dir == ".":
                    parent_dir = ""
                if lower_fname in ("tsconfig.json", "jsconfig.json", "tsconfig.base.json"):
                    extracted_aliases = parse_tsconfig_aliases(parent_dir, decoded)
                    for k, v in extracted_aliases.items():
                        tsconfig_aliases.setdefault(k, []).extend(
                            x for x in v if x not in tsconfig_aliases.get(k, [])
                        )
                elif lower_fname == "go.mod":
                    go_mod_info = parse_go_mod_module(parent_dir, decoded)
                    if go_mod_info:
                        go_modules[go_mod_info[0]] = go_mod_info[1]

                is_sens = lower_fname in SENSITIVE_FILENAMES
                file_fingerprints[rel_id] = FileFingerprint(
                    rel_path=rel_id,
                    content_sha256=content_sha,
                    size_bytes=fsize,
                    encoding=enc,
                    is_sensitive=is_sens,
                )
                file_hashes[rel_id] = content_sha

            limits_fp = compute_limits_fingerprint(self.limits)
            workspace_cfg_hashes = collect_workspace_config_hashes(self.root_resolved)
            resolver_fp = compute_resolver_config_fingerprint(
                tsconfig_aliases,
                go_modules,
                workspace_config_hashes=workspace_cfg_hashes,
            )
            repo_identity = compute_repo_identity(
                self.root_resolved,
                SourceType.LOCAL.value,
                str(self.root_resolved),
            )
            git_head_sha, git_state_fp = _fast_git_state(self.root_resolved)
            snapshot_identity = compute_manifest_snapshot_identity(
                repo_identity=repo_identity,
                git_commit_sha=git_head_sha,
                file_fingerprints=file_fingerprints,
                limits_fp=limits_fp,
                resolver_fp=resolver_fp,
                git_state_fp=git_state_fp,
            )

            changed = (
                previous_snapshot_identity is None
                or snapshot_identity != previous_snapshot_identity
            )
            return ReconciliationResult(
                workspace_accessible=True,
                snapshot_identity=snapshot_identity,
                repo_identity=repo_identity,
                git_commit_sha=git_head_sha,
                git_state_fp=git_state_fp,
                resolver_fp=resolver_fp,
                file_count=len(file_fingerprints),
                file_hashes=file_hashes,
                changed_since_previous=changed,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except InterruptedError:
            raise
        except Exception as exc:
            return ReconciliationResult(
                workspace_accessible=False,
                snapshot_identity=None,
                repo_identity=None,
                git_commit_sha=None,
                git_state_fp="error",
                resolver_fp="",
                file_count=0,
                file_hashes={},
                changed_since_previous=True,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail=str(exc),
            )
