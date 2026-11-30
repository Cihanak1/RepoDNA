# RepoDNA v1.0.1 — LinkedIn Launch Draft (EN) [NOT AUTO-PUBLISHED]

I am releasing **RepoDNA v1.0.1** (Security & Reliability Update) on GitHub Releases.

**RepoDNA** is a local-first repository architecture, deep code quality, multi-repository, and AI agent intelligence platform with zero execution of analyzed target repository code:

- **9-Language Tree-sitter Static Analysis:** Dependency graphs, cycle detection, complexity contributors, structural clone detection, and SARIF 2.1.0 export across Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, and C++.
- **47 Read-Only MCP Tools for AI Agents:** Task-conditioned context packing (using an estimated local tokenizer; `91.67%` File Recall@5 and `86.67%` negative-task abstention on our v1.0.1 held-out set), progressive expansion, and read-only preflight/postflight checks.
- **Multi-Repository Federation (`repodna-workspace.yml`):** Validated on pinned Pallets (`402` files, `N=2` declared package edges) and Encode (`205` files, `N=1` edge) OSS stacks with warm cache reuse.
- **v1.0.1 Security & Supply-Chain Hardening:** Closed all `15` findings from an independent security audit — fail-closed workspace & MCP `allowed_roots` containment, contract/history sensitive-file guards, unified secret redaction, per-launch local API session authentication (`HttpOnly; SameSite=Strict`), VS Code HMAC-SHA256 handshake verification, alias-disabled bounded YAML, structural ReDoS protection, SHA-pinned GitHub Actions, `0` CVEs (`pip-audit` + `npm audit`), and a transitive CycloneDX 1.5 SBOM (`68` components).

**Honest Boundaries:** Static analysis is not runtime test coverage or proven vulnerability scanning; no external LLM agent A/B study is claimed; external registries (PyPI `repodna-engine`, VS Code Marketplace, GHCR) are not yet published — verified wheels, sdists, VSIX, SBOM, and SHA-256 checksums are available on GitHub Releases.

Repository & Release: https://github.com/Cihanak1/RepoDNA/releases/tag/v1.0.1
