"""Cross-platform filesystem observers: Native watchfiles (Rust notify) + stdlib polling fallback."""

from __future__ import annotations

import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from repodna.core.analyzer import IGNORED_DIRS
from repodna.live.filtering import LivePathFilter
from repodna.live.models import FilesystemEvent, NormalizedEventKind, WatcherBackend
from repodna.performance.identity import WORKSPACE_CONFIG_RELATIVE_PATHS
from repodna.security.validators import is_safe_subpath

try:
    import watchfiles

    HAS_WATCHFILES = True
except ImportError:  # pragma: no cover - fallback tested explicitly
    watchfiles = None  # type: ignore[assignment]
    HAS_WATCHFILES = False

logger = logging.getLogger("repodna.live.observer")

EventCallback = Callable[[FilesystemEvent], None]
StatusCallback = Callable[[WatcherBackend, str | None], None]

# If a single 50ms native yield exceeds this many raw paths, treat as burst/possible OS queue overflow
_RAW_BURST_OVERFLOW_THRESHOLD = 1000


class BaseFilesystemObserver(ABC):
    """Abstract interface for filesystem change observers."""

    backend: WatcherBackend

    @abstractmethod
    def start(self) -> None:
        """Start observing workspace changes on a background thread."""

    @abstractmethod
    def stop(self, timeout: float = 3.0) -> None:
        """Stop observing and release all OS directory handles and threads."""

    @abstractmethod
    def is_alive(self) -> bool:
        """Return True if the observer thread is actively running."""


