# RepoDNA v0.10.0 — Static Test Relationship Mapping

Implementation: `backend/repodna/quality/test_mapping.py`

## Mandatory Disclosure

> **Static test mapping identifies AST/naming relationships between test files and production code. It does NOT measure runtime code coverage.**

RepoDNA never executes test suites (`pytest`, `jest`, `vitest`, `go test`, `cargo test`, `dotnet test`, `mvn test`, `ctest`).

## Supported Test Ecosystems

- **Python**: `pytest`, `unittest`
- **JavaScript / TypeScript**: `Vitest`, `Jest`
- **Go**: `Go testing` (`*_test.go`)
- **Rust**: `Rust #[test]` (`tests/`, `#[test]`)
- **C#**: `xUnit`, `NUnit`, `MSTest`
- **Java**: `JUnit`, `TestNG`
- **C / C++**: `GoogleTest`, `Catch2`, `C/C++ test` (`*test*.c/cpp`)

## Relationship Classification

Every production file receives an honest classification:
- `direct_static_reference`: Directly imported or symbol-referenced by one or more discovered test files.
- `indirect_static_reference`: Reachable via static dependency graph from a directly tested module.
- `naming_candidate`: Matches a test file by naming convention (e.g. `OrderService.cs` ↔ `OrderServiceTests.cs`) without a direct resolved import edge.
- `no_observed_relationship`: No static import, symbol reference, or naming link observed from discovered test files.
- `unknown_unsupported`: Language or file type not statically mappable.
