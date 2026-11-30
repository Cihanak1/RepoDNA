"""Federated multi-repository analysis orchestrator with bounded concurrency and incremental reuse.

Design invariants:
- Reuses the canonical single-repository `run_repository_analysis` engine per repository.
- Bounded global concurrency (`MAX_CONCURRENT_REPOS = 4`); no nested worker explosion.
- Per-workspace cancellation tokens prevent cancelling Workspace A from interrupting Workspace B.
- Re-verifies repository Git HEAD / dirty state before snapshot publication (`CHANGES_PENDING` honesty).
- Caches per-repository static artifacts keyed by canonical repository_id + content fingerprint
  so editing one repository reuses unchanged repositories cleanly.
"""

from __future__ import annotations

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from repodna.core.analyzer import run_repository_analysis
from repodna.schemas.models import ScanRequest, SourceType
from repodna.workspace.contracts import discover_repository_contracts
from repodna.workspace.identity import (
    build_workspace_snapshot,
    compute_canonical_repository_id,
    detect_git_metadata,
)
from repodna.workspace.manifest import (
    compute_policies_fingerprint,
    load_and_validate_workspace_manifest,
    resolve_member_path,
)
from repodna.workspace.models import (
    MAX_CONCURRENT_REPOS,
    ContractDefinition,
    PackageDependencyDecl,
    PackageIdentity,
    RepositoryMembershipStatus,
    RepositorySnapshotRef,
    ServiceIdentity,
    WorkspaceAnalysisResult,
    WorkspaceManifest,
    WorkspaceRepositoryEntry,
)
from repodna.workspace.packages import evaluate_version_constraints, extract_repository_packages
from repodna.workspace.policies import evaluate_workspace_policies
from repodna.workspace.services import discover_repository_services
from repodna.workspace.topology import build_workspace_topology, resolve_cross_repository_edges


@dataclass
class _RepoFederationArtifact:
    fingerprint: str
    ref: RepositorySnapshotRef
    packages: list[PackageIdentity]
    dependencies: list[PackageDependencyDecl]
    contracts: list[ContractDefinition]
    services: list[ServiceIdentity]


