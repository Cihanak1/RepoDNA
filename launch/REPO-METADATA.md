# GitHub Repository Metadata & Discoverability Plan

## 1. Recommended Repository "About" Description (145 characters)

Current description (166 chars):
> Static architecture intelligence, Tree-sitter AST dependency graph visualizer, Tarjan SCC cycle detector, and explainable code health platform for local & GitHub repositories.

Recommended description (**145 chars** — concise, positioning-first, readable in GitHub search cards):
> Understand your codebase before you change it. Local-first architecture & code intelligence for developers and AI coding agents (Tree-sitter, MCP).

Recommended Homepage URL (once GitHub Pages workflow `.github/workflows/pages.yml` is merged & enabled):
> `https://cihanak1.github.io/RepoDNA/`

Recommended Social Preview Image (upload in **Settings → General → Social preview**):
> `docs/media/social-preview-1280x640.png` (`1280×640` PNG)

---

## 2. 20 Validated GitHub Topics

GitHub enforces a **hard limit of 20 topics per repository**.
Currently active topics on `Cihanak1/RepoDNA` include two obsolete topics (`code-health` and `react-flow`) that **must be removed before adding the remaining topics**, otherwise GitHub will reject the update for exceeding 20 topics.

| # | Topic | Category / Discovery Intent |
| :-: | :--- | :--- |
| 1 | `static-analysis` | Core static AST analysis discovery |
| 2 | `software-architecture` | Architecture analysis & dependency governance |
| 3 | `code-intelligence` | Code intelligence & symbol/impact navigation |
| 4 | `tree-sitter` | 9-language Tree-sitter parser ecosystem |
| 5 | `dependency-graph` | Directed module/package dependency visualization |
| 6 | `circular-dependencies` | Tarjan SCC cycle detection |
| 7 | `mcp` | Model Context Protocol ecosystem |
| 8 | `mcp-server` | 47 read-only MCP tools discovery |
| 9 | `ai-coding-agents` | Context packing & preflight/postflight for coding agents |
| 10 | `local-first` | Offline, privacy-preserving local architecture |
| 11 | `code-quality` | Complexity, clones, unused candidates, SARIF 2.1.0 |
| 12 | `sarif` | Security/CI code scanning interoperability |
| 13 | `monorepo` | Multi-repository & workspace federation |
| 14 | `developer-tools` | Broad developer productivity category |
| 15 | `vscode-extension` | Published VS Code Marketplace extension (`Cihanak1.repodna-vscode`) |
| 16 | `cli` | `repodna` command-line interface |
| 17 | `python` | Python 3.12+ engine (`pip install repodna-engine`) |
| 18 | `typescript` | React/TypeScript Workstation UI & VS Code extension |
| 19 | `fastapi` | Local HTTP/SSE backend architecture |
| 20 | `open-source` | MIT-licensed open-source discovery |

---

## 3. Ready-to-Run Maintainer Commands (Apply After Approval)

Step 1 — Remove obsolete topics first so the 20-topic GitHub limit is not exceeded:

```bash
gh repo edit Cihanak1/RepoDNA --remove-topic code-health,react-flow
```

Step 2 — Update About description, Homepage URL, and apply the exact 20 topics:

```bash
gh repo edit Cihanak1/RepoDNA \
  --description "Understand your codebase before you change it. Local-first architecture & code intelligence for developers and AI coding agents (Tree-sitter, MCP)." \
  --homepage "https://cihanak1.github.io/RepoDNA/" \
  --add-topic static-analysis,software-architecture,code-intelligence,tree-sitter,dependency-graph,circular-dependencies,mcp,mcp-server,ai-coding-agents,local-first,code-quality,sarif,monorepo,developer-tools,vscode-extension,cli,python,typescript,fastapi,open-source
```
