"""Unified language capability matrix and parser support contract for Deep Code Intelligence."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from repodna.schemas.models import LanguageSupportLevel


class CapabilityLevel(StrEnum):
    """Granular static-analysis capability level for a single intelligence dimension."""

    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"


class LanguageCapabilityProfile(BaseModel):
    """Explicit, honest static-analysis capability declaration for one language."""

    model_config = ConfigDict(extra="forbid")

    language: str
    support_level: LanguageSupportLevel
    grammar_package: str | None = None
    parsing: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    imports: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    symbols: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    references: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    scope_resolution: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    complexity: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    duplicates: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    unused_candidates: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    test_mapping: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    security_signals: CapabilityLevel = CapabilityLevel.UNSUPPORTED
    known_limitations: list[str] = Field(default_factory=list)


_BASE_PROFILES: dict[str, LanguageCapabilityProfile] = {
    "Python": LanguageCapabilityProfile(
        language="Python",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-python",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Dynamic imports (__import__, importlib.import_module), metaclass/exec codegen, and runtime monkey-patching remain unresolved or candidate.",
            "No runtime type inference or interprocedural dataflow/taint analysis.",
        ],
    ),
    "TypeScript": LanguageCapabilityProfile(
        language="TypeScript",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-typescript",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Syntactic AST analysis only; does not execute tsc type-checking or conditional type evaluation.",
            "Dynamic import(expr) and reflection/DI containers are classified as candidate or unresolved.",
        ],
    ),
    "TypeScript (TSX)": LanguageCapabilityProfile(
        language="TypeScript (TSX)",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-typescript",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Syntactic TSX AST analysis only; JSX runtime component dispatch is heuristic/candidate.",
        ],
    ),
    "JavaScript": LanguageCapabilityProfile(
        language="JavaScript",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-javascript",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Dynamic property access, CommonJS computed require(), and prototype mutation are unresolved.",
        ],
    ),
    "JavaScript (JSX)": LanguageCapabilityProfile(
        language="JavaScript (JSX)",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-javascript",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Dynamic JSX props/render callbacks and runtime bindings are candidate or unresolved.",
        ],
    ),
    "Go": LanguageCapabilityProfile(
        language="Go",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-go",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Build tags (//go:build) are not evaluated per OS/arch target; implicit interface satisfaction is heuristic/candidate.",
        ],
    ),
    "Rust": LanguageCapabilityProfile(
        language="Rust",
        support_level=LanguageSupportLevel.FULL_AST,
        grammar_package="tree-sitter-rust",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.SUPPORTED,
        scope_resolution=CapabilityLevel.SUPPORTED,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.SUPPORTED,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Procedural/declarative macro expansion and #[cfg(...)] conditional compilation are not expanded.",
        ],
    ),
    "C#": LanguageCapabilityProfile(
        language="C#",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-c-sharp",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Syntactic Tree-sitter AST only; no Roslyn type-checking, overload resolution, or MSBuild source-generator execution.",
            "Virtual dispatch, reflection, DI containers, dynamic, and WinForms Designer event bindings are classified conservatively (candidate/excluded).",
        ],
    ),
    "Java": LanguageCapabilityProfile(
        language="Java",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-java",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.SUPPORTED,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.SUPPORTED,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Syntactic Tree-sitter AST only; no javac/Maven/Gradle execution, annotation processing, or overload resolution.",
            "Wildcard imports, reflection, Spring DI/annotation entrypoints, and runtime polymorphism are classified conservatively.",
        ],
    ),
    "C": LanguageCapabilityProfile(
        language="C",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-c",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.PARTIAL,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.PARTIAL,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Preprocessor macros and #if/#ifdef conditional compilation branches are not expanded without a build toolchain.",
            "System headers and function-pointer indirect calls remain unresolved or candidate.",
        ],
    ),
    "C/C++ Header": LanguageCapabilityProfile(
        language="C/C++ Header",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-cpp",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.PARTIAL,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.PARTIAL,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Headers (.h) may contain C or C++ constructs; preprocessor macros and include-guard branches are not evaluated.",
        ],
    ),
    "C++": LanguageCapabilityProfile(
        language="C++",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-cpp",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.PARTIAL,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.PARTIAL,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Syntactic Tree-sitter AST only; no Clang compilation, template instantiation, ADL/overload resolution, or macro expansion.",
            "compile_commands.json is read strictly as data for repo-local include paths; compiler commands are never executed.",
        ],
    ),
    "C++ Header": LanguageCapabilityProfile(
        language="C++ Header",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package="tree-sitter-cpp",
        parsing=CapabilityLevel.SUPPORTED,
        imports=CapabilityLevel.PARTIAL,
        symbols=CapabilityLevel.SUPPORTED,
        references=CapabilityLevel.PARTIAL,
        scope_resolution=CapabilityLevel.PARTIAL,
        complexity=CapabilityLevel.SUPPORTED,
        duplicates=CapabilityLevel.SUPPORTED,
        unused_candidates=CapabilityLevel.PARTIAL,
        test_mapping=CapabilityLevel.PARTIAL,
        security_signals=CapabilityLevel.SUPPORTED,
        known_limitations=[
            "Template specialization, preprocessor macros, and conditional compilation are not expanded.",
        ],
    ),
    "Kotlin": LanguageCapabilityProfile(
        language="Kotlin",
        support_level=LanguageSupportLevel.PARTIAL_STATIC,
        grammar_package=None,
        parsing=CapabilityLevel.PARTIAL,
        imports=CapabilityLevel.PARTIAL,
        symbols=CapabilityLevel.PARTIAL,
        references=CapabilityLevel.UNSUPPORTED,
        scope_resolution=CapabilityLevel.UNSUPPORTED,
        complexity=CapabilityLevel.UNSUPPORTED,
        duplicates=CapabilityLevel.PARTIAL,
        unused_candidates=CapabilityLevel.UNSUPPORTED,
        test_mapping=CapabilityLevel.PARTIAL,
        security_signals=CapabilityLevel.UNSUPPORTED,
        known_limitations=[
            "Static import/type scanner only; no Kotlin Tree-sitter grammar installed.",
        ],
    ),
}


def get_language_capability(
    language: str,
    *,
    available_grammars: dict[str, str] | None = None,
) -> LanguageCapabilityProfile:
    """
    Return the honest capability profile for `language`, automatically degrading
    AST capabilities to PARTIAL/UNSUPPORTED if the required Tree-sitter grammar
    is not available in the active runtime environment.
    """
    base = _BASE_PROFILES.get(language)
    if base is None:
        return LanguageCapabilityProfile(
            language=language,
            support_level=LanguageSupportLevel.UNSUPPORTED,
            known_limitations=[f"No static AST parser registered for '{language}'."],
        )

    if available_grammars is not None and base.grammar_package is not None:
        grammar_key_map = {
            "tree-sitter-python": "python",
            "tree-sitter-typescript": "typescript",
            "tree-sitter-javascript": "javascript",
            "tree-sitter-go": "go",
            "tree-sitter-rust": "rust",
            "tree-sitter-c-sharp": "c_sharp",
            "tree-sitter-java": "java",
            "tree-sitter-c": "c",
            "tree-sitter-cpp": "cpp",
        }
        gkey = grammar_key_map.get(base.grammar_package)
        if gkey and gkey not in available_grammars and gkey != "python":
            return base.model_copy(
                update={
                    "support_level": LanguageSupportLevel.PARTIAL_STATIC,
                    "parsing": CapabilityLevel.PARTIAL,
                    "symbols": CapabilityLevel.PARTIAL,
                    "references": CapabilityLevel.UNSUPPORTED,
                    "scope_resolution": CapabilityLevel.UNSUPPORTED,
                    "complexity": CapabilityLevel.UNSUPPORTED,
                    "unused_candidates": CapabilityLevel.UNSUPPORTED,
                    "known_limitations": [
                        *base.known_limitations,
                        f"Optional/required grammar package '{base.grammar_package}' is not installed; degraded to static scanner.",
                    ],
                }
            )
    return base.model_copy()


def get_full_capability_matrix(
    available_grammars: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Return the complete ordered language capability matrix for API, MCP, and docs."""
    return [
        get_language_capability(lang, available_grammars=available_grammars).model_dump(mode="json")
        for lang in _BASE_PROFILES
    ]
