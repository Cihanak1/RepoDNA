# RepoDNA v0.8.0 — Validation & Verification Evidence

## 1. Automated Verification Summary

| Verification Layer | Command | Result |
| :--- | :--- | :--- |
| **Backend Pytest Suite** | `python -m pytest -v` | **265 passed, 1 OS-conditional skipped (Windows symlink privilege; active on Linux/macOS CI)** |
| **Backend Ruff Linter** | `python -m ruff check backend` | **0 warnings / 0 errors** |
| **Backend Mypy Typecheck** | `python -m mypy backend` | **0 errors across 116 source files** |
| **Frontend TypeScript** | `npm run typecheck` | **0 errors** |
| **Frontend ESLint** | `npm run lint` (`--max-warnings 0`) | **0 warnings / 0 errors** |
| **Frontend Vitest Unit Tests** | `npm test` | **41 passed (7 test files)** |
| **Frontend Production Build** | `npm run build` | **Clean Vite bundle (`2.42 s`)** |
| **Playwright Chromium E2E** | `npx playwright test e2e/performance.spec.ts e2e/intelligence-workstation.spec.ts e2e/timemachine.spec.ts e2e/advisor.spec.ts e2e/repodna.spec.ts --project=chromium` | **7/7 passed (`performance.spec.ts`, `intelligence-workstation.spec.ts`, `timemachine.spec.ts`, `advisor.spec.ts`, `repodna.spec.ts`)** |
| **WCAG 2.2 AA (`axe-core`)** | Executed inside `performance.spec.ts` & `repodna.spec.ts` | **0 violations** |
| **7-Repo Benchmark Equivalence** | `python benchmarks/run_v08_benchmarks.py` | **49/49 canonical equivalence checks passed (`100%`)** |
| **RepoDNA Self-Analysis** | `repodna analyze . --mode auto` | **219 files, 587 edges, 0 cyclic SCCs, 0 cycles, 91.4% AST LOC coverage** |

---

## 2. New Test Suites Added in v0.8.0

1. [`backend/tests/test_performance_cache.py`](../../backend/tests/test_performance_cache.py) — 10 tests covering SQLite WAL persistence, Layer-1A/1B/2 roundtrips, schema version invalidation, LRU quota eviction, corrupted blob recovery, corrupted DB rebuild, and workspace isolation.
2. [`backend/tests/test_incremental_and_parallel.py`](../../backend/tests/test_incremental_and_parallel.py) — 11 tests covering snapshot delta computation, transitive reverse-dependency closure, conservative fallback triggers, thread-local Tree-sitter parser safety, and bounded parallel equivalence.
3. [`backend/tests/test_performance_api_cli_mcp.py`](../../backend/tests/test_performance_api_cli_mcp.py) — 12 tests covering FastAPI in-flight job coalescing, `/api/cache/stats`, `/api/cache/clear`, `/api/analyses/{id}/performance`, CLI `analyze --mode --no-cache --workers`, `cache stats/clear`, `performance report`, and MCP 23-tool + stdout cleanliness + `snapshot_freshness`.
4. [`backend/tests/test_differential_equivalence.py`](../../backend/tests/test_differential_equivalence.py) — 4 multi-step seeded PRNG mutation suites (3 Python seeds + TypeScript) verifying 100% Core + Brain semantic equivalence across adds, edits, public symbol mutations, cycles, deletes, renames, same-mtime edits, CRLF changes, and resolver config changes.
5. [`backend/tests/test_performance_security.py`](../../backend/tests/test_performance_security.py) — 8 adversarial security tests covering zero-`pickle` AST check, symlink escape prevention, tampered blob/DB recovery, cross-repo isolation, scan-limit isolation, cancellation atomicity, unwritable cache degradation, and zero secret leakage.
6. [`frontend/src/__tests__/performance-workstation.test.tsx`](../../frontend/src/__tests__/performance-workstation.test.tsx) — 5 tests covering Simple/Advanced mode telemetry, TR/EN localization, Guardrails cache management modal, error feedback, and geometry-separated graph layout stability.
7. [`frontend/e2e/performance.spec.ts`](../../frontend/e2e/performance.spec.ts) — Real Chromium E2E against live FastAPI + Vite verifying Cold -> Warm -> Incremental -> TR/EN switch -> Modal Cache Clear -> Full re-scan, WCAG 2.2 AA compliance, and 5-viewport zero-overflow checks (`1920x1080`, `1440x900`, `1366x768`, `768x1024`, `390x844`).

---

## 3. Visual Browser Proof Artifacts

Captured directly from live Chromium runs in [`docs/design/after/`](../design/after/):
- `perf-advanced-1440.png` — Advanced mode with live Performance Engine diagnostics (`PARTIAL HIT`, `3 reused / 1 parsed`)
- `perf-turkish-1440.png` — Turkish localization (`Performans Motoru`, `KISMİ İSABET`, `Artımlı`)
- `perf-settings-dialog-1440.png` — Guardrails & Performance Cache controls modal
- `perf-viewport-1920.png`, `perf-viewport-1366.png`, `perf-viewport-768.png`, `perf-viewport-390.png` — Verified responsive layouts with zero horizontal overflow
