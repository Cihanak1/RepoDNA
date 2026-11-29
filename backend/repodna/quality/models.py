"""Unified typed Pydantic v2 domain models for RepoDNA v0.10.0 Deep Code Intelligence."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from repodna.parsers.capabilities import CapabilityLevel
from repodna.schemas.models import SeverityLevel

QUALITY_ENGINE_VERSION = "0.10.0"
QUALITY_SCHEMA_VERSION = 1


class QualityConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class FindingStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    SUPPRESSED = "SUPPRESSED"
    UNKNOWN = "UNKNOWN"


class FindingCategory(StrEnum):
    COMPLEXITY = "complexity"
    DUPLICATION = "duplication"
    UNUSED_CODE = "unused_code"
    TEST_GAP = "test_gap"
    SECURITY_SIGNAL = "security_signal"
    COUPLING = "coupling"
    COVERAGE = "coverage"


class ComplexityContributor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    construct_kind: str
    line: int = Field(ge=1)
    cyclomatic_delta: int = Field(ge=0, default=1)
    nesting_depth: int = Field(ge=0, default=0)
    nesting_weighted_delta: int = Field(ge=0, default=0)


class SymbolComplexityMetric(BaseModel):
    """Explainable function/method complexity metric. Uses None (never fake 0) when unsupported."""

    model_config = ConfigDict(extra="forbid")

    symbol_id: str
    symbol_name: str
    qualified_name: str | None = None
    file_path: str
    language: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    cyclomatic_complexity: int | None = Field(default=None, ge=1)
    nesting_weighted_complexity: int | None = Field(
        default=None,
        ge=0,
        description="RepoDNA explainable nesting/branch metric (distinct from Sonar Cognitive Complexity).",
    )
    max_nesting_depth: int | None = Field(default=None, ge=0)
    logical_sloc: int | None = Field(default=None, ge=0)
    function_length: int = Field(ge=1)
    parameter_count: int | None = Field(default=None, ge=0)
    branch_count: int | None = Field(default=None, ge=0)
    return_count: int | None = Field(default=None, ge=0)
    methodology: str = "mccabe_cyclomatic_v1+repodna_nesting_weighted_v1"
    capability: CapabilityLevel = CapabilityLevel.SUPPORTED
    has_syntax_error: bool = False
    contributors: list[ComplexityContributor] = Field(default_factory=list)
    evidence_id: str | None = None


class CloneType(StrEnum):
    TYPE_1 = "type_1_exact"
    TYPE_2 = "type_2_normalized"


class CloneLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    token_start: int = Field(ge=0)
    token_count: int = Field(ge=1)
    language: str
    evidence_id: str | None = None


class CloneGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clone_group_id: str
    clone_type: CloneType
    language: str
    occurrence_count: int = Field(ge=2)
    token_count: int = Field(ge=1)
    normalized_fingerprint: str
    confidence: QualityConfidence = QualityConfidence.HIGH
    locations: list[CloneLocation] = Field(default_factory=list)
    exclusion_reason: str | None = None
    explanation: str = ""


class DuplicateAnalysisSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_clone_groups: int = 0
    total_duplicated_locations: int = 0
    total_duplicated_tokens: int = 0
    min_tokens_threshold: int = 50
    incomplete_coverage: bool = False
    incomplete_reason: str | None = None
    groups: list[CloneGroup] = Field(default_factory=list)


class UnusedCandidateCategory(StrEnum):
    UNREFERENCED_PRIVATE_FUNCTION = "unreferenced_private_function"
    UNREFERENCED_PRIVATE_METHOD = "unreferenced_private_method"
    UNUSED_LOCAL_IMPORT = "unused_local_import"
    UNREFERENCED_INTERNAL_SYMBOL = "unreferenced_internal_symbol"
    UNREACHABLE_STATEMENT = "unreachable_statement"


class UnusedCodeCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    symbol_id: str | None = None
    symbol_name: str
    qualified_name: str | None = None
    file_path: str
    language: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    category: UnusedCandidateCategory
    incoming_reference_count: int = Field(ge=0, default=0)
    applicable_exclusions: list[str] = Field(default_factory=list)
    analysis_scope: str = "repository_static_ast"
    confidence: QualityConfidence = QualityConfidence.MEDIUM
    evidence_id: str | None = None
    explanation: str
    known_limitations: list[str] = Field(default_factory=list)


class TestRelationshipKind(StrEnum):
    __test__ = False

    DIRECT_STATIC_REFERENCE = "direct_static_reference"
    INDIRECT_STATIC_REFERENCE = "indirect_static_reference"
    NAMING_CANDIDATE = "naming_candidate"
    NO_OBSERVED_RELATIONSHIP = "no_observed_relationship"
    UNKNOWN_UNSUPPORTED = "unknown_unsupported"


class TestMappingEntry(BaseModel):
    __test__ = False

    model_config = ConfigDict(extra="forbid")

    production_file: str
    production_symbol_id: str | None = None
    production_symbol_name: str | None = None
    language: str
    relationship_kind: TestRelationshipKind
    mapped_test_files: list[str] = Field(default_factory=list)
    mapped_test_symbols: list[str] = Field(default_factory=list)
    ecosystems_detected: list[str] = Field(default_factory=list)
    confidence: QualityConfidence = QualityConfidence.MEDIUM
    explanation: str = ""


class TestMappingSummary(BaseModel):
    __test__ = False

    model_config = ConfigDict(extra="forbid")

    methodology: str = "static_test_relationship_mapping_v1"
    disclosure: str = (
        "Static test mapping identifies AST/naming relationships between test files and production code. "
        "It does NOT measure runtime code coverage."
    )
    total_test_files: int = 0
    total_production_files: int = 0
    direct_mapped_count: int = 0
    indirect_mapped_count: int = 0
    naming_candidate_count: int = 0
    no_observed_relationship_count: int = 0
    unknown_unsupported_count: int = 0
    ecosystems_detected: list[str] = Field(default_factory=list)
    entries: list[TestMappingEntry] = Field(default_factory=list)


class SecuritySignalCategory(StrEnum):
    DYNAMIC_EXECUTION = "risky_dynamic_execution"
    UNSAFE_DESERIALIZATION = "unsafe_deserialization_candidate"
    WEAK_CRYPTO = "weak_crypto_primitive_candidate"
    UNSAFE_COMMAND_EXEC = "unsafe_command_execution_pattern"
    HARDCODED_CREDENTIAL = "hardcoded_credential_indicator"


class SecuritySignal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal_id: str
    rule_id: str
    category: SecuritySignalCategory
    severity: SeverityLevel
    confidence: QualityConfidence
    language: str
    file_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    symbol_name: str | None = None
    cwe_id: str | None = None
    evidence_id: str | None = None
    redacted_snippet: str | None = None
    explanation: str
    limitations: str = (
        "Structural AST signal only; no interprocedural dataflow or taint analysis was performed. "
        "Presence of an API call does not prove exploitability."
    )


class QualityFinding(BaseModel):
    """Unified, evidence-backed finding across complexity, duplicates, unused code, tests, and security signals."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str
    rule_id: str
    rule_version: str = "1.0.0"
    category: FindingCategory
    severity: SeverityLevel
    confidence: QualityConfidence
    language: str
    symbol_id: str | None = None
    symbol_name: str | None = None
    file_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str
    metric_values: dict[str, Any] = Field(default_factory=dict)
    snapshot_identity: str | None = None
    ruleset_fingerprint: str = ""
    coverage_status: str = "supported"
    suggested_action: str = ""
    status: FindingStatus = FindingStatus.ACTIVE
    suppression_reason: str | None = None

    @classmethod
    def compute_stable_id(
        cls,
        *,
        rule_id: str,
        file_path: str,
        symbol_key: str,
        discriminator: str = "",
    ) -> str:
        """
        Compute a line-movement-resistant deterministic finding ID tied to rule, file, and symbol identity
        (independent of timestamp, analysis_id, or shifted line numbers).
        """
        raw = f"{rule_id}|{file_path}|{symbol_key}|{discriminator}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"qf_{digest}"


class TechnicalDebtItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str
    symbol_name: str | None = None
    language: str
    debt_index: float = Field(ge=0.0)
    contributing_signals: list[str] = Field(default_factory=list)
    finding_ids: list[str] = Field(default_factory=list)
    suggested_action: str = ""


class TechnicalDebtSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    methodology: str = "repodna_explainable_debt_index_v1"
    formula: str = (
        "debt_index = 2.0*complexity_excess + 1.5*duplication_groups + 1.0*unused_candidates "
        "+ 1.5*high_coupling + 1.0*test_gap + 2.5*security_signals + 2.0*contract_violations"
    )
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "complexity_excess": 2.0,
            "duplication_groups": 1.5,
            "unused_candidates": 1.0,
            "high_coupling": 1.5,
            "test_gap": 1.0,
            "security_signals": 2.5,
            "contract_violations": 2.0,
        }
    )
    total_debt_index: float = 0.0
    coverage_pct: float = 0.0
    confidence: QualityConfidence = QualityConfidence.MEDIUM
    limitations: list[str] = Field(
        default_factory=lambda: [
            "Debt index is an explainable weighted signal count, not a time-to-fix hour estimate.",
            "Comparisons require identical ruleset fingerprints and comparable language coverage.",
            "Missing/unsupported regions are excluded rather than counted as zero debt.",
        ]
    )
    hotspots: list[TechnicalDebtItem] = Field(default_factory=list)


