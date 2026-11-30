"""CLI subcommands for RepoDNA v0.13.0 Multi-Repository Workspace Intelligence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from repodna.ecosystem.contracts import CLIExitCode
from repodna.workspace.context import compile_workspace_context
from repodna.workspace.federation import get_workspace_orchestrator
from repodna.workspace.impact import compute_workspace_impact
from repodna.workspace.manifest import (
    add_repository_to_manifest,
    load_and_validate_workspace_manifest,
    remove_repository_from_manifest,
    save_workspace_manifest,
)
from repodna.workspace.models import (
    ResolutionStatus,
    WorkspaceManifest,
    WorkspacePolicyVerdict,
    WorkspaceValidationError,
)


def register_workspace_subparser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    ws_parser = subparsers.add_parser(
        "workspace",
        help="Multi-repository workspace intelligence (create, add, remove, inspect, analyze, graph, contracts, impact, context, verify).",
    )
    ws_sub = ws_parser.add_subparsers(dest="workspace_action", required=True)

    p_create = ws_sub.add_parser("create", help="Create a new repodna-workspace.yml manifest.")
    p_create.add_argument("manifest", help="Target manifest path (e.g. repodna-workspace.yml).")
    p_create.add_argument("--id", required=True, dest="workspace_id", help="Unique workspace ID.")
    p_create.add_argument("--name", required=True, help="Human-readable workspace name.")
    p_create.add_argument("--description", default="", help="Optional description.")
    p_create.add_argument("--force", action="store_true", help="Overwrite existing manifest file.")

    p_add = ws_sub.add_parser("add", help="Explicitly add a repository to a workspace manifest.")
    p_add.add_argument("manifest", help="Path to repodna-workspace.yml.")
    p_add.add_argument("--alias", required=True, help="Unique alias for the repository inside this workspace.")
    p_add.add_argument("--path", required=True, dest="repo_path", help="Relative or explicit repository path.")
    p_add.add_argument("--role", default="service", help="Repository role (service, frontend, sdk, library).")
    p_add.add_argument("--contract", action="append", default=[], help="Optional relative path to OpenAPI contract.")

    p_rem = ws_sub.add_parser("remove", help="Remove a repository alias from a workspace manifest.")
    p_rem.add_argument("manifest", help="Path to repodna-workspace.yml.")
    p_rem.add_argument("--alias", required=True, help="Repository alias to remove.")

    for action_name, help_text in (
        ("inspect", "Validate and inspect workspace manifest membership."),
        ("analyze", "Run federated multi-repository analysis."),
        ("contracts", "List discovered API contracts across workspace repositories."),
        ("verify", "Evaluate workspace architecture policies and return standardized CI exit code."),
    ):
        sp = ws_sub.add_parser(action_name, help=help_text)
        sp.add_argument("manifest", help="Path to repodna-workspace.yml.")
        sp.add_argument("--format", choices=["json", "text"], default="text")
        if action_name in ("analyze", "contracts", "verify"):
            sp.add_argument("--no-cache", action="store_true", help="Disable incremental repository artifact reuse.")

    p_graph = ws_sub.add_parser("graph", help="Display cross-repository dependency topology.")
    p_graph.add_argument("manifest", help="Path to repodna-workspace.yml.")
    p_graph.add_argument("--verified-only", action="store_true", help="Filter to VERIFIED cross-repo edges only.")
    p_graph.add_argument("--format", choices=["json", "text"], default="text")

    p_imp = ws_sub.add_parser("impact", help="Trace bounded cross-repository change impact.")
    p_imp.add_argument("manifest", help="Path to repodna-workspace.yml.")
    p_imp.add_argument("--changed", required=True, help="Alias of the changed repository.")
    p_imp.add_argument("--target", action="append", default=[], help="Optional changed symbol/endpoint target.")
    p_imp.add_argument("--format", choices=["json", "text"], default="text")

    p_ctx = ws_sub.add_parser("context", help="Compile global token-budgeted multi-repository agent context.")
    p_ctx.add_argument("manifest", help="Path to repodna-workspace.yml.")
    p_ctx.add_argument("--task", required=True, help="Natural language task prompt.")
    p_ctx.add_argument("--budget", type=int, default=2048, help="Global token budget across all repositories.")
    p_ctx.add_argument("--format", choices=["json", "text"], default="text")


def handle_workspace_command(args: argparse.Namespace) -> int:
    action = args.workspace_action
    try:
        if action == "create":
            manifest = WorkspaceManifest(
                workspace_id=args.workspace_id,
                name=args.name,
                description=args.description,
            )
            saved = save_workspace_manifest(manifest, Path(args.manifest), overwrite=bool(args.force))
            print(f"[OK] Created workspace manifest '{saved}' (workspace_id={manifest.workspace_id}).")
            return int(CLIExitCode.SUCCESS)

        if action == "add":
            updated = add_repository_to_manifest(
                args.manifest,
                alias=args.alias,
                repo_path=args.repo_path,
                role=args.role,
                contracts=list(args.contract or []),
            )
            print(f"[OK] Added repository '{args.alias}' to workspace '{updated.workspace_id}' ({len(updated.repositories)} members).")
            return int(CLIExitCode.SUCCESS)

        if action == "remove":
            updated = remove_repository_from_manifest(args.manifest, alias=args.alias)
            print(f"[OK] Removed repository '{args.alias}' from workspace '{updated.workspace_id}' ({len(updated.repositories)} remaining).")
            return int(CLIExitCode.SUCCESS)

        if action == "inspect":
            manifest = load_and_validate_workspace_manifest(args.manifest)
            if args.format == "json":
                print(manifest.model_dump_json(indent=2))
            else:
                print(f"Workspace: {manifest.name} ({manifest.workspace_id}) | Members: {len(manifest.repositories)}")
                for r in manifest.repositories:
                    print(f"  - {r.alias} ({r.role}) -> {r.path}")
            return int(CLIExitCode.SUCCESS)

        orch = get_workspace_orchestrator()
        use_cache = not bool(getattr(args, "no_cache", False))
        result = orch.analyze_manifest_file(args.manifest, use_incremental_cache=use_cache)

        if action == "analyze":
            if args.format == "json":
                print(result.model_dump_json(indent=2))
            else:
                snap = result.snapshot
                print(
                    f"Workspace '{result.workspace_name}' ({result.workspace_id}) | "
                    f"Consistency: {snap.consistency_status.value} | "
                    f"Available: {snap.available_count}/{len(snap.repositories)} | "
                    f"Edges: {len(result.topology.edges)} | Contracts: {len(result.contracts)} | "
                    f"Policy: {result.policy_report.verdict.value}"
                )
            return int(CLIExitCode.SUCCESS)

        if action == "graph":
            edges = (
                [e for e in result.topology.edges if e.resolution_status == ResolutionStatus.VERIFIED]
                if args.verified_only
                else result.topology.edges
            )
            if args.format == "json":
                payload = result.topology.model_copy(update={"edges": edges})
                print(payload.model_dump_json(indent=2))
            else:
                print(f"Workspace Topology ({result.workspace_id}) — {len(edges)} edge(s):")
                for e in edges:
                    print(f"  - {e.source_alias} -> {e.target_alias or 'external'} [{e.kind.value} / {e.resolution_status.value}]")
            return int(CLIExitCode.SUCCESS)

        if action == "contracts":
            if args.format == "json":
                print(json.dumps([c.model_dump(mode="json") for c in result.contracts], indent=2))
            else:
                print(f"Workspace Contracts ({len(result.contracts)}):")
                for c in result.contracts:
                    print(f"  - [{c.repository_alias}] {c.title} ({c.format}, {c.support_status}) — {len(c.operations)} ops")
            return int(CLIExitCode.SUCCESS)

        if action == "impact":
            imp = compute_workspace_impact(result, changed_alias=args.changed, changed_targets=list(args.target or []))
            if args.format == "json":
                print(imp.model_dump_json(indent=2))
            else:
                print(
                    f"Impact for '{imp.changed_alias}': {len(imp.direct_impacts)} direct, "
                    f"{len(imp.transitive_impacts)} transitive."
                )
                for item in [*imp.direct_impacts, *imp.transitive_impacts]:
                    print(f"  - {item.repository_alias} [{item.impact_level.value}, hop={item.hop_distance}]")
            return int(CLIExitCode.SUCCESS)

        if action == "context":
            pack = compile_workspace_context(result, task=args.task, token_budget=args.budget)
            if args.format == "json":
                print(pack.model_dump_json(indent=2))
            else:
                print(
                    f"Workspace Context ({pack.workspace_id}) | Tokens: {pack.used_tokens}/{pack.token_budget} "
                    f"({pack.tokenizer_mode}) | Blocks: {len(pack.blocks)} (omitted: {pack.omitted_count})"
                )
                for blk in pack.blocks:
                    print(f"  [{blk.repository_alias}] {blk.title} (~{blk.estimated_tokens} tok)")
            return int(CLIExitCode.SUCCESS)

        if action == "verify":
            pol = result.policy_report
            if args.format == "json":
                print(pol.model_dump_json(indent=2))
            else:
                print(f"Workspace Policy Verdict: {pol.verdict.value} ({len(pol.findings)} findings)")
                if pol.incomplete_reason:
                    print(f"  Incomplete: {pol.incomplete_reason}")
            if pol.verdict == WorkspacePolicyVerdict.FAIL:
                return int(CLIExitCode.POLICY_VIOLATION)
            if pol.verdict == WorkspacePolicyVerdict.INCONCLUSIVE:
                return int(CLIExitCode.INCOMPLETE_ANALYSIS)
            return int(CLIExitCode.SUCCESS)

    except WorkspaceValidationError as exc:
        print(f"[ERROR] Workspace validation failed [{exc.code}]: {exc.message}", file=sys.stderr)
        return int(CLIExitCode.INVALID_CONFIG)
    except Exception as exc:
        print(f"[ERROR] Workspace operation failed: {exc}", file=sys.stderr)
        return int(CLIExitCode.INTERNAL_ERROR)

    return int(CLIExitCode.INVALID_CONFIG)
