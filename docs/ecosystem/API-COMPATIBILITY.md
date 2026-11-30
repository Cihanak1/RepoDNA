# Ecosystem API Compatibility & CLI Exit Codes

## Protocol Versioning (`ECOSYSTEM_PROTOCOL_VERSION = "1.0"`)

All ecosystem clients negotiate compatibility with the local RepoDNA backend via:

`GET /api/ecosystem/handshake?client_protocol=1.0`

- **Major Version Match (`1.x` == `1.x`)**: `compatible: true`.
- **Major Version Mismatch (e.g., `2.0` vs `1.0`)**: `compatible: false` with a clear `compatibility_message`.
- **Health & Capabilities**: Exposes `read_only: true`, `local_first: true`, `zero_execution: true`, `mcp_tool_count: 42`, `plugin_schema_version: "1.0"`, and feature capability flags.

## Environment Diagnostics

- `GET /api/ecosystem/doctor`
- `repodna doctor [--format json] [--check-docker]`

## Standardized CLI Exit Codes (`CLIExitCode`)

| Exit Code | Enum Name | Meaning |
| :---: | :--- | :--- |
| `0` | `SUCCESS` | Operation succeeded / Advisory pass |
| `1` | `POLICY_VIOLATION` | Enforceable architecture, contract, or plugin violation |
| `2` | `INVALID_CONFIG` | Invalid CLI arguments, invalid Git ref, or invalid plugin/contract manifest |
| `3` | `INCOMPLETE_ANALYSIS` | Inconclusive result (e.g., shallow clone missing baseline commit) |
| `4` | `INTERNAL_ERROR` | Unexpected internal runtime error |