class NativeWatchfilesObserver(BaseFilesystemObserver):
    """
    Cross-platform native filesystem observer powered by `watchfiles` (Rust `notify` crate):
    - Windows: ReadDirectoryChangesW
    - Linux: inotify
    - macOS: FSEvents

    Callback does ONLY lightweight boundary filtering and normalized event enqueueing.
    """

    backend = WatcherBackend.NATIVE_WATCHFILES

    def __init__(
        self,
        root_path: Path,
        path_filter: LivePathFilter,
        on_event: EventCallback,
        on_crash: Callable[[Exception | None], None] | None = None,
        rust_timeout_ms: int = 200,
    ) -> None:
        if not HAS_WATCHFILES or watchfiles is None:
            raise RuntimeError("watchfiles package is not installed.")
        self.root_resolved = root_path.resolve(strict=True)
        self.path_filter = path_filter
        self._on_event = on_event
        self._on_crash = on_crash
        self._rust_timeout_ms = max(50, min(1000, int(rust_timeout_ms)))
        self._stop_event = threading.Event()
        self._started_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._start_error: Exception | None = None

    def _fast_raw_filter(self, _change: object, raw_path: str) -> bool:
        """
        Pre-filter inside watchfiles to discard high-noise subtrees (node_modules, .venv,
        .git/objects, __pycache__) cheaply before building normalized events.
        """
        norm = raw_path.replace("\\", "/")
        # Drop .git/objects, .git/logs, .git/*.lock storms immediately
        if "/.git/objects/" in norm or "/.git/logs/" in norm or norm.endswith(".lock"):
            return False
        parts = norm.split("/")
        for part in parts[:-1]:
            if part in IGNORED_DIRS and part != ".git":
                return False
        return True

    def _collect_watch_targets(self) -> list[Path]:
        targets = [self.root_resolved]
        git_dir = self.path_filter.git_dir
        if git_dir is not None and git_dir.exists() and git_dir.is_dir():
            try:
                if not git_dir.is_relative_to(self.root_resolved):
                    # Git worktree points to external gitdir; watch it for HEAD/index/ref changes
                    targets.append(git_dir)
            except (ValueError, OSError):
                pass
        return targets

    def _run_loop(self) -> None:
        assert watchfiles is not None
        targets = self._collect_watch_targets()
        crashed_exc: Exception | None = None
        try:
            watcher_gen = watchfiles.watch(
                *targets,
                watch_filter=self._fast_raw_filter,
                debounce=50,
                step=25,
                stop_event=self._stop_event,
                rust_timeout=self._rust_timeout_ms,
                yield_on_timeout=True,
                raise_interrupt=False,
                force_polling=False,
                ignore_permission_denied=True,
            )
            self._started_event.set()

            for changes in watcher_gen:
                if self._stop_event.is_set():
                    break

                # Detect workspace root disappearance / unmount / rename
                if not self.root_resolved.exists() or not self.root_resolved.is_dir():
                    now = time.monotonic()
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.WATCH_ERROR,
                            observed_at_monotonic=now,
                            detail="Watched workspace root directory no longer exists or is inaccessible.",
                        )
                    )
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.RECONCILIATION_REQUIRED,
                            observed_at_monotonic=now,
                            detail="Workspace root disappeared.",
                        )
                    )
                    break

                if not changes:
                    continue

                now = time.monotonic()
                if len(changes) >= _RAW_BURST_OVERFLOW_THRESHOLD:
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.WATCH_OVERFLOW,
                            observed_at_monotonic=now,
                            detail=f"Native watcher burst ({len(changes)} raw events) exceeded safe window; reconciliation required.",
                        )
                    )

                for change_type, raw_path in changes:
                    if self._stop_event.is_set():
                        break
                    cls = self.path_filter.classify_path(raw_path, allow_deleted=True)
                    if not cls.accepted:
                        continue
                    if cls.is_ignore_file:
                        self.path_filter.reload_ignore_rules()

                    if cls.is_config or cls.is_git_metadata:
                        kind = NormalizedEventKind.CONFIG_CHANGED
                    elif change_type == watchfiles.Change.added:
                        kind = NormalizedEventKind.CREATED
                    elif change_type == watchfiles.Change.deleted:
                        kind = NormalizedEventKind.DELETED
                    else:
                        kind = NormalizedEventKind.MODIFIED

                    self._on_event(
                        FilesystemEvent(
                            kind=kind,
                            rel_path=cls.rel_posix,
                            is_config=cls.is_config,
                            is_git_metadata=cls.is_git_metadata,
                            observed_at_monotonic=now,
                        )
                    )
        except Exception as exc:
            crashed_exc = exc
            self._start_error = exc
            self._started_event.set()
            if not self._stop_event.is_set():
                now = time.monotonic()
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.WATCH_ERROR,
                        observed_at_monotonic=now,
                        detail=f"Native observer error: {exc}",
                    )
                )
        finally:
            self._started_event.set()
            if not self._stop_event.is_set() and self._on_crash is not None:
                try:
                    self._on_crash(crashed_exc)
                except Exception:
                    logger.debug("Observer crash callback raised", exc_info=True)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._started_event.clear()
        self._start_error = None
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"repodna_watch_{self.root_resolved.name[:16]}",
            daemon=True,
        )
        self._thread.start()
        self._started_event.wait(timeout=2.0)
        if self._start_error is not None:
            raise self._start_error

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()


