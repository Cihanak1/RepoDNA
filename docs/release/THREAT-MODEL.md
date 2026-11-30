# RepoDNA v1.0.0 — Threat Model

## Threat Actors & Trust Boundaries

| Threat Actor | Entry Surface | Primary Mitigation in Codebase |
| :--- | :--- | :--- |
| Malicious analyzed repository | Source files, `.csproj`, `pom.xml`, `openapi.yaml` | Zero-execution AST parsing; XXE rejection (`<!DOCTYPE`/`<!ENTITY`); remote `$ref` SSRF block (`workspace/contracts.py`); secret redaction (`agent/safety.py`, `quality/security_signals.py`). |
| Malicious workspace/plugin manifest | `repodna-workspace.yml`, `.repodna/plugins/*.yml` | `yaml.safe_load`, size/depth caps, explicit denylist of executable keys (`script`, `command`, `exec`, `eval`, `python`, `hook`), ReDoS guard (`plugins/validator.py`), canonical repo containment. |
| Path traversal / symlink / UNC escape | REST, CLI, MCP, WebUI `/assets/*`, VS Code navigation | `Path.resolve()` + `relative_to()` containment (`security/validators.py`, `api/app.py`, `extensions/vscode/src/diagnostics.ts`, `backend.ts`). |
| Untrusted local browser / Webview | Localhost REST API, VS Code Architecture Webview | Loopback-only host validation (`isLoopbackUrl`), port-impersonation handshake check (`service === 'repodna-backend'`), 128-bit random CSP nonce + HTML escaping (`webview.ts`). |
| Untrusted fork PR / CI injection | `integrations/github-action/` | Zero shell interpolation (`env:` passing only), strict Git ref regex validation, randomized `EOF_<24-hex>` `GITHUB_OUTPUT` delimiters, `pull_request` + `contents: read` templates. |
| Cross-process cache contention | SQLite WAL persistent cache | Cross-process file lock protocol (`performance/cache.py`), operational vs corruption error separation, bounded payload decompression. |
| Package-name confusion | PyPI `repodna` (third-party) | Distribution renamed to `repodna-engine` in `pyproject.toml`; all docs direct users to verified GitHub Release wheels with `SHA256SUMS.txt`. |
