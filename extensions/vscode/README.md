# RepoDNA VS Code Extension (v0.12.0)

Local-first repository architecture, deep code quality, live monitoring, and AI agent context intelligence inside Visual Studio Code.

## Features
- **Native Activity Bar & 6 Tree Views:** Repository Overview, Architecture, Quality Findings, Live Changes, Agent Context, Analysis Status.
- **Unicode-Accurate Diagnostics:** Maps architecture contract violations, complexity hotspots, duplicates, conservative unused candidates (`Hint`), and AST security signals (`Warning`).
- **Secure Architecture Webview:** Strict nonce CSP, HTML-escaped rendering, Light/Dark/High-Contrast VS Code theme tokens.
- **Workspace Trust First:** Restricted Mode disables backend process startup, live monitoring, and workspace path overrides.
- **Local-First & Zero Execution:** Connects strictly over `127.0.0.1` with `/api/ecosystem/handshake` verification and terminates only extension-owned backend child processes.

## Local VSIX Installation
```bash
code --install-extension repodna-0.12.0.vsix
```
