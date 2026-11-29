"""Conservative Unused-Code Candidate Analyzer with framework, public API, and WinForms exclusions.

Key Honesty Rule:
- Absence of an incoming static reference does NOT prove dead code.
- Public/exported APIs, framework/DI/reflection entrypoints, WinForms Designer event handlers,
  override/virtual/abstract members, constructors/destructors, and test methods are
  conservatively excluded to prioritize high precision over noisy false positives.
- Never performs automatic code deletion.
"""

from __future__ import annotations

import hashlib
import re

from repodna.brain.models import SymbolDefinition, SymbolKind, SymbolReference
from repodna.quality.models import (
    QualityConfidence,
    UnusedCandidateCategory,
    UnusedCodeCandidate,
)

_FRAMEWORK_ANNOTATIONS = frozenset({
    # Spring / Jakarta / Java DI & web
    "RestController", "Controller", "Service", "Component", "Repository",
    "Configuration", "Bean", "Autowired", "Inject", "EventListener", "Scheduled",
    "GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping",
    "RequestMapping", "WebServlet", "Entity", "Override", "Test", "ParameterizedTest",
    "BeforeEach", "AfterEach", "BeforeAll", "AfterAll", "PostConstruct", "PreDestroy",
    # C# / ASP.NET / xUnit / NUnit / MSTest
    "ApiController", "HttpGet", "HttpPost", "HttpPut", "HttpDelete", "HttpPatch",
    "Route", "Authorize", "Fact", "Theory", "TestMethod", "TestClass", "TestFixture",
    "SetUp", "TearDown", "OneTimeSetUp", "TestInitialize", "TestCleanup",
    "JsonPropertyName", "DataMember", "Serializable",
    # Python / Rust
    "fixture", "route", "get", "post", "put", "delete", "command", "task",
    "property", "classmethod", "staticmethod", "abstractmethod", "test", "derive",
})

_ENTRYPOINT_NAMES = frozenset({
    "main", "Main", "init", "InitializeComponent", "Dispose", "Configure",
    "ConfigureServices", "Startup", "setup", "teardown", "setUp", "tearDown",
    "run", "app", "handler", "lambda_handler",
})

_WINFORMS_EVENT_RE = re.compile(
    r"_(Click|DoubleClick|Load|Closing|Closed|FormClosing|FormClosed|Changed|"
    r"TextChanged|SelectedIndexChanged|CheckedChanged|KeyDown|KeyUp|KeyPress|"
    r"MouseDown|MouseUp|MouseMove|Paint|Resize|Tick|Shown)$"
)

_TEST_PATH_HINTS = ("/test", "test_", "_test.", ".test.", ".spec.", "tests/", "__tests__/")


def _is_test_file(file_path: str) -> bool:
    lower = "/" + file_path.replace("\\", "/").lower()
    return any(h in lower for h in _TEST_PATH_HINTS)


def _compute_exclusions(sym: SymbolDefinition, all_file_paths: set[str]) -> list[str]:
    reasons: list[str] = []
    lower_path = sym.file_path.replace("\\", "/").lower()

    if sym.kind in (
        SymbolKind.CONSTRUCTOR,
        SymbolKind.DESTRUCTOR,
        SymbolKind.IMPORT,
        SymbolKind.EXPORT,
        SymbolKind.NAMESPACE,
        SymbolKind.MACRO,
        SymbolKind.EVENT,
        SymbolKind.PROPERTY,
        SymbolKind.FIELD,
    ):
        reasons.append(f"excluded_kind({sym.kind.value})")

    if sym.name in _ENTRYPOINT_NAMES or (sym.name.startswith("__") and sym.name.endswith("__")):
        reasons.append("entrypoint_or_magic_method")

    if sym.is_override:
        reasons.append("override_virtual_or_abstract_member")

    if sym.is_partial or lower_path.endswith(".designer.cs"):
        reasons.append("partial_or_designer_generated")

    # WinForms Designer event handler protection (e.g., btnSave_Click in Form1.cs paired with Form1.Designer.cs)
    if sym.language == "C#" and _WINFORMS_EVENT_RE.search(sym.name):
        reasons.append("winforms_event_handler_pattern")
    if sym.language == "C#" and sym.signature and "EventArgs" in sym.signature:
        reasons.append("dotnet_event_handler_signature")

    # Check if sibling *.Designer.cs exists for this C# file
    if sym.language == "C#" and lower_path.endswith(".cs") and not lower_path.endswith(".designer.cs"):
        designer_cand = lower_path[:-3] + ".designer.cs"
        if any(p.replace("\\", "/").lower() == designer_cand for p in all_file_paths):
            if (
                sym.visibility in ("private", "protected")
                and sym.kind == SymbolKind.METHOD
                and not sym.name.startswith("_")
                and "_" in sym.name
            ):
                reasons.append("paired_designer_codebehind_handler")

    # Framework / DI / Test annotations
    matched_anns = [a for a in sym.annotations if a.split(".")[-1] in _FRAMEWORK_ANNOTATIONS]
    if matched_anns:
        reasons.append(f"framework_annotation({','.join(matched_anns[:3])})")

    if _is_test_file(sym.file_path) or sym.name.lower().startswith("test"):
        reasons.append("test_discovery_symbol")

    # Public / exported API protection (conservative by default)
    if sym.is_exported and sym.visibility not in ("private", "static"):
        reasons.append("public_or_exported_api")

    return reasons


