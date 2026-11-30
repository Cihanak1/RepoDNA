# Workspace Manifest Specification (`repodna-workspace.yml`)

Workspaces are declared explicitly via YAML/JSON (`schema_version: "1.0"`). See working example in [`examples/repodna-workspace.yml`](../../examples/repodna-workspace.yml).

## Security & Validation Rules (`manifest.py`)

- Safe YAML parsing (`yaml.safe_load`) with size limit (`256 KiB`), nesting depth cap, and max repository cap (`50`).
- Rejects executable keys (`script`, `command`, `exec`, `eval`, `shell`, `python`, `hook`) with `EXECUTABLE_KEY_FORBIDDEN`.
- Rejects duplicate repository aliases (`DUPLICATE_ALIAS`) and invalid paths.
- Relative repository paths resolve strictly against `manifest.parent`.
- Missing or inaccessible repositories are marked `MISSING` / `INACCESSIBLE` and force `WorkspaceConsistencyStatus.INCOMPLETE` and `WorkspacePolicyVerdict.INCONCLUSIVE` — never a false `PASS`.
