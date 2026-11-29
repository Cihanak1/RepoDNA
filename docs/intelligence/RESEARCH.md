# RepoDNA v0.10.0 — Deep Code Intelligence Technical Field Research (`RESEARCH.md`)

## 1. Official Tree-sitter Grammar Packages Evaluation

All four target language grammars are maintained under the official `tree-sitter` organization, published to PyPI with prebuilt binary wheels for Python 3.12 on Windows, Linux, and macOS, and licensed under **MIT**:

| Package | PyPI Version | License | Python Req | ABI Compat (`tree-sitter 0.26.0`) | Decision |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `tree-sitter-c-sharp` | `0.24.0` | MIT | `>= 3.9` | Verified | **Adopt (required dependency)** |
| `tree-sitter-java` | `0.23.5` | MIT | `>= 3.9` | Verified | **Adopt (required dependency)** |
| `tree-sitter-c` | `0.24.2` | MIT | `>= 3.10` | Verified | **Adopt (required dependency)** |
| `tree-sitter-cpp` | `0.23.4` | MIT | `>= 3.9` | Verified | **Adopt (required dependency)** |

### Why Tree-sitter Over Compiler Frontends (Roslyn / JavaParser / libclang)
- **Zero-Execution & Local-First Constraint**: Roslyn MSBuild workspaces, Gradle/Maven Java builds, and Clang compilation databases require build toolchains, SDKs, or package restores — violating RepoDNA's zero-execution, zero-external-toolchain guarantee.
- **Error Tolerance**: Tree-sitter produces concrete syntax trees with explicit `ERROR` / `MISSING` nodes on incomplete or syntactically broken files, enabling honest partial extraction without crashing.
- **Honest Boundary**: Tree-sitter provides syntactic ASTs, **not** compiler type-checking, overload resolution, macro expansion, or runtime dispatch resolution. RepoDNA explicitly classifies cross-file references as `VERIFIED`, `CANDIDATE`, or `UNRESOLVED` and never markets AST analysis as compiler-level semantic proof.

---

## 2. Complexity Metrics Methodology

Evaluated against **McCabe Cyclomatic Complexity** (Radon / Lizard) and **Nesting-Weighted Structural Complexity**:
- **Cyclomatic Complexity (`CC`)**: Base `1` per function/method, `+1` per language-aware decision point (`if`, `elif`/`else if`, loops `for`/`while`/`do`/`foreach`, `switch`/`match` cases, `catch`/`except`, ternary/conditional expressions, and short-circuit boolean operators `&&`, `||`, `and`, `or`, null-coalescing `??`). Every contributor is recorded with line number and construct kind.
- **Nesting-Weighted Complexity (RepoDNA Explainable Nesting Score)**: Explicitly documented as a RepoDNA-specific deterministic nesting/branch metric (`sum(1 + nesting_depth)` over control-flow branches) — **never** claimed to be Sonar Cognitive Complexity.
- **Honesty Rule**: Unsupported languages or unparseable constructs report `None` (`UNKNOWN` / `not_applicable`), **never** a fake `0`.

---

## 3. Duplicate Code Detection (Type-1 & Type-2 Clones)

Evaluated against **PMD CPD** and **MOSS Winnowing** (Schleimer, Wilkerson, Aiken):
- **Scope**: Strictly **Type-1** (exact tokens ignoring whitespace & comments) and **Type-2** (normalized identifiers & literals preserving keywords, operators, and punctuation). Type-3 near-miss and Type-4 semantic clones are explicitly out of scope to avoid noisy similarity heuristics.
- **Algorithm**:
  1. Language-aware AST/lexical tokenization stripping comments & whitespace.
  2. Dual token streams: raw-structural (Type-1) and identifier/literal-normalized (Type-2).
  3. Rolling $k$-gram hashing + Winnowing window selection (eliminating $O(N^2)$ pairwise file comparisons).
  4. Bounded candidate bucket cap (`max_bucket_size`) preventing candidate explosion on repetitive generated code; limit breaches set `incomplete_coverage=True`.
  5. **Exact Normalized Token Sequence Verification**: Hash collisions are **never** treated as clone proof; candidate spans are verified token-for-token and maximally extended, then deduplicated for overlapping windows.
- **Noise Suppression**: Configurable `min_tokens` (default `50`), exclusion of generated/designer/vendored/boilerplate files, and trivial getter/setter filtering.

---

## 4. Conservative Unused-Code Candidates

Evaluated against **Vulture** and static reachability literature:
- Absence of a static incoming reference does **not** prove dead code.
- Conservative exclusions protect: public/exported APIs, framework/DI/reflection entrypoints (Spring `@Bean`/`@RestController`/`@Service`/`@EventListener`, ASP.NET `[HttpGet]`/`[ApiController]`, WinForms `*.Designer.cs` / `*_Click` / `InitializeComponent` event handlers, Python `@app.route`/`@pytest.fixture`, Go `init`/`main`, Rust `#[test]`/`pub`), `override`/`virtual`/`abstract`/interface members, constructors/destructors, and test methods.
- Whenever AST coverage is incomplete or files are truncated, candidates carry explicit coverage limitations and lower confidence.

---

## 5. Static Test Mapping & Bounded Security Signals

- **Static Test Mapping**: Maps test files and test functions (`pytest`, `unittest`, `Jest`, `Vitest`, `Go testing`, `Rust #[test]`, `JUnit`, `xUnit`, `NUnit`, `MSTest`) to production symbols via `direct_static_reference`, `indirect_static_reference`, `naming_candidate`, `no_observed_relationship`, or `unknown_unsupported`. Explicitly distinguishes static test relationships from runtime code coverage (zero fake coverage percentages).
- **Bounded AST Security Signals**: Strictly structural AST patterns (ignoring strings, comments, and docs) for risky dynamic execution, unsafe deserialization candidates, weak crypto primitives, unsafe command execution patterns, and hardcoded credential indicators — always separating `severity` from `confidence`, redacting secret values everywhere, mapping CWE IDs only where definitions match, and explicitly disclosing the absence of taint/dataflow analysis.
