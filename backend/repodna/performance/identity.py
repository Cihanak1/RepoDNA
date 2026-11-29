"""Deterministic cache identity, fingerprinting, and cross-platform cache path resolution."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
from pathlib import Path

from repodna import __version__
from repodna.performance.models import FileFingerprint
from repodna.schemas.models import ScanLimits

CACHE_SCHEMA_VERSION = 2

# Files whose modification invalidates repository-wide import resolution or governance configuration
RESOLVER_CONFIG_FILENAMES = frozenset(
    {
        "tsconfig.json",
        "jsconfig.json",
        "tsconfig.base.json",
        "go.mod",
        "cargo.toml",
        "pyproject.toml",
        "package.json",
        "architecture.yml",
        "architecture.yaml",
        ".gitignore",
        ".repodnaignore",
        ".mailmap",
    }
)

# Relative paths explicitly hashed for snapshot freshness even if skipped by dot-dir discovery or max_files truncation
WORKSPACE_CONFIG_RELATIVE_PATHS: tuple[str, ...] = (
    "tsconfig.json",
    "jsconfig.json",
    "tsconfig.base.json",
    "go.mod",
    "pyproject.toml",
    "Cargo.toml",
    "package.json",
    ".gitignore",
    ".repodnaignore",
    ".mailmap",
    "architecture.yml",
    "architecture.yaml",
    ".repodna/architecture.yml",
    ".repodna/architecture.yaml",
    ".repodna/quality.yml",
    ".repodna/quality.yaml",
    "compile_commands.json",
)

_MAX_CONFIG_HASH_BYTES = 512 * 1024  # 512 KB cap for sidecar config hashing

_CACHED_PARSER_FP: str | None = None


def get_default_cache_dir() -> Path:
    """
    Resolve a safe, user-owned cache directory OUTSIDE analyzed repositories.

    Priority:
    1. REPODNA_CACHE_DIR environment variable (if set and non-empty).
    2. Windows: %LOCALAPPDATA%/RepoDNA/cache
    3. macOS: ~/Library/Caches/RepoDNA
    4. Linux / POSIX: $XDG_CACHE_HOME/repodna or ~/.cache/repodna
    """
    env_override = os.environ.get("REPODNA_CACHE_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser().resolve()

    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            return (Path(local_app) / "RepoDNA" / "cache").resolve()
        return (Path.home() / "AppData" / "Local" / "RepoDNA" / "cache").resolve()

    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Caches" / "RepoDNA").resolve()

    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        return (Path(xdg_cache) / "repodna").resolve()
    return (Path.home() / ".cache" / "repodna").resolve()


def _pkg_version(dist_name: str) -> str:
    try:
        return importlib.metadata.version(dist_name)
    except Exception:
        return "none"


def get_parser_and_grammar_fingerprint() -> str:
    """
    Deterministic fingerprint combining Tree-sitter core, installed language grammar
    packages, RepoDNA engine version, and cache schema version.
    Any upgrade to parsers, grammars, or schema automatically separates cache keys.
    """
    global _CACHED_PARSER_FP
    if _CACHED_PARSER_FP is not None:
        return _CACHED_PARSER_FP

    parts = [
        f"engine={__version__}",
        f"schema={CACHE_SCHEMA_VERSION}",
        f"ts={_pkg_version('tree-sitter')}",
        f"py={_pkg_version('tree-sitter-python')}",
        f"js={_pkg_version('tree-sitter-javascript')}",
        f"tsg={_pkg_version('tree-sitter-typescript')}",
        f"go={_pkg_version('tree-sitter-go')}",
        f"rs={_pkg_version('tree-sitter-rust')}",
        f"cs={_pkg_version('tree-sitter-c-sharp')}",
        f"java={_pkg_version('tree-sitter-java')}",
        f"c={_pkg_version('tree-sitter-c')}",
        f"cpp={_pkg_version('tree-sitter-cpp')}",
    ]
    raw = "|".join(parts)
    _CACHED_PARSER_FP = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    return _CACHED_PARSER_FP


def compute_content_sha256(raw_bytes: bytes) -> str:
    """Compute exact SHA-256 hex digest of raw file bytes (preserves CRLF/LF & encoding distinctions)."""
    return hashlib.sha256(raw_bytes).hexdigest()


def compute_repo_identity(
    root_path: Path,
    source_type: str = "local",
    target_display: str | None = None,
) -> str:
    """
    Compute collision-resistant repository identity.

    Two different repositories sharing the same directory basename (e.g. /a/app and /b/app)
    always produce distinct identities because the canonical absolute path and Git root
    commit (when available) are hashed together.
    """
    resolved = root_path.resolve()
    canonical_loc = (
        target_display.strip()
        if source_type == "github" and target_display
        else resolved.as_posix()
    )

    root_commit = ""
    if (resolved / ".git").exists():
        try:
            proc = subprocess.run(
                [
                    "git",
                    "--no-optional-locks",
                    "-C",
                    str(resolved),
                    "rev-list",
                    "--max-parents=0",
                    "--max-count=1",
                    "HEAD",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if proc.returncode == 0:
                root_commit = proc.stdout.strip()[:40]
        except Exception:
            pass

    raw = f"{source_type}|{canonical_loc}|{root_commit}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"repo_{digest}"


def compute_limits_fingerprint(limits: ScanLimits) -> str:
    """Deterministic fingerprint of analyzer resource limits affecting discovered files."""
    payload = json.dumps(
        {
            "max_files": limits.max_files,
            "max_file_size_bytes": limits.max_file_size_bytes,
            "max_total_size_bytes": limits.max_total_size_bytes,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def collect_workspace_config_hashes(root_path: Path) -> dict[str, str]:
    """
    Safely hash semantic workspace configuration files outside normal source discovery
    (dot-directories like .repodna/architecture.yml, ignore files, .mailmap, and root
    resolver configs that might be truncated under low max_files limits).

    Never follows symlinks and enforces a 512 KB read cap per file.
    """
    resolved_root = root_path.resolve()
    hashes: dict[str, str] = {}
    for rel in WORKSPACE_CONFIG_RELATIVE_PATHS:
        candidate = resolved_root / rel
        try:
            if candidate.is_symlink() or not candidate.is_file():
                continue
            # Ensure resolved path stays strictly inside repository root (blocks NTFS junctions/escapes)
            try:
                candidate.resolve().relative_to(resolved_root)
            except ValueError:
                continue
            st = candidate.stat(follow_symlinks=False)
            if st.st_size > _MAX_CONFIG_HASH_BYTES:
                hashes[rel] = f"oversized:{st.st_size}"
                continue
            hashes[rel] = compute_content_sha256(candidate.read_bytes())
        except OSError:
            continue
    return hashes


def compute_resolver_config_fingerprint(
    tsconfig_aliases: dict[str, list[str]],
    go_modules: dict[str, str],
    workspace_config_hashes: dict[str, str] | None = None,
) -> str:
    """
    Deterministic fingerprint of repository-level import resolver & semantic workspace configuration.

    CRITICAL: Preserves exact target priority order in `tsconfig_aliases[key]` because TypeScript
    `compilerOptions.paths` resolution is order-sensitive (first matching target wins).
    """
    # Preserve list order for each alias key (semantic resolution priority)
    ordered_ts = [[k, list(v)] for k, v in sorted(tsconfig_aliases.items())]
    ordered_go = [[k, v] for k, v in sorted(go_modules.items())]
    ordered_cfg = [[k, v] for k, v in sorted((workspace_config_hashes or {}).items())]
    payload = json.dumps(
        {
            "tsconfig_aliases": ordered_ts,
            "go_modules": ordered_go,
            "workspace_configs": ordered_cfg,
        },
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def compute_file_artifact_key(
    content_sha256: str,
    filename: str,
    extension: str,
    is_sensitive: bool,
    is_test_path: bool,
    parser_fp: str | None = None,
) -> str:
    """
    Content-addressable Layer-1 file artifact key.
    Decoupled from repository path / Git revision so unchanged files remain cached
    across branches, commits, and renames unless language/test/sensitivity traits differ.
    """
    fp = parser_fp or get_parser_and_grammar_fingerprint()
    # Special filenames (Dockerfile, Makefile) affect language detection
    special_name = filename.lower() if filename.lower() in ("dockerfile", "makefile") or filename.lower().startswith("dockerfile.") else ""
    raw = (
        f"v{CACHE_SCHEMA_VERSION}|{fp}|{content_sha256}|"
        f"{extension.lower()}|{special_name}|s={int(is_sensitive)}|t={int(is_test_path)}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_brain_artifact_key(
    content_sha256: str,
    rel_path: str,
    parser_fp: str | None = None,
) -> str:
    """
    Content-addressable Layer-1 deep symbol/reference extraction key.
    Includes normalized rel_path because deterministic symbol IDs incorporate file_path.
    """
    fp = parser_fp or get_parser_and_grammar_fingerprint()
    norm_rel = rel_path.replace("\\", "/").lstrip("/")
    raw = f"brain:v{CACHE_SCHEMA_VERSION}|{fp}|{norm_rel}|{content_sha256}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_manifest_snapshot_identity(
    repo_identity: str,
    git_commit_sha: str | None,
    file_fingerprints: dict[str, FileFingerprint],
    limits_fp: str,
    resolver_fp: str = "",
    git_state_fp: str = "",
) -> str:
    """
    Exact content-verified snapshot identity.
    Never trusts mtime or size alone: hashes every discovered file's (rel_path, content_sha256, size_bytes)
    along with resolver_fp (ordered aliases + hidden/root semantic configs) and git_state_fp
    (branch ref, HEAD OID, dirty porcelain status).
    Guarantees distinct identities for:
    - Same commit SHA with different dirty working tree or different branch name
    - Same-size or same-mtime edits
    - Resolver alias priority reordering or hidden config (.repodna/architecture.yml, .gitignore) edits
    - Branch switches, file additions, deletions, and renames
    """
    hasher = hashlib.sha256()
    hasher.update(
        f"snap:v{CACHE_SCHEMA_VERSION}|{repo_identity}|{git_commit_sha or 'nogit'}|"
        f"{limits_fp}|{resolver_fp}|{git_state_fp}\n".encode()
    )
    for rel_path in sorted(file_fingerprints.keys()):
        fp = file_fingerprints[rel_path]
        hasher.update(f"{rel_path}|{fp.content_sha256}|{fp.size_bytes}\n".encode())
    digest = hasher.hexdigest()[:24]
    prefix = f"git:{git_commit_sha[:12]}" if git_commit_sha else "dir"
    return f"{prefix}:{digest}"


def compute_snapshot_cache_key(
    repo_identity: str,
    snapshot_identity: str,
    limits_fp: str,
    parser_fp: str | None = None,
    resolver_fp: str = "",
) -> str:
    """Primary key for Layer-2 repository snapshot cache lookups."""
    fp = parser_fp or get_parser_and_grammar_fingerprint()
    raw = (
        f"rsnap:v{CACHE_SCHEMA_VERSION}|{fp}|{repo_identity}|"
        f"{snapshot_identity}|{limits_fp}|{resolver_fp}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_resolver_config_file(rel_path: str) -> bool:
    """Return True if a file path affects repository-wide import/contract resolution."""
    name = rel_path.rsplit("/", 1)[-1].lower()
    return name in RESOLVER_CONFIG_FILENAMES
