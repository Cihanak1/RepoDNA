"""Standards-compliant deterministic SARIF 2.1.0 & JSON quality report exporter."""

from __future__ import annotations

import json
from typing import Any

from repodna import __version__
from repodna.quality.config import KNOWN_QUALITY_RULES
from repodna.quality.models import FindingStatus, QualityReport
from repodna.quality.security_signals import redact_secrets_in_text
from repodna.schemas.models import SeverityLevel

_SARIF_SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"

_SEV_TO_SARIF_LEVEL: dict[SeverityLevel, str] = {
    SeverityLevel.CRITICAL: "error",
    SeverityLevel.WARNING: "warning",
    SeverityLevel.INFO: "note",
}


def export_quality_to_sarif(report: QualityReport) -> dict[str, Any]:
    """
    Build a deterministic SARIF 2.1.0 log object with rule metadata, valid relative POSIX
    artifact URIs, stable fingerprints, and secret-redacted messages.
    """
    rules_payload: list[dict[str, Any]] = []
    for rid, meta in sorted(KNOWN_QUALITY_RULES.items()):
        rules_payload.append(
            {
                "id": rid,
                "name": str(meta["name"]).replace(" ", ""),
                "shortDescription": {"text": str(meta["name"])},
                "properties": {
                    "ruleVersion": str(meta["version"]),
                    "defaultThreshold": meta["default_threshold"],
                },
            }
        )

    results_payload: list[dict[str, Any]] = []
    for f in report.findings:
        if f.status == FindingStatus.SUPPRESSED:
            continue
        rel_uri = f.file_path.replace("\\", "/").lstrip("/")
        results_payload.append(
            {
                "ruleId": f.rule_id,
                "level": _SEV_TO_SARIF_LEVEL.get(f.severity, "note"),
                "message": {"text": redact_secrets_in_text(f.explanation)},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": rel_uri},
                            "region": {
                                "startLine": max(1, f.line_start),
                                "endLine": max(max(1, f.line_start), f.line_end),
                            },
                        }
                    }
                ],
                "partialFingerprints": {
                    "repodnaFindingId/v1": f.finding_id,
                },
                "properties": {
                    "category": f.category.value,
                    "confidence": f.confidence.value,
                    "language": f.language,
                    "coverageStatus": f.coverage_status,
                },
            }
        )

    return {
        "$schema": _SARIF_SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "RepoDNA Deep Code Intelligence",
                        "version": __version__,
                        "informationUri": "https://github.com/Cihanak1/RepoDNA",
                        "rules": rules_payload,
                    }
                },
                "results": results_payload,
                "properties": {
                    "rulesetFingerprint": report.ruleset_fingerprint,
                    "snapshotIdentity": report.snapshot_identity,
                },
            }
        ],
    }


def export_quality_to_json(report: QualityReport, *, deterministic: bool = True) -> str:
    """Serialize QualityReport to JSON; when deterministic=True, strip volatile timestamps/durations."""
    data = report.model_dump(mode="json")
    if deterministic:
        data["generated_at"] = "1970-01-01T00:00:00Z"
        data["duration_ms"] = 0
        data["cache_hit"] = False
        data["phase_durations_ms"] = {}
        data["analysis_id"] = "deterministic"
    return json.dumps(data, indent=2, sort_keys=True)
