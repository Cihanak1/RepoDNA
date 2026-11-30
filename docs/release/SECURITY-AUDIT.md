# RepoDNA v1.0.0 — Independent Security & Architecture Audit

| Finding ID | Severity | Component | Description & Resolution | Status |
| :---: | :---: | :--- | :--- | :---: |
| `AUDIT-001` | **High** | `pyproject.toml` / Distribution | PyPI name `repodna` is occupied by unrelated `github.com/repodna/repodna`. Resolved by adopting unambiguous distribution name `repodna-engine` (preserving `import repodna` & `repodna` CLI) and updating all install/publish metadata. | **CLOSED** |
| `AUDIT-002` | **Medium** | `extensions/vscode/src/hostTest/` | v0.14.0 verified activation and 12-command registration but did not execute live backend commands inside Electron Extension Host. Resolved by running live loopback backend handshake + `repodna.doctor` + `repodna.analyzeWorkspace` inside Electron `Code.exe 1.145.2`. | **CLOSED** |
| `AUDIT-003` | **Medium** | `backend/tests/` | Added dedicated v1.0.0 production hardening regression suite (`test_v100_production_hardening.py`) covering adversarial path traversal/UNC/symlinks, malformed AST fuzzing, secret redaction, SQLite multiprocessing contention, and snapshot freshness races. | **CLOSED** |
| `AUDIT-004` | **Low** | Supply Chain | Added CycloneDX 1.5 JSON SBOM generator (`scripts/generate_sbom.py`), verified `npm audit --omit=dev` (0 vulnerabilities in frontend), and documented external registry status honestly. | **CLOSED** |

- **Unresolved Critical Findings:** `0`
- **Unresolved High Findings:** `0`
