# RepoDNA v0.12.0 — Unified Installation Guide

## 1. Python Package (GitHub Release Wheel / Source)

```bash
# From GitHub Release wheel
pip install repodna-0.12.0-py3-none-any.whl

# Or from source checkout
pip install -e ".[dev]"

# Verify installation & ecosystem health
repodna --version
repodna doctor
```

> Note: `repodna` on PyPI is occupied by an unrelated project (`github.com/repodna/repodna`). Install from GitHub Release artifacts or source until PyPI naming is resolved.

## 2. VS Code Extension (VSIX)

```bash
code --install-extension repodna-0.12.0.vsix
```

## 3. GitHub Actions CI

Reference directly from your repository workflow:

```yaml
- uses: Cihanak1/RepoDNA/integrations/github-action@v0.12.0
  with:
    repository: "."
    profile: "advisory"
    quality: "true"
    architecture: "true"
```

## 4. Docker Container

```bash
docker build -f docker/Dockerfile -t repodna:0.12.0 .
REPODNA_WORKSPACE_DIR=/path/to/repo docker compose -f docker/docker-compose.yml up
```

## 5. AI Agent / MCP Setup

```bash
repodna setup antigravity
repodna setup codex
repodna doctor --format json
```
