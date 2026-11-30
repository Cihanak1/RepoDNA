# Multilingual Package Resolution & Version Constraints (`packages.py`)

Extracts static package identities and dependency declarations without executing build scripts across:
- Python (`pyproject.toml`, `requirements*.txt`) — PEP 440 constraint evaluation
- JavaScript/TypeScript (`package.json`) — npm semver evaluation
- C# (`.csproj` `ProjectReference` / `PackageReference`, XXE-safe)
- Java (`pom.xml`, static Gradle declarations)
- Go (`go.mod`), Rust (`Cargo.toml`), C/C++ (`CMakeLists.txt` / `compile_commands.json`)

## Honesty Semantics

- **Package Identity ≠ Repository Identity**: Multiple repositories declaring the same package name trigger `AMBIGUOUS` / `AMBIGUOUS_PROVIDER` instead of fabricating a `VERIFIED` edge.
- **Version Statuses**: `DECLARED_COMPATIBLE`, `DECLARED_INCOMPATIBLE`, `VERSION_UNKNOWN`, `CONSTRAINT_UNSUPPORTED`, `AMBIGUOUS_PROVIDER`. Never queries external registries automatically.
