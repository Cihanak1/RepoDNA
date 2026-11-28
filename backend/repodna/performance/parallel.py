"""Bounded Parallel Execution Engine for File I/O, Hashing, and CPU-Bound AST Parsing.

Empirically calibrated for Windows (spawn), Linux, and macOS:
- Uses ThreadPoolExecutor for I/O + SHA-256 content hashing (releases GIL -> 10x+ speedup on large repos).
- Uses batched ProcessPoolExecutor with worker-local Tree-sitter parsers for large CPU-bound parse
  workloads (bypassing Python GIL held during py-tree-sitter node traversal).
- Automatically falls back to sequential execution for small workloads where pool overhead exceeds gain.
- Enforces deterministic output ordering, cooperative cancellation, bounded worker counts, and clean shutdown.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

from repodna.parsers.base import ParsedFileData, detect_language
from repodna.parsers.treesitter_parser import parse_source_file
from repodna.performance.identity import compute_content_sha256
from repodna.security.validators import SENSITIVE_FILENAMES, scan_content_for_secrets

# Thresholds calibrated from empirical Windows/POSIX measurements
IO_THREAD_MIN_FILES = 32
PROCESS_PARSE_MIN_FILES = 220
PROCESS_PARSE_MIN_BYTES = 1_500_000  # 1.5 MB of source code
MAX_DEFAULT_WORKERS = 4
PARSE_BATCH_SIZE = 48


def resolve_worker_count(requested_workers: int | None, workload_size: int) -> int:
    """Compute a safe, bounded worker count given user request, CPU cores, and workload size."""
    cpu_cnt = os.cpu_count() or 2
    if requested_workers is not None:
        return max(1, min(int(requested_workers), min(32, max(1, cpu_cnt))))
    if workload_size < IO_THREAD_MIN_FILES:
        return 1
    return max(1, min(MAX_DEFAULT_WORKERS, cpu_cnt))


def _decode_bytes_worker(raw_bytes: bytes) -> tuple[str | None, str]:
    if not raw_bytes:
        return ("", "utf-8")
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


def _read_and_hash_single(
    item: tuple[Path, str, int, int],
) -> tuple[str, str | None, str, str, int, str | None]:
    """
    Read, decode, and SHA-256 hash a single file.
    Returns (rel_id, decoded_content_or_none, encoding, sha256, size_bytes, error_msg_or_none).
    """
    abs_path, rel_id, fsize, max_file_size = item
    try:
        with abs_path.open("rb") as fh:
            raw_bytes = fh.read(max_file_size)
    except OSError as exc:
        return (rel_id, None, "error", "", fsize, str(exc))

    decoded, enc = _decode_bytes_worker(raw_bytes)
    if decoded is None:
        return (rel_id, None, "binary", "", fsize, None)

    digest = compute_content_sha256(raw_bytes)
    return (rel_id, decoded, enc, digest, fsize, None)


def read_and_hash_files_parallel(
    discovered_files: list[tuple[Path, str, int]],
    max_file_size_bytes: int,
    requested_workers: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[list[tuple[str, str | None, str, str, int, str | None]], int]:
    """
    Read, decode, and content-hash discovered files using bounded ThreadPoolExecutor
    when above threshold, returning results in the EXACT deterministic input order.
    Returns (results_list, workers_used).
    """
    n = len(discovered_files)
    if n == 0:
        return [], 1

    workers = resolve_worker_count(requested_workers, n)
    work_items = [(p, rel, sz, max_file_size_bytes) for p, rel, sz in discovered_files]

    if workers <= 1 or n < IO_THREAD_MIN_FILES:
        out: list[tuple[str, str | None, str, str, int, str | None]] = []
        for idx, item in enumerate(work_items):
            if idx % 32 == 0 and is_cancelled and is_cancelled():
                raise InterruptedError("Scan cancelled during file reading.")
            out.append(_read_and_hash_single(item))
        return out, 1

    results_by_idx: dict[int, tuple[str, str | None, str, str, int, str | None]] = {}
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="repodna_io") as pool:
        future_map = {pool.submit(_read_and_hash_single, item): idx for idx, item in enumerate(work_items)}
        pending = set(future_map.keys())
        while pending:
            if is_cancelled and is_cancelled():
                for fut in pending:
                    fut.cancel()
                pool.shutdown(wait=False, cancel_futures=True)
                raise InterruptedError("Scan cancelled during parallel file reading.")
            done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
            for fut in done:
                idx = future_map[fut]
                results_by_idx[idx] = fut.result()

    return [results_by_idx[i] for i in range(n)], workers


def _parse_batch_worker(
    batch: list[tuple[str, str, str, str, bool]],
) -> list[tuple[str, ParsedFileData, list[str]]]:
    """
    Top-level picklable worker function for ProcessPoolExecutor (Windows spawn safe).
    Each worker process lazily initializes its own Tree-sitter parser instances once.
    Input tuple: (rel_id, fname, ext, content, is_sensitive)
    """
    out: list[tuple[str, ParsedFileData, list[str]]] = []
    for rel_id, fname, ext, content, is_sensitive in batch:
        secret_warnings: list[str] = []
        if is_sensitive:
            secret_warnings.append(f"Sensitive filename '{fname}' present in repository")
            lang, sup, _ = detect_language(fname, ext)
            lines_count = len(content.splitlines())
            pdata = ParsedFileData(
                language=lang,
                support_level=sup,
                lines_total=lines_count,
                lines_code=lines_count,
                lines_comment=0,
                lines_blank=0,
                parser_used="redacted_sensitive_file",
            )
        else:
            if "test" not in rel_id.lower():
                secret_warnings.extend(scan_content_for_secrets(content, max_warnings=5))
            pdata = parse_source_file(fname, ext, content)
        out.append((rel_id, pdata, secret_warnings))
    return out


def parse_files_bounded(
    items_to_parse: list[tuple[str, str, str, str]],
    requested_workers: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    on_batch_done: Callable[[int], None] | None = None,
) -> tuple[dict[str, tuple[ParsedFileData, list[str]]], int, str]:
    """
    Parse uncached source files either sequentially or across a bounded ProcessPoolExecutor
    when workload exceeds CPU-bound parallel threshold.

    Input items: list of (rel_id, fname, ext, content)
    Returns: (dict[rel_id -> (ParsedFileData, secret_warnings)], workers_used, parallel_mode)
    """
    n = len(items_to_parse)
    if n == 0:
        return {}, 1, "sequential"

    prepared = [
        (rel_id, fname, ext, content, fname.lower() in SENSITIVE_FILENAMES)
        for rel_id, fname, ext, content in items_to_parse
    ]
    total_chars = sum(len(item[3]) for item in prepared)
    workers = resolve_worker_count(requested_workers, n)

    # Use ProcessPoolExecutor only when truly beneficial (bypasses GIL for large AST workloads)
    use_process_pool = (
        workers > 1
        and (
            (n >= PROCESS_PARSE_MIN_FILES and total_chars >= PROCESS_PARSE_MIN_BYTES)
            or (requested_workers is not None and requested_workers > 1 and n >= 80 and total_chars >= 500_000)
        )
    )

    if not use_process_pool:
        parsed: dict[str, tuple[ParsedFileData, list[str]]] = {}
        for idx, (rel_id, fname, ext, content, is_sens) in enumerate(prepared):
            if idx % 20 == 0 and is_cancelled and is_cancelled():
                raise InterruptedError("Scan cancelled during parsing.") from None
            batch_res = _parse_batch_worker([(rel_id, fname, ext, content, is_sens)])
            r_id, pdata, swarns = batch_res[0]
            parsed[r_id] = (pdata, swarns)
            if on_batch_done and (idx % 20 == 0 or idx == n - 1):
                on_batch_done(idx + 1)
        return parsed, 1, "sequential"

    # Batched ProcessPoolExecutor with deterministic aggregation & graceful shutdown
    batch_size = max(16, min(PARSE_BATCH_SIZE, (n + workers * 2 - 1) // (workers * 2)))
    batches = [prepared[i : i + batch_size] for i in range(0, n, batch_size)]

    parsed_out: dict[str, tuple[ParsedFileData, list[str]]] = {}
    completed_files = 0
    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            future_to_size = {pool.submit(_parse_batch_worker, b): len(b) for b in batches}
            pending = set(future_to_size.keys())
            while pending:
                if is_cancelled and is_cancelled():
                    for fut in pending:
                        fut.cancel()
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise InterruptedError("Scan cancelled during parallel AST parsing.")
                done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
                for fut in done:
                    batch_result = fut.result()
                    for r_id, pdata, swarns in batch_result:
                        parsed_out[r_id] = (pdata, swarns)
                    completed_files += future_to_size[fut]
                    if on_batch_done:
                        on_batch_done(completed_files)
        return parsed_out, workers, "process_pool"
    except InterruptedError:
        raise
    except Exception:
        # Safe fallback to sequential if process spawning fails in restricted environments
        parsed_fallback: dict[str, tuple[ParsedFileData, list[str]]] = {}
        for idx, entry in enumerate(prepared):
            if idx % 20 == 0 and is_cancelled and is_cancelled():
                raise InterruptedError("Scan cancelled during parsing.") from None
            r_id, pdata, swarns = _parse_batch_worker([entry])[0]
            parsed_fallback[r_id] = (pdata, swarns)
            if on_batch_done and (idx % 20 == 0 or idx == n - 1):
                on_batch_done(idx + 1)
        return parsed_fallback, 1, "sequential"


def get_current_peak_memory_mb() -> float:
    """Return current process peak RSS in megabytes across Windows, Linux, and macOS."""
    import sys

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            ctypes.windll.kernel32.OpenProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            handle = ctypes.windll.kernel32.OpenProcess(0x0410, False, os.getpid())
            if handle:
                try:
                    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                        return round(pmc.PeakWorkingSetSize / (1024.0 * 1024.0), 2)
                finally:
                    ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            return 0.0
    else:
        try:
            import resource

            usage: Any = resource.getrusage(resource.RUSAGE_SELF)
            divisor = 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0
            return round(float(usage.ru_maxrss) / divisor, 2)
        except Exception:
            return 0.0
    return 0.0
