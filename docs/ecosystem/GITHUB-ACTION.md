# RepoDNA Composite GitHub Action (`integrations/github-action/`)

The RepoDNA Composite GitHub Action runs deterministic architecture analysis, quality intelligence (with SARIF 2.1.0 export), declarative plugin packs, and PR baseline regression checks directly in GitHub Actions.

## Security Hardening

- **Zero Shell Interpolation**: All action inputs are passed via `env:` variables into `run_action.py`, never interpolated into shell strings.
- **Strict Git Ref Validation**: `baseline_ref` is validated against `_SAFE_BRANCH_RE` before invoking `git` without `shell=True`.
- **Safe `GITHUB_OUTPUT`**: Uses randomized `EOF_<24-hex>` delimiters to prevent newline or command injection.
- **Fork-Safe Default**: Example workflows (`examples/workflows/`) run on `pull_request` with `contents: read` and never use `pull_request_target` with untrusted checkout.
- **Shallow-Clone Honesty**: If `baseline_ref` is absent due to `fetch-depth: 1`, the action reports `completeness: incomplete`, `verdict: INCONCLUSIVE`, and exits with `CLIExitCode.INCOMPLETE_ANALYSIS` (`3`) rather than fabricating a clean diff.

## Reusable Workflow Templates (`examples/workflows/`)

1. `repodna-advisory.yml` — Non-blocking PR architecture & quality report.
2. `repodna-strict-contract.yml` — Enforcing PR baseline regression gate (`fetch-depth: 0`).
3. `repodna-sarif-artifact.yml` — Generates and uploads validated SARIF 2.1.0 artifact.
4. `repodna-scheduled-health.yml` — Weekly scheduled repository health audit.

## Marketplace Status

- **GitHub Actions Marketplace**: `NOT PUBLISHED` (usable directly via repository path `Cihanak1/RepoDNA/integrations/github-action@v0.12.0`).