class SymbolImpactChangeKind(StrEnum):
    ADDED = "added"
    REMOVED = "removed"
    RENAMED_CANDIDATE = "renamed_candidate"
    SIGNATURE_CHANGED = "signature_changed"
    VISIBILITY_CHANGED = "visibility_changed"
    COMPLEXITY_CHANGED = "complexity_changed"
    QUALITY_REGRESSION = "quality_regression"
    QUALITY_RESOLVED = "quality_resolved"
    UNKNOWN_COVERAGE_LOSS = "unknown_coverage_loss"


class SymbolImpactItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol_name: str
    qualified_name: str | None = None
    file_path: str
    language: str
    change_kind: SymbolImpactChangeKind
    is_potential_breaking: bool = False
    breaking_reason: str | None = None
    verified_impacted_files: list[str] = Field(default_factory=list)
    candidate_impacted_files: list[str] = Field(default_factory=list)
    complexity_before: int | None = None
    complexity_after: int | None = None
    before_evidence_id: str | None = None
    after_evidence_id: str | None = None
    explanation: str = ""


class SymbolImpactReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before_snapshot_identity: str | None = None
    after_snapshot_identity: str | None = None
    total_changes: int = 0
    potential_breaking_count: int = 0
    coverage_loss_detected: bool = False
    items: list[SymbolImpactItem] = Field(default_factory=list)
    summary_text: str = ""


class QualityRuleThresholdConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    severity: SeverityLevel | None = None
    max_cyclomatic: int | None = Field(default=None, ge=1, le=500)
    max_nesting_depth: int | None = Field(default=None, ge=1, le=50)
    max_function_length: int | None = Field(default=None, ge=5, le=5000)
    max_parameters: int | None = Field(default=None, ge=1, le=50)
    min_clone_tokens: int | None = Field(default=None, ge=15, le=1000)


class QualitySuppressionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    file_path: str
    symbol_name: str | None = None
    reason: str = "Suppressed in .repodna/quality.yml"


class QualityConfig(BaseModel):
    """Strict, declarative schema for `.repodna/quality.yml` (zero code execution)."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1"
    exclude_paths: list[str] = Field(default_factory=list)
    rules: dict[str, QualityRuleThresholdConfig] = Field(default_factory=dict)
    suppressions: list[QualitySuppressionEntry] = Field(default_factory=list)


class QualityReport(BaseModel):
    """Top-level Deep Code Intelligence quality report for an analyzed repository snapshot."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = QUALITY_SCHEMA_VERSION
    engine_version: str = QUALITY_ENGINE_VERSION
    analysis_id: str
    repo_name: str
    snapshot_identity: str | None = None
    ruleset_fingerprint: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    cache_hit: bool = False
    duration_ms: int = 0
    supported_files_count: int = 0
    unsupported_files_count: int = 0
    syntax_error_files_count: int = 0
    language_capabilities: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[QualityFinding] = Field(default_factory=list)
    complexity_metrics: list[SymbolComplexityMetric] = Field(default_factory=list)
    duplicates: DuplicateAnalysisSummary = Field(default_factory=DuplicateAnalysisSummary)
    unused_candidates: list[UnusedCodeCandidate] = Field(default_factory=list)
    test_mapping: TestMappingSummary = Field(default_factory=TestMappingSummary)
    security_signals: list[SecuritySignal] = Field(default_factory=list)
    technical_debt: TechnicalDebtSummary = Field(default_factory=TechnicalDebtSummary)
    phase_durations_ms: dict[str, float] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
