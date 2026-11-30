# Contributing to RepoDNA

Thank you for your interest in contributing to **RepoDNA**.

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

```bash
# Backend lint, types, and tests
python -m ruff check backend
python -m mypy backend
python -m pytest -q

# Frontend checks and tests
cd frontend && npm run typecheck && npm run lint && npm test -- --run && npm run build

# VS Code extension checks
cd extensions/vscode && npm run compile && npm test
```

## Engineering Rules

- **Zero Target Code Execution:** Never execute analyzed repository code, build scripts, or tests.
- **Evidence Over Claims:** Every static finding must cite verifiable AST/file evidence and honestly disclose limitations (`UNKNOWN`, `CANDIDATE`, `INCOMPLETE`).
- **Pull Requests:** Develop on feature branches (`feat/...`, `fix/...`), keep commits atomic and meaningful, and ensure all CI jobs pass before merge.
- **Security Issues:** Report privately via GitHub Security Advisories (see [`SECURITY.md`](./SECURITY.md)).
