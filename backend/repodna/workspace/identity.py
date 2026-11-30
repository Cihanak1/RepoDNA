"""Canonical repository identity and composite workspace snapshot vector helpers.

Guarantees:
- Repository ID is derived from canonical realpath (never directory basename or remote URL alone).
- Two sibling checkouts, forks, or Git worktrees of the same remote receive distinct repository IDs.
- Remote URLs have embedded userinfo/credentials stripped before storage.
- WorkspaceSnapshot explicitly models non-atomic vector consistency across repositories.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

from repodna.workspace.models import (
    RepositoryMembershipStatus,
    RepositorySnapshotRef,
    WorkspaceConsistencyStatus,
    WorkspaceSnapshot,
)

_URL_CREDS_RE = re.compile(r"(https?://)([^/@\s]+)@", re.IGNORECASE)


def normalize_canonical_path(path: Path | str) -> str:
    """Resolves symlinks/junctions to a canonical path string (case-normalized on Windows)."""
    resolved = os.path.realpath(str(path))
    if os.name == "nt":
        resolved = os.path.normcase(resolved)
    return resolved


def compute_canonical_repository_id(repo_path: Path | str) -> str:
    """Computes a stable, collision-resistant repository_id from canonical realpath."""
    canon = normalize_canonical_path(repo_path)
    digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]
    return f"repo_{digest}"


def sanitize_remote_url(raw_url: str | None) -> str | None:
    """Strips embedded credentials from Git remote URLs."""
    if not raw_url:
        return None
    cleaned = raw_url.strip()
    if not cleaned:
        return None
    return _URL_CREDS_RE.sub(r"\1[REDACTED]@", cleaned)


def detect_git_metadata(repo_path: Path) -> tuple[str | None, str | None, bool, bool]:
    """Reads read-only Git metadata (commit_sha, sanitized_remote, is_dirty, is_worktree).

    Never runs hooks, fetches remotes, or executes repository code.
    """
    if not repo_path.exists() or not repo_path.is_dir():
        return None, None, False, False

    def _run_git(args: list[str]) -> str | None:
        try:
            proc = subprocess.run(
                ["git", "-C", str(repo_path), *args],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.strip()
        except Exception:
            return None
        return None

    commit_sha = _run_git(["rev-parse", "HEAD"])
    if not commit_sha:
        return None, None, False, False

    remote_raw = _run_git(["config", "--get", "remote.origin.url"])
    remote_url = sanitize_remote_url(remote_raw)
    status_out = _run_git(["status", "--porcelain"])
    is_dirty = bool(status_out)

    git_dir = _run_git(["rev-parse", "--git-dir"])
    common_dir = _run_git(["rev-parse", "--git-common-dir"])
    is_worktree = bool(
        git_dir and common_dir and normalize_canonical_path(repo_path / git_dir) != normalize_canonical_path(repo_path / common_dir)
    )
    return commit_sha, remote_url, is_dirty, is_worktree


def build_workspace_snapshot(
    *,
    workspace_id: str,
    manifest_fingerprint: str,
    policy_fingerprint: str,
    repo_refs: list[RepositorySnapshotRef],
    post_check_dirty_drift: bool = False,
) -> WorkspaceSnapshot:
    """Builds a composite WorkspaceSnapshot vector with honest consistency classification."""
    ordered = sorted(repo_refs, key=lambda r: (r.alias, r.repository_id))
    parts = [
        workspace_id,
        manifest_fingerprint,
        policy_fingerprint,
        *(
            f"{r.repository_id}:{r.status.value}:{r.snapshot_id or 'none'}:{r.commit_sha or 'nogit'}:{int(r.is_dirty)}"
            for r in ordered
        ),
    ]
    vec_hash = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]
    ws_snap_id = f"wsnap_{vec_hash}"

    available = sum(1 for r in ordered if r.status == RepositoryMembershipStatus.AVAILABLE)
    missing_or_failed = len(ordered) - available

    if not ordered:
        status = WorkspaceConsistencyStatus.UNKNOWN
        note = "Workspace contains no repositories."
    elif missing_or_failed > 0:
        status = WorkspaceConsistencyStatus.INCOMPLETE
        note = (
            f"{missing_or_failed} of {len(ordered)} repository members are missing, inaccessible, or failed; "
            "workspace results are incomplete."
        )
    elif post_check_dirty_drift:
        status = WorkspaceConsistencyStatus.CHANGES_PENDING
        note = "One or more repositories changed while federated analysis was in flight; re-analysis recommended."
    elif any(r.is_dirty for r in ordered):
        status = WorkspaceConsistencyStatus.PARTIALLY_VERIFIED
        note = (
            "All repositories analyzed; one or more have uncommitted working-tree changes "
            "(composite snapshot vector, not globally atomic)."
        )
    else:
        status = WorkspaceConsistencyStatus.VERIFIED_VECTOR
        note = (
            "All repository snapshots verified against current Git HEADs "
            "(composite snapshot vector across independent repositories)."
        )

    return WorkspaceSnapshot(
        workspace_id=workspace_id,
        workspace_snapshot_id=ws_snap_id,
        manifest_fingerprint=manifest_fingerprint,
        policy_fingerprint=policy_fingerprint,
        consistency_status=status,
        consistency_note=note,
        repositories=ordered,
        available_count=available,
        missing_or_failed_count=missing_or_failed,
    )


def compute_repo_snapshot_id(repo_path: Path, commit_sha: str | None, is_dirty: bool) -> str:
    """Computes a content-verified snapshot ID for dirty Git or non-Git repositories (COR-02)."""
    hasher = hashlib.sha256()
    hasher.update(f"{commit_sha or 'nogit'}|{int(is_dirty)}|".encode("utf-8"))
    ignored = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__"}
    files_hashed = 0
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = sorted(d for d in dirs if d not in ignored and (not d.startswith(".") or d == ".repodna"))
        for fname in sorted(files):
            fpath = Path(root) / fname
            if fpath.is_symlink():
                continue
            try:
                st = fpath.stat()
                if st.st_size > 2 * 1024 * 1024:
                    continue
                rel = fpath.relative_to(repo_path).as_posix()
                digest = hashlib.blake2b(fpath.read_bytes(), digest_size=12).hexdigest()
                hasher.update(f"{rel}:{digest}\n".encode("utf-8"))
                files_hashed += 1
                if files_hashed >= 2000:
                    break
            except OSError:
                continue
        if files_hashed >= 2000:
            break
    prefix = f"git:{commit_sha[:12]}+dirty:" if (commit_sha and is_dirty) else ("dir:" if commit_sha is None else f"git:{commit_sha[:12]}:")
    return f"{prefix}{hasher.hexdigest()[:16]}"


def check_workspace_freshness(snapshot: WorkspaceSnapshot) -> WorkspaceConsistencyStatus:
    """Re-checks repository HEAD, dirty state, and content identity to detect stale workspace snapshots."""
    if snapshot.missing_or_failed_count > 0:
        return WorkspaceConsistencyStatus.INCOMPLETE
    for ref in snapshot.repositories:
        p = Path(ref.canonical_path)
        if not p.exists() or not p.is_dir():
            return WorkspaceConsistencyStatus.INCOMPLETE
        commit_sha, _, is_dirty, _ = detect_git_metadata(p)
        if commit_sha != ref.commit_sha or is_dirty != ref.is_dirty:
            return WorkspaceConsistencyStatus.STALE
        # For dirty Git repos or non-Git repos, also verify actual file content digest (COR-02)
        if is_dirty or commit_sha is None:
            current_snap_id = compute_repo_snapshot_id(p, commit_sha, is_dirty)
            if ref.snapshot_id and ref.snapshot_id.startswith(("dir:", "git:")) and current_snap_id != ref.snapshot_id:
                return WorkspaceConsistencyStatus.STALE
    return snapshot.consistency_status
