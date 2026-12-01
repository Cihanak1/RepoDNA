# Contributing to RepoDNA

Thank you for your interest in contributing to **RepoDNA**. Whether you are fixing a bug, improving documentation, adding a declarative rule pack, or sharpening AST analysis, this guide covers everything you need to get started.

## Where to Start

- Browse [`docs/GOOD-FIRST-ISSUES.md`](./docs/GOOD-FIRST-ISSUES.md) for scoped starter tasks.
- Use our structured issue forms when reporting a [Bug Report](https://github.com/Cihanak1/RepoDNA/issues/new?template=bug_report.yml) or proposing a [Feature Request](https://github.com/Cihanak1/RepoDNA/issues/new?template=feature_request.yml).
- For security vulnerabilities, report privately via [GitHub Security Advisories](https://github.com/Cihanak1/RepoDNA/security/advisories/new) — see [`SECURITY.md`](./SECURITY.md).

## Development Setup

```bash
git clone https://github.com/Cihanak1/RepoDNA.git
cd RepoDNA

# Python 3.12+ backend
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

# React/TypeScript frontend
cd frontend && npm ci && cd ..

# VS Code extension
cd extensions/vscode && npm ci && cd ..
```

## Verification Commands

Run the relevant checks before opening a pull request:

```bash
# Backend lint, static typing, and tests
python -m ruff check backend
python -m mypy backend
python -m pytest -q

# Frontend typecheck, lint, tests, and production build
cd frontend && npm run typecheck && npm run lint && npm test -- --run && npm run build

# VS Code extension compile and tests
cd extensions/vscode && npm run compile && npm test
```

## Engineering Invariants

1. **Zero Target Code Execution:** Never execute analyzed repository code, build scripts, tests, Docker Compose files, or user-supplied Python plugins.
2. **Evidence Over Claims:** Every static finding must cite verifiable AST/file evidence and honestly disclose analysis boundaries (`UNKNOWN`, `CANDIDATE`, `INCOMPLETE`).
3. **Local-First by Default:** Core analysis, Workstation UI, and MCP tools must work locally without requiring external cloud APIs or telemetry.
4. **Pull Requests:** Develop on focused branches (`feat/...`, `fix/...`, `docs/...`), keep commits atomic and meaningful, fill out the PR checklist, and ensure all CI jobs pass before merge.