class PollingFilesystemObserver(BaseFilesystemObserver):
    """
    Cross-platform pure-Python polling fallback observer.
    Safe on network filesystems (NFS/SMB), restricted containers, and `--polling` mode.
    Strictly enforces `follow_symlinks=False` and repository boundary containment.
    """

    backend = WatcherBackend.POLLING_FALLBACK

    def __init__(
        self,
        root_path: Path,
        path_filter: LivePathFilter,
        on_event: EventCallback,
        poll_interval_ms: int = 500,
        max_files_cap: int = 25000,
    ) -> None:
        self.root_resolved = root_path.resolve(strict=True)
        self.path_filter = path_filter
        self._on_event = on_event
        self._poll_interval_s = max(0.1, float(poll_interval_ms) / 1000.0)
        self._max_files_cap = max(100, int(max_files_cap))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot: dict[str, tuple[int, int]] = {}
        self._meta_snapshot: dict[str, tuple[int, int]] = {}

    def _scan_state(self) -> tuple[dict[str, tuple[int, int]], dict[str, tuple[int, int]], bool]:
        """Walk workspace safely without following symlinks and record (size, mtime_ns)."""
        files_map: dict[str, tuple[int, int]] = {}
        meta_map: dict[str, tuple[int, int]] = {}
        truncated = False

        if not self.root_resolved.exists() or not self.root_resolved.is_dir():
            raise FileNotFoundError(f"Workspace root disappeared: {self.root_resolved}")

        # 1. Track workspace semantic config files explicitly (including dot-dirs like .repodna/architecture.yml)
        for rel_cfg in WORKSPACE_CONFIG_RELATIVE_PATHS:
            cfg_p = self.root_resolved / rel_cfg
            try:
                if cfg_p.is_symlink() or not cfg_p.is_file():
                    continue
                if not is_safe_subpath(self.root_resolved, cfg_p):
                    continue
                st = cfg_p.stat(follow_symlinks=False)
                meta_map[rel_cfg] = (st.st_size, st.st_mtime_ns)
            except OSError:
                continue

        # 2. Track lightweight Git metadata files (HEAD, index, packed-refs, refs/heads/*)
        git_dir = self.path_filter.git_dir
        if git_dir is not None and git_dir.exists():
            for name in ("HEAD", "index", "packed-refs", "MERGE_HEAD", "REBASE_HEAD"):
                gp = git_dir / name
                try:
                    if gp.is_file() and not gp.is_symlink():
                        st = gp.stat(follow_symlinks=False)
                        meta_map[f".git/{name}"] = (st.st_size, st.st_mtime_ns)
                except OSError:
                    continue
            refs_heads = git_dir / "refs" / "heads"
            if refs_heads.is_dir() and not refs_heads.is_symlink():
                stack_refs = [refs_heads]
                while stack_refs:
                    cur = stack_refs.pop()
                    try:
                        for entry in os.scandir(cur):
                            if entry.is_symlink():
                                continue
                            ep = Path(entry.path)
                            if entry.is_dir(follow_symlinks=False):
                                stack_refs.append(ep)
                            elif entry.is_file(follow_symlinks=False):
                                rel_r = ep.relative_to(git_dir).as_posix()
                                st = entry.stat(follow_symlinks=False)
                                meta_map[f".git/{rel_r}"] = (st.st_size, st.st_mtime_ns)
                    except OSError:
                        continue

        # 3. Walk source tree respecting analyzer ignore & boundary rules
        stack: list[Path] = [self.root_resolved]
        while stack and not self._stop_event.is_set():
            cur_dir = stack.pop()
            try:
                entries = list(os.scandir(cur_dir))
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    ep = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        if (
                            entry.name in IGNORED_DIRS
                            or entry.name.endswith(".egg-info")
                            or (entry.name.startswith(".") and entry.name not in {".github"})
                        ):
                            continue
                        if not is_safe_subpath(self.root_resolved, ep):
                            continue
                        stack.append(ep)
                    elif entry.is_file(follow_symlinks=False):
                        cls = self.path_filter.classify_path(ep, allow_deleted=False)
                        if not cls.accepted:
                            continue
                        st = entry.stat(follow_symlinks=False)
                        files_map[cls.rel_posix] = (st.st_size, st.st_mtime_ns)
                        if len(files_map) >= self._max_files_cap:
                            truncated = True
                            break
                except OSError:
                    continue
            if truncated:
                break

        return files_map, meta_map, truncated

    def _run_loop(self) -> None:
        try:
            self._snapshot, self._meta_snapshot, _ = self._scan_state()
        except Exception as exc:
            self._on_event(
                FilesystemEvent(
                    kind=NormalizedEventKind.WATCH_ERROR,
                    observed_at_monotonic=time.monotonic(),
                    detail=f"Polling observer baseline scan failed: {exc}",
                )
            )
            return

        while not self._stop_event.wait(timeout=self._poll_interval_s):
            try:
                curr_files, curr_meta, truncated = self._scan_state()
            except FileNotFoundError as exc:
                now = time.monotonic()
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.WATCH_ERROR,
                        observed_at_monotonic=now,
                        detail=str(exc),
                    )
                )
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.RECONCILIATION_REQUIRED,
                        observed_at_monotonic=now,
                        detail="Workspace root disappeared during polling.",
                    )
                )
                break
            except Exception as exc:
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.WATCH_ERROR,
                        observed_at_monotonic=time.monotonic(),
                        detail=f"Polling scan error: {exc}",
                    )
                )
                continue

            now = time.monotonic()
            # Diff metadata & configs first
            all_meta_keys = set(self._meta_snapshot.keys()) | set(curr_meta.keys())
            for mk in sorted(all_meta_keys):
                if self._meta_snapshot.get(mk) != curr_meta.get(mk):
                    if mk.lower() in (".gitignore", ".repodnaignore"):
                        self.path_filter.reload_ignore_rules()
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.CONFIG_CHANGED,
                            rel_path=mk,
                            is_config=True,
                            is_git_metadata=mk.startswith(".git/"),
                            observed_at_monotonic=now,
                        )
                    )

            # Diff source files
            prev_keys = set(self._snapshot.keys())
            curr_keys = set(curr_files.keys())

            for added in sorted(curr_keys - prev_keys):
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.CREATED,
                        rel_path=added,
                        observed_at_monotonic=now,
                    )
                )
            for removed in sorted(prev_keys - curr_keys):
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.DELETED,
                        rel_path=removed,
                        observed_at_monotonic=now,
                    )
                )
            for common in sorted(prev_keys & curr_keys):
                if self._snapshot[common] != curr_files[common]:
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.MODIFIED,
                            rel_path=common,
                            observed_at_monotonic=now,
                        )
                    )

            if truncated:
                self._on_event(
                    FilesystemEvent(
                        kind=NormalizedEventKind.RECONCILIATION_REQUIRED,
                        observed_at_monotonic=now,
                        detail="Polling scan reached file cap; reconciliation required.",
                    )
                )

            self._snapshot = curr_files
            self._meta_snapshot = curr_meta

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"repodna_poll_{self.root_resolved.name[:16]}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()


