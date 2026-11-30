# Security Policy — RepoDNA

## Security Model

RepoDNA is designed as a **local-first, read-only, zero-execution** repository architecture and code intelligence platform:

1. **Zero Target Code Execution:** RepoDNA never executes analyzed repository source code, build scripts, package manager hooks, test suites, Docker Compose commands, Kubernetes manifests, or Python plugin code.
2. **Loopback-Only Binding & Per-Launch Session Auth (`v1.0.1+`):** `repodna start` binds to `127.0.0.1` and generates a per-launch cryptographic `REPODNA_API_TOKEN`, bootstrapped to the same-origin bundled UI via an `HttpOnly; SameSite=Strict` cookie (never in URLs or `localStorage`). Cross-port localhost browser origins, missing `Host` headers, and non-loopback redirects are rejected. VS Code managed backends verify an HMAC-SHA256 `instance_proof` on handshake. *(Honest boundary: local API authentication protects against cross-origin/cross-port browser CSRF and casual port-takeover, but cannot sandbox malicious native processes running under the same OS user account.)*
3. **Explicit Workspace Authorization:** RepoDNA never scans home directories or auto-enrolls unauthorized host paths. Both MCP (`allowed_roots`) and REST workspace routes enforce fail-closed canonical containment across manifests and member repositories.
4. **Unified Secret Redaction & Prompt Injection Defense:** Analyzed source code, comments, Git blobs, and API schemas are treated as untrusted data. All outward evidence paths (Brain, History, Legacy Context, Agent Context, REST, MCP) pass through the centralized `redact_secrets_unified` redactor (covering multiline PEM key blocks, modern PAT/API keys, Authorization headers, DB URI credentials, and assignments). Pattern-based redaction is defense-in-depth and cannot guarantee detection of every custom secret format.
5. **Bounded Static Analysis & Supply Chain:** Tree-sitter AST depth, alias-disabled bounded YAML parsing, structural ReDoS regex validation, OpenAPI remote `$ref` and symlink blocking, cross-process SQLite recovery locking, SHA-pinned GitHub Actions, and transitive CycloneDX 1.5 SBOMs are enforced.

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `>= 1.0.1` | Yes (recommended) |
| `1.0.0` | Upgrade to `1.0.1` (security & reliability closure) |
| `< 1.0.0` | No (pre-1.0 development milestones) |

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately via **GitHub Security Advisories** on the repository:

- https://github.com/Cihanak1/RepoDNA/security/advisories/new

Please include reproduction steps, affected component/version, and impact assessment. Do not disclose unpatched vulnerabilities in public GitHub Issues.
