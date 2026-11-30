# RepoDNA v1.0.0 — Reproducible Multi-Repository Demo Workspace

A self-contained, zero-execution static fixture demonstrating RepoDNA's architecture graph, OpenAPI 3.0 contract extraction, cross-repository impact, and agent context packing.

## Try It Locally

```bash
# Single-repository analysis on the provider service
repodna analyze demo/auth-api --format json

# Multi-repository workspace analysis
repodna workspace analyze demo/repodna-workspace.yml --format json

# Cross-repository change impact from auth-api -> web-client
repodna workspace impact demo/repodna-workspace.yml --changed auth-api --format json
```