class ResilientObserver:
    """
    Supervises the active filesystem observer with bounded exponential backoff restart
    and automatic degraded fallback to PollingFilesystemObserver if native watching fails.
    """

    def __init__(
        self,
        root_path: Path,
        path_filter: LivePathFilter,
        on_event: EventCallback,
        on_status_change: StatusCallback | None = None,
        *,
        force_polling: bool = False,
        poll_interval_ms: int = 500,
        max_restarts: int = 5,
    ) -> None:
        self.root_resolved = root_path.resolve(strict=True)
        self.path_filter = path_filter
        self._on_event = on_event
        self._on_status_change = on_status_change
        self._force_polling = force_polling
        self._poll_interval_ms = poll_interval_ms
        self._max_restarts = max(1, int(max_restarts))

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._active: BaseFilesystemObserver | None = None
        self._backend: WatcherBackend = WatcherBackend.DISABLED
        self._restart_count = 0
        self._degraded_reason: str | None = None
        self._recovery_thread: threading.Thread | None = None

    @property
    def backend(self) -> WatcherBackend:
        with self._lock:
            return self._backend

    @property
    def restart_count(self) -> int:
        with self._lock:
            return self._restart_count

    @property
    def degraded_reason(self) -> str | None:
        with self._lock:
            return self._degraded_reason

    def is_alive(self) -> bool:
        with self._lock:
            return self._active is not None and self._active.is_alive()

    def _notify_status(self, backend: WatcherBackend, degraded_reason: str | None) -> None:
        if self._on_status_change is not None:
            try:
                self._on_status_change(backend, degraded_reason)
            except Exception:
                logger.debug("Observer status callback failed", exc_info=True)

    def _handle_native_crash(self, exc: Exception | None) -> None:
        if self._stop_event.is_set():
            return
        if not self.root_resolved.exists():
            with self._lock:
                self._degraded_reason = "Workspace directory disappeared."
            self._notify_status(self._backend, self._degraded_reason)
            return

        # Spawn bounded exponential backoff recovery off the crashing thread
        def _recover() -> None:
            with self._lock:
                if self._stop_event.is_set():
                    return
                self._restart_count += 1
                attempt = self._restart_count

            backoff_s = min(10.0, 0.5 * (2 ** min(attempt - 1, 4)))
            if self._stop_event.wait(timeout=backoff_s):
                return

            if not self.root_resolved.exists():
                return

            if attempt <= self._max_restarts and HAS_WATCHFILES:
                try:
                    self._start_native()
                    self._on_event(
                        FilesystemEvent(
                            kind=NormalizedEventKind.RECONCILIATION_REQUIRED,
                            observed_at_monotonic=time.monotonic(),
                            detail=f"Native watcher recovered on attempt {attempt}; reconciliation required.",
                        )
                    )
                    return
                except Exception as restart_exc:
                    logger.warning("Native watcher restart attempt %d failed: %s", attempt, restart_exc)

            # Fallback to polling observer
            reason = f"Native watcher fell back to polling after error: {exc or 'unexpected exit'}"
            self._start_polling(degraded_reason=reason)
            self._on_event(
                FilesystemEvent(
                    kind=NormalizedEventKind.RECONCILIATION_REQUIRED,
                    observed_at_monotonic=time.monotonic(),
                    detail=reason,
                )
            )

        t = threading.Thread(target=_recover, name="repodna_watch_recover", daemon=True)
        with self._lock:
            self._recovery_thread = t
        t.start()

    def _start_native(self) -> None:
        obs = NativeWatchfilesObserver(
            root_path=self.root_resolved,
            path_filter=self.path_filter,
            on_event=self._on_event,
            on_crash=self._handle_native_crash,
        )
        obs.start()
        with self._lock:
            self._active = obs
            self._backend = WatcherBackend.NATIVE_WATCHFILES
            self._degraded_reason = None
        self._notify_status(WatcherBackend.NATIVE_WATCHFILES, None)

    def _start_polling(self, degraded_reason: str | None = None) -> None:
        obs = PollingFilesystemObserver(
            root_path=self.root_resolved,
            path_filter=self.path_filter,
            on_event=self._on_event,
            poll_interval_ms=self._poll_interval_ms,
        )
        obs.start()
        with self._lock:
            self._active = obs
            self._backend = WatcherBackend.POLLING_FALLBACK
            self._degraded_reason = degraded_reason
        self._notify_status(WatcherBackend.POLLING_FALLBACK, degraded_reason)

    def start(self) -> WatcherBackend:
        """Start native observer or fall back safely to polling."""
        self._stop_event.clear()
        if self._force_polling or not HAS_WATCHFILES:
            reason = None if self._force_polling else "watchfiles package unavailable; using polling fallback."
            self._start_polling(degraded_reason=reason)
            return self.backend

        try:
            self._start_native()
            return self.backend
        except Exception as exc:
            reason = f"Native watcher unavailable ({exc}); using polling fallback."
            logger.warning(reason)
            self._start_polling(degraded_reason=reason)
            return self.backend

    def stop(self, timeout: float = 3.0) -> None:
        """Stop active observer and any pending recovery thread cleanly."""
        self._stop_event.set()
        with self._lock:
            obs = self._active
            self._active = None
            rec = self._recovery_thread
            self._recovery_thread = None
            self._backend = WatcherBackend.DISABLED
        if obs is not None:
            obs.stop(timeout=timeout)
        if rec is not None and rec.is_alive() and rec is not threading.current_thread():
            rec.join(timeout=min(1.0, timeout))
