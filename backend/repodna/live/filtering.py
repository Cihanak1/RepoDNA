"""Repository boundary enforcement, ignore filtering, and self-event prevention for live watching."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pathspec

from repodna.core.analyzer import BINARY_EXTENSIONS, IGNORED_DIRS, IGNORED_LOCKFILES
from repodna.performance.identity import (
    RESOLVER_CONFIG_FILENAMES,
    WORKSPACE_CONFIG_RELATIVE_PATHS,
    get_default_cache_dir,
)
from repodna.security.validators import is_safe_subpath

# IDE temporary / swap / atomic-save scratch patterns
_TEMP_FILE_SUFFIXES = (
    ".swp",
    ".swo",
    ".swx",
    ".tmp",
    ".temp",
    ".bak",
    ".orig",
    ".part",
    ".crdownload",
    "~",
)
_TEMP_FILE_PREFIXES = (".#", "#")

# RepoDNA internal generated artifacts that MUST NEVER trigger self-event loops
_REPODNA_INTERNAL_PREFIXES = (
    ".repodna/history_cache",
    ".repodna/live",
    ".repodna/cache",
    ".repodna_tmp",
)
_REPODNA_GENERATED_FILES = frozenset(
    {
        ".repodna/passport.json",
        ".repodna/passport.md",
        ".repodna/baseline.json",
    }
)

# Targeted Git metadata files whose change indicates revision/branch/index state changes
_GIT_STATE_FILES = frozenset(
    {
        "HEAD",
        "index",
        "packed-refs",
        "MERGE_HEAD",
        "REBASE_HEAD",
        "CHERRY_PICK_HEAD",
        "FETCH_HEAD",
        "commondir",
    }
)

_WORKSPACE_CONFIG_SET = frozenset(p.lower() for p in WORKSPACE_CONFIG_RELATIVE_PATHS)


@dataclass(frozen=True)
class PathClassification:
    """Result of validating and classifying a raw filesystem path against workspace policy."""

    accepted: bool
    rel_posix: str = ""
    reason: str = "accepted"
    is_config: bool = False
    is_git_metadata: bool = False
    is_ignore_file: bool = False


class LivePathFilter:
    """
    Validates raw watcher paths against strict repository boundary containment,
    symlinks/junctions, RepoDNA self-event loops, IDE temporary files, and
    repository ignore rules (`.gitignore`, `.repodnaignore`, and core analyzer rules).
    """

    def __init__(self, root_path: Path, extra_ignore_dirs: set[Path] | None = None) -> None:
        self.root_resolved = root_path.resolve(strict=True)
        self._cache_dir = get_default_cache_dir().resolve()
        self._extra_ignore_dirs: list[Path] = [self._cache_dir]
        if extra_ignore_dirs:
            for d in extra_ignore_dirs:
                try:
                    self._extra_ignore_dirs.append(d.resolve())
                except OSError:
                    continue
        self._git_dir: Path | None = self._resolve_git_dir(self.root_resolved)
        self._ignore_spec: pathspec.PathSpec | None = None
        self.reload_ignore_rules()

    @property
    def git_dir(self) -> Path | None:
        return self._git_dir

    @staticmethod
    def _resolve_git_dir(root_resolved: Path) -> Path | None:
        """Resolve `.git` directory or Git worktree `.git` pointer file safely without executing git."""
        dot_git = root_resolved / ".git"
        if not dot_git.exists():
            return None
        try:
            if dot_git.is_dir() and not dot_git.is_symlink():
                return dot_git.resolve()
            if dot_git.is_file() and not dot_git.is_symlink():
                raw = dot_git.read_text(encoding="utf-8", errors="replace").strip()
                if raw.lower().startswith("gitdir:"):
                    target = raw.split(":", 1)[1].strip()
                    p = Path(target)
                    if not p.is_absolute():
                        p = (root_resolved / p).resolve()
                    else:
                        p = p.resolve()
                    if p.exists() and p.is_dir():
                        return p
        except OSError:
            return None
        return None

    def reload_ignore_rules(self) -> None:
        """Load `.gitignore` and `.repodnaignore` patterns from workspace root safely."""
        lines: list[str] = []
        for fname in (".gitignore", ".repodnaignore"):
            candidate = self.root_resolved / fname
            try:
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                if not is_safe_subpath(self.root_resolved, candidate):
                    continue
                st = candidate.stat(follow_symlinks=False)
                if st.st_size > 512 * 1024:
                    continue
                text = candidate.read_text(encoding="utf-8", errors="replace")
                for line in text.splitlines():
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#"):
                        lines.append(stripped)
            except OSError:
                continue
        self._ignore_spec = pathspec.PathSpec.from_lines("gitignore", lines) if lines else None

    def is_in_excluded_external_dir(self, path: Path) -> bool:
        """Prevent self-events from RepoDNA cache or external artifact directories."""
        try:
            resolved = path.resolve(strict=False)
        except OSError:
            return True
        for ext in self._extra_ignore_dirs:
            try:
                if resolved == ext or resolved.is_relative_to(ext):
                    return True
            except (ValueError, OSError):
                continue
        return False

    def is_temp_or_editor_scratch(self, filename: str) -> bool:
        """Return True for transient IDE/editor swap or scratch filenames."""
        lower = filename.lower()
        if lower.startswith(_TEMP_FILE_PREFIXES) or lower.endswith(_TEMP_FILE_SUFFIXES):
            return True
        if ".___jb_" in lower:
            return True
        # VS Code / Antigravity atomic save temp files like `file.py.tmp.1234` or `.file.py.swp`
        if ".tmp." in lower or (lower.startswith(".") and lower.endswith(".swp")):
            return True
        if lower.endswith((".log", ".pid", ".lck")):
            return True
        return False

    def classify_git_metadata_path(self, raw_path: Path) -> PathClassification | None:
        """
        Check if `raw_path` is one of the targeted lightweight Git metadata files
        (`.git/HEAD`, `.git/index`, `.git/packed-refs`, `.git/refs/heads/*`, worktree gitdir).
        Explicitly ignores `.git/objects/*`, `.git/logs/*`, and `.git/*.lock` storms.
        """
        if self._git_dir is None:
            return None
        try:
            resolved = raw_path.resolve(strict=False)
            if not resolved.is_relative_to(self._git_dir):
                return None
            rel_git = resolved.relative_to(self._git_dir).as_posix()
        except (ValueError, OSError):
            return None

        if not rel_git or rel_git == ".":
            return PathClassification(accepted=False, reason="git_dir_root_ignored")

        lower_git = rel_git.lower()
        if lower_git.endswith(".lock"):
            return PathClassification(accepted=False, reason="git_lock_ignored")
        if lower_git.startswith(("objects/", "logs/", "hooks/", "info/")):
            return PathClassification(accepted=False, reason="git_internal_ignored")

        if rel_git in _GIT_STATE_FILES or rel_git.startswith("refs/heads/") or rel_git.startswith("refs/tags/"):
            return PathClassification(
                accepted=True,
                rel_posix=f".git/{rel_git}",
                reason="git_metadata",
                is_config=True,
                is_git_metadata=True,
            )
        return PathClassification(accepted=False, reason="git_other_ignored")

    def classify_path(self, raw_path: str | Path, *, allow_deleted: bool = True) -> PathClassification:
        """
        Validate boundary containment and classify a raw filesystem path.

        Security invariants:
        - Rejects paths containing null bytes or resolving outside `root_resolved`.
        - Rejects symlinks, NTFS junctions, and reparse points (never watches outside root).
        - Blocks self-events from RepoDNA cache & generated artifacts.
        - Always accepts semantic config / ignore files (`.gitignore`, `.repodnaignore`,
          `.repodna/architecture.yml`, `tsconfig.json`, `pyproject.toml`, etc.) even when
          located in dot-directories.
        """
        raw_str = str(raw_path)
        if not raw_str or "\x00" in raw_str:
            return PathClassification(accepted=False, reason="invalid_path")

        candidate = Path(raw_str)

        # 0. Targeted Git metadata (including external Git worktree gitdir)
        git_cls = self.classify_git_metadata_path(candidate)
        if git_cls is not None:
            return git_cls

        # 1. Self-event block for RepoDNA cache dir
        if self.is_in_excluded_external_dir(candidate):
            return PathClassification(accepted=False, reason="self_cache_ignored")

        # 2. Strict repository boundary containment + symlink/junction protection
        try:
            if not candidate.is_absolute():
                candidate = self.root_resolved / candidate

            # Check every existing ancestor from candidate up to root for symlink/junction escape
            is_junction_fn = getattr(os.path, "isjunction", None)
            check_p = candidate
            while True:
                if check_p == self.root_resolved:
                    break
                if os.path.islink(check_p) or (is_junction_fn is not None and is_junction_fn(check_p)):
                    return PathClassification(accepted=False, reason="symlink_or_junction_blocked")
                if check_p.exists() and not is_safe_subpath(self.root_resolved, check_p):
                    return PathClassification(accepted=False, reason="boundary_escape_blocked")
                parent = check_p.parent
                if parent == check_p:
                    break
                check_p = parent

            resolved_candidate = candidate.resolve(strict=False)
            if resolved_candidate == self.root_resolved:
                return PathClassification(accepted=False, reason="repo_root_self")
            if not resolved_candidate.is_relative_to(self.root_resolved):
                return PathClassification(accepted=False, reason="outside_repository_root")

            if not allow_deleted and not resolved_candidate.exists():
                return PathClassification(accepted=False, reason="nonexistent")

            rel_posix = resolved_candidate.relative_to(self.root_resolved).as_posix()
        except (ValueError, OSError):
            return PathClassification(accepted=False, reason="boundary_error")

        rel_lower = rel_posix.lower()

        # 3. RepoDNA generated artifacts self-event prevention
        if rel_lower in _REPODNA_GENERATED_FILES or any(
            rel_lower == pfx or rel_lower.startswith(pfx + "/")
            for pfx in _REPODNA_INTERNAL_PREFIXES
        ):
            return PathClassification(accepted=False, reason="repodna_artifact_ignored")

        parts = rel_posix.split("/")
        filename = parts[-1]
        filename_lower = filename.lower()

        # 4. Semantic workspace config / ignore / contract files MUST ALWAYS be accepted
        if rel_lower in _WORKSPACE_CONFIG_SET or filename_lower in RESOLVER_CONFIG_FILENAMES:
            # Make sure it's not inside an ignored dir like node_modules/pkg/package.json
            if not any(part in IGNORED_DIRS for part in parts[:-1]):
                return PathClassification(
                    accepted=True,
                    rel_posix=rel_posix,
                    reason="semantic_config",
                    is_config=True,
                    is_ignore_file=filename_lower in (".gitignore", ".repodnaignore"),
                )

        # 5. Ignored directories (matches core/analyzer.py discovery semantics)
        for part in parts[:-1]:
            if (
                part in IGNORED_DIRS
                or part.endswith(".egg-info")
                or (part.startswith(".") and part not in {".github"})
            ):
                return PathClassification(accepted=False, reason="ignored_directory")

        # Also ignore directory events for ignored dir names themselves
        if (
            filename in IGNORED_DIRS
            or filename.endswith(".egg-info")
            or (filename.startswith(".") and filename not in {".github", ".gitignore", ".repodnaignore", ".mailmap", ".env"})
        ):
            return PathClassification(accepted=False, reason="ignored_hidden_or_dir")

        # 6. IDE scratch / temporary files & lockfiles & binaries
        if self.is_temp_or_editor_scratch(filename):
            return PathClassification(accepted=False, reason="temp_or_editor_file")

        if filename_lower in IGNORED_LOCKFILES:
            return PathClassification(accepted=False, reason="lockfile_ignored")

        ext = Path(filename).suffix.lower()
        if ext in BINARY_EXTENSIONS:
            return PathClassification(accepted=False, reason="binary_ignored")

        # 7. Repository `.gitignore` / `.repodnaignore` rules (via pathspec)
        if self._ignore_spec is not None and self._ignore_spec.match_file(rel_posix):
            return PathClassification(accepted=False, reason="gitignore_matched")

        return PathClassification(accepted=True, rel_posix=rel_posix, reason="accepted")
