"""RepoDNA v0.10.0 Deep Code Intelligence package."""

from repodna.quality.complexity import analyze_file_complexity
from repodna.quality.config import (
    KNOWN_QUALITY_RULES,
    compute_ruleset_fingerprint,
    find_quality_config_file,
    load_quality_config,
)
from repodna.quality.debt import compute_technical_debt
from repodna.quality.duplicates import detect_duplicates
from repodna.quality.engine import QualityIntelligenceEngine
from repodna.quality.impact import compute_symbol_impact
from repodna.quality.models import (
    QUALITY_ENGINE_VERSION,
    QUALITY_SCHEMA_VERSION,
    CloneGroup,
    CloneLocation,
    CloneType,
    ComplexityContributor,
    DuplicateAnalysisSummary,
    FindingCategory,
    FindingStatus,
    QualityConfidence,
    QualityConfig,
    QualityFinding,
    QualityReport,
    SecuritySignal,
    SecuritySignalCategory,
    SymbolComplexityMetric,
    SymbolImpactChangeKind,
    SymbolImpactItem,
    SymbolImpactReport,
    TechnicalDebtItem,
    TechnicalDebtSummary,
    TestMappingEntry,
    TestMappingSummary,
    TestRelationshipKind,
    UnusedCandidateCategory,
    UnusedCodeCandidate,
)
from repodna.quality.rules import evaluate_quality_rules
from repodna.quality.sarif import export_quality_to_json, export_quality_to_sarif
from repodna.quality.security_signals import analyze_file_security_signals, redact_secrets_in_text
from repodna.quality.test_mapping import build_static_test_mapping
from repodna.quality.unused import analyze_unused_candidates

__all__ = [
    "KNOWN_QUALITY_RULES",
    "QUALITY_ENGINE_VERSION",
    "QUALITY_SCHEMA_VERSION",
    "CloneGroup",
    "CloneLocation",
    "CloneType",
    "ComplexityContributor",
    "DuplicateAnalysisSummary",
    "FindingCategory",
    "FindingStatus",
    "QualityConfidence",
    "QualityConfig",
    "QualityFinding",
    "QualityIntelligenceEngine",
    "QualityReport",
    "SecuritySignal",
    "SecuritySignalCategory",
    "SymbolComplexityMetric",
    "SymbolImpactChangeKind",
    "SymbolImpactItem",
    "SymbolImpactReport",
    "TechnicalDebtItem",
    "TechnicalDebtSummary",
    "TestMappingEntry",
    "TestMappingSummary",
    "TestRelationshipKind",
    "UnusedCandidateCategory",
    "UnusedCodeCandidate",
    "analyze_file_complexity",
    "analyze_file_security_signals",
    "analyze_unused_candidates",
    "build_static_test_mapping",
    "compute_ruleset_fingerprint",
    "compute_symbol_impact",
    "compute_technical_debt",
    "detect_duplicates",
    "evaluate_quality_rules",
    "export_quality_to_json",
    "export_quality_to_sarif",
    "find_quality_config_file",
    "load_quality_config",
    "redact_secrets_in_text",
]
