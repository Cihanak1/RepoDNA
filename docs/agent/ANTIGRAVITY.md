# Antigravity & Other Agent Integrations

## 1. Primary Integration: Google Antigravity

- **Setup command:** `repodna setup --agent antigravity [--scope project|user]`
- **Config paths:**
  - Project scope: `.agents/mcp_config.json` + `.agents/skills/repodna/SKILL.md`
  - User scope: `~/.gemini/config/mcp_config.json` + `~/.gemini/antigravity/skills/repodna/SKILL.md`
- **Hardening Guarantees (`repodna/cli/installer.py`):**
  - Creates `.bak` backup before any modification.
  - Preserves all existing user MCP servers and credentials; never logs secret values.
  - Fails closed with an actionable error if existing JSON is malformed (never silently wipes user config).
  - Idempotent on repeated runs; atomic file replacement; Windows path handling & virtualenv Python executable discovery.
- **Skill Overhead Optimization:** `SKILL.md` was streamlined to ~3.5 KB (>60% smaller than v0.10.0) and teaches the exact 8-step evidence-grounded workflow.

## 2. Other Agent Integrations

- **Codex:** Preserved via `.codex/config.toml` + `.codex/skills/repodna/SKILL.md`.
- **Claude Code / Generic Stdio MCP Clients:** Standard stdio MCP configuration (`python -m repodna.mcp --allowed-root <path>`) is supported. Generic stdio examples do not imply every external client was end-to-end tested in CI.
- **Scope Boundary:** Full VS Code extension development is deferred to v0.12.0.
- **Verification Distinction:** Real MCP subprocess protocol testing verifies JSON-RPC transport and tool execution; it is distinct from an external LLM A/B coding evaluation.
