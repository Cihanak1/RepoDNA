# LinkedIn Post Draft (EN — User Approval Required Before Publishing)

I just released **RepoDNA v1.0.0** on GitHub — an open-source, local-first, zero-execution architecture and code intelligence workstation built through an AI-assisted engineering workflow.

RepoDNA helps developers and AI coding agents understand complex single-repository and multi-repository codebases without executing target code, build scripts, or tests, and without sending source code to external services.

Some of the most interesting engineering problems solved along the way:
- **Cross-process SQLite WAL cache safety:** Separating transient operational errors from genuine database corruption with cross-process locking and deterministic cache fingerprints.
- **9-language Tree-sitter AST intelligence:** Bounded complexity contributors, Winnowing Type-1/Type-2 clone detection, conservative unused-code candidates, static test mapping, and validated SARIF 2.1.0 export.
- **Multi-repository & SSRF-safe OpenAPI 3.0/3.1 intelligence:** Verified on real interconnected open-source stacks — Pallets (`MarkupSafe` + `Jinja2` + `Flask`, 402 files) and Encode (`HTTPCore` + `HTTPX`, 205 files) — achieving `1.0000` precision/recall on cross-repository dependency resolution and bounded impact tracing.
- **Developer ecosystem:** 47 read-only MCP tools, a production React Workstation UI bundled directly inside the Python wheel, a VS Code extension verified inside a real Electron Extension Host, a fork-safe Composite GitHub Action, and a hardened non-root Docker image.

We kept strict engineering honesty throughout: static analysis does not replace runtime tests, estimated context tokens are not LLM billing tokens, and no external agent A/B study is claimed where unavailable.

Check it out or try the reproducible demo workspace:
GitHub: https://github.com/Cihanak1/RepoDNA
v1.0.0 Release (Wheel, SDist, VSIX, CycloneDX SBOM & SHA256SUMS): https://github.com/Cihanak1/RepoDNA/releases/tag/v1.0.0

#SoftwareEngineering #OpenSource #StaticAnalysis #DeveloperTools #MCP #SoftwareArchitecture
