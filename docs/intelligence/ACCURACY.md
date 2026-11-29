# RepoDNA v0.10.0 — Accuracy, False Positives, and False Negatives

## Verified Real-World Accuracy Across 11 Repositories

Tested against 11 real repositories (`RepoDNA`, `psf/requests`, `pallets/flask`, `colinhacks/zod`, `expressjs/express`, `go-chi/chi`, `BurntSushi/ripgrep`, `DapperLib/Dapper`, `google/gson`, `jqlang/jq`, `fmtlib/fmt`) plus golden multilingual fixtures (`backend/tests/test_multilang_ast_and_capabilities.py`, `backend/tests/test_quality_engines_and_security.py`):

| Language / Repo | Symbols Extracted | Syntax-Error Files (Honest Disclosure) | Unused Candidates | Security Signals | Notes |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **C# (`DapperLib/Dapper`)** | 1,904 | 1 | 20 | 0 | xUnit test ecosystem detected (67 test files); partial classes & attributes preserved |
| **Java (`google/gson`)** | 3,516 | 0 | 4 | 3 | JUnit detected (152 test files); `@Override` & public APIs protected from false-positive unused flags |
| **C (`jqlang/jq`)** | 723 | 21 | 98 | 5 | Complex C preprocessor macros (`jv.c`, `oniguruma`) honestly flagged `has_syntax_error=True` |
| **C++ (`fmtlib/fmt`)** | 4,625 | 39 | 18 | 0 | Heavy C++20 `constexpr`/macro headers honestly flagged `has_syntax_error=True`; 0 false security signals |
| **TypeScript (`colinhacks/zod`)** | 1,932 | 0 | 0 | 1 | Vitest/Jest detected (212 test files) |
| **Python (`pallets/flask`, `psf/requests`)** | 2,966 | 0 | 10 | 20 | pytest/unittest detected; `eval`/`md5`/test fixtures surfaced as structural signals |
| **Go (`go-chi/chi`)** | 428 | 0 | 0 | 0 | Go testing detected (35 test files) |
| **Rust (`BurntSushi/ripgrep`)** | 435 | 0 | 0 | 0 | Rust `#[test]` detected (34 test files) |

## Explicit False-Positive & False-Negative Boundaries

1. **C / C++ Preprocessor Macros**: Conditional `#ifdef` blocks and function-like macros that alter syntax can produce Tree-sitter `ERROR` nodes (`syntax_error_files: 21` on `jq`, `39` on `fmt`). RepoDNA discloses these honestly rather than invoking `cpp`/`clang`.
2. **Dynamic Dispatch, DI & Reflection**: C# reflection, Spring `@Autowired`/`@Bean`, Python `getattr`, and JS dynamic `require()` cannot be statically proven; RepoDNA's unused-candidate engine errs on the side of **false negatives** (protecting public, annotated, override, and WinForms event-handler methods) to avoid noisy false positives.
3. **Clone Coverage Bound**: On large repetitive codebases, Winnowing caps verified groups at 150 and sets `incomplete_coverage=True` rather than risking O(N²) memory blowup.
4. **Security Signals**: AST-only pattern matching cannot track whether an argument to `eval()` or `subprocess` is attacker-controlled (no taint analysis).
