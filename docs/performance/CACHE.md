# RepoDNA v0.8.0 — Persistent Cache Specification

## 1. Storage Location & Hygiene

RepoDNA stores its persistent SQLite WAL cache **outside** every analyzed repository so repository working trees, `.gitignore` rules, and Git status remain completely untouched:

| Platform | Default Cache Directory |
| :--- | :--- |
| **Windows** | `%LOCALAPPDATA%\RepoDNA\cache` |
| **macOS** | `~/Library/Caches/RepoDNA` |
| **Linux / POSIX** | `$XDG_CACHE_HOME/repodna` (fallback `~/.cache/repodna`) |
| **Explicit Override** | `$REPODNA_CACHE_DIR` (used for CI, containers, and isolated tests) |

Database file: `<cache_dir>/repodna_perf_cache.sqlite3` (with SQLite WAL sidecar files `-wal` and `-shm`). Directory permissions are restricted to user-only (`0700` on POSIX) upon creation.

---

## 2. SQLite Schema & Concurrency Model

Connection pragmas applied on every open:
- `PRAGMA busy_timeout = 5000;`
- `PRAGMA journal_mode = WAL;`
- `PRAGMA synchronous = NORMAL;`
- `PRAGMA foreign_keys = ON;`
- `PRAGMA temp_store = MEMORY;`
- Explicit write transactions via `BEGIN IMMEDIATE` and process/thread-safe locking (`threading.Lock`).

### Tables (`CACHE_SCHEMA_VERSION = 1`)
1. `cache_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)` — Stores `schema_version`. Any mismatch drops and recreates artifact tables cleanly.
2. `file_artifacts(artifact_key PRIMARY KEY, content_sha256, language, payload_compressed, payload_sha256, size_bytes, created_at, last_accessed_at)` — Layer-1A per-file parse artifacts.
3. `brain_artifacts(brain_key PRIMARY KEY, content_sha256, rel_path, payload_compressed, payload_sha256, size_bytes, created_at, last_accessed_at)` — Layer-1B per-file `SymbolIndexer` deep extraction artifacts.
4. `repo_snapshots(snapshot_key PRIMARY KEY, repo_identity, repo_label, snapshot_identity, limits_fp, resolver_fp, manifest_compressed, manifest_sha256, result_compressed, result_sha256, size_bytes, created_at, last_accessed_at)` — Layer-2 complete repository snapshots + manifests.

---

## 3. Serialization & Integrity Verification

- **Format**: Deterministic UTF-8 JSON (`model_dump_json()`) compressed with `zlib.compress(level=6)`.
- **Integrity Check**: SHA-256 digest of the uncompressed UTF-8 payload is stored alongside every compressed blob (`payload_sha256`, `manifest_sha256`, `result_sha256`).
- **Verification on Read**: Every read decompresses, recomputes SHA-256, verifies exact digest equality, and validates the payload through Pydantic v2 (`model_validate_json` / `TypeAdapter`). Any mismatch deletes the corrupted row, increments `corrupted_entries_recovered`, and treats the lookup as a clean cache miss.
- **No Arbitrary Code Execution**: `pickle`, `marshal`, `shelve`, and `eval` are strictly forbidden.

---

## 4. Invalidation & Isolation Guarantees

| Change Event | Cache Behavior |
| :--- | :--- |
| Unchanged repository (exact same file hashes, limits, resolver config, parser version) | **Layer-2 Warm Snapshot Hit** (`analysis_mode_executed = "warm_snapshot"`). |
| File content edited (even with identical file size and `mtime_ns`) | Content SHA-256 changes -> snapshot miss -> **Incremental** reparse of changed + affected files. |
| File added, deleted, or renamed | Manifest delta detected -> **Incremental** update + full graph/rules recomputation. |
| Resolver config changed (`pyproject.toml`, `tsconfig.json`, `package.json`, `go.mod`, `Cargo.toml`) | `resolver_fp` changes -> **Conservative Full Fallback** (`fallback_reason = "resolver_config_changed"`). |
| Scan limits changed (`max_files`, `max_file_size_bytes`, etc.) | `limits_fp` changes -> isolated snapshot key; truncated scan never reused for larger limits. |
| RepoDNA or Tree-sitter grammar version upgraded | `parser_fingerprint` changes -> automatic invalidation of old keys. |
| Two repositories with identical relative paths (`src/main.py`) | Distinct `repo_identity` (path + Git root commit hash) -> zero snapshot collision. |
| User passes `--no-cache` or UI disables cache | Cache bypassed (`cache_status = "bypassed"`); clean full scan executed. |

---

## 5. Disk Quota & LRU Eviction

- Default quota: **512 MB** (`DEFAULT_QUOTA_BYTES = 512 * 1024 * 1024`).
- After writes, if total stored bytes exceed quota, the cache evicts least-recently-accessed entries (`ORDER BY last_accessed_at ASC`) across `repo_snapshots`, `brain_artifacts`, and `file_artifacts` until usage drops to $\le 85\%$ of quota.
- Users can inspect usage and clear either a single repository or the entire cache via:
  - CLI: `repodna cache stats` / `repodna cache clear [--repo <path>]`
  - API: `GET /api/cache/stats` / `POST /api/cache/clear`
  - Web UI: **Guardrails & Performance Engine** dialog -> **Clear Cache**
