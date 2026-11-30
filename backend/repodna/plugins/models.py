"""Typed Pydantic schemas and resource bounds for RepoDNA Declarative Plugin SDK.

Security invariant:
- Declarative plugins contain ZERO executable code (no Python imports, no eval/exec, no shell).
- Strict resource bounds cap manifest bytes, rule counts, regex length, match counts, and runtime.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

PLUGIN_SCHEMA_VERSION = "1.0"
MAX_MANIFEST_BYTES = 262_144  # 256 KB
MAX_RULES_PER_PACK = 50
MAX_REGEX_LEN = 160
MAX_FINDINGS_PER_RULE = 200
MAX_EVAL_TIME_MS = 5_000
MAX_YAML_DEPTH = 12


class PluginTrustLevel(StrEnum):
    """Explicit trust model separation."""

    DECLARATIVE_ZERO_EXECUTION = "declarative_zero_execution"
    # Note: In-process executable Python plugins are NOT auto-loaded in v0.12.0.


class PluginRuleKind(StrEnum):
    """Explicit allowlist of supported declarative rule predicates."""

    COMPLEXITY_THRESHOLD = "complexity_threshold"
    PROHIBITED_AST_CONSTRUCT = "prohibited_ast_construct"
    NAMING_CONVENTION = "naming_convention"
    PROHIBITED_DEPENDENCY_DIRECTION = "prohibited_dependency_direction"
    FORBIDDEN_IMPORT = "forbidden_import"
    REQUIRED_BOUNDARY = "required_boundary"
    SYMBOL_VISIBILITY = "symbol_visibility"
    TEST_RELATIONSHIP = "test_relationship"


class PluginValidationError(ValueError):
    """Raised when a declarative plugin manifest violates schema, safety, or ReDoS guards."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DeclarativeRule(BaseModel):
    """Single bounded declarative rule inside a plugin manifest."""

    rule_id: str = Field(..., min_length=3, max_length=64, pattern=r"^[A-Z][A-Z0-9_-]{2,63}$")
    kind: PluginRuleKind
    title: str = Field(..., min_length=3, max_length=160)
    severity: str = Field(default="warning", pattern=r"^(critical|warning|info)$")
    languages: list[str] = Field(default_factory=list)
    enabled: bool = True
    params: dict[str, Any] = Field(default_factory=dict)
    remediation: str = ""


class DeclarativePluginManifest(BaseModel):
    """Versioned, zero-execution declarative rule pack manifest."""

    plugin_id: str = Field(..., min_length=3, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]{2,79}$")
    plugin_version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    schema_version: str = Field(default=PLUGIN_SCHEMA_VERSION)
    compatible_repodna_versions: str = Field(default=">=0.12.0,<1.0.0")
    description: str = Field(..., min_length=4, max_length=500)
    author: str = Field(default="Community", max_length=120)
    license: str = Field(default="MIT", max_length=64)
    trust_level: PluginTrustLevel = PluginTrustLevel.DECLARATIVE_ZERO_EXECUTION
    capabilities: list[str] = Field(default_factory=lambda: ["declarative_rules"])
    supported_languages: list[str] = Field(default_factory=list)
    rules: list[DeclarativeRule] = Field(default_factory=list, max_length=MAX_RULES_PER_PACK)


class PluginFinding(BaseModel):
    """Deterministic finding emitted by a declarative plugin rule."""

    finding_id: str
    plugin_id: str
    plugin_version: str
    rule_id: str
    kind: PluginRuleKind
    severity: str
    file_path: str
    line_start: int = 1
    line_end: int = 1
    symbol_name: str | None = None
    message: str
    remediation: str = ""
    evidence_id: str | None = None


class PluginEvaluationResult(BaseModel):
    """Bounded result of evaluating one or more declarative rule packs."""

    schema_version: str = PLUGIN_SCHEMA_VERSION
    plugins_evaluated: list[str] = Field(default_factory=list)
    plugins_fingerprint: str = ""
    findings: list[PluginFinding] = Field(default_factory=list)
    truncated_rules: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    trust_notice: str = (
        "Declarative plugins executed strictly via zero-execution AST/metric predicates. "
        "No plugin Python code or shell commands were imported or executed."
    )
