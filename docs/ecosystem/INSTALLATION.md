# RepoDNA — Unified Installation Guide (`v1.0.1`)

## 1. Python Package & Local Workstation UI (PyPI)

Install `repodna-engine` into a Python 3.12+ virtual environment (includes the full React Workstation UI — no Node.js required):

```bash
pip install repodna-engine
repodna start --open-browser
```

Verify installation & ecosystem health:

```bash
repodna --version
repodna doctor
```

> **Package Naming Note:** `repodna` on PyPI is an unrelated third-party project (`github.com/repodna/repodna`). Always install `repodna-engine`.

## 2. VS Code Extension (VS Code Marketplace)

Install from the [Visual Studio Code Marketplace](https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode):

```bash
code --install-extension Cihanak1.repodna-vscode
```

## 3. GitHub Actions CI

Reference the fork-safe Composite Action directly in your workflow:

```yaml
- uses: Cihanak1/RepoDNA/integrations/github-action@v1.0.1
  with:
    repository: "."
    profile: "advisory"
    quality: "true"
    architecture: "true"
```

## 4. Docker Container (Local Build)

```bash
docker build -f docker/Dockerfile -t repodna:1.0.1 .
REPODNA_WORKSPACE_DIR=/path/to/repo docker compose -f docker/docker-compose.yml up
```

*(Note: GHCR public container publishing is currently `NOT PUBLISHED`; build locally from `docker/Dockerfile`.)*

## 5. AI Agent / MCP Setup (47 Read-Only Tools)

```bash
repodna setup antigravity
repodna setup codex
repodna mcp --tool-profile minimal
```
