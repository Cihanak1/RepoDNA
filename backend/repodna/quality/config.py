"""Safe declarative `.repodna/quality.yml` loader with strict schema validation and fingerprinting."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from repodna.quality.models import QualityConfig, QualityRuleThresholdConfig
from repodna.schemas.models import SeverityLevel
from repodna.security.validators import SecurityValidationError, is_safe_subpath

_MAX_QUALITY_CONFIG_BYTES = 256 * 1024

KNOWN_QUALITY_RULES: dict[str, dict[str, object]] = {
    "QUAL-001": {
        "name": "Excessive Cyclomatic Complexity",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 15,
    },
    "QUAL-002": {
        "name": "Deep Control-Flow Nesting",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 4,
    },
    "QUAL-003": {
        "name": "Oversized Function or Method",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 80,
    },
    "QUAL-004": {
        "name": "Excessive Parameter Count",
        "version": "1.0.0",
        "default_severity": SeverityLevel.INFO,
        "default_threshold": 6,
    },
    "QUAL-005": {
        "name": "Structural Duplicate Code Group",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 50,
    },
    "QUAL-006": {
        "name": "Conservative Unused Code Candidate",
        "version": "1.0.0",
        "default_severity": SeverityLevel.INFO,
        "default_threshold": 0,
    },
    "QUAL-007": {
        "name": "High Coupling Module Hotspot",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 8,
    },
    "QUAL-008": {
        "name": "Static Test Mapping Gap",
        "version": "1.0.0",
        "default_severity": SeverityLevel.INFO,
        "default_threshold": 0,
    },
    "QUAL-009": {
        "name": "Bounded Security Signal Candidate",
        "version": "1.0.0",
        "default_severity": SeverityLevel.WARNING,
        "default_threshold": 0,
    },
    "QUAL-010": {
        "name": "Unsupported or Syntax-Error Analysis Region",
        "version": "1.0.0",
        "default_severity": SeverityLevel.INFO,
        "default_threshold": 0,
    },
}


def find_quality_config_file(root_path: Path) -> Path | None:
    """Locate `.repodna/quality.yml` or `.repodna/quality.yaml` strictly inside `root_path`."""
    resolved_root = root_path.resolve()
    for rel in (".repodna/quality.yml", ".repodna/quality.yaml"):
        cand = resolved_root / rel
        if cand.exists() and cand.is_file() and not cand.is_symlink():
            if is_safe_subpath(resolved_root, cand):
                return cand
    return None


def load_quality_config(root_path: Path | None = None) -> tuple[QualityConfig, str]:
    """
    Load and strictly validate `.repodna/quality.yml` if present, or return defaults.
    Rejects unknown rules, oversized configs, symlinks escaping repo root, and unsafe YAML tags.
    Returns `(config, deterministic_ruleset_fingerprint)`.
    """
    cfg = QualityConfig()
    if root_path is not None:
        cfg_file = find_quality_config_file(root_path)
        if cfg_file is not None:
            st = cfg_file.stat(follow_symlinks=False)
            if st.st_size > _MAX_QUALITY_CONFIG_BYTES:
                raise SecurityValidationError(
                    "QUALITY_CONFIG_TOO_LARGE",
                    f"Quality configuration '{cfg_file.name}' exceeds 256 KB limit.",
                )
            raw_text = cfg_file.read_text(encoding="utf-8", errors="replace")
            try:
                from repodna.security.safe_yaml import safe_load_bounded_yaml

                parsed = safe_load_bounded_yaml(raw_text, max_bytes=_MAX_QUALITY_CONFIG_BYTES, max_aliases=0)
            except SecurityValidationError:
                raise
            except yaml.YAMLError as exc:
                raise SecurityValidationError(
                    "INVALID_QUALITY_CONFIG_YAML",
                    f"Malformed YAML in '{cfg_file.name}': {exc}",
                ) from exc

            if parsed is None:
                parsed = {}
            if not isinstance(parsed, dict):
                raise SecurityValidationError(
                    "INVALID_QUALITY_CONFIG_SCHEMA",
                    "Quality config root must be a YAML mapping.",
                )

            try:
                cfg = QualityConfig.model_validate(parsed)
            except ValidationError as exc:
                raise SecurityValidationError(
                    "INVALID_QUALITY_CONFIG_SCHEMA",
                    f"Quality config schema validation failed: {exc.errors()[0]['msg']}",
                ) from exc

            unknown_rules = sorted(set(cfg.rules.keys()) - set(KNOWN_QUALITY_RULES.keys()))
            if unknown_rules:
                raise SecurityValidationError(
                    "UNKNOWN_QUALITY_RULE",
                    f"Unknown quality rule ID(s) in .repodna/quality.yml: {', '.join(unknown_rules)}",
                )

    return cfg, compute_ruleset_fingerprint(cfg)


def compute_ruleset_fingerprint(cfg: QualityConfig) -> str:
    """Compute deterministic fingerprint incorporating every rule version and active threshold."""
    payload = {
        "rule_versions": {rid: meta["version"] for rid, meta in sorted(KNOWN_QUALITY_RULES.items())},
        "config": cfg.model_dump(mode="json"),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return f"qr_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"


def get_rule_config(cfg: QualityConfig, rule_id: str) -> QualityRuleThresholdConfig:
    return cfg.rules.get(rule_id, QualityRuleThresholdConfig())
