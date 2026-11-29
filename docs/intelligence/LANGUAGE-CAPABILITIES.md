# RepoDNA v0.10.0 — Language Capability Matrix

All capability claims below are backed by `backend/repodna/parsers/capabilities.py`, `backend/repodna/parsers/treesitter_parser.py`, `backend/repodna/brain/multilang_extractors.py`, and golden fixture tests in `backend/tests/test_multilang_ast_and_capabilities.py`.

## Honest Static Analysis Boundary

- **AST parsing is NOT compiler semantic analysis.** RepoDNA does not invoke `roslyn`, `javac`, `clang`, `gcc`, `mypy`, `tsc`, or `cargo`, and never executes repository code or build scripts.
- **Automatic Graceful Degradation:** If a Tree-sitter grammar wheel is absent at runtime, `get_language_capability()` automatically degrades `parsing` to `partial` and `complexity`/`ast_extraction` to `unsupported` rather than fabricating metrics.
- **Syntax-Error Transparency:** Files whose Tree-sitter parse tree contains `ERROR` or `MISSING` nodes set `has_syntax_error=True` on both `ParsedFileData` and extracted `SymbolDefinition` records.

## Capability Matrix by Language

| Language | Extensions | Parsing Engine | AST Extraction | Imports / Includes | Symbols & Scopes | References | Complexity | Duplicates | Unused Candidates | Test Mapping | Known Static Boundaries |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Python** | `.py` | `tree-sitter-python` | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Dynamic `getattr`/`importlib`/metaclass wiring not statically resolved |
| **TypeScript / TSX** | `.ts`, `.tsx` | `tree-sitter-typescript` | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Dynamic `import()` and complex mapped/conditional types not evaluated |
| **JavaScript / JSX** | `.js`, `.jsx`, `.mjs`, `.cjs` | `tree-sitter-javascript` | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Runtime prototype mutation and dynamic `require()` not resolved |
| **Go** | `.go` | `tree-sitter-go` | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Implicit interface satisfaction & reflection not statically resolved |
| **Rust** | `.rs` | `tree-sitter-rust` | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Supported | Procedural macros (`#[derive]`, `macro_rules!`) not expanded |
| **C#** | `.cs` | `tree-sitter-c-sharp` | Supported | Supported | Supported | Partial | Supported | Supported | Supported | Supported | Partial classes, WinForms `.Designer.cs`, DI/reflection, NuGet binary metadata not compiled; `LanguageSupportLevel.PARTIAL_STATIC` preserved honestly |
| **Java** | `.java` | `tree-sitter-java` | Supported | Supported | Supported | Partial | Supported | Supported | Supported | Supported | Spring/CDI reflection, annotation processors, and JAR classpath resolution not executed |
| **C** | `.c`, `.h` | `tree-sitter-c` | Supported | Supported | Supported | Partial | Supported | Supported | Supported | Supported | C preprocessor macro expansion and conditional `#ifdef` branches are not evaluated; system headers `<...>` separated from project includes |
| **C++** | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hh`, `.hxx` | `tree-sitter-cpp` | Supported | Supported | Supported | Partial | Supported | Supported | Supported | Supported | Template instantiation, ADL, overload resolution, and preprocessor macros are not evaluated; `compile_commands.json` parsed strictly as read-only JSON data |

## Safe Project Metadata Readers (`parsers/project_metadata.py`)

RepoDNA reads optional project metadata files **strictly as untrusted static data** (never executing MSBuild, Maven, Gradle, CMake, or shell commands):
- `.csproj`: Safe XML parser rejecting `<!DOCTYPE` / `<!ENTITY` (XXE-blocked), extracts `<RootNamespace>`, `<TargetFramework>`, `<ImplicitUsings>`, and `<ProjectReference>`.
- `pom.xml`: Safe XML parser rejecting XXE, extracts `<groupId>`, `<artifactId>`, `<modules>`.
- `build.gradle` / `build.gradle.kts`: Bounded regex-only text extraction of `group =` and `include(...)` (never executes Groovy/Kotlin DSL).
- `compile_commands.json`: Bounded JSON parser extracting `-I` / `-isystem` include paths, enforcing canonical repository-root containment and rejecting external/escaping paths (`rejected_external_paths`).
