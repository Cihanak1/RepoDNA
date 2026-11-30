# Multi-Repository Security & Resource Boundaries

- **Zero-Execution Guarantee**: No target repository code, build script, Docker Compose command, Kubernetes manifest, or plugin code is ever executed.
- **Explicit Authorization**: Never scans the user's home directory; analyzes only repositories explicitly listed in a user-authorized `repodna-workspace.yml`.
- **Identity & Root Isolation**: Canonical path hashing prevents basename collision; VS Code `isPathWithinAuthorizedRoots()` prevents cross-root evidence leakage.
- **OpenAPI SSRF & DoS Defense**: Remote `$ref` blocked by default; local `$ref` strictly contained; circular `$ref` cycle-detected and depth-bounded.
- **Bounded Concurrency & Context Budget**: `MAX_CONCURRENT_REPOS` prevents nested worker explosion; workspace agent context strictly enforces a single global `token_budget` across all repositories.
- **Read-Only MCP**: All 5 new workspace MCP tools (`47` total) are strictly read-only; no repository add/remove or arbitrary host traversal via MCP.
