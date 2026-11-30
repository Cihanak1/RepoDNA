"""Secure workspace manifest (`repodna-workspace.yml`) loader, validator, and local registry."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from repodna.workspace.identity import normalize_canonical_path
from repodna.workspace.models import (
    MAX_MANIFEST_BYTES,
    MAX_WORKSPACE_REPOS,
    MAX_YAML_DEPTH,
    WORKSPACE_SCHEMA_VERSION,
    WorkspaceManifest,
    WorkspaceRepositoryEntry,
    WorkspaceValidationError,
)

_FORBIDDEN_EXECUTABLE_KEYS: frozenset[str] = frozenset(
    {"script", "command", "exec", "shell", "eval", "python", "python_module", "entrypoint", "hook", "run"}
)


def _check_depth_and_forbidden_keys(obj: Any, depth: int = 0) -> None:
    if depth > MAX_YAML_DEPTH:
        raise WorkspaceValidationError(
            "EXCESSIVE_NESTING",
            f"Workspace manifest exceeds maximum nesting depth ({MAX_YAML_DEPTH}).",
        )
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _FORBIDDEN_EXECUTABLE_KEYS:
                raise WorkspaceValidationError(
                    "EXECUTABLE_KEY_FORBIDDEN",
                    f"Executable key '{k}' is disallowed in zero-execution workspace manifests.",
                )
            _check_depth_and_forbidden_keys(v, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            _check_depth_and_forbidden_keys(item, depth + 1)


def resolve_member_path(
    entry_path: str,
    manifest_dir: Path,
    *,
    authorized_roots: list[Path] | None = None,
) -> Path:
    """Resolves a repository entry path relative to manifest_dir and enforces optional root boundaries."""
    raw = Path(entry_path)
    candidate = raw if raw.is_absolute() else (manifest_dir / raw)
    resolved = Path(normalize_canonical_path(candidate)) if candidate.exists() else candidate.resolve()

    if authorized_roots:
        allowed = False
        res_norm = normalize_canonical_path(resolved)
        for root in authorized_roots:
            root_norm = normalize_canonical_path(root)
            if res_norm == root_norm or res_norm.startswith(root_norm.rstrip("\\/") + ("\\" if "\\" in root_norm else "/")):
                allowed = True
                break
        if not allowed:
            raise WorkspaceValidationError(
                "UNAUTHORIZED_PATH",
                f"Repository path '{entry_path}' escapes authorized workspace roots.",
            )
    return resolved


def compute_manifest_fingerprint(manifest: WorkspaceManifest) -> str:
    """Computes deterministic SHA-256 fingerprint over semantic manifest fields."""
    payload = manifest.model_dump(
        mode="json",
        exclude={"manifest_fingerprint", "manifest_dir"},
    )
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def compute_policies_fingerprint(manifest: WorkspaceManifest) -> str:
    """Computes deterministic SHA-256 fingerprint over workspace policy rules."""
    payload = [p.model_dump(mode="json") for p in manifest.policies]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def load_and_validate_workspace_manifest(
    manifest_path: Path | str,
    *,
    authorized_roots: list[Path] | None = None,
) -> WorkspaceManifest:
    """Safely loads and validates a `repodna-workspace.yml` or `.json` manifest."""
    p = Path(manifest_path).resolve()
    if not p.exists() or not p.is_file():
        raise WorkspaceValidationError("MANIFEST_NOT_FOUND", f"Workspace manifest not found: '{p}'.")

    size = p.stat().st_size
    if size > MAX_MANIFEST_BYTES:
        raise WorkspaceValidationError(
            "MANIFEST_TOO_LARGE",
            f"Workspace manifest size ({size:,} bytes) exceeds limit ({MAX_MANIFEST_BYTES:,} bytes).",
        )

    raw_text = p.read_text(encoding="utf-8", errors="replace")
    try:
        data = json.loads(raw_text) if p.suffix.lower() == ".json" else yaml.safe_load(raw_text)
    except Exception as exc:
        raise WorkspaceValidationError("PARSE_ERROR", f"Failed to parse workspace manifest: {exc}") from exc

    if not isinstance(data, dict):
        raise WorkspaceValidationError("INVALID_ROOT", "Workspace manifest root must be a YAML/JSON mapping.")

    _check_depth_and_forbidden_keys(data)

    try:
        manifest = WorkspaceManifest.model_validate(data)
    except Exception as exc:
        raise WorkspaceValidationError("SCHEMA_INVALID", f"Workspace manifest schema invalid: {exc}") from exc

    if manifest.schema_version != WORKSPACE_SCHEMA_VERSION:
        raise WorkspaceValidationError(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"Unsupported schema_version '{manifest.schema_version}'; expected '{WORKSPACE_SCHEMA_VERSION}'.",
        )

    if len(manifest.repositories) > MAX_WORKSPACE_REPOS:
        raise WorkspaceValidationError(
            "TOO_MANY_REPOSITORIES",
            f"Workspace declares {len(manifest.repositories)} repositories; max allowed is {MAX_WORKSPACE_REPOS}.",
        )

    seen_aliases: set[str] = set()
    for repo in manifest.repositories:
        if repo.alias in seen_aliases:
            raise WorkspaceValidationError("DUPLICATE_ALIAS", f"Duplicate repository alias '{repo.alias}'.")
        seen_aliases.add(repo.alias)
        if "\x00" in repo.path:
            raise WorkspaceValidationError("INVALID_PATH", f"Null byte in repository path for '{repo.alias}'.")
        # Validate boundary containment if authorized_roots provided
        resolve_member_path(repo.path, p.parent, authorized_roots=authorized_roots)

    manifest.manifest_dir = str(p.parent)
    manifest.manifest_fingerprint = compute_manifest_fingerprint(manifest)
    return manifest


def save_workspace_manifest(
    manifest: WorkspaceManifest,
    target_path: Path | str,
    *,
    overwrite: bool = False,
) -> Path:
    """Writes a WorkspaceManifest safely to YAML, honoring overwrite protection."""
    p = Path(target_path).resolve()
    if p.exists() and not overwrite:
        raise WorkspaceValidationError(
            "FILE_EXISTS",
            f"Manifest '{p}' already exists; pass overwrite=True (--force) to replace it.",
        )
    p.parent.mkdir(parents=True, exist_ok=True)
    data = manifest.model_dump(mode="json", exclude={"manifest_dir", "manifest_fingerprint"})
    p.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return p


def add_repository_to_manifest(
    manifest_path: Path | str,
    *,
    alias: str,
    repo_path: str,
    role: str = "service",
    contracts: list[str] | None = None,
) -> WorkspaceManifest:
    """Explicitly adds a repository entry to an existing workspace manifest."""
    manifest = load_and_validate_workspace_manifest(manifest_path)
    if any(r.alias == alias for r in manifest.repositories):
        raise WorkspaceValidationError("DUPLICATE_ALIAS", f"Repository alias '{alias}' already exists.")
    if len(manifest.repositories) >= MAX_WORKSPACE_REPOS:
        raise WorkspaceValidationError("TOO_MANY_REPOSITORIES", f"Maximum {MAX_WORKSPACE_REPOS} repositories reached.")
    manifest.repositories.append(
        WorkspaceRepositoryEntry(
            alias=alias,
            path=repo_path,
            role=role,
            contracts=contracts or [],
        )
    )
    save_workspace_manifest(manifest, manifest_path, overwrite=True)
    return load_and_validate_workspace_manifest(manifest_path)


def remove_repository_from_manifest(manifest_path: Path | str, *, alias: str) -> WorkspaceManifest:
    """Explicitly removes a repository entry by alias from a workspace manifest."""
    manifest = load_and_validate_workspace_manifest(manifest_path)
    kept = [r for r in manifest.repositories if r.alias != alias]
    if len(kept) == len(manifest.repositories):
        raise WorkspaceValidationError("ALIAS_NOT_FOUND", f"Repository alias '{alias}' not found in workspace.")
    manifest.repositories = kept
    save_workspace_manifest(manifest, manifest_path, overwrite=True)
    return load_and_validate_workspace_manifest(manifest_path)
