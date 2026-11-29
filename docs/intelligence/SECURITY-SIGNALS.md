# RepoDNA v0.10.0 — Structural Security Signals

Implementation: `backend/repodna/quality/security_signals.py`

## Honest Scope Disclosure

> **Structural AST signal only; no interprocedural dataflow or taint analysis was performed. Presence of an API call does not prove exploitability.**

RepoDNA is NOT a full SAST/DAST vulnerability scanner. It surfaces high-signal structural AST indicators for developer review:
- **Dynamic Execution (`QUAL-008`)**: `eval()`, `exec()`, `new Function(...)` in AST call nodes (ignores comments and string literals).
- **Unsafe Command Execution (`QUAL-008`)**: `os.system(...)`, `subprocess.*(..., shell=True)`, `child_process.exec(...)`, `Runtime.getRuntime().exec(...)`, `Process.Start(...)` in AST calls.
- **Unsafe Deserialization (`QUAL-009`)**: `pickle.loads/load`, `yaml.load` (without SafeLoader), `BinaryFormatter`, `ObjectInputStream`.
- **Weak Crypto Primitives (`QUAL-010`)**: `hashlib.md5`, `hashlib.sha1`, `MD5.Create`, `SHA1.Create`, `MessageDigest.getInstance("MD5"|"SHA-1")`.
- **Hardcoded Credential Indicators (`QUAL-010`)**: Assignments of high-entropy literal tokens to secret-named identifiers (`api_key`, `secret`, `password`, `token`).

## Secret Redaction & Privacy Guarantee

- Raw credential values are **NEVER** stored in `redacted_snippet`, evidence records, logs, SQLite caches, REST API payloads, CLI outputs, MCP tool responses, or SARIF exports.
- Every matched credential snippet is strictly redacted (`[REDACTED]`) before model construction (verified by `test_security_signals_ast_only_and_secret_redaction`).
