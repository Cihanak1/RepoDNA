# Security Policy — RepoDNA

## Security Model

RepoDNA is designed as a **local-first, read-only, zero-execution** repository architecture and code intelligence platform:

1. **Zero Target Code Execution:** RepoDNA never executes analyzed repository source code, build scripts, package manager hooks, test suites, Docker Compose commands, Kubernetes manifests, or Python plugin code.
2. **Loopback-Only Local Binding:** Local backend servers bind to `127.0.0.1` by default. Containerized deployments (`docker/docker-compose.yml`) run as non-root `UID 10001`, `read_only: true`, `cap_drop: [ALL]`, `/workspace:ro`, and map `127.0.0.1:8000:8000`.
3. **Explicit Workspace Authorization:** RepoDNA never scans home directories or auto-enrolls unauthorized host paths. All path-consuming interfaces enforce canonical `Path.resolve()` containment within authorized roots.
4. **Prompt Injection & Secret Redaction:** Analyzed source code, comments, and API schemas are treated as untrusted data. Secret-like tokens are redacted (`[REDACTED]`) before export, logging, MCP, or UI display.
5. **Bounded Static Analysis:** Tree-sitter AST depth, YAML nesting, manifest size, regex ReDoS guards, OpenAPI remote `$ref` blocking (SSRF defense), circular `$ref` cycle caps, worker concurrency, and token budgets are strictly bounded.

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `1.0.x` | Yes |
| `< 1.0.0` | No (pre-1.0 development milestones) |

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately via **GitHub Security Advisories** on the repository:

- https://github.com/Cihanak1/RepoDNA/security/advisories/new

Please include reproduction steps, affected component/version, and impact assessment. Do not disclose unpatched vulnerabilities in public GitHub Issues.
