# RepoDNA VS Code Extension (`extensions/vscode/`)

The RepoDNA VS Code extension (`Cihanak1.repodna-vscode`) brings architecture health, quality diagnostics, live change tracking, declarative plugin findings, and AI agent context directly into Visual Studio Code.

## Marketplace Status (Verified)

- **VS Code Marketplace:** **PUBLISHED** (`v1.0.1`) — https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode
- **Open VSX Registry:** `NOT PUBLISHED` (not yet published; VSIX artifact is also attached to GitHub Releases).

Install directly from the VS Code Marketplace:

```bash
code --install-extension Cihanak1.repodna-vscode
```

## Capabilities

- **6 Native Activity Bar TreeViews**: Repository Overview, Architecture, Quality Findings, Live Changes, Agent Context, and Analysis Status.
- **Status Bar Indicator**: Displays current connection status, health grade, and finding counts.
- **12 Registered Commands**: Analyze workspace, refresh analysis, open Architecture Webview, show quality findings, start/pause/stop live monitoring, generate task context, inspect change impact, verify changes, open Workstation, and run Doctor.
- **UTF-16 Unicode Diagnostics**: `src/unicodeRange.ts` converts byte/UTF-8 offsets safely into VS Code UTF-16 `Range` positions so multi-byte characters and surrogate pairs never misalign diagnostics.
- **CSP-Hardened Architecture Webview**: `src/webview.ts` generates a cryptographically random 128-bit nonce per render, enforces `default-src 'none'; script-src 'nonce-...'`, and escapes all repository identifiers against XSS.
- **Workspace Trust (`limited`)**: Never auto-spawns backend processes or executes workspace-configured binaries in untrusted workspaces.

## Engine Installation

```bash
pip install repodna-engine
repodna --version
repodna doctor
```

## Local Build & Clean-Profile Installation

```bash
cd extensions/vscode
npm ci
npm run compile
npm test
npm run package
code --install-extension repodna-vscode-1.0.1.vsix
```

## Marketplace Identity

- **Publisher:** `Cihanak1` (Cihan Akalın)
- **Extension ID:** `Cihanak1.repodna-vscode`
- **Version:** `1.0.1`
