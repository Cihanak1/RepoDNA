"""CLI subcommands for RepoDNA Declarative Plugin SDK (`repodna plugin ...`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.ecosystem.contracts import CLIExitCode
from repodna.plugins import (
    PluginValidationError,
    compute_plugins_fingerprint,
    discover_local_plugin_manifests,
    evaluate_declarative_plugins,
    export_plugin_json_schema,
    load_and_validate_plugin_manifest,
)
from repodna.quality import QualityIntelligenceEngine
from repodna.schemas.models import ScanRequest, SourceType


def register_plugin_subcommands(subparsers: Any) -> None:
    """Registers `repodna plugin <validate|inspect|list|test|schema>`."""
    p = subparsers.add_parser(
        "plugin",
        help="Validate, inspect, list, test, and export schema for zero-execution declarative rule packs.",
    )
    psub = p.add_subparsers(dest="plugin_command", required=True)

    val_p = psub.add_parser("validate", help="Validate a declarative plugin YAML/JSON manifest.")
    val_p.add_argument("path", help="Path to plugin manifest file.")
    val_p.add_argument("--format", choices=["table", "json"], default="json")

    insp_p = psub.add_parser("inspect", help="Inspect plugin metadata, rules, and cache fingerprint.")
    insp_p.add_argument("path", help="Path to plugin manifest file.")
    insp_p.add_argument("--format", choices=["table", "json"], default="json")

    list_p = psub.add_parser("list", help="List discovered declarative plugin manifests in a repository.")
    list_p.add_argument("target", nargs="?", default=".")
    list_p.add_argument("--format", choices=["table", "json"], default="json")

    test_p = psub.add_parser("test", help="Evaluate a declarative plugin manifest against a repository.")
    test_p.add_argument("path", help="Path to plugin manifest file.")
    test_p.add_argument("--target", default=".", help="Target repository directory.")
    test_p.add_argument("--format", choices=["table", "json"], default="json")
    test_p.add_argument("--fail-on-findings", action="store_true", default=False)

    psub.add_parser("schema", help="Output the JSON Schema for declarative plugin manifests v1.0.")


def handle_plugin_command(args: argparse.Namespace) -> int:
    sub = args.plugin_command

    if sub == "schema":
        sys.stdout.write(json.dumps(export_plugin_json_schema(), indent=2) + "\n")
        return int(CLIExitCode.SUCCESS)

    if sub == "list":
        root = Path(args.target).resolve()
        paths = discover_local_plugin_manifests(root)
        items: list[dict[str, Any]] = []
        for mp in paths:
            try:
                m = load_and_validate_plugin_manifest(mp, repo_root=root)
                items.append(
                    {
                        "path": str(mp.relative_to(root)).replace("\\", "/"),
                        "plugin_id": m.plugin_id,
                        "plugin_version": m.plugin_version,
                        "rules_count": len(m.rules),
                        "valid": True,
                        "fingerprint": compute_plugins_fingerprint([m]),
                    }
                )
            except PluginValidationError as exc:
                items.append(
                    {
                        "path": str(mp.relative_to(root)).replace("\\", "/"),
                        "valid": False,
                        "error_code": exc.code,
                        "error": exc.message,
                    }
                )
        sys.stdout.write(json.dumps({"target": str(root), "plugins": items}, indent=2) + "\n")
        return int(CLIExitCode.SUCCESS)

    if sub in ("validate", "inspect"):
        try:
            manifest = load_and_validate_plugin_manifest(args.path)
        except PluginValidationError as exc:
            sys.stderr.write(f"[{exc.code}] {exc.message}\n")
            return int(CLIExitCode.INVALID_CONFIG)
        out = {
            "valid": True,
            "plugin_id": manifest.plugin_id,
            "plugin_version": manifest.plugin_version,
            "schema_version": manifest.schema_version,
            "trust_level": manifest.trust_level.value,
            "fingerprint": compute_plugins_fingerprint([manifest]),
            "rules_count": len(manifest.rules),
            "manifest": manifest.model_dump(mode="json") if sub == "inspect" else None,
        }
        sys.stdout.write(json.dumps(out, indent=2) + "\n")
        return int(CLIExitCode.SUCCESS)

    if sub == "test":
        try:
            manifest = load_and_validate_plugin_manifest(args.path)
        except PluginValidationError as exc:
            sys.stderr.write(f"[{exc.code}] {exc.message}\n")
            return int(CLIExitCode.INVALID_CONFIG)

        repo_root = Path(args.target).resolve()
        analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo_root)))
        indexer = SymbolIndexer(root_path=repo_root, revision="WORKING_TREE", analysis=analysis, use_cache=True)
        indexer.index_all()
        q_report = QualityIntelligenceEngine().analyze(
            root_path=repo_root, analysis=analysis, indexer=indexer, use_cache=True
        )
        res = evaluate_declarative_plugins([manifest], analysis, indexer=indexer, quality_report=q_report)
        sys.stdout.write(res.model_dump_json(indent=2) + "\n")
        if args.fail_on_findings and res.findings:
            return int(CLIExitCode.POLICY_VIOLATION)
        return int(CLIExitCode.SUCCESS)

    return int(CLIExitCode.INVALID_CONFIG)