class FederatedWorkspaceOrchestrator:
    """Coordinates bounded, incremental multi-repository analysis across workspace members."""

    def __init__(self, *, max_cached_repos: int = 128) -> None:
        self._lock = threading.Lock()
        self._repo_cache: dict[str, _RepoFederationArtifact] = {}
        self._max_cached_repos = max_cached_repos

    def clear_cache(self) -> None:
        with self._lock:
            self._repo_cache.clear()

    @staticmethod
    def _compute_repo_content_fingerprint(repo_path: Path, commit_sha: str | None, is_dirty: bool) -> str:
        """Computes a fast deterministic fingerprint over mtimes/sizes of source & manifest files."""
        h = hashlib.sha256()
        h.update(f"{commit_sha or 'nogit'}|{int(is_dirty)}|".encode())
        count = 0
        for p in sorted(repo_path.rglob("*")):
            if count >= 600:
                break
            if not p.is_file():
                continue
            if any(part in (".git", "node_modules", ".venv", "venv", "dist", "__pycache__") for part in p.parts):
                continue
            try:
                st = p.stat()
                rel = p.relative_to(repo_path).as_posix()
                h.update(f"{rel}:{st.st_size}:{st.st_mtime_ns}|".encode())
                count += 1
            except OSError:
                continue
        return h.hexdigest()[:16]

    def _analyze_member(
        self,
        entry: WorkspaceRepositoryEntry,
        manifest_dir: Path,
        *,
        authorized_roots: list[Path] | None,
        use_incremental_cache: bool,
        cancel_event: threading.Event | None,
    ) -> _RepoFederationArtifact:
        t0 = time.perf_counter()
        if cancel_event and cancel_event.is_set():
            return _RepoFederationArtifact(
                fingerprint="cancelled",
                ref=RepositorySnapshotRef(
                    repository_id=f"cancelled_{entry.alias}",
                    alias=entry.alias,
                    display_name=entry.alias,
                    canonical_path=entry.path,
                    status=RepositoryMembershipStatus.FAILED,
                    error_message="Workspace analysis cancelled before repository start.",
                ),
                packages=[],
                dependencies=[],
                contracts=[],
                services=[],
            )

        try:
            resolved = resolve_member_path(entry.path, manifest_dir, authorized_roots=authorized_roots)
        except Exception as exc:
            return _RepoFederationArtifact(
                fingerprint="unauthorized",
                ref=RepositorySnapshotRef(
                    repository_id=f"unauth_{entry.alias}",
                    alias=entry.alias,
                    display_name=entry.alias,
                    canonical_path=entry.path,
                    status=RepositoryMembershipStatus.INACCESSIBLE,
                    error_message=str(exc),
                ),
                packages=[],
                dependencies=[],
                contracts=[],
                services=[],
            )

        if not resolved.exists() or not resolved.is_dir():
            return _RepoFederationArtifact(
                fingerprint="missing",
                ref=RepositorySnapshotRef(
                    repository_id=compute_canonical_repository_id(resolved),
                    alias=entry.alias,
                    display_name=resolved.name or entry.alias,
                    canonical_path=str(resolved),
                    status=RepositoryMembershipStatus.MISSING,
                    error_message=f"Repository directory does not exist: '{resolved}'.",
                ),
                packages=[],
                dependencies=[],
                contracts=[],
                services=[],
            )

        repo_id = compute_canonical_repository_id(resolved)
        commit_sha, remote_url, is_dirty, is_worktree = detect_git_metadata(resolved)
        fp = self._compute_repo_content_fingerprint(resolved, commit_sha, is_dirty)
        cache_key = f"{repo_id}|{entry.alias}|{','.join(entry.contracts)}|{fp}"

        if use_incremental_cache:
            with self._lock:
                cached = self._repo_cache.get(cache_key)
                if cached is not None:
                    reused_ref = cached.ref.model_copy(
                        update={
                            "reused_from_cache": True,
                            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        }
                    )
                    return _RepoFederationArtifact(
                        fingerprint=cached.fingerprint,
                        ref=reused_ref,
                        packages=list(cached.packages),
                        dependencies=list(cached.dependencies),
                        contracts=list(cached.contracts),
                        services=list(cached.services),
                    )

        try:
            analysis = run_repository_analysis(
                ScanRequest(source_type=SourceType.LOCAL, target=str(resolved))
            )
            pkgs, deps = extract_repository_packages(
                resolved, repository_id=repo_id, repository_alias=entry.alias
            )
            contracts = discover_repository_contracts(
                resolved,
                repository_id=repo_id,
                repository_alias=entry.alias,
                explicit_paths=entry.contracts,
            )
            services = discover_repository_services(
                resolved,
                repository_id=repo_id,
                repository_alias=entry.alias,
                contracts=contracts,
            )
            langs = sorted({ls.language for ls in analysis.languages})
            snap_id = (
                analysis.performance.snapshot_identity
                if analysis.performance and analysis.performance.snapshot_identity
                else f"snap_{fp}"
            )
            ref = RepositorySnapshotRef(
                repository_id=repo_id,
                alias=entry.alias,
                display_name=analysis.repo_name,
                canonical_path=str(resolved),
                status=RepositoryMembershipStatus.AVAILABLE,
                snapshot_id=snap_id,
                commit_sha=commit_sha,
                is_dirty=is_dirty,
                is_worktree=is_worktree,
                remote_url=remote_url,
                languages=langs,
                total_files=analysis.total_files,
                health_score=analysis.health_report.overall_score,
                health_grade=analysis.health_report.grade,
                reused_from_cache=False,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
            artifact = _RepoFederationArtifact(
                fingerprint=fp,
                ref=ref,
                packages=pkgs,
                dependencies=deps,
                contracts=contracts,
                services=services,
            )
            if use_incremental_cache:
                with self._lock:
                    if len(self._repo_cache) >= self._max_cached_repos:
                        oldest = next(iter(self._repo_cache))
                        del self._repo_cache[oldest]
                    self._repo_cache[cache_key] = artifact
            return artifact
        except Exception as exc:
            return _RepoFederationArtifact(
                fingerprint=fp,
                ref=RepositorySnapshotRef(
                    repository_id=repo_id,
                    alias=entry.alias,
                    display_name=resolved.name or entry.alias,
                    canonical_path=str(resolved),
                    status=RepositoryMembershipStatus.FAILED,
                    commit_sha=commit_sha,
                    is_dirty=is_dirty,
                    is_worktree=is_worktree,
                    remote_url=remote_url,
                    error_message=str(exc),
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                ),
                packages=[],
                dependencies=[],
                contracts=[],
                services=[],
            )

    def analyze_workspace(
        self,
        manifest: WorkspaceManifest,
        *,
        authorized_roots: list[Path] | None = None,
        use_incremental_cache: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> WorkspaceAnalysisResult:
        """Executes federated multi-repository analysis with bounded concurrency."""
        t0 = time.perf_counter()
        manifest_dir = Path(manifest.manifest_dir) if manifest.manifest_dir else Path.cwd()
        max_workers = min(
            max(manifest.limits.max_concurrent_repos, 1),
            MAX_CONCURRENT_REPOS,
            max(len(manifest.repositories), 1),
        )

        artifacts: list[_RepoFederationArtifact] = []
        if max_workers == 1 or len(manifest.repositories) <= 1:
            for entry in manifest.repositories:
                artifacts.append(
                    self._analyze_member(
                        entry,
                        manifest_dir,
                        authorized_roots=authorized_roots,
                        use_incremental_cache=use_incremental_cache,
                        cancel_event=cancel_event,
                    )
                )
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = [
                    pool.submit(
                        self._analyze_member,
                        entry,
                        manifest_dir,
                        authorized_roots=authorized_roots,
                        use_incremental_cache=use_incremental_cache,
                        cancel_event=cancel_event,
                    )
                    for entry in manifest.repositories
                ]
                for fut in as_completed(futs):
                    artifacts.append(fut.result())

        artifacts.sort(key=lambda a: (a.ref.alias, a.ref.repository_id))

        # Re-check Git HEAD / dirty state before snapshot publication to detect concurrent drift
        post_drift = False
        for art in artifacts:
            if art.ref.status == RepositoryMembershipStatus.AVAILABLE:
                c_sha, _, dirty_now, _ = detect_git_metadata(Path(art.ref.canonical_path))
                if c_sha != art.ref.commit_sha or dirty_now != art.ref.is_dirty:
                    post_drift = True

        repo_refs = [a.ref for a in artifacts]
        all_packages = [p for a in artifacts for p in a.packages]
        all_deps = [d for a in artifacts for d in a.dependencies]
        all_contracts = [c for a in artifacts for c in a.contracts]
        all_services = [s for a in artifacts for s in a.services]

        policy_fp = compute_policies_fingerprint(manifest)
        snapshot = build_workspace_snapshot(
            workspace_id=manifest.workspace_id,
            manifest_fingerprint=manifest.manifest_fingerprint,
            policy_fingerprint=policy_fp,
            repo_refs=repo_refs,
            post_check_dirty_drift=post_drift,
        )

        version_findings = evaluate_version_constraints(all_packages, all_deps)
        edges = resolve_cross_repository_edges(
            manifest=manifest,
            repo_refs=repo_refs,
            packages=all_packages,
            package_deps=all_deps,
            services=all_services,
            contracts=all_contracts,
            snapshot_vector_id=snapshot.workspace_snapshot_id,
        )
        topology = build_workspace_topology(
            workspace_id=manifest.workspace_id,
            repo_refs=repo_refs,
            services=all_services,
            contracts=all_contracts,
            edges=edges,
        )
        policy_report = evaluate_workspace_policies(
            manifest=manifest,
            snapshot=snapshot,
            topology=topology,
        )

        reused = sum(1 for r in repo_refs if r.reused_from_cache)
        recomputed = sum(
            1 for r in repo_refs if r.status == RepositoryMembershipStatus.AVAILABLE and not r.reused_from_cache
        )

        limitations = [
            "Static federated analysis only; target repository code and services were never executed.",
            snapshot.consistency_note,
        ]
        if snapshot.missing_or_failed_count > 0:
            limitations.append(
                f"{snapshot.missing_or_failed_count} repository member(s) could not be analyzed; cross-repository edges may be incomplete."
            )

        return WorkspaceAnalysisResult(
            workspace_id=manifest.workspace_id,
            workspace_name=manifest.name,
            snapshot=snapshot,
            packages=all_packages,
            package_dependencies=all_deps,
            version_findings=version_findings,
            services=all_services,
            contracts=all_contracts,
            topology=topology,
            policy_report=policy_report,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            reused_repositories=reused,
            recomputed_repositories=recomputed,
            limitations=limitations,
        )

    def analyze_manifest_file(
        self,
        manifest_path: Path | str,
        *,
        authorized_roots: list[Path] | None = None,
        require_authorized_roots: bool = False,
        use_incremental_cache: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> WorkspaceAnalysisResult:
        manifest = load_and_validate_workspace_manifest(
            manifest_path,
            authorized_roots=authorized_roots,
            require_authorized_roots=require_authorized_roots,
        )
        return self.analyze_workspace(
            manifest,
            authorized_roots=authorized_roots,
            use_incremental_cache=use_incremental_cache,
            cancel_event=cancel_event,
        )


_GLOBAL_ORCHESTRATOR = FederatedWorkspaceOrchestrator()


def get_workspace_orchestrator() -> FederatedWorkspaceOrchestrator:
    return _GLOBAL_ORCHESTRATOR
