## Summary

<!-- Describe what this PR changes and why. Link related issues: Closes #123 -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] New feature (non-breaking change adding functionality)
- [ ] Documentation / developer experience improvement
- [ ] Refactoring or test improvement

## Verification Checklist

- [ ] Target repository code is **never executed** (zero-execution invariant preserved).
- [ ] Static findings disclose evidence and honest boundaries (`UNKNOWN`, `CANDIDATE`, `INCOMPLETE` where applicable).
- [ ] Backend checks pass (`python -m ruff check backend`, `python -m mypy backend`, `python -m pytest -q`).
- [ ] Frontend checks pass, if applicable (`cd frontend && npm run typecheck && npm run lint && npm test -- --run && npm run build`).
- [ ] VS Code extension checks pass, if applicable (`cd extensions/vscode && npm run compile && npm test`).
- [ ] Relevant documentation updated (and screenshots attached for UI changes).
