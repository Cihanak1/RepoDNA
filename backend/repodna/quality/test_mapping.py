"""Multi-ecosystem Static Test-to-Source Relationship Mapper.

Honesty Invariant:
- Maps static AST imports, symbol references, and naming conventions between test files
  and production code across pytest, unittest, Jest, Vitest, Go testing, Rust #[test],
  JUnit, xUnit, NUnit, and MSTest.
- NEVER produces fake runtime code coverage percentages.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath

from repodna.brain.models import SymbolDefinition, SymbolReference
from repodna.parsers.capabilities import CapabilityLevel, get_language_capability
from repodna.quality.models import (
    QualityConfidence,
    TestMappingEntry,
    TestMappingSummary,
    TestRelationshipKind,
)
from repodna.schemas.models import AnalysisResult, FileNode

_TEST_ANNOTATIONS = {
    "Test": "JUnit/NUnit",
    "ParameterizedTest": "JUnit",
    "Fact": "xUnit",
    "Theory": "xUnit",
    "TestMethod": "MSTest",
    "TestClass": "MSTest",
    "TestFixture": "NUnit",
    "test": "Rust #[test]",
}


def detect_test_file_and_ecosystem(
    file_node: FileNode,
    file_symbols: list[SymbolDefinition],
    content_preview: str = "",
) -> tuple[bool, list[str]]:
    """Classify whether `file_node` is a test source file and identify detected test ecosystems."""
    rel = file_node.id.replace("\\", "/")
    lower = rel.lower()
    name = PurePosixPath(rel).name.lower()
    stem = PurePosixPath(rel).stem.lower()
    lang = file_node.language
    ecosystems: set[str] = set()
    is_test = False

    if "/tests/" in f"/{lower}" or "/__tests__/" in f"/{lower}" or "/test/" in f"/{lower}" or "/spec/" in f"/{lower}":
        is_test = True

    if lang == "Python":
        if name.startswith("test_") or name.endswith("_test.py"):
            is_test = True
        if "pytest" in content_preview:
            ecosystems.add("pytest")
            is_test = True
        if "unittest" in content_preview:
            ecosystems.add("unittest")
            is_test = True
        if is_test and not ecosystems:
            ecosystems.add("pytest/unittest")
    elif lang in ("TypeScript", "TypeScript (TSX)", "JavaScript", "JavaScript (JSX)"):
        if ".test." in name or ".spec." in name:
            is_test = True
        if "vitest" in content_preview:
            ecosystems.add("Vitest")
            is_test = True
        elif "jest" in content_preview or ("describe(" in content_preview and "expect(" in content_preview):
            ecosystems.add("Jest/Vitest")
            is_test = True
        elif is_test:
            ecosystems.add("Jest/Vitest")
    elif lang == "Go":
        if name.endswith("_test.go"):
            is_test = True
            ecosystems.add("Go testing")
    elif lang == "Rust":
        if "#[test]" in content_preview or "#[cfg(test)]" in content_preview or name.endswith("_test.rs"):
            is_test = True
            ecosystems.add("Rust #[test]")
    elif lang == "Java":
        if stem.endswith(("test", "tests", "it")) or "/src/test/" in f"/{lower}":
            is_test = True
            ecosystems.add("JUnit")
    elif lang == "C#":
        if stem.endswith(("test", "tests", "spec")) or ".tests/" in f"/{lower}":
            is_test = True
        if "using Xunit" in content_preview:
            ecosystems.add("xUnit")
            is_test = True
        if "using NUnit" in content_preview:
            ecosystems.add("NUnit")
            is_test = True
        if "Microsoft.VisualStudio.TestTools" in content_preview:
            ecosystems.add("MSTest")
            is_test = True
        if is_test and not ecosystems:
            ecosystems.add("xUnit/NUnit/MSTest")
    elif lang in ("C", "C++"):
        if stem.startswith("test_") or stem.endswith(("_test", "_tests")):
            is_test = True
            ecosystems.add("C/C++ test")

    for sym in file_symbols:
        for ann in sym.annotations:
            short = ann.split(".")[-1]
            if short in _TEST_ANNOTATIONS:
                is_test = True
                ecosystems.add(_TEST_ANNOTATIONS[short])

    return is_test, sorted(ecosystems)


def _normalize_stem(file_path: str) -> str:
    stem = PurePosixPath(file_path).stem.lower()
    for pfx in ("test_", "tests_"):
        if stem.startswith(pfx):
            stem = stem[len(pfx) :]
    for sfx in ("_test", "_tests", ".test", ".spec", "test", "tests", "spec"):
        if stem.endswith(sfx) and len(stem) > len(sfx):
            stem = stem[: -len(sfx)]
    return stem.strip("._-")


def build_static_test_mapping(
    *,
    analysis: AnalysisResult,
    symbols_by_file: dict[str, list[SymbolDefinition]],
    references: list[SymbolReference],
    content_by_file: dict[str, str],
) -> TestMappingSummary:
    """Build static test-to-source relationship mapping across all discovered files."""
    test_files: dict[str, list[str]] = {}
    prod_files: list[FileNode] = []
    all_ecosystems: set[str] = set()

    for fnode in analysis.files:
        syms = symbols_by_file.get(fnode.id, [])
        preview = content_by_file.get(fnode.id, "")[:4096]
        is_t, ecos = detect_test_file_and_ecosystem(fnode, syms, preview)
        if is_t:
            test_files[fnode.id] = ecos
            all_ecosystems.update(ecos)
        else:
            prod_files.append(fnode)

    # Direct graph edges from test files -> production files
    direct_tests_by_prod: dict[str, set[str]] = defaultdict(set)
    direct_test_syms_by_prod: dict[str, set[str]] = defaultdict(set)
    adjacency: dict[str, set[str]] = defaultdict(set)

    for edge in analysis.edges:
        adjacency[edge.source].add(edge.target)
        if edge.source in test_files and edge.target not in test_files:
            direct_tests_by_prod[edge.target].add(edge.source)

    # Also incorporate AST symbol references originating from test files
    for ref in references:
        if ref.file_path in test_files and ref.target_file_path and ref.target_file_path not in test_files:
            direct_tests_by_prod[ref.target_file_path].add(ref.file_path)
            if ref.source_symbol_name:
                direct_test_syms_by_prod[ref.target_file_path].add(ref.source_symbol_name)

    # 2-hop indirect static reachability from test files
    indirect_tests_by_prod: dict[str, set[str]] = defaultdict(set)
    for tfile in test_files:
        hop1 = adjacency.get(tfile, set())
        for mid in hop1:
            for hop2 in adjacency.get(mid, set()):
                if hop2 not in test_files and tfile not in direct_tests_by_prod.get(hop2, set()):
                    indirect_tests_by_prod[hop2].add(tfile)

    # Naming-convention index for test files
    tests_by_norm_stem: dict[str, list[str]] = defaultdict(list)
    for tfile in test_files:
        ns = _normalize_stem(tfile)
        if ns and len(ns) >= 3:
            tests_by_norm_stem[ns].append(tfile)

    entries: list[TestMappingEntry] = []
    direct_cnt = indirect_cnt = naming_cnt = none_cnt = unknown_cnt = 0

    for pf in prod_files:
        cap = get_language_capability(pf.language)
        if cap.test_mapping == CapabilityLevel.UNSUPPORTED:
            unknown_cnt += 1
            entries.append(
                TestMappingEntry(
                    production_file=pf.id,
                    language=pf.language,
                    relationship_kind=TestRelationshipKind.UNKNOWN_UNSUPPORTED,
                    confidence=QualityConfidence.UNKNOWN,
                    explanation=f"Language '{pf.language}' is unsupported for static test mapping.",
                )
            )
            continue

        direct = sorted(direct_tests_by_prod.get(pf.id, set()))
        indirect = sorted(indirect_tests_by_prod.get(pf.id, set()))
        pstem = _normalize_stem(pf.id)
        naming = sorted(tests_by_norm_stem.get(pstem, []))

        if direct:
            direct_cnt += 1
            ecos = sorted({e for tf in direct for e in test_files.get(tf, [])})
            entries.append(
                TestMappingEntry(
                    production_file=pf.id,
                    language=pf.language,
                    relationship_kind=TestRelationshipKind.DIRECT_STATIC_REFERENCE,
                    mapped_test_files=direct[:15],
                    mapped_test_symbols=sorted(direct_test_syms_by_prod.get(pf.id, set()))[:15],
                    ecosystems_detected=ecos,
                    confidence=QualityConfidence.HIGH,
                    explanation=f"Directly imported or referenced by {len(direct)} test file(s).",
                )
            )
        elif indirect:
            indirect_cnt += 1
            ecos = sorted({e for tf in indirect for e in test_files.get(tf, [])})
            entries.append(
                TestMappingEntry(
                    production_file=pf.id,
                    language=pf.language,
                    relationship_kind=TestRelationshipKind.INDIRECT_STATIC_REFERENCE,
                    mapped_test_files=indirect[:15],
                    ecosystems_detected=ecos,
                    confidence=QualityConfidence.MEDIUM,
                    explanation=f"Reached indirectly (2-hop import) from {len(indirect)} test file(s).",
                )
            )
        elif naming:
            naming_cnt += 1
            ecos = sorted({e for tf in naming for e in test_files.get(tf, [])})
            entries.append(
                TestMappingEntry(
                    production_file=pf.id,
                    language=pf.language,
                    relationship_kind=TestRelationshipKind.NAMING_CANDIDATE,
                    mapped_test_files=naming[:10],
                    ecosystems_detected=ecos,
                    confidence=QualityConfidence.LOW,
                    explanation=f"Matched by file naming convention to {len(naming)} test file(s) (no direct AST import observed).",
                )
            )
        else:
            none_cnt += 1
            entries.append(
                TestMappingEntry(
                    production_file=pf.id,
                    language=pf.language,
                    relationship_kind=TestRelationshipKind.NO_OBSERVED_RELATIONSHIP,
                    confidence=QualityConfidence.MEDIUM,
                    explanation="No static import, symbol reference, or naming relationship observed from discovered test files.",
                )
            )

    return TestMappingSummary(
        total_test_files=len(test_files),
        total_production_files=len(prod_files),
        direct_mapped_count=direct_cnt,
        indirect_mapped_count=indirect_cnt,
        naming_candidate_count=naming_cnt,
        no_observed_relationship_count=none_cnt,
        unknown_unsupported_count=unknown_cnt,
        ecosystems_detected=sorted(all_ecosystems),
        entries=entries,
    )
