# Awesome Lists — Eligibility Audit & Pull Request Drafts

> **Policy Notice:** No pull requests have been submitted automatically to any third-party repository. Review eligibility criteria and approve each draft manually before opening a PR.

---

## 1. Eligibility Matrix (Audited 2026-12-01)

| Target Repository | Contribution Requirements | RepoDNA Eligibility | Action |
| :--- | :--- | :---: | :--- |
| **`wong2/awesome-mcp-servers`** | Public installable repository; strict alphabetical order within category; concise description matching README style. | **ELIGIBLE NOW** | Ready for manual PR submission after `launch-preparation` merges to `main`. |
| **`punkpeye/awesome-mcp-servers`** | Public repo; strict alphabetical order; **requires verified Glama MCP server listing backlink** (in README or website) noted in PR description. | **ELIGIBLE AFTER GLAMA LISTING** | Register `Cihanak1/RepoDNA` on `glama.ai/mcp/servers`, add backlink, then submit PR. |
| **`modelcontextprotocol/servers`** | Core reference implementations only; does not accept arbitrary standalone products into source tree. | **NOT APPLICABLE (Reference Repo)** | Do **not** submit product code PR. Use community registries / Awesome lists instead. |
| **`analysis-tools-dev/static-analysis`** | Requires **≥ 6 months** project history, **≥ 20 GitHub stars**, and **> 1 human contributor**. | **NOT YET ELIGIBLE** | Wait until RepoDNA reaches ≥ 20 organic stars, ≥ 6 months history, and ≥ 2 human contributors. |
| **`vinta/awesome-python`** | Requires **≥ 1 month** age, production-ready, strict **hard cap of 5 entries per use case** (3 obvious + 2 challengers with adoption evidence; requires displacing an entry if full). | **DEFERRED (HIGH BAR)** | Re-evaluate after organic Python community adoption and PyPI traction. |

---

## 2. PR Draft A — `wong2/awesome-mcp-servers` (Ready Now)

- **Target file:** `README.md` (Category: **Developer Tools** or **Code Analysis**, placed strictly in alphabetical order under `R`)
- **Branch name:** `add-repodna-mcp-server`
- **PR Title:** `Add RepoDNA local-first architecture & code intelligence MCP server`

### Proposed Markdown Entry
```markdown
- [RepoDNA](https://github.com/Cihanak1/RepoDNA) - Local-first architecture and code intelligence MCP server (47 read-only tools, 9-language Tree-sitter AST, token-budgeted context packing, preflight/postflight verification, zero target code execution).
```

### PR Description
```markdown
### Summary
Adds **RepoDNA** (`https://github.com/Cihanak1/RepoDNA`), an MIT-licensed, local-first static architecture and code intelligence MCP server for Python 3.12+ (`pip install repodna-engine`).

### Verification Checklist
- [x] Public, installable open-source repository (`v1.0.1` on PyPI and GitHub Releases)
- [x] Runs locally via `repodna mcp --tool-profile minimal|architecture|code-intelligence|full`
- [x] 47 read-only MCP tools with zero execution of analyzed target repository code
- [x] Placed in strict alphabetical order matching existing README formatting
```

---

## 3. PR Draft B — `punkpeye/awesome-mcp-servers` (After Glama Listing)

- **Prerequisite:** Submit `https://github.com/Cihanak1/RepoDNA` to `https://glama.ai/mcp/servers`, obtain the verified listing URL, and add the Glama backlink to `site/index.html` or `README.md`.
- **Target file:** `README.md` (Category: **Developer Tools**, alphabetical order under `R`)
- **Branch name:** `add-repodna`
- **PR Title:** `Add RepoDNA (local-first code & architecture intelligence)`

### Proposed Markdown Entry
```markdown
- [Cihanak1/RepoDNA](https://github.com/Cihanak1/RepoDNA) 🐍 🏠 - Local-first architecture and code intelligence server with 47 read-only MCP tools, 9-language Tree-sitter AST analysis, token-budgeted context packing, and zero target code execution.
```
*(Verify exact emoji legend in `punkpeye/awesome-mcp-servers` README before submitting: `🐍` Python, `🏠` Local.)*

### PR Description
```markdown
### Summary
Adds **RepoDNA** (`https://github.com/Cihanak1/RepoDNA`), an open-source (MIT) local-first architecture and code intelligence MCP server.

### Glama Backlink Verification
- Glama listing URL: `<INSERT_VERIFIED_GLAMA_URL>`
- Backlink location: `<INSERT_README_OR_SITE_URL>`

### Checklist
- [x] Entry placed in strict alphabetical order
- [x] Matches repository style, capitalization, and punctuation
- [x] Installable via `pip install repodna-engine` and runnable via `repodna mcp`
```

---

## 4. Deferred PR Draft C — `analysis-tools-dev/static-analysis` (Hold Until Milestones Met)

- **Do NOT open until:** RepoDNA has **≥ 6 months** history, **≥ 20 organic GitHub stars**, and **≥ 2 human contributors**.
- **Proposed entry (Multi-language / Architecture):**
```markdown
- [RepoDNA](https://github.com/Cihanak1/RepoDNA) — Local-first static architecture and code intelligence platform (9-language Tree-sitter AST, Tarjan SCC cycle detection, complexity, Winnowing clones, SARIF 2.1.0, zero target code execution).
```
