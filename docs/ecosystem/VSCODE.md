# RepoDNA VS Code Extension (`extensions/vscode/`)

The RepoDNA VS Code extension (`Cihanak1.repodna-vscode`) brings architecture health, quality diagnostics, live change tracking, declarative plugin findings, and AI agent context directly into VS Code.

## Marketplace Status (Verified)

- **VS Code Marketplace**: **PUBLISHED** (`v1.0.1`) — https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode
- **Open VSX Registry**: `NOT PUBLISHED` (not yet published; VSIX artifact is also attached to GitHub Releases).

Install directly from the VS Code Marketplace:

```bash
code --install-extension Cihanak1.repodna-vscode
```

Ensure the local Python engine is installed:

```bash
pip install repodna-engine
repodna doctor
```

## Capabilities

- **6 Native Activity Bar TreeViews**: Architecture Overview, Architecture Violations, Quality Findings, Live Architecture Alerts, Agent Context, and Declarative Plugins.
- **Status Bar Indicator**: Displays current connection status, health grade, and finding counts.
- **12 Registered Commands**: Scan workspace, open Architecture Graph Webview, run Doctor, validate plugins, refresh diagnostics, start/stop local backend, pack AI agent context, and inspect Workspace Trust status.
- **UTF-16 Unicode Diagnostics**: `src/unicodeRange.ts` converts byte/UTF-8 offsets safely into VS Code UTF-16 `Range` positions so multi-byte characters and surrogate pairs never misalign diagnostics.
- **CSP-Hardened Architecture Webview**: `src/webview.ts` generates a cryptographically random 128-bit nonce per render, enforces `default-src 'none'; script-src 'nonce-...'`, and escapes all repository identifiers against XSS.
- **Workspace Trust (`limited`)**: Never auto-spawns backend processes or executes workspace-configured binaries in untrusted workspaces.

## Local Build & Development

```bash
cd extensions/vscode
npm ci
npm run compile
npm test
npm run package
```