def analyze_unused_candidates(
    *,
    symbols: list[SymbolDefinition],
    references: list[SymbolReference],
    all_file_paths: set[str],
    ast_coverage_incomplete: bool = False,
) -> list[UnusedCodeCandidate]:
    """
    Identify conservative Unused Code Candidates (never claiming proven dead code).
    Only private/non-exported functions and methods with zero observed incoming references
    and zero framework/WinForms/override/entrypoint exclusions are reported.
    """
    # Count incoming references by both target_symbol_id and symbol_name (conservative: any name match protects!)
    refs_by_id: dict[str, int] = {}
    refs_by_name: dict[str, int] = {}
    for ref in references:
        if ref.target_symbol_id:
            refs_by_id[ref.target_symbol_id] = refs_by_id.get(ref.target_symbol_id, 0) + 1
        if ref.symbol_name:
            refs_by_name[ref.symbol_name] = refs_by_name.get(ref.symbol_name, 0) + 1

    candidates: list[UnusedCodeCandidate] = []
    for sym in symbols:
        if sym.kind not in (SymbolKind.FUNCTION, SymbolKind.METHOD):
            continue

        exclusions = _compute_exclusions(sym, all_file_paths)
        if exclusions:
            continue

        incoming = max(
            len(sym.verified_references) + len(sym.candidate_references),
            refs_by_id.get(sym.id, 0),
            refs_by_name.get(sym.name, 0),
        )
        if incoming > 0:
            continue

        if sym.kind == SymbolKind.METHOD:
            cat = UnusedCandidateCategory.UNREFERENCED_PRIVATE_METHOD
        elif sym.visibility in ("private", "static") or sym.name.startswith("_"):
            cat = UnusedCandidateCategory.UNREFERENCED_PRIVATE_FUNCTION
        else:
            cat = UnusedCandidateCategory.UNREFERENCED_INTERNAL_SYMBOL

        conf = (
            QualityConfidence.LOW
            if (ast_coverage_incomplete or sym.has_syntax_error)
            else QualityConfidence.MEDIUM
        )
        lims = [
            "Absence of static references does not prove runtime unreachability.",
            "Reflection, dynamic dispatch, macro-generated calls, FFI, or external consumers cannot be ruled out statically.",
        ]
        if ast_coverage_incomplete:
            lims.append("Repository has partial/incomplete AST coverage; confidence reduced to LOW.")

        cid = "uc_" + hashlib.sha256(f"{sym.file_path}|{sym.qualified_name or sym.name}|{cat.value}".encode()).hexdigest()[:14]
        candidates.append(
            UnusedCodeCandidate(
                candidate_id=cid,
                symbol_id=sym.id,
                symbol_name=sym.name,
                qualified_name=sym.qualified_name,
                file_path=sym.file_path,
                language=sym.language,
                line_start=sym.line_start,
                line_end=sym.line_end,
                category=cat,
                incoming_reference_count=0,
                applicable_exclusions=[],
                confidence=conf,
                evidence_id=sym.evidence_id,
                explanation=(
                    f"Private/internal {sym.kind.value} '{sym.qualified_name or sym.name}' has 0 observed static "
                    f"references across analyzed files. Review manually before removing."
                ),
                known_limitations=lims,
            )
        )

    candidates.sort(key=lambda c: (c.file_path, c.line_start, c.symbol_name))
    return candidates
