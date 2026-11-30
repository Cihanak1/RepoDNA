# RepoDNA v0.12.0 — Technical Field Research

## 1. VS Code Extension API & Security Model
- **Activation & Startup:** Avoid `*` activation events. Activate lazily on commands (`onCommand:repodna.*`), views (`onView:repodna.*`), or workspace config (`.repodna/architecture.yml`).
- **Workspace Trust (`capabilities.untrustedWorkspaces`):**
  - Declare `supported: "limited"` with explicit `restrictedConfigurations` (locking down `repodna.pythonPath`, `repodna.backendUrl`, `repodna.autoStartBackend`).
  - In Restricted Mode: NEVER auto-start backend subprocesses, NEVER install dependencies, NEVER start file watchers, NEVER load plugins. Re-evaluate cleanly on `vscode.workspace.onDidGrantWorkspaceTrust`.
- **Webview Security:**
  - Mandatory strict CSP meta tag with per-render cryptographic nonce (`default-src 'none'; style-src ${webview.cspSource} 'nonce-...'; script-src 'nonce-...'; img-src ${webview.cspSource} data:;`).
  - No `unsafe-eval`, no remote scripts, restricted `localResourceRoots`, typed message schema validation, HTML-escaped repository names/symbols/messages.
- **Unicode Source Ranges:** Tree-sitter emits UTF-8 byte offsets; VS Code `vscode.Position(line, character)` uses 0-indexed **UTF-16 code units**. Conversion must account for multibyte UTF-8 characters (e.g., Turkish `ğ/ş/ı`, CJK, emoji surrogate pairs) and CRLF/LF line endings.
- **Backend Process Ownership:** Bind strictly to `127.0.0.1` on an OS-assigned free port, verify the process via a signed/versioned `/api/ecosystem/handshake` before sending workspace data, and terminate ONLY child processes spawned and owned by this extension instance.

## 2. GitHub Actions Security & Composite Action Design
- **Action Type:** **Composite Action** (`integrations/github-action/action.yml`) invoking RepoDNA's canonical Python CLI. Portable across Linux/macOS/Windows runners with zero Node bundle bloat and zero duplicate analysis logic.
- **Hardening:**
  - Least-privilege default `permissions: { contents: read }`.
  - Never use `pull_request_target` to check out untrusted PR head code.
  - Map ALL inputs to `env:` variables before shell steps (never `${{ inputs.* }}` directly inside `run:`).
  - Write `GITHUB_OUTPUT` using randomized EOF delimiters (`<<EOF_<hex>`) to eliminate newline/workflow-command injection.
  - Validate Git refs strictly (`_SAFE_BRANCH_RE`) and never execute target repository build/test/package scripts.
  - SARIF 2.1.0 upload is explicit opt-in via artifact handoff or `security-events: write`; secret values are redacted prior to SARIF emission.

## 3. Python Packaging & PyPI Trusted Publishing (OIDC)
- **PyPI Name Audit:** Verified `https://pypi.org/pypi/repodna/json` returns `HTTP 200` for an unrelated package (`github.com/repodna/repodna`). RepoDNA must NOT claim ownership or attempt unauthorized upload.
- **Trusted Publishing Workflow:** Separate `build` job from `pypi-publish` job; grant `id-token: write` ONLY to the `pypi-publish` job gated by a protected GitHub Environment (`pypi`) and `release: [published]` trigger. Zero long-lived PyPI API tokens in repository or secrets.

## 4. Container Distribution (Docker / OCI)
- Multi-stage Dockerfile (`node:22-alpine` frontend build + `python:3.12-slim` runtime).
- Non-root user (`repodna`, UID `10001`), read-only workspace mount (`/workspace:ro`), explicit bounded cache volume (`/cache`), OCI standard labels (`org.opencontainers.image.*`), `HEALTHCHECK` against `/api/health`, default host binding `127.0.0.1:8000:8000`.
- Compatible with RepoDNA's `loopback_security_middleware` (validates `Host: localhost:8000` / `127.0.0.1:8000` without disabling CSRF/DNS-rebinding protection).

## 5. Safe Plugin SDK Architecture
- **Core Rule:** Python `entry_points` execute arbitrary code on import — an in-process Python plugin is NEVER a sandbox.
- **v0.12.0 Mandatory Safe Model:** **Declarative, zero-execution rule packs** (typed JSON/YAML manifests with strict schema version, size limits, depth limits, bounded safe regex/predicates, zero `eval`/`exec`/`import`, deterministic finding IDs, and automatic cache-fingerprint invalidation).
- Untrusted repositories can NEVER trigger automatic Python plugin imports or executable hooks.
