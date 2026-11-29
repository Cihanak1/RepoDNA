# RepoDNA v0.10.0 — Quality Rule Engine & Configuration

Implementations: `backend/repodna/quality/config.py`, `backend/repodna/quality/rules.py`, `backend/repodna/quality/debt.py`, `backend/repodna/quality/sarif.py`

## Built-In Rules (`QUAL-001` .. `QUAL-010`)

| Rule ID | Category | Default Severity | Description |
| :--- | :--- | :--- | :--- |
| `QUAL-001` | Complexity | Warning | Cyclomatic complexity exceeds configured threshold (`max_cyclomatic`, default `15`) |
| `QUAL-002` | Complexity | Warning | Nesting-weighted complexity exceeds threshold (`max_nesting_weighted`, default `25`) |
| `QUAL-003` | Complexity | Info | Nesting depth exceeds threshold (`max_nesting_depth`, default `4`) |
| `QUAL-004` | Complexity | Info | Function length (`max_function_lines`, default `80`) or parameter count (`max_parameters`, default `6`) exceeded |
| `QUAL-005` | Duplicates | Warning | Verified Type-1 or Type-2 structural clone group meets minimum token threshold (`min_clone_tokens`, default `40`) |
| `QUAL-006` | Unused Candidates | Info | Private/internal function or method has zero observed static references (review candidate only) |
| `QUAL-007` | Test Mapping | Info | Production module has no observed static test relationship |
| `QUAL-008` | Security Signals | Warning | Risky dynamic execution (`eval`, `exec`, `new Function`) or unsafe command execution pattern |
| `QUAL-009` | Security Signals | Warning | Unsafe deserialization candidate (`pickle.loads`, `yaml.load`, `BinaryFormatter`, `ObjectInputStream`) |
| `QUAL-010` | Security Signals | Warning | Weak crypto primitive candidate (`MD5`, `SHA1`) or hardcoded credential indicator (always redacted) |

## Configuration (`.repodna/quality.yml`)

- Bounded to **256 KB** (`safe_load` only, no custom YAML tags).
- Unknown rule IDs or invalid schema keys are strictly rejected (`QualityConfigError`).
- Every configuration produces a deterministic SHA-256 `ruleset_fingerprint` (`qr_<16hex>`), embedded into cache keys so changing `.repodna/quality.yml` automatically invalidates cached quality reports.
- **Suppressions**: Suppressed findings remain explicitly visible with `status=SUPPRESSED` and `suppression_reason` rather than being silently dropped.
- **Line-Movement-Resistant Finding IDs**: `qf_<16hex>` is computed from `rule_id | file_path | symbol_key | discriminator`, independent of line shifts, timestamps, or `analysis_id`.

## SARIF 2.1.0 Export

`GET /api/analyses/{id}/quality?format=sarif` and `repodna quality <path> --format sarif` emit valid **SARIF 2.1.0** (`$schema`, `version: "2.1.0"`, `runs[0].tool.driver.rules`, `runs[0].results` with `partialFingerprints` and `suppressions`).
