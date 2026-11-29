# Snapshot-Backed Postflight Verification

## 1. Postflight Workflow (`repodna/agent/postflight.py`)

After edits are made using standard IDE tools, `ChangePostflightEngine.verify()` compares a verified `before` snapshot against the `after` snapshot:
- Actual changed files and changed symbols
- Added/removed internal dependency edges
- New and resolved circular dependency SCCs
- Architecture contract regressions and quality finding regressions
- **Coverage-Loss Guard:** If AST LOC coverage dropped by >0.5% between snapshots, missing quality findings are NEVER marked as resolved.
- Intent-vs-actual scope comparison (explicitly without guessing authorship between human and agent).
- If the `before` snapshot is missing or evicted, returns **`INCONCLUSIVE`** honestly.

## 2. Verdict Semantics

| Verdict | Meaning |
| :--- | :--- |
| `PASS` | Evaluated static architectural and quality checks passed. **Does NOT mean repository tests passed or runtime behavior is proven correct.** |
| `WARNING` | Non-critical regressions, unexpected changed files outside intent scope, or coverage drop detected. |
| `FAIL` | New circular dependency or critical/high contract or quality regression detected. |
| `INCONCLUSIVE` | Missing baseline snapshot; verified delta cannot be computed. |
