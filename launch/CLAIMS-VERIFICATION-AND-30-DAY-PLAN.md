# Claims Verification Matrix & 30-Day Public Launch Plan

## Part 1: Claims Verification Matrix (Task 24)

Every public claim in `README.md`, `site/index.html`, `docs/media/social-preview-1280x640.png`, and `launch/LAUNCH-KITS.md` is verified against real repository artifacts:

| Public Claim | Verification Status | Exact Evidence Source |
| :--- | :---: | :--- |
| `pip install repodna-engine` installs `v1.0.1` from PyPI | **VERIFIED** | `GET https://pypi.org/pypi/repodna-engine/json` → HTTP `200`, `version: "1.0.1"` |
| `Cihanak1.repodna-vscode` `v1.0.1` is live on VS Code Marketplace | **VERIFIED** | VS Marketplace Gallery API + `https://marketplace.visualstudio.com/items?itemName=Cihanak1.repodna-vscode` → HTTP `200`, `version: "1.0.1"` |
| `repodna start --open-browser` launches local Workstation UI | **VERIFIED** | Executed live (`repodna 1.0.1`), captured real screenshots, 16s GIF, and 72.5s MP4 |
| 9-language Tree-sitter AST parsing | **VERIFIED** | Live `/api/health` confirms `tree-sitter` parsers for Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, C++ |
| 47 read-only MCP tools with 4 profiles | **VERIFIED** | `docs/agent/MCP-PROTOCOL.md`, `backend/repodna/mcp/`, `docs/multi-repo/RELEASE-GATE.md` (`mcp_tool_count == 47`) |
| `1,046 ms` cold → `261 ms` warm (`4.02×`, `58.9 MB` RSS) on RepoDNA (`504` files, `93,316` LOC) | **VERIFIED** | `benchmarks/results/v101_large_repo_stress.json` |
| `12,622 ms` cold → `4,836 ms` warm (`2.61×`, `120.2 MB` RSS) on `5,050` synthetic files | **VERIFIED** | `benchmarks/results/v101_large_repo_stress.json` |
| `91.67%` File Recall@5 (`12` pos) & `86.67%` negative-task abstention (`13/15` neg) | **VERIFIED** | `benchmarks/results/v101_ai_retrieval_abstention.json` (discloses local `heuristic_code_v1` tokenizer & no external LLM A/B study) |
| 60-minute live soak: `50/50` analyses OK, `0` failures, `+2.92 MB` RSS, `0.37%` avg CPU | **VERIFIED** | `benchmarks/results/v101_live_soak_60m.json` |
| Multi-repo Pallets (`2/2`) & Encode (`1/1`) package edges | **VERIFIED** | `benchmarks/results/v100_real_multi_repo_validation.json` (discloses small-sample Python-only caveat) |
| Declarative plugin overhead `0.925 ms` median (`0.172%`) | **VERIFIED** | `docs/ecosystem/BENCHMARKS.md` |
| Zero target code execution & local-first | **VERIFIED** | `SECURITY.md`, `docs/release/THREAT-MODEL.md`, `backend/repodna/security/` |
| Open VSX / GitHub Actions Marketplace | **NOT PUBLISHED (Verified 404)** | HTTP 404 verified 2026-12-01 on Open VSX API and GitHub Marketplace Action URL |
| GHCR (`ghcr.io/cihanak1/repodna`) | **RELEASE-GATED / UNVERIFIED** | Release-gated behind `vars.ENABLE_GHCR_PUBLISH` in `.github/workflows/publish-release.yml` (unauthenticated HTTP 401 is not treated as proof of non-existence; requires `read:packages` scope to verify) |

---

## Part 2: 30-Day Ethical Open-Source Launch Plan

> **Principles:** Zero fake stars, zero automated voting, zero mass unsolicited DMs, zero spam, human-reviewed submissions only.

### Week 1 (Days 1–7): Foundation & Repository Polish
- **Day 1:** Review and merge `launch-preparation` PR into `main` (preserving `v1.0.1` tag and release untouched).
- **Day 2:** Enable GitHub Pages (`Settings → Pages → Source: GitHub Actions`) and verify `https://cihanak1.github.io/RepoDNA/` goes live.
- **Day 2:** Upload `docs/media/social-preview-1280x640.png` in `Settings → General → Social preview` and apply the `gh repo edit` About description + 20 topics from `launch/REPO-METADATA.md`.
- **Day 3:** Create 4–6 real GitHub Issues from `docs/GOOD-FIRST-ISSUES.md` with the `good first issue` label.
- **Day 4:** Capture Week 1 baseline metrics snapshot via `python scripts/launch_metrics.py`.
- **Day 5–7:** Register RepoDNA on `glama.ai/mcp/servers` (required prerequisite for `punkpeye/awesome-mcp-servers`), verify all README absolute image URLs render cleanly on GitHub, PyPI, and VS Code Marketplace.

### Week 2 (Days 8–14): Developer Community & Awesome Lists
- **Day 8:** Manually submit RepoDNA via `https://mcpservers.org/submit` for `wong2/awesome-mcp-servers` (per live README: PRs are not accepted; web form only).
- **Day 9:** Publish LinkedIn English & Turkish posts manually (from `launch/LAUNCH-KITS.md`) with the real 72-second MP4 walkthrough attached.
- **Day 10:** Publish Technical Article #1 (*Designing a Zero-Execution Static Code Intelligence Engine in Python*) on blog / Dev.to.
- **Day 12:** Manually submit to **DevHunt** and share technical walkthrough in `r/mcp` (following subreddit rules).
- **Day 14:** Run Week 2 `scripts/launch_metrics.py` snapshot; triage any incoming GitHub issues or PRs within 24 hours.

### Week 3 (Days 15–21): Technical Deep Dives & Broader Discovery
- **Day 15:** Once Glama listing is verified, manually open PR to `punkpeye/awesome-mcp-servers` (Draft B).
- **Day 16:** Publish Technical Article #3 (*Token-Budgeted Context Packing & Negative-Task Abstention for AI Coding Agents*).
- **Day 17:** Maintainer personally writes and submits **Show HN** following `launch/LAUNCH-KITS.md` §6 rules (stay available 2–4 hours to answer technical questions candidly; zero vote solicitation).
- **Day 19:** Share technical breakdown on `r/Python` (Showoff Sunday) using the rule-respecting draft in `launch/LAUNCH-KITS.md`.
- **Day 21:** Run Week 3 `scripts/launch_metrics.py` snapshot and review top referrers and clone-to-install funnel.

### Week 4 (Days 22–30): Product Hunt, Ecosystem Articles & Retrospective
- **Day 23:** Optional **Product Hunt** launch (using verified real media + maker comment in `launch/LAUNCH-KITS.md`).
- **Day 25:** Publish Technical Article #2 (*9-Language Dependency Graph with Tree-sitter & Tarjan SCC*) and Article #5 (*Incremental Caching & 60-Minute Soak Benchmarks*).
- **Day 28:** Review all community feedback, bug reports, and contributor PRs; evaluate eligibility progress toward `analysis-tools-dev/static-analysis` (≥ 20 stars, ≥ 6 months, > 1 contributor).
- **Day 30:** Run Day 30 `scripts/launch_metrics.py` snapshot and publish a transparent 30-day open-source retrospective noting real lessons learned and next roadmap priorities.
