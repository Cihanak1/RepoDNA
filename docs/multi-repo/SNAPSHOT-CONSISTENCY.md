# Workspace Snapshot Vector Consistency (`identity.py`, `federation.py`)

Analyzing multiple independent repositories does **not** produce a globally atomic distributed snapshot.

- **Snapshot Vector**: `WorkspaceSnapshot` records `manifest_fingerprint`, `policy_fingerprint`, and per-repository `(repository_id, snapshot_id, commit_sha, is_dirty)` entries.
- **Consistency Statuses**: `VERIFIED_VECTOR`, `PARTIALLY_VERIFIED`, `CHANGES_PENDING`, `STALE`, `INCOMPLETE`, `UNKNOWN`.
- **Freshness Re-Verification**: `check_workspace_freshness()` and `GET /api/workspaces/{id}/freshness` re-check member repository state so stale cross-repository results are never published as fresh.
