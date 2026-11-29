"""CLI subcommands for RepoDNA v0.11.0 AI Agent Intelligence (`repodna agent ...`).

All commands delegate to the shared AgentIntelligenceService.
Machine-readable stdout stays strictly clean; file outputs never overwrite existing files
unless `--overwrite` is explicitly supplied by the user.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from repodna.agent.models import (
    ChangeIntent,
    ChangeOperationType,
    RepositoryMapMode,
)
from repodna.agent.service import AgentIntelligenceService
from repodna.agent.telemetry import get_agent_telemetry


def register_agent_subcommands(subparsers: Any) -> None:
    """Registers `repodna agent <subcommand>` parsers."""
    agent_p = subparsers.add_parser(
        "agent",
        help="AI Agent Intelligence commands (context, map, preflight, inspect-patch, postflight, verify-evidence, diagnostics).",
    )
    agent_sub = agent_p.add_subparsers(dest="agent_command", required=True)

    # repodna agent context TARGET --task "..." --budget 2048
    ctx_p = agent_sub.add_parser("context", help="Compile a token-budgeted task-conditioned context pack.")
    ctx_p.add_argument("target", nargs="?", default=".")
    ctx_p.add_argument("--task", required=True, help="Natural-language developer task (EN/TR).")
    ctx_p.add_argument("--budget", type=int, default=2048, help="Token budget (64..65536).")
    ctx_p.add_argument("--model", default="generic", help="Target model name for tokenizer disclosure.")
    ctx_p.add_argument("--tokenizer", default="auto", choices=["auto", "heuristic", "cl100k_base", "o200k_base"])
    ctx_p.add_argument("--profile", default="balanced")
    ctx_p.add_argument("--offset", type=int, default=0)
    ctx_p.add_argument("--format", choices=["json", "markdown"], default="json")
    ctx_p.add_argument("--output", default=None, help="Explicit output file path.")
    ctx_p.add_argument("--overwrite", action="store_true", default=False, help="Allow overwriting existing --output file.")
    ctx_p.add_argument("--include-quality", action="store_true", default=False)
    ctx_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent map TARGET
    map_p = agent_sub.add_parser("map", help="Compile a token-aware, evidence-backed repository map.")
    map_p.add_argument("target", nargs="?", default=".")
    map_p.add_argument(
        "--mode",
        choices=[m.value for m in RepositoryMapMode],
        default="overview",
    )
    map_p.add_argument("--task", default=None)
    map_p.add_argument("--symbol", default=None)
    map_p.add_argument("--budget", type=int, default=2048)
    map_p.add_argument("--max-modules", type=int, default=25)
    map_p.add_argument("--format", choices=["json", "markdown"], default="json")
    map_p.add_argument("--output", default=None)
    map_p.add_argument("--overwrite", action="store_true", default=False)
    map_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent preflight TARGET
    pre_p = agent_sub.add_parser("preflight", help="Run read-only pre-edit change preflight analysis.")
    pre_p.add_argument("target", nargs="?", default=".")
    pre_p.add_argument("--files", nargs="*", default=[], help="Intended file paths to modify.")
    pre_p.add_argument("--symbols", nargs="*", default=[], help="Intended symbol names or IDs.")
    pre_p.add_argument(
        "--operation",
        choices=[o.value for o in ChangeOperationType],
        default="modify",
    )
    pre_p.add_argument(
        "--proposed-edge",
        action="append",
        default=[],
        help="Proposed new dependency edge as 'source->target' (evaluated hypothetically).",
    )
    pre_p.add_argument("--format", choices=["json"], default="json")
    pre_p.add_argument("--output", default=None)
    pre_p.add_argument("--overwrite", action="store_true", default=False)
    pre_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent inspect-patch TARGET PATCH_FILE
    pat_p = agent_sub.add_parser("inspect-patch", help="Bounded read-only unified diff inspection.")
    pat_p.add_argument("target", nargs="?", default=".")
    pat_p.add_argument("patch_file", help="Path to unified diff file.")
    pat_p.add_argument("--format", choices=["json"], default="json")
    pat_p.add_argument("--output", default=None)
    pat_p.add_argument("--overwrite", action="store_true", default=False)
    pat_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent postflight TARGET
    post_p = agent_sub.add_parser("postflight", help="Run static postflight verification (does not execute tests).")
    post_p.add_argument("target", nargs="?", default=".")
    post_p.add_argument("--files", nargs="*", default=[], help="Intended files for intent-vs-actual scope check.")
    post_p.add_argument("--format", choices=["json"], default="json")
    post_p.add_argument("--output", default=None)
    post_p.add_argument("--overwrite", action="store_true", default=False)
    post_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent verify-evidence TARGET EVIDENCE_ID
    ev_p = agent_sub.add_parser("verify-evidence", help="Verify an evidence ID against current repository snapshot.")
    ev_p.add_argument("target", nargs="?", default=".")
    ev_p.add_argument("evidence_id", help="Evidence ID to verify.")
    ev_p.add_argument("--snapshot-id", default=None)
    ev_p.add_argument("--format", choices=["json"], default="json")
    ev_p.add_argument("--no-cache", action="store_true", default=False)

    # repodna agent diagnostics
    diag_p = agent_sub.add_parser("diagnostics", help="Show local-first agent context diagnostics.")
    diag_p.add_argument("--format", choices=["json"], default="json")

    # repodna agent capabilities
    cap_p = agent_sub.add_parser("capabilities", help="Show agent intelligence capabilities and resource limits.")
    cap_p.add_argument("--format", choices=["json"], default="json")


def _emit_output(text: str, output_path: str | None, overwrite: bool) -> int:
    if output_path:
        dest = Path(output_path).resolve()
        if dest.exists() and not overwrite:
            sys.stderr.write(
                f"Refusing to overwrite existing file '{dest}'. Pass --overwrite to replace it explicitly.\n"
            )
            return 2
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        return 0
    sys.stdout.write(text + "\n")
    return 0


def handle_agent_command(args: argparse.Namespace) -> int:
    """Executes `repodna agent <subcommand>` and returns exit code."""
    sub = args.agent_command

    if sub == "diagnostics":
        summary = get_agent_telemetry().summary()
        return _emit_output(summary.model_dump_json(indent=2), None, False)

    if sub == "capabilities":
        caps = AgentIntelligenceService.get_capabilities()
        return _emit_output(caps.model_dump_json(indent=2), None, False)

    use_cache = not bool(getattr(args, "no_cache", False))
    include_quality = bool(getattr(args, "include_quality", False))
    svc = AgentIntelligenceService.from_target(
        args.target,
        include_quality=include_quality,
        use_cache=use_cache,
    )

    if sub == "context":
        pack = svc.build_task_context(
            task_text=args.task,
            token_budget=args.budget,
            target_model=args.model,
            tokenizer_pref=args.tokenizer,
            profile=args.profile,
            offset=args.offset,
        )
        out_text = pack.rendered_markdown if args.format == "markdown" else pack.model_dump_json(indent=2)
        return _emit_output(out_text, args.output, args.overwrite)

    if sub == "map":
        rmap = svc.compile_repository_map(
            mode=RepositoryMapMode(args.mode),
            task_text=args.task,
            focus_symbol=args.symbol,
            token_budget=args.budget,
            max_modules=args.max_modules,
        )
        if args.format == "markdown":
            lines = [
                f"# Repository Map [{rmap.mode.value}] — {rmap.freshness.repository}",
                f"Snapshot: `{rmap.freshness.snapshot_id}` | Languages: {', '.join(rmap.supported_languages) or 'None'}",
                f"Budget: {rmap.budget.counted_tokens}/{rmap.budget.requested_budget} ({rmap.budget.exact_or_estimated.value}, {rmap.budget.tokenizer_name})",
                "",
            ]
            for mod in rmap.modules:
                lines.append(f"## `{mod.file_id}` ({mod.language}, {mod.lines_code} LOC, Fan-In: {mod.fan_in})")
                for sym in mod.exported_symbols:
                    lines.append(f"- `{sym.signature}` (L{sym.line_start}-{sym.line_end})")
                lines.append("")
            out_text = "\n".join(lines)
        else:
            out_text = rmap.model_dump_json(indent=2)
        return _emit_output(out_text, args.output, args.overwrite)

    if sub == "preflight":
        edges: list[tuple[str, str]] = []
        for raw_edge in args.proposed_edge:
            if "->" in raw_edge:
                a, b = raw_edge.split("->", 1)
                edges.append((a.strip(), b.strip()))
        intent = ChangeIntent(
            intended_files=list(args.files),
            intended_symbols=list(args.symbols),
            operation_type=ChangeOperationType(args.operation),
            proposed_dependency_edges=edges,
        )
        plan = svc.evaluate_preflight(intent)
        return _emit_output(plan.model_dump_json(indent=2), args.output, args.overwrite)

    if sub == "inspect-patch":
        patch_path = Path(args.patch_file).resolve()
        if not patch_path.exists() or not patch_path.is_file():
            sys.stderr.write(f"Patch file not found: '{patch_path}'\n")
            return 2
        patch_text = patch_path.read_text(encoding="utf-8", errors="replace")
        report = svc.inspect_patch(patch_text)
        return _emit_output(report.model_dump_json(indent=2), args.output, args.overwrite)

    if sub == "postflight":
        post_intent = ChangeIntent(intended_files=list(args.files)) if args.files else None
        res = svc.evaluate_postflight(change_intent=post_intent)
        return _emit_output(res.model_dump_json(indent=2), args.output, args.overwrite)

    if sub == "verify-evidence":
        ev_res = svc.verify_evidence(
            evidence_id=args.evidence_id,
            expected_snapshot_id=args.snapshot_id,
        )
        return _emit_output(ev_res.model_dump_json(indent=2), None, False)

    return 1
