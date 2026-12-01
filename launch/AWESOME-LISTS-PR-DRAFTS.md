# Awesome Lists — Live-Verified Eligibility Audit & Submission Drafts

> **Policy Notice:** No pull requests or web form submissions have been sent automatically to any third-party repository or directory. Recheck each target's live `CONTRIBUTING.md` / `README.md` immediately before submitting manually.

---

## 1. Live-Verified Eligibility Matrix (Rechecked 2026-12-01 via GitHub API)

| Target Repository | Live-Verified Submission Rules | RepoDNA Eligibility | Action |
| :--- | :--- | :---: | :--- |
| **`wong2/awesome-mcp-servers`** | Live `README.md` explicitly states: *"We do not accept PRs. Please submit your MCP on the website: https://mcpservers.org/submit"*. | **ELIGIBLE VIA WEB FORM (NO PRs)** | Do **not** open a GitHub PR. Submit manually via `https://mcpservers.org/submit` after PR #18 merges. |
| **`punkpeye/awesome-mcp-servers`** | Live `CONTRIBUTING.md` requires: public installable GitHub repo (not remote-only), strict alphabetical order, matching README style, and a **verified backlink to your `https://glama.ai/mcp/servers` listing** (in README or website) noted in PR description. | **ELIGIBLE AFTER GLAMA LISTING** | Register `Cihanak1/RepoDNA` on `glama.ai/mcp/servers`, add backlink, then submit PR Draft A. |
| **`modelcontextprotocol/servers`** | Core reference implementations only; does not accept arbitrary standalone products into source tree. | **NOT APPLICABLE (Reference Repo)** | Do **not** submit product code PR. |
| **`analysis-tools-dev/static-analysis`** | Requires **≥ 6 months** project history, **≥ 20 GitHub stars**, and **> 1 human contributor**. | **NOT YET ELIGIBLE** | Hold until RepoDNA reaches ≥ 20 organic stars, ≥ 6 months history, and ≥ 2 human contributors. |
| **`vinta/awesome-python`** | Requires **≥ 1 month** age, production-ready, strict **hard cap of 5 entries per use case** (3 obvious + 2 challengers with adoption evidence; requires displacing an entry if full). | **DEFERRED (HIGH BAR)** | Re-evaluate after organic Python community adoption. |

---

## 2. Web Form Submission Draft — `wong2/awesome-mcp-servers` (`https://mcpservers.org/submit`)

- **Do NOT open a GitHub PR** (rejected per live `README.md`).
- **Submission URL:** `https://mcpservers.org/submit`
- **Repository URL:** `https://github.com/Cihanak1/RepoDNA`
- **Name:** `RepoDNA`
- **Category:** Developer Tools / Code Analysis
- **Concise Description:**
  > Local-first architecture and code intelligence MCP server (47 read-only tools across 4 profiles, 9-language Tree-sitter AST, token-budgeted context packing, preflight/postflight verification, zero target code execution). Install via `pip install repodna-engine` and run `repodna mcp --tool-profile minimal`.

---

## 3. PR Draft A — `punkpeye/awesome-mcp-servers` (After Glama Listing)

- **Prerequisite:** Submit `https://github.com/Cihanak1/RepoDNA` to `https://glama.ai/mcp/servers`, obtain the verified listing URL, and add the Glama backlink to `site/index.html` or `README.md`.
- **Target file:** `README.md` (Category: **Developer Tools**, strict alphabetical order under `R`)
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
- [x] Public installable repository (`pip install repodna-engine` → `repodna mcp`)
```

---

## 4. Deferred PR Draft B — `analysis-tools-dev/static-analysis` (Hold Until Milestones Met)

- **Do NOT open until:** RepoDNA has **≥ 6 months** history, **≥ 20 organic GitHub stars**, and **≥ 2 human contributors**.
- **Proposed entry (Multi-language / Architecture):**
```markdown
- [RepoDNA](https://github.com/Cihanak1/RepoDNA) — Local-first static architecture and code intelligence platform (9-language Tree-sitter AST, Tarjan SCC cycle detection, complexity, Winnowing clones, SARIF 2.1.0, zero target code execution).
```
