"""Safe, zero-execution Declarative Plugin SDK for RepoDNA v0.12.0."""

from __future__ import annotations

from repodna.plugins.evaluator import evaluate_declarative_plugins
from repodna.plugins.models import (
    MAX_EVAL_TIME_MS,
    MAX_FINDINGS_PER_RULE,
    MAX_MANIFEST_BYTES,
    MAX_REGEX_LEN,
    MAX_RULES_PER_PACK,
    DeclarativePluginManifest,
    DeclarativeRule,
    PluginEvaluationResult,
    PluginFinding,
    PluginRuleKind,
    PluginTrustLevel,
    PluginValidationError,
)
from repodna.plugins.validator import (
    compute_plugins_fingerprint,
    discover_local_plugin_manifests,
    export_plugin_json_schema,
    load_and_validate_plugin_manifest,
    validate_safe_regex,
)

__all__ = [
    "DeclarativePluginManifest",
    "DeclarativeRule",
    "MAX_EVAL_TIME_MS",
    "MAX_FINDINGS_PER_RULE",
    "MAX_MANIFEST_BYTES",
    "MAX_REGEX_LEN",
    "MAX_RULES_PER_PACK",
    "PluginEvaluationResult",
    "PluginFinding",
    "PluginRuleKind",
    "PluginTrustLevel",
    "PluginValidationError",
    "compute_plugins_fingerprint",
    "discover_local_plugin_manifests",
    "evaluate_declarative_plugins",
    "export_plugin_json_schema",
    "load_and_validate_plugin_manifest",
    "validate_safe_regex",
]
