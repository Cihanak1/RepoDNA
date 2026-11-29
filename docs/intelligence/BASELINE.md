# RepoDNA v0.10.0 — Deep Code Intelligence Baseline (`BASELINE.md`)

## 1. Verified Baseline State

- **Repository**: `https://github.com/Cihanak1/RepoDNA`
- **Verified `main` SHA**: `a02d5040df2d1cf2d86a76c7408ebe2470c3f035` (`v0.9.0 — Live Architecture Engine`)
- **Baseline `main` Commit Count**: `155`
- **Development Branch**: `feat/v0.10-deep-code-intelligence`
- **Environment**: Windows 11 (`10.0.26300`), Python `3.12.10`, `tree-sitter 0.26.0`, `watchfiles 1.3.0`, Node.js `22.x`
- **Baseline Automated Verification**:
  - Backend: `306 passed, 1 skipped` (`ruff=0`, `mypy=0` across `131` files)
  - Frontend: `46 passed` across 8 Vitest files (`typecheck=0`, `lint=0`, `vite build=0`)
  - Playwright E2E: `live-architecture.spec.ts` (`2/2` Chromium + Edge) + existing 4 suites (`5/5`)
  - MCP Server: `27` read-only tools
  - Main CI (`46286574056`): `6/6 PASS` (`Backend`, `Frontend`, `Playwright E2E`, `ubuntu-latest`, `macos-latest`, `windows-latest`)

---

## 2. Pre-v0.10.0 Language Capability Matrix (Verified From Source)

Audited directly against `backend/repodna/parsers/base.py`, `backend/repodna/parsers/treesitter_parser.py`, `backend/repodna/parsers/resolver.py`, and `backend/repodna/brain/extractor.py`:

| Language | Support Level (v0.9.0) | Parser Backend | Imports / Includes | Symbols | References | Scope / Namespace | Complexity | Duplicates | Unused Candidates | Test Mapping |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Python** | `full_ast` | `tree-sitter-python 0.25.0` | Supported (relative + dynamic) | Functions, classes, methods | Calls, imports | Container + local shadow | None | None | None | None |
| **TypeScript / TSX** | `full_ast` | `tree-sitter-typescript 0.23.2` | Supported (tsconfig paths + dynamic) | Functions, classes, interfaces, types, methods | Calls, imports | Container | None | None | None | None |
| **JavaScript / JSX** | `full_ast` | `tree-sitter-javascript` | Supported (relative + dynamic) | Functions, classes, methods | Calls, imports | Container | None | None | None | None |
| **Go** | `full_ast` | `tree-sitter-go 0.25.0` | Supported (`go.mod` module resolution) | Functions, methods, structs, interfaces | Calls, imports | Receiver / package | None | None | None | None |
| **Rust** | `full_ast` | `tree-sitter-rust 0.24.2` | Supported (`use`, `mod`) | Functions, structs, enums, traits, modules | Calls, imports | Impl / module | None | None | None | None |
| **C#** | `partial_static` | Regex scanner only | Regex `using` only | Regex top-level types only | None | None | None | None | None | None |
| **Java** | `partial_static` | Regex scanner only | Regex `import` only | Regex top-level types only | None | None | None | None | None | None |
| **C** | `partial_static` | Regex `#include` only | Regex `#include` only | None | None | None | None | None | None | None |
| **C++** | `partial_static` | Regex `#include` only | Regex `#include` only | None | None | None | None | None | None | None |
| **Kotlin** | `partial_static` | Regex scanner only | Regex `import` only | Regex types only | None | None | None | None | None | None |

---

## 3. Baseline Gaps Addressed by v0.10.0

1. C#, Java, C, and C++ lacked real Tree-sitter AST parsing, member/method extraction, namespace/package/header resolution, and cross-file symbol indexing.
2. No language-aware function/method complexity metrics with explainable contributors existed.
3. No Type-1/Type-2 structural duplicate code detection existed.
4. No conservative, framework-aware unused-code candidate analysis existed.
5. No static test-to-source relationship mapping existed.
6. No symbol-level before/after change impact engine, configurable code quality rule engine (`.repodna/quality.yml`), bounded AST security signals, or unified Code Quality Workstation UI existed.
