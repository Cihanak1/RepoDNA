# Security, Prompt Injection & Agent Trust Boundaries

## 1. Threat Model & Trust Boundaries

Analyzed repository files (READMEs, comments, strings, fake `SKILL.md`, unified diffs) are **UNTRUSTED DATA**.
- Every context pack, repository map, preflight/postflight report, and patch report includes explicit `TrustBoundaryMetadata` with `untrusted_data_notice`.
- **Defense-in-Depth Sanitization (`repodna/agent/safety.py`):** Strips null bytes, neutralizes markdown fence breakouts (` ``` `), redacts secret patterns (GitHub tokens, AWS keys, Slack tokens, private keys, OpenAI/Anthropic/Google API keys, JWTs), and flags/neutralizes high-confidence EN/TR prompt-injection phrases.
- **Explicit Limitation:** Regex/heuristic prompt-injection filters are defense-in-depth ONLY and cannot guarantee complete prevention of indirect prompt injection. Hard security comes from RepoDNA's architecture: **zero code execution, zero shell execution, read-only local-first operation, and workspace root allowlists**.

## 2. Privacy & Local-First Boundary

- RepoDNA never transmits source code or telemetry to external services.
- **External MCP Client Boundary:** Once an MCP client (e.g., an IDE agent) receives a context pack from RepoDNA over local stdio, that client's own model-provider data policy governs whether the context is sent to an external LLM API. RepoDNA cannot automatically enforce a third-party MCP client's privacy policy.

## 3. Redaction Provenance & Bounds

- When a secret is redacted in an evidence snippet, `content_hash` remains the hash of the original range (so staleness checks still work), while `redacted = true` and `redacted_snippet_hash` records the hash of the safe redacted output.
- All inputs and outputs are strictly bounded (`MAX_TASK_TEXT_CHARS=8000`, `MAX_PATCH_BYTES=1MB`, `MAX_RESPONSE_BYTES=2MB`, `MAX_AGENT_SESSIONS=100`, `MAX_AGENT_SESSIONS_BYTES=16MB`).
- Continuation cursors are HMAC-signed and strictly bound to `(repo_id, snapshot_id)`; trailing base64 padding tampering is rejected.
- Agent sessions are isolated by `repo_id`, never persist raw prompts or source code, close SQLite handles deterministically on Windows/Linux/macOS, and quarantine corrupt DBs cleanly.
