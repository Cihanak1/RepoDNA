# RepoDNA v0.10.0 — Conservative Unused Code Candidates

Implementation: `backend/repodna/quality/unused.py`

## Core Principle: Candidates, Never Proven Dead Code

Static AST analysis cannot observe reflection, dependency injection containers, dynamic dispatch, external library callers, or cross-binary entrypoints. RepoDNA therefore **never claims proven dead code**; it reports **Unused Code Candidates** (`UnusedCodeCandidate`) strictly for human review.

## Conservative Protection Rules (Zero-Noise First)

A symbol is **excluded** (protected) from unused-candidate reporting whenever ANY of the following holds:
- **Public / Exported API**: `is_exported=True` and visibility not `private`/`static`.
- **Entrypoints & Lifecycle Hooks**: `main`, `Main`, `__init__`, dunder methods, constructors, destructors.
- **Overrides & Polymorphism**: `is_override=True` (`@Override`, `override`, `virtual`, `abstract`).
- **Partial & Designer Files**: `is_partial=True` or `*.Designer.cs`.
- **WinForms Event Handlers**: C# methods matching `*_Click`, `*_Load`, `*_Changed`, `EventArgs` signatures, or paired code-behind `Control_Event` methods (`not name.startswith("_") and "_" in name`) when a sibling `*.Designer.cs` exists.
- **Framework / DI / Test Annotations**: `@GetMapping`, `@PostMapping`, `@Bean`, `@Component`, `@Test`, `[Fact]`, `[Theory]`, `[HttpGet]`, `[ApiController]`, etc.
- **Test Files & Functions**: Symbols inside test files or starting with `test`.
- **Any Observed Incoming Reference**: Both verified symbol-ID references AND conservative symbol-name matches protect a symbol.
