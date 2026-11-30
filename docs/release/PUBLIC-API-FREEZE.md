# RepoDNA v1.0.0 — Public API & Protocol Compatibility Freeze

Stable interfaces frozen under Semantic Versioning (`1.x`):

| Interface | Frozen Contract | Notes |
| :--- | :--- | :--- |
| **Python Distribution / Import / CLI** | Dist: `repodna-engine`, Import: `repodna`, CLI: `repodna` | Eliminates third-party PyPI `repodna` collision while keeping imports & CLI unchanged. |
| **CLI Exit Codes (`CLIExitCode`)** | `0` SUCCESS, `1` POLICY_VIOLATION, `2` INVALID_CONFIG, `3` INCOMPLETE_ANALYSIS, `4` INTERNAL_ERROR | Shared across CLI and Composite GitHub Action. |
| **Ecosystem Handshake Protocol** | `GET /api/ecosystem/handshake?client_protocol=1.0`, `GET /api/ecosystem/doctor` | Major-version negotiated (`1.0`). |
| **MCP Server Tool Inventory** | **47 read-only tools** (`42` single-repo/agent + `5` workspace) | Opt-in `--tool-profile` (`minimal`, `architecture`, `code-intelligence`, `full`). |
| **Declarative Plugin Schema** | `schema_version: "1.0"` (`sdk/declarative-plugin-schema-v1.json`) | Zero-execution YAML/JSON; executable keys permanently forbidden. |
| **Workspace Manifest Schema** | `schema_version: "1.0"` (`repodna-workspace.yml`) | Explicit authorized repository membership only. |
| **Export Formats** | Analysis JSON/HTML, SARIF `2.1.0`, Repository Passport JSON/MD, CycloneDX `1.5` SBOM | Deterministic outputs with provenance & limitations disclosure. |
