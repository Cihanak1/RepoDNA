# RepoDNA v0.9.0 — Live Architecture Security Model (`SECURITY.md`)

RepoDNA v0.9.0 enforces local-first, loopback-only, zero-execution, opt-in live monitoring security boundaries.

---

## 1. Opt-In & Zero-Execution Guarantees

- **No Automatic Watching**: Launching RepoDNA (CLI, FastAPI, or Web UI) starts zero filesystem watchers. Monitoring begins only upon explicit user consent (`POST /api/live/sessions` or `repodna watch <target>`).
- **No System-Wide Daemons**: No OS services, registry keys, launchd plists, systemd units, or login startup tasks are installed.
- **Zero Target Execution**: Analyzed repositories' source code, build scripts, Git hooks, package manager hooks, or executables are never executed.
- **No Remote Polling**: `LiveSessionManager.create_session()` explicitly rejects `http://`, `https://`, `git://`, `ssh://`, and `file://` URLs with `REMOTE_WATCH_UNSUPPORTED`.
- **Home Directory Protection**: `validate_live_workspace_root()` reuses `validate_local_directory()` and additionally blocks watching the user's home directory root (`HOME_DIR_WATCH_BLOCKED`).

---

## 2. Loopback-Only API, DNS Rebinding & CSRF Protection

Implemented in `backend/repodna/api/app.py`:

1. **Host Header Validation (`loopback_security_middleware`)**:
   - Rejects any request whose `Host` header is not in `{"localhost", "127.0.0.1", "::1", "[::1]", "testserver"}` with HTTP `403` (`FORBIDDEN_HOST`).
   - Defends against browser DNS rebinding attacks targeting `127.0.0.1:8000`.
2. **Origin Header Validation**:
   - When a browser sends an `Origin` header, it must match `^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$` (or an explicit `REPODNA_ALLOWED_ORIGINS` opt-in override). Untrusted origins (e.g., `https://evil.example`, `null`) are rejected with HTTP `403` (`FORBIDDEN_ORIGIN`).
   - Non-browser local CLI clients without an `Origin` header remain supported.
3. **Tightened CORS Middleware**:
   - Replaces wildcard `allow_origins=["*"]` with explicit loopback regex `allow_origin_regex`, `allow_credentials=False`, and minimal allowed methods (`GET`, `POST`, `DELETE`, `OPTIONS`) and headers (`Content-Type`, `Last-Event-ID`, `Accept`, `Cache-Control`).

---

## 3. Repository Boundary, Symlink, Junction & Traversal Protection

Implemented in `backend/repodna/live/filtering.py` (`LivePathFilter`):

- Raw paths delivered by native OS watchers are treated as untrusted input.
- Every path is validated against:
  - Null-byte rejection (`\x00`)
  - Ancestor-by-ancestor symlink and Windows NTFS junction checks (`os.path.islink()` and `os.path.isjunction()`)
  - Canonical containment (`is_safe_subpath()` + `resolved.is_relative_to(root_resolved)`)
- Paths resolving outside the canonical workspace root (via `..` traversal, symlinks, or junctions) are unconditionally dropped before entering `EventCoordinator`.
- `PollingFilesystemObserver` scans strictly with `follow_symlinks=False` and `is_safe_subpath()`.

---

## 4. Self-Event Loop Prevention & Privacy

- **Cache & Artifact Isolation**:
  - `LiveStatePersistence` writes `repodna_live_state.sqlite3` inside the user's OS cache directory (`get_default_cache_dir()`), strictly outside watched repositories, with owner-only POSIX permissions (`0o700` dir / `0o600` DB).
  - `LivePathFilter` explicitly ignores the RepoDNA cache directory and repository-local generated artifacts (`.repodna/history_cache`, `.repodna/live`, `.repodna/cache`, `.repodna/passport.json`, `.repodna/passport.md`, `.repodna/baseline.json`).
- **Event & Persistence Redaction**:
  - `sanitize_and_bound_payload()` strips `raw_source`, `source_code`, `file_content`, `content`, `secret`, `token`, `password`, `api_key`, `private_key`, and `authorization` from every SSE and JSONL frame and bounds payloads to `64 KB`.
  - Live history stores structural metadata and architectural deltas only — never raw file bodies or secrets.

---

## 5. Resource Exhaustion & DoS Guardrails

All live structures are strictly bounded (`LiveResourceLimits`):
- Concurrent live sessions: max `4` (`HTTP 429` above cap)
- Pending raw event queue: max `4,096` (non-silent overflow triggers reconciliation)
- Replay ring buffer: max `500` events
- Per-subscriber SSE queue: max `256` events (slow clients receive `stream_reset`, never stalling the producer)
- History retention: max `200` entries and `8 MB` estimated JSON size (both in-memory and SQLite WAL)
- Abandoned idle timeout: `3,600 s` when `active_subscribers == 0`
