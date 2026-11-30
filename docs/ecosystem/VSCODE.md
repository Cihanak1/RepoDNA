# RepoDNA VS Code Extension (`extensions/vscode/`)

The RepoDNA VS Code extension (`repodna-dev.repodna-vscode`) brings architecture health, quality diagnostics, live change tracking, declarative plugin findings, and AI agent context directly into VS Code.

## Capabilities

- **6 Native Activity Bar TreeViews**: Architecture Overview, Architecture Violations, Quality Findings, Live Architecture Alerts, Agent Context, and Declarative Plugins.
- **Status Bar Indicator**: Displays current connection status, health grade, and finding counts.
- **12 Registered Commands**: Scan workspace, open Architecture Graph Webview, run Doctor, validate plugins, refresh diagnostics, start/stop local backend, pack AI agent context, and inspect Workspace Trust status.
- **UTF-16 Unicode Diagnostics**: `src/unicodeRange.ts` converts byte/UTF-8 offsets safely into VS Code UTF-16 `Range` positions so multi-byte characters and surrogate pairs never misalign diagnostics.
- **CSP-Hardened Architecture Webview**: `src/webview.ts` generates a cryptographically random 128-bit nonce per render, enforces `default-src 'none'; script-src 'nonce-...'`, and escapes all repository identifiers against XSS.
- **Workspace Trust (`limited`)**: Never auto-spawns backend processes or executes workspace-configured binaries in untrusted workspaces.

## Local Build & Clean-Profile Installation

```bash
cd extensions/vscode
npm ci
npm run compile
npm test
npm run package
code --install-extension repodna-0.12.0.vsix
```

## Marketplace Status

- **VS Code Marketplace**: `NOT PUBLISHED` (no external Marketplace publisher PAT configured in this environment).
- **Open VSX**: `NOT PUBLISHED` (no external Open VSX token configured).
- **Installable Artifact**: `repodna-0.12.0.vsix` is built, verified in a clean isolated VS Code profile (`1.145.2`), and attached to the GitHub Release with SHA-256 checksums.
