# Good First Issues — Starter Guide for Contributors

Welcome to **RepoDNA**! Every task below is scoped to a real module in the codebase, requires no architectural overhaul, and preserves RepoDNA's core invariants (**local-first**, **zero target code execution**, **evidence-backed static analysis**).

Before starting, read [`CONTRIBUTING.md`](../CONTRIBUTING.md) and run `python -m pytest -q` to confirm your local environment is green.

---

## 1. Add `--format markdown` summary table option to `repodna doctor`
- **Labels:** `good first issue`, `enhancement`, `cli`
- **Area:** `backend/repodna/cli/main.py`
- **Context:** `repodna doctor` currently supports human-readable text and `--format json`. Developers sharing diagnostics in GitHub issues or PRs benefit from a concise Markdown table output.
- **Acceptance criteria:**
  - Add `--format markdown` option to the `doctor` subcommand without breaking existing `text` or `json` outputs.
  - Redact absolute home directory prefixes if needed or keep output clean for issue pasting.
  - Add unit tests in `backend/tests/` verifying exit codes and Markdown table formatting.

## 2. Add copy-to-clipboard button for CLI commands in Workstation Report Center
- **Labels:** `good first issue`, `enhancement`, `frontend`
- **Area:** `frontend/src/components/`
- **Context:** The Workstation UI displays findings and export actions, and developers frequently want to copy a ready-to-run `repodna` CLI reproduction command for a finding or file path.
- **Acceptance criteria:**
  - Add an accessible copy button (`aria-label`, keyboard focusable, `Copied` confirmation state) next to file paths or report summary commands.
  - Support both English and Turkish strings via the existing localization dictionary.
  - Verify with `cd frontend && npm run typecheck && npm run lint && npm test -- --run`.

## 3. Add a declarative rule pack example for layered web APIs in `sdk/`
- **Labels:** `good first issue`, `documentation`, `ecosystem`
- **Area:** `sdk/` and `examples/`
- **Context:** RepoDNA supports zero-execution declarative YAML plugins (`sdk/`). Adding a clean, documented rule pack example that forbids `routes` → `db` direct imports (requiring a `services` layer) helps new users adopt Architecture Guardian quickly.
- **Acceptance criteria:**
  - Add a valid YAML rule pack in `examples/` validated by `repodna plugins validate`.
  - Include a minimal fixture test demonstrating both a passing and failing import edge.
  - Keep it strictly declarative (zero Python code execution).

## 4. Add VS Code walkthrough step for running `repodna doctor`
- **Labels:** `good first issue`, `vscode-extension`, `dx`
- **Area:** `extensions/vscode/package.json` and `extensions/vscode/README.md`
- **Context:** First-time VS Code extension users occasionally install `Cihanak1.repodna-vscode` before installing `repodna-engine` via `pip`. Adding a `contributes.walkthroughs` entry guides them through `pip install repodna-engine` and `RepoDNA: Doctor`.
- **Acceptance criteria:**
  - Add a 3-step VS Code walkthrough in `extensions/vscode/package.json` respecting Workspace Trust (`limited`).
  - Verify compilation and tests with `cd extensions/vscode && npm run compile && npm test`.

## 5. Expand Turkish (`TR`) glossary & troubleshooting FAQ in `docs/`
- **Labels:** `good first issue`, `documentation`, `i18n`
- **Area:** `docs/README.tr.md`
- **Context:** RepoDNA supports both English and Turkish in the Workstation UI and task localization engine. Adding a concise Turkish troubleshooting section (virtual environment setup, Python 3.12 check, `repodna` vs `repodna-engine` PyPI clarification, MCP client paths) lowers friction for Turkish-speaking developers.
- **Acceptance criteria:**
  - Document 5–8 concrete troubleshooting Q&As verified against actual `v1.0.1` CLI behavior.
  - Cross-link cleanly between `docs/README.md` and `docs/README.tr.md`.

## 6. Add benchmark verification script check for SARIF 2.1.0 schema edge cases
- **Labels:** `good first issue`, `testing`, `quality`
- **Area:** `backend/tests/`
- **Context:** RepoDNA exports validated SARIF 2.1.0 reports for CI code scanning. Adding edge-case tests for Windows backslash path normalization (`/` in SARIF `artifactLocation.uri`) and empty-repository SARIF output hardens cross-platform CI reliability.
- **Acceptance criteria:**
  - Add deterministic unit tests covering Windows-style paths, Unicode filenames, and zero-finding repositories.
  - Confirm `python -m ruff check backend && python -m mypy backend && python -m pytest -q` pass.
