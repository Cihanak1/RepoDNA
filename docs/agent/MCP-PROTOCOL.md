# MCP Protocol Interoperability & Tool Profiles

## 1. Protocol Support (`repodna/mcp/server.py`, `agent_tools.py`)

- **SDK:** Official Python MCP SDK v2 (`mcp 2.3.0`, `LATEST_PROTOCOL_VERSION = 2026-07-28`) + JSON-RPC 2.0 stdio fallback (`2024-11-05` / `2025-03-26` / `2025-06-18` / `2026-07-28` version negotiation).
- **Backward Compatibility:** Default profile (`full`) exposes all **34 legacy MCP tools** unchanged plus **8 new v0.11.0 Agent Intelligence tools** = **42 tools** total (`25,817` bytes `tools/list` JSON).
- **Opt-In Tool Profiles (`--tool-profile` / `REPODNA_MCP_TOOL_PROFILE`):**
  - `full` (default): 42 tools (`25,817` bytes)
  - `minimal`: 9 tools (`5,928` bytes — **77.0% metadata overhead reduction**)
  - `architecture`: 18 tools
  - `code-intelligence`: 18 tools
- **Tool Annotations:** Every tool sets `readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true`, `openWorldHint: false`. Per the MCP spec, annotations are advisory hints, not security enforcement.
- **Stdout Integrity:** All diagnostics log strictly to `stderr`; `stdout` emits only valid JSON-RPC frames. Verified via real subprocess stdio protocol tests (`backend/tests/test_agent_mcp_protocol_and_adversarial.py`).
