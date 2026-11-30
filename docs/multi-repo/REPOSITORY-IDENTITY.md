# Canonical Repository Identity (`identity.py`)

- **Repository ID ≠ Filesystem Basename**: `compute_canonical_repository_id()` hashes the normalized canonical path (case-normalized on Windows, resolved symlinks). Two distinct repositories with the same basename (`team-a/service` vs `team-b/service`) always receive distinct `repository_id` values and are never merged.
- **Git Metadata**: Extracts commit SHA, dirty working-tree state, worktree indicator, and credential-sanitized remote URL. Same remote URL across two checkouts never implies identical source state.
