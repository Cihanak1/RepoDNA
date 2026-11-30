# RepoDNA v0.12.0 — Multi-Stage Non-Root Container Distribution
# Zero-execution local-first repository intelligence workstation & CLI.

# Stage 1: Build the React Workstation UI
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Minimal Python 3.12 non-root runtime
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="RepoDNA" \
      org.opencontainers.image.description="Local-first, zero-execution repository architecture, quality, and AI agent intelligence platform." \
      org.opencontainers.image.source="https://github.com/Cihanak1/RepoDNA" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.13.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REPODNA_CACHE_DIR=/cache

# Install git only (needed for read-only commit history / baseline diff inspection)
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 repodna \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin repodna \
    && mkdir -p /app /workspace /cache \
    && chown -R 10001:10001 /app /cache

WORKDIR /app

# Copy package metadata, backend source, and built frontend assets
COPY pyproject.toml README.md LICENSE ./
COPY backend/ ./backend/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN pip install --no-cache-dir . \
    && chown -R 10001:10001 /app /cache

USER 10001:10001

# Allow read-only inspection of mounted Git repositories owned by host UIDs
RUN git config --global --add safe.directory '*'

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

ENTRYPOINT ["repodna"]
CMD ["start", "--host", "0.0.0.0", "--port", "8000"]
