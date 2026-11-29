# RepoDNA v0.9.0 — Live Architecture Event Protocol (`EVENT-PROTOCOL.md`)

This document specifies the versioned Server-Sent Events (SSE) and CLI JSONL event protocol implemented by `backend/repodna/live/events.py`, `backend/repodna/api/app.py`, `backend/repodna/cli/main.py`, and `frontend/src/utils/liveStream.ts`.

---

## 1. Transport Choice: SSE Over WebSocket

Live architecture delivery is strictly server-to-client push (`GET /api/live/sessions/{session_id}/events`), while control commands (`POST /pause`, `POST /resume`, `POST /reconcile`, `DELETE /sessions/{id}`, `POST /alerts/{id}/acknowledge`) are standard idempotent REST endpoints.

- **Media Type**: `text/event-stream`
- **Headers**:
  - `Cache-Control: no-cache, no-transform`
  - `Connection: keep-alive`
  - `X-Accel-Buffering: no`
- **Retry Hint**: Every stream opens with `retry: 2000`.
- **Heartbeats**: Periodic `: heartbeat <ISO-8601 UTC>` SSE comment frames (default every `15.0s`, configurable `1.0s–60.0s`) keep local proxies and browsers alive without advancing `Last-Event-ID`.

---

## 2. Canonical Event Envelope (`schema_version = 1`)

Every emitted event (SSE `data:` JSON or CLI `--format jsonl` line) conforms to `LiveEventEnvelope`:

```json
{
  "schema_version": 1,
  "session_id": "live_a1b2c3d4e5f6",
  "session_generation": 1,
  "event_id": "1:42",
  "sequence": 42,
  "event_type": "snapshot_published",
  "timestamp": "2026-11-29T16:10:19.123456+00:00",
  "snapshot_identity": "dir:d20d198716a4270e88a30b...",
  "payload": {}
}
```

### Ordering & Identity Invariants
1. **Composite Event ID**: `event_id` is formatted as `<session_generation>:<sequence>`.
2. **Monotonic Sequence**: `sequence` strictly increases (`1, 2, 3, ...`) within a `(session_id, session_generation)`.
3. **Frontend Monotonic Guard**: `LiveEventStreamManager` in `frontend/src/utils/liveStream.ts` rejects any out-of-order or stale event where `session_generation < lastGeneration` or `(session_generation == lastGeneration && sequence <= lastSequence)` — except `stream_reset`, which resets client tracking to authoritative REST state.

---

## 3. Supported Event Types

| Event Type | Trigger | Key Payload Fields |
| :--- | :--- | :--- |
| `session_started` | Live session begins | `repo_name`, `workspace_identity`, `watcher_backend`, `limits` |
| `session_state_changed` | Valid lifecycle state transition | `from_state`, `to_state`, `reason` |
| `freshness_changed` | Freshness badge transitions | `from_freshness`, `to_freshness`, `reason` |
| `filesystem_batch` | Coalesced debounce/max-wait batch flushes | `batch_id`, `change_generation`, `raw_event_count`, `coalesced_count`, `paths_preview`, `config_changed`, `git_metadata_changed`, `overflow_detected`, `reason` |
| `analysis_started` | Authoritative cycle starts | `start_generation`, `reconcile_reason`, `changed_paths_count` |
| `analysis_progress` | Forwarded from v0.8.0 analyzer callbacks | `phase`, `message`, `progress_percent`, `files_discovered`, `files_processed` |
| `analysis_completed` | Authoritative analysis finishes (before publish) | `analysis_id`, `duration_ms`, `total_files`, `total_edges`, `cycle_count`, `health_score`, `health_grade`, `analysis_mode_executed`, `reused_files`, `reparsed_files` |
| `analysis_superseded` | Newer edit/stop/pause invalidated in-flight run | `reason`, `start_generation`, `current_generation`, `superseded_snapshot_identity` |
| `analysis_failed` | Analysis timeout, validation, or workspace error | `error_code`, `message` |
| `architecture_delta` | Structural diff between verified snapshots | `LiveArchitectureDelta` (modules, verified/candidate renames, edges, cycles, contract violations, public symbols, health delta, `has_architectural_changes`, `summary_text`) |
| `alert_created` | New deduplicated architectural or operational alert | `LiveAlert` (`alert_id`, `category`, `severity`, `status`, `title`, `explanation`, `affected_modules`, `is_underlying_issue_present`) |
| `alert_resolved` | Verified fix or operational recovery clears alert | `LiveAlert` (`status: "RESOLVED"`, `resolution_state`) |
| `snapshot_published` | Authoritative snapshot committed & ready for REST fetch | `analysis_id`, `snapshot_identity`, `published_generation`, `has_architectural_changes`, `active_alerts_count` |
| `reconciliation_required` | Queue overflow, watcher error, or manual trigger | `reason`, `overflow` |
| `stream_reset` | Replay gap, generation mismatch, or slow-client overflow | `reason`, `latest_sequence`, `session` (authoritative `LiveSessionInfo`) |
| `session_stopped` | Clean session shutdown completed | `session_id`, `reason` |

---

## 4. Reconnect, Replay & Slow-Client Protection

### 4.1 `Last-Event-ID` Replay
- Clients reconnect sending the standard `Last-Event-ID` HTTP header (or `?last_event_id=<gen>:<seq>` query fallback).
- `LiveEventBus` retains a bounded replay ring (`max_replay_events`, default `500`).
- If `requested_generation == session_generation` and `requested_sequence >= oldest_buffered_sequence - 1`, missed events are replayed in strict sequence order without loss.

### 4.2 Explicit `stream_reset` (Zero Silent Gaps)
A `stream_reset` event carrying the current authoritative `LiveSessionInfo` is emitted whenever:
- `requested_generation != session_generation` (`session_generation_mismatch`)
- `requested_sequence < oldest_buffered_sequence - 1` (`replay_buffer_gap`)
- `Last-Event-ID` is malformed (`invalid_last_event_id`)
- A slow subscriber fills its bounded queue (`max_subscriber_queue`, default `256`): the producer drains only that slow client's queue and enqueues a `stream_reset` (`slow_subscriber_queue_overflow`) without blocking the publisher or affecting healthy subscribers.

Upon receiving `stream_reset`, the browser client (`LiveEventStreamManager`) refreshes authoritative state via `GET /api/live/sessions/{id}`, `/snapshot`, `/history`, and `/alerts`.

---

## 5. Payload Security & Size Bounding

Every published payload passes through `sanitize_and_bound_payload()` (`backend/repodna/live/events.py`):
- **Forbidden Keys Stripped Recursively**: `raw_source`, `source_code`, `file_content`, `content`, `secret`, `token`, `password`, `api_key`, `private_key`, `authorization`.
- **Serialized Byte Cap**: Default `64 KB` (`max_event_payload_bytes`). Oversized lists are truncated to 25 items with `*_truncated: true` and `*_total_count`; oversized strings are bounded cleanly. Raw source code and secrets are never transmitted over SSE or JSONL.
