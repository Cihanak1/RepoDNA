# RepoDNA v0.8.0 — Persistent Cache Specification

## 1. Storage Location & Hygiene

RepoDNA stores its persistent SQLite WAL cache **outside** every analyzed repository so repository working trees, `.gitignore` rules, and Git status remain completely untouched:

| Platform | Default Cache Directory |
| :--- | :--- |
| **Windows** | `%LOCALAPPDATA%\RepoDNA\cache` |
| **macOS** | `~/Library/Caches/RepoDNA` |
| **Linux / POSIX** | `$XDG_CACHE_HOME/repodna` (fallback `~/.cache/repodna`) |
| **Explicit Override** | `$REPODNA_CACHE_DIR` (used for CI, containers, and isolated tests) |

Database file: `<cache_dir>/repodna_perf_cache.sqlite3` (with SQLite WAL sidecars `-wal`, `-shm`, and cross-process recovery lockfile `repodna_perf_cache.recovery.lock`). Directory permissions are restricted to user-only (`0700` on POSIX) upon creation.

---

## 2. SQLite Schema, Error Classification & Concurrency Model

Connection pragmas applied on every open:
- `PRAGMA busy_timeout = 5000;` (configurable for testing)
- `PRAGMA journal_mode = WAL;`
- `PRAGMA synchronous = NORMAL;`
- `PRAGMA foreign_keys = ON;`
- `PRAGMA temp_store = MEMORY;`
- `PRAGMA auto_vacuum = INCREMENTAL;` (on fresh database initialization)
- Explicit write transactions via `BEGIN IMMEDIATE` and bounded transient backoff retries (`3` attempts on `SQLITE_BUSY`/`SQLITE_LOCKED`).

### SQLite Error Classification & Cross-Process RW Lock Protocol (`classify_sqlite_error`)
Errors are strictly separated using SQLite primary & extended error codes (`sqlite_errorcode & 0xFF`):
1. **All Normal Cache Connections (`LOCK_SH`)**: Every normal SQLite cache connection holds a **shared** cross-process advisory lock (`fcntl.flock(LOCK_SH)` on POSIX, `kernel32.LockFileEx` shared lock on Windows) on `repodna_perf_cache.recovery.lock` for the full duration the connection is open. Unlimited concurrent normal readers and writers run in parallel with zero mutual blocking.
2. **Verified Corruption Recovery (`LOCK_EX`)**: Only `SQLITE_CORRUPT` (11) and `SQLITE_NOTADB` (26) can trigger recovery, and ONLY after acquiring a non-blocking **exclusive** cross-process lock (`LOCK_EX | LOCK_NB`) on the same lockfile — guaranteeing ZERO coordinated RepoDNA readers or writers are active — and holding `LOCK_EX` continuously across probe → unlink → schema rebuild (eliminating TOCTOU between RepoDNA processes). Before unlinking, recovery also probes for external uncoordinated WAL readers via `PRAGMA wal_checkpoint(TRUNCATE)` (`busy == 0`) + `PRAGMA locking_mode = EXCLUSIVE` + `BEGIN EXCLUSIVE` + `PRAGMA quick_check(1)`.
3. **Transient Lock Contention (`SQLITE_BUSY`, `SQLITE_LOCKED`, `SQLITE_PROTOCOL`)**: **NEVER triggers unlink or recovery.** Retried with bounded backoff, then degrades non-destructively to uncached execution while preserving the healthy database.
4. **Operational Errors (`SQLITE_READONLY`, `SQLITE_FULL`, `SQLITE_IOERR`, `SQLITE_CANTOPEN`, `SQLITE_PERM`, `SQLITE_NOMEM`)**: **NEVER triggers unlink or recovery.** Degrades cleanly to uncached execution without deleting existing cache files.

### Tables (`CACHE_SCHEMA_VERSION = 2`)
1. `cache_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)` — Stores `schema_version`. Any version mismatch (e.g., v1 → v2) drops and recreates artifact tables atomically.
2. `file_artifacts(artifact_key PRIMARY KEY, content_sha256, language, payload_compressed, payload_sha256, size_bytes, created_at, last_accessed_at)` — Layer-1A per-file parse artifacts.
3. `brain_artifacts(brain_key PRIMARY KEY, content_sha256, rel_path, payload_compressed, payload_sha256, size_bytes, created_at, last_accessed_at)` — Layer-1B per-file `SymbolIndexer` deep extraction artifacts.
4. `repo_snapshots(snapshot_key PRIMARY KEY, repo_identity, repo_label, snapshot_identity, limits_fp, resolver_fp, manifest_compressed, manifest_sha256, result_compressed, result_sha256, size_bytes, created_at, last_accessed_at)` — Layer-2 complete repository snapshots + manifests.

---

## 3. Serialization, Bounded Decompression & Integrity Verification

