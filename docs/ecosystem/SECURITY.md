# RepoDNA v0.12.0 — Ecosystem Security Model

RepoDNA preserves its **local-first, read-only, zero-execution** identity across every new ecosystem surface.

## Threat Mitigations by Surface

1. **VS Code Extension (`extensions/vscode/`)**:
   - Declares `untrustedWorkspaces.supported = "limited"` with `pythonPath`, `backendUrl`, and `autoStartBackend` in `restrictedConfigurations`.
   - Enforces loopback-only (`127.0.0.1` / `localhost` / `[::1]`) backend URL validation to prevent SSRF or exfiltrating repository data to remote hosts.
   - Webview enforces strict CSP (`default-src 'none'; script-src 'nonce-<128-bit>'`) and HTML-escapes all repository paths/symbols against XSS.
2. **Composite GitHub Action (`integrations/github-action/`)**:
   - Zero shell interpolation of inputs (strict `env:` passing to Python).
   - Strict Git ref regex validation before `subprocess.run(..., shell=False)`.
   - Randomized `EOF_<hex>` delimiters for `GITHUB_OUTPUT` to eliminate newline/command injection.
   - Fork-safe example workflows (`pull_request` + `contents: read`).
   - Validated SARIF 2.1.0 export with zero raw secrets.
3. **Declarative Plugin SDK (`backend/repodna/plugins/`)**:
   - Strictly YAML/JSON declarative schema — zero Python `import`, `eval`, or subprocess execution.
   - Explicit denylist of executable keys (`entrypoint`, `python_module`, `script`, `command`, `exec`, `shell`, `eval`, `python`, `hook`).
   - ReDoS regex guard, YAML nesting depth cap (`16`), file size cap (`256 KiB`), rule count cap (`100`), finding cap (`200/rule`), evaluation time budget (`5000 ms`), and repo boundary path containment.
4. **Docker Distribution (`docker/`)**:
   - Non-root user (`10001:10001`), `read_only: true` root filesystem, `cap_drop: [ALL]`, `no-new-privileges:true`, `/workspace:ro` bind mount, and `127.0.0.1:8000:8000` host loopback port mapping.
5. **Release Distribution (`.github/workflows/publish-release.yml`)**:
   - Triggered strictly on `release: [published]`, never on PRs.
   - Isolated PyPI OIDC Trusted Publishing job (`id-token: write`, zero static tokens) guarded by `vars.ENABLE_PYPI_PUBLISH == 'true'`.
