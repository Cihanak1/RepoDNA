# Docker Container Distribution (`docker/`)

RepoDNA provides a hardened, multi-stage Docker image that bundles the built React Workstation UI and Python 3.12 backend into a minimal non-root container.

## Security Properties

- **Multi-Stage Build**: Frontend built in `node:22-alpine`; final runtime uses `python:3.12-slim` with no Node.js toolchain or build caches.
- **Non-Root Execution**: Runs strictly as `UID 10001 / GID 10001` (`repodna`).
- **Read-Only Root & Workspace**: `docker/docker-compose.yml` enforces `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true`, `/tmp` as `noexec,nosuid,nodev` tmpfs, and mounts target repositories as `/workspace:ro`.
- **Loopback-Only Host Binding**: Maps `127.0.0.1:8000:8000` so the workstation is never exposed to external network interfaces by default.
- **Healthcheck**: Probes `http://127.0.0.1:8000/api/health` every 30s.

## Usage

```bash
# Build locally
docker build -f docker/Dockerfile -t repodna:0.12.0 .

# Run with hardened Compose (mounts current repo read-only)
REPODNA_WORKSPACE_DIR=/path/to/repo docker compose -f docker/docker-compose.yml up
```

## Verification & Registry Status

- **Local Host Docker**: `NOT VERIFIED` (local Docker Desktop Linux daemon is not running on the Windows build host).
- **GitHub Actions CI (`ubuntu-latest`)**: `VERIFIED` — the `ecosystem-integration` CI job builds `docker/Dockerfile`, starts the container with `--read-only --cap-drop ALL --security-opt no-new-privileges:true` and `:ro` workspace mount, asserts `id -u == 10001`, and verifies `/api/health` and `/api/ecosystem/handshake`.
- **GHCR Registry**: `NOT PUBLISHED` (release-gated in `.github/workflows/publish-release.yml` behind `vars.ENABLE_GHCR_PUBLISH == 'true'`).