- **Format**: Deterministic UTF-8 JSON (`model_dump_json()`) compressed with `zlib.compress(level=6)`.
- **Bounded Streaming Decompression**: `_decompress_json()` uses `zlib.decompressobj().decompress(data, max_length=limit + 1)` with strict per-layer upper bounds to defeat zip-bomb memory exhaustion:
  - Layer-1A (`file_artifacts`): **16 MB** (`MAX_FILE_ARTIFACT_DECOMPRESSED_BYTES`)
  - Layer-1B (`brain_artifacts`): **32 MB** (`MAX_BRAIN_ARTIFACT_DECOMPRESSED_BYTES`)
  - Layer-2 (`repo_snapshots`): **128 MB** (`MAX_SNAPSHOT_DECOMPRESSED_BYTES`)
- **Integrity Checks on Every Read**: Rejects oversized outputs, truncated zlib streams (`not decomp.eof`), malformed zlib bytes, SHA-256 checksum mismatches, invalid UTF-8, and Pydantic validation errors. Any rejected row is purged cleanly and recomputed from source.
- **No Arbitrary Code Execution**: `pickle`, `marshal`, `shelve`, `dill`, and unsafe YAML loaders are strictly forbidden and blocked by automated AST tests.

---

## 4. Snapshot Identity, Config Freshness & Invalidation Guarantees

`snapshot_identity` and `snapshot_cache_key` cryptographically bind:
1. All discovered files' `(rel_path, content_sha256, size_bytes)`.
2. `limits_fingerprint` (`max_files`, `max_file_size_bytes`, `max_total_size_bytes`).
3. `resolver_config_fingerprint`, which preserves **exact alias priority ordering** in `tsconfig.json`/`jsconfig.json` `compilerOptions.paths` (never sorted!) PLUS content SHA-256 hashes of hidden and root semantic configuration files (`tsconfig.json`, `jsconfig.json`, `tsconfig.base.json`, `go.mod`, `pyproject.toml`, `Cargo.toml`, `package.json`, `.gitignore`, `.repodnaignore`, `.mailmap`, `architecture.yml`, `.repodna/architecture.yml`).
4. `git_state_fingerprint` from a single read-only `git --no-optional-locks status --porcelain=v2 --branch` call (capturing `HEAD` OID, active branch ref, and dirty working tree status).

| Change Event | Cache Behavior |
| :--- | :--- |
| Unchanged repository (identical file hashes, configs, limits, Git branch & status, parser version) | **Layer-2 Warm Snapshot Hit** (`analysis_mode_executed = "warm_snapshot"`). |
| File content edited (even with identical size and `mtime_ns`) | Content SHA-256 changes -> **Incremental** reparse of changed + closure files. |
| Alias target priority swapped in `tsconfig.json` (`["src/a/*", "src/b/*"]` -> `["src/b/*", "src/a/*"]`) | Ordered `resolver_fp` changes -> **Conservative Full Fallback** (`resolver_config_changed`). |
| Hidden/root config edited (`.repodna/architecture.yml`, `.gitignore`, `.repodnaignore`, `.mailmap`, `jsconfig.json`, `go.mod`, `pyproject.toml`) | `workspace_config_hashes` changes `resolver_fp` & `snapshot_identity` -> **Conservative Full Fallback** (`resolver_config_changed`). |
| Git branch switched to new branch at identical commit SHA, or dirty status changed | `git_state_fp` changes `snapshot_identity` -> warm snapshot invalidated cleanly. |
| Scan limits changed (`max_files`, `max_file_size_bytes`, etc.) | `limits_fp` changes -> isolated snapshot key; truncated scan never reused for larger limits. |
| Cache schema or parser/grammar upgraded (e.g. v1 → v2) | Automatic table invalidation / distinct key namespace. |
| User passes `--no-cache` or UI disables cache | Cache bypassed (`cache_status = "bypassed"`); clean full scan executed. |

---

## 5. Physical Disk Quota, Checkpoint & Compaction

- Default quota: **512 MB** (`DEFAULT_QUOTA_BYTES = 512 * 1024 * 1024`; configurable down to `64 KB` for tests).
- Quota is enforced against **BOTH** physical disk footprint (`.sqlite3` + `-wal` + `-shm`) AND logical payload bytes (`SUM(size_bytes)`):
  1. If WAL growth alone exceeds quota, runs `PRAGMA wal_checkpoint(TRUNCATE)` before evicting any valid rows.
  2. If still over quota, evicts LRU entries (`repo_snapshots` → `brain_artifacts` → `file_artifacts`) down to 75% target while preserving the newest fitting entry.
  3. Reclaims pages with `PRAGMA incremental_vacuum` + `PRAGMA wal_checkpoint(TRUNCATE)`.
  4. Never runs `VACUUM` on every write; performs bounded `VACUUM` only if physical size still exceeds quota, freelist waste is significant ($\ge \max(32\text{ KB}, 15\%\text{ of quota})$), cooldown elapsed, and no concurrent reader/writer holds a lock.
- API (`GET /api/cache/stats`), CLI (`repodna cache stats`), and Web UI honestly report **both** `physical_disk_bytes` (DB + WAL + SHM) and `logical_payload_bytes` (compressed artifact payloads), plus `wal_size_bytes` and `free_pages_bytes`.
