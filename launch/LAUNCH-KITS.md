# RepoDNA — Platform-Specific Launch Materials

> **Policy Notice:** Do **not** publish to any external platform automatically. Every draft below is for human review, editing, and manual submission. No fake statistics, no invented testimonials, no automated voting, no spam.

---

## 1. Product Hunt

- **Name:** RepoDNA
- **Tagline (59 chars):** Local-first architecture & code intelligence for devs & AI
- **Alternative Tagline (50 chars):** Understand your codebase before you change it
- **Topics:** Developer Tools, Open Source, Artificial Intelligence, GitHub
- **Links:**
  - Website: `https://cihanak1.github.io/RepoDNA/`
  - GitHub: `https://github.com/Cihanak1/RepoDNA`
  - PyPI: `https://pypi.org/project/repodna-engine/`
  - VS Code Marketplace: `https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode`
- **Gallery Assets (Real Product Media):**
  1. `docs/media/social-preview-1280x640.png` (Cover)
  2. `docs/media/workstation-architecture.png` (Architecture Studio & Package Clusters)
  3. `docs/media/workstation-report.png` (Explainable Health & Transparency Report)
  4. `docs/media/repodna-demo.mp4` (72-second real product walkthrough)
- **Description:**
  > RepoDNA is an MIT-licensed, local-first architecture and code intelligence platform for developers and AI coding agents. It parses 9 languages with Tree-sitter ASTs (Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, C++), builds interactive dependency graphs with Tarjan SCC cycle detection, computes complexity and clone hotspots, exports SARIF 2.1.0, and exposes 47 read-only MCP tools with token-budgeted context packing — all without ever executing analyzed target repository code or sending source code to external clouds.
- **First Maker Comment (Human-Reviewed Draft):**
  > Hi everyone — I built RepoDNA because both human engineers and AI coding agents constantly make risky edits without seeing module boundaries, circular dependencies, or cross-repo impact first.
  >
  > Two design principles shaped every release up to v1.0.1:
  > 1. **Zero target code execution & local-first**: RepoDNA never runs target repository code, build scripts, or tests, and never uploads source code anywhere.
  > 2. **Honest static boundaries**: Every finding cites AST/file evidence and explicitly discloses what static analysis cannot prove (e.g., static test mapping is not runtime coverage, and estimated context tokens are not LLM billing tokens).
  >
  > You can try it locally in under a minute:
  > `pip install repodna-engine && repodna start --open-browser`
  > (Or install the VS Code extension: `Cihanak1.repodna-vscode`.)
  >
  > I'd love candid feedback on the Architecture Studio graph, the MCP tool profiles, or any language/parser edge cases you hit on your own repos.

---

## 2. DevHunt

- **Title:** RepoDNA — Understand your codebase before you change it
- **Short Summary:** Open-source, local-first architecture & code intelligence (9-language Tree-sitter AST, 47 read-only MCP tools, VS Code extension, zero target code execution).
- **Quickstart Snippet:**
  ```bash
  pip install repodna-engine
  repodna start --open-browser
  ```
- **Why developers care:**
  - Inspect directed dependency graphs, Tarjan SCC circular dependencies, and Git hotspots locally in a bundled React Workstation UI (`1,046 ms` cold → `261 ms` warm on RepoDNA's own 504-file / 93k LOC codebase).
  - Feed coding agents deterministic, token-budgeted context packs and preflight/postflight checks via 47 read-only MCP tools.
  - Export SARIF 2.1.0 or run in CI via the fork-safe GitHub Action.

---

## 3. LinkedIn (English)

> **Understand your codebase before you change it.**
>
> Over the past several months I've been building **RepoDNA** — an open-source (MIT), local-first architecture and code intelligence platform for developers and AI coding agents.
>
> `v1.0.1` is now live on **PyPI** (`repodna-engine`) and the **VS Code Marketplace** (`Cihanak1.repodna-vscode`).
>
> What it does locally (with zero execution of analyzed target code and zero cloud uploads):
> - **9-language Tree-sitter AST analysis** (Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, C++): dependency graphs, Tarjan SCC circular dependency detection, complexity hotspots, Winnowing clones, conservative unused candidates, and SARIF 2.1.0 export.
> - **47 read-only MCP tools** for AI coding agents: deterministic EN/TR task localization, signature-first repo maps, token-budgeted context packing, and preflight/postflight change verification.
> - **Multi-repository federation** via `repodna-workspace.yml` and SSRF-safe OpenAPI 3.0/3.1 structural compatibility checks.
> - **Bundled local Workstation UI**: `pip install repodna-engine && repodna start --open-browser`.
>
> Every benchmark (including a 60-minute live monitoring soak test and held-out retrieval/abstention tests) is published as raw JSON in the repository alongside explicit boundaries on what static analysis can and cannot prove.
>
> GitHub: https://github.com/Cihanak1/RepoDNA
> PyPI: https://pypi.org/project/repodna-engine/
> VS Code Marketplace: https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode
>
> Feedback, bug reports, and first-time contributors are very welcome.

---

## 4. LinkedIn (Türkçe)

> **Değişiklik yapmadan önce kod tabanınızı anlayın.**
>
> Geliştiriciler ve yapay zeka kodlama ajanları için açık kaynaklı (MIT), tamamen yerel çalışan (**local-first**) bir mimari ve kod zekası platformu olan **RepoDNA v1.0.1** artık **PyPI** (`repodna-engine`) ve **VS Code Marketplace** (`Cihanak1.repodna-vscode`) üzerinde yayında.
>
> RepoDNA analiz ettiği hedef kod tabanını **asla çalıştırmaz** ve kaynak kodunuzu hiçbir dış servise göndermez. Tek komutla yerel Workstation arayüzünü başlatabilirsiniz:
>
> `pip install repodna-engine`
> `repodna start --open-browser`
>
> Öne çıkan yetenekler:
> - **9 dilde Tree-sitter AST analizi** (Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, C++): bağımlılık grafikleri, Tarjan SCC döngüsel bağımlılık tespiti, karmaşıklık odakları, Winnowing kopya kod tespiti ve SARIF 2.1.0 dışa aktarımı.
> - **47 salt-okunur MCP aracı**: Türkçe/İngilizce görev yerelleştirme, token bütçeli bağlam derleme ve değişiklik öncesi/sonrası (preflight/postflight) mimari doğrulama.
> - **Çoklu-repository (multi-repo) analizi**: `repodna-workspace.yml` federasyonu ve OpenAPI 3.0/3.1 yapısal uyumluluk kontrolü.
> - **Türkçe ve İngilizce arayüz + dokümantasyon**.
>
> Tüm performans, erişim ve 60 dakikalık canlı izleme kararlılık ölçümleri ham JSON verileriyle repository içinde açık olarak paylaşılmaktadır.
>
> GitHub: https://github.com/Cihanak1/RepoDNA
> PyPI: https://pypi.org/project/repodna-engine/
> VS Code Marketplace: https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode

---

## 5. Reddit Drafts (Rule-Respecting, Technical, Non-Spam)

### A. `r/Python` (Showoff Sunday / Project Share)
- **Title:** `RepoDNA v1.0.1: Local-first static architecture & code intelligence (Tree-sitter AST, Tarjan SCC, 47 read-only MCP tools) — MIT`
- **Body:**
  > I built **RepoDNA** (`pip install repodna-engine`), an MIT-licensed Python 3.12+ local-first architecture and code intelligence tool with a bundled React Workstation UI (`repodna start --open-browser`).
  >
  > **Why I built it:** Understanding module coupling, circular dependencies, and blast radius before refactoring — or before letting an AI coding agent touch a repo — usually requires either heavy cloud SaaS or ad-hoc grep scripts.
  >
  > **Architecture & technical notes:**
  > - Parses 9 languages via `tree-sitter` bindings without ever executing analyzed repository code or build scripts.
  > - Incremental cache achieves `1,046 ms` cold → `261 ms` warm (`4.02×`, `58.9 MB` RSS) on RepoDNA's own 504-file / 93k LOC repo (`benchmarks/results/v101_large_repo_stress.json`).
  > - Exposes 47 read-only MCP tools (`--tool-profile minimal|architecture|code-intelligence|full`) with deterministic task localization and negative-task abstention (`86.67%` on a 15-task out-of-scope set).
  > - Note on naming: `repodna` on PyPI is an unrelated third-party package, so this package is published as `repodna-engine` (still `import repodna` and `repodna` CLI).
  >
  > **Honest limitations:** Static AST analysis is not compiler type-checking; static test mapping is not runtime coverage; OpenAPI 3.0/3.1 is supported for structural compatibility while GraphQL/Protobuf are partial/unsupported.
  >
  > Repo: https://github.com/Cihanak1/RepoDNA — happy to answer technical questions on Tree-sitter resolution, caching, or MCP tool design.

### B. `r/mcp` (Model Context Protocol Community)
- **Title:** `Built a local-first, read-only MCP server (47 tools, 4 profiles) for codebase architecture & token-budgeted context packing`
- **Body:**
  > Sharing **RepoDNA** (`https://github.com/Cihanak1/RepoDNA`, MIT), a local-first static architecture and code intelligence engine that includes a read-only MCP server (`repodna mcp --tool-profile minimal|architecture|code-intelligence|full`).
  >
  > **Key MCP design decisions:**
  > - **Tool profiles** so agents don't pay tool-schema bloat when they only need core navigation (`minimal` vs `architecture` vs `code-intelligence` vs `full`).
  > - **Token-budgeted context packing** with explicit `exact` (`tiktoken`) vs `estimated` (`heuristic_code_v1`) disclosure and acknowledged delta packs.
  > - **Abstention on out-of-scope tasks**: instead of returning unrelated high-centrality hubs when a task doesn't match the repo, localization abstains (`13/15` on held-out negative tasks).
  > - **Read-only / zero-execution**: never runs target repository code, tests, or build scripts.
  >
  > Install: `pip install repodna-engine` → `repodna mcp --tool-profile minimal`. Would appreciate feedback on the tool profiles and schema ergonomics.

---

## 6. Hacker News (`Show HN`) — Official Rules & Human Topic Plan ONLY

> **Strict Rule Compliance:** Per project launch rules, **no Hacker News post prose is generated here**. The maintainer must write the Show HN submission and opening comment personally in their own words.

### Official `Show HN` Submission Guidelines (`news.ycombinator.com/showhn.html`)
1. **Must be tryable immediately:** Link directly to the GitHub repository (`https://github.com/Cihanak1/RepoDNA`) where readers can inspect code and run `pip install repodna-engine && repodna start --open-browser` with zero sign-up or paywall.
2. **Title format:** Must start with `Show HN:` followed by a plain, factual description (no hype, no superlatives, no exclamation marks).
3. **Personal involvement:** Only submit if you built it personally and can stay online for 2–4 hours to answer technical questions candidly.
4. **No vote or comment solicitation:** Never ask friends, social media followers, Discord/Slack servers, or communities to upvote or comment on the HN thread.
5. **No landing-page fluff or minor-release announcements:** Treat it as a first public technical introduction of the tool itself, not a marketing release note.

### Topic Outline for Human-Written Opening Comment
1. **Concrete engineering problem you personally hit:** Why static architecture visibility + bounded agent context mattered in your own workflow.
2. **Key technical trade-offs:**
   - Why Tree-sitter static ASTs instead of language-specific compilers (9 languages, zero target code execution, explicit precision trade-off).
   - How incremental caching + content hashing keeps warm runs fast (`261 ms` on 504 files).
   - Why negative-task abstention matters for AI coding agents (preventing hub-file hallucination).
3. **Honest boundaries & known gaps:** Explicitly state what RepoDNA does *not* do (no runtime coverage, no compiler semantic type-checking, OpenAPI only for full structural contract diffing).
4. **Specific technical questions for HN readers:** Invite critique on import-resolution heuristics across polyglot repos, MCP tool-profile granularity, or SARIF/CI ergonomics.
