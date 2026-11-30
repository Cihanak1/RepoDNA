"""Standalone CLI scanner, diff engine, context builder, and agent installer for RepoDNA."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from repodna import __version__
from repodna.advisor import (
    AdvisorCategory,
    RefactoringAdvisorEngine,
    RefactoringAdvisorReport,
)
from repodna.benchmarks.engine import BenchmarkEngine
from repodna.brain.indexer import SymbolIndexer
from repodna.brain.models import (
    EvidenceLedgerResponse,
    SearchResponse,
    SymbolQueryResponse,
)
from repodna.brain.retrieval import SmartRetrievalEngine
from repodna.cli.agent_cmd import handle_agent_command, register_agent_subcommands
from repodna.cli.installer import AgentInstaller, run_doctor
from repodna.cli.plugin_cmd import handle_plugin_command, register_plugin_subcommands
from repodna.cli.workspace_cmd import handle_workspace_command, register_workspace_subparser
from repodna.context.builder import AgentContextBuilder
from repodna.contract import (
    ArchitectureContract,
    ContractEvaluator,
    ContractMode,
    find_contract_file,
    init_starter_contract,
    load_contract_file,
)
from repodna.core.analyzer import run_repository_analysis
from repodna.diff.engine import ArchitectureDiffEngine
from repodna.diff.snapshot import SnapshotManager
from repodna.guardian import PRArchitectureGuardian
from repodna.history.cache import HistoricalCache
from repodna.history.diff import EvolutionDiffEngine
from repodna.history.engine import HistoricalSnapshotEngine
from repodna.history.models import (
    HistoricalSnapshot,
)
from repodna.history.timeline import TimelineEngine
from repodna.mcp.server import RepoDNAMCPServer
from repodna.passport import (
    export_passport_to_json,
    export_passport_to_markdown,
    generate_repository_passport,
    validate_passport_file,
)
from repodna.performance.cache import get_performance_cache
from repodna.performance.models import CacheStatsReport
from repodna.reports.exporter import export_analysis_to_html, export_analysis_to_json
from repodna.schemas.models import AnalysisResult, ScanLimits, ScanRequest, SourceType
from repodna.security.validators import SecurityValidationError


def _detect_source_type(target: str) -> SourceType:
    cleaned = target.strip()
    if cleaned.lower() == "demo":
        return SourceType.DEMO
    if cleaned.startswith(("http://", "https://", "git://", "ssh://", "file://")):
        return SourceType.GITHUB
    return SourceType.LOCAL


def _format_search_table(response: SearchResponse) -> str:
    lines = [
        "=" * 76,
        f"RepoDNA Code Search — Query: '{response.query}' (Intent: {response.query_intent})",
        "=" * 76,
        f"Total Matches : {response.total_matches} module(s)",
        f"Keywords      : {', '.join(response.tokens_evaluated)}",
        "-" * 76,
    ]
    if not response.matches:
        lines.append("No matching modules found.")
    for i, m in enumerate(response.matches, 1):
        hub_flag = " [HUB]" if m.is_hub else ""
        cycle_flag = " [IN CYCLE]" if m.in_cycle else ""
        comment_flag = " [COMMENT ONLY]" if m.is_comment_only_match else ""
        lines.append(
            f"{i}. {m.file_id} (Score: {m.score:.1f}, Tier: {m.relevance_tier}){hub_flag}{cycle_flag}{comment_flag}"
        )
        lines.append(
            f"   Language: {m.language} | LOC: {m.lines_code} | Fan-In: {m.fan_in} | Fan-Out: {m.fan_out}"
        )
        if m.match_reasons:
            lines.append(f"   Why: {'; '.join(m.match_reasons)}")
        if m.matched_symbols:
            sym_strs = [f"{s.kind.value} {s.name}:{s.line_start}" for s in m.matched_symbols[:4]]
            lines.append(f"   Symbols: {', '.join(sym_strs)}")
        if m.snippet:
            lines.append(f"   Snippet: {m.snippet.splitlines()[0][:70]}")
        lines.append("-" * 76)
    lines.append(response.summary_text)
    lines.append("=" * 76)
    return "\n".join(lines)


def _format_symbols_table(response: SymbolQueryResponse) -> str:
    lines = [
        "=" * 76,
        f"RepoDNA Symbol Index — {response.total_symbols} symbol(s)",
        "=" * 76,
        f"{'KIND':<10} | {'NAME':<24} | {'LOCATION':<36}",
        "-" * 76,
    ]
    for s in response.symbols:
        loc = f"{s.file_path}:{s.line_start}"
        container = f" ({s.container_name})" if s.container_name else ""
        name_disp = f"{s.name}{container}"[:24]
        lines.append(f"{s.kind.value:<10} | {name_disp:<24} | {loc:<36}")
    lines.append("=" * 76)
    return "\n".join(lines)


def _format_evidence_table(response: EvidenceLedgerResponse) -> str:
    lines = [
        "=" * 76,
        f"RepoDNA Evidence Ledger — {response.total_evidence} Citation(s) ({response.stale_count} Stale)",
        "=" * 76,
        f"{'EVIDENCE ID':<14} | {'TYPE':<20} | {'LOCATION':<36}",
        "-" * 76,
    ]
    for ev in response.evidence_items:
        loc = f"{ev.file_path}:{ev.line_start}-{ev.line_end}"
        stale = " [STALE]" if ev.is_stale else ""
        lines.append(f"{ev.evidence_id:<14} | {ev.evidence_type.value:<20} | {loc:<36}{stale}")
        if ev.confidence_reason:
            lines.append(f"   Reason: {ev.confidence_reason}")
    lines.append("=" * 76)
    return "\n".join(lines)


def _format_historical_snapshot_table(snap: HistoricalSnapshot) -> str:
    lines = [
        "=" * 76,
        f"RepoDNA Historical Architecture Snapshot — {snap.repo_identity}",
        "=" * 76,
        f"Commit SHA   : {snap.commit_sha}",
        f"Committed At : {snap.commit_timestamp} by {snap.commit_author}",
        f"Subject      : {snap.commit_message}",
        f"Health Score : {snap.health.score:.1f} (Grade {snap.health.grade}, Status: {snap.health.status})"
        if snap.health.score is not None
        else "Health Score : N/A",
        f"Architecture : {len(snap.modules)} modules | {len(snap.dependencies)} dependencies | {len(snap.cycles)} cycles",
        f"Coverage     : {snap.total_files} files, {snap.total_lines_code} LOC, {snap.ast_loc_coverage_pct:.1f}% AST coverage",
        f"Languages    : {', '.join(f'{k} ({v.percentage:.1f}%)' for k, v in snap.languages.items()) or 'None'}",
        f"Cache Hit    : {'YES (loaded from disk cache)' if snap.cache_hit else 'NO (cold AST analysis)'}",
        "-" * 76,
        "TOP ARCHITECTURAL MODULES:",
    ]
    for m in sorted(snap.modules, key=lambda x: (x.is_hub, x.lines_code), reverse=True)[:8]:
        hub_flag = " [HUB]" if m.is_hub else ""
        cycle_flag = " [CYCLE]" if m.in_cycle else ""
        lines.append(
            f"  - {m.path:<40} {m.language:<10} {m.lines_code:>5} LOC (In:{m.fan_in} Out:{m.fan_out}){hub_flag}{cycle_flag}"
        )
    if snap.limitations:
        lines.append("-" * 76)
        lines.append("ANALYSIS LIMITATIONS:")
        for lim in snap.limitations[:5]:
            lines.append(f"  ! {lim}")
    lines.append("=" * 76)
    return "\n".join(lines)


def _format_historical_snapshot_markdown(snap: HistoricalSnapshot) -> str:
    lines = [
        f"# Historical Architecture Snapshot: `{snap.commit_sha[:10]}`",
        "",
        f"- **Repository:** {snap.repo_identity}",
        f"- **Commit SHA:** `{snap.commit_sha}`",
        f"- **Committed:** {snap.commit_timestamp} by **{snap.commit_author}**",
        f"- **Subject:** {snap.commit_message}",
        f"- **Health:** **{snap.health.score}** (Grade {snap.health.grade})",
        f"- **AST Coverage:** {snap.ast_loc_coverage_pct:.1f}% ({snap.total_files} files, {snap.total_lines_code:,} LOC)",
        f"- **Cache:** {'Hit' if snap.cache_hit else 'Cold Analysis'}",
        "",
        "## Languages",
        "",
        "| Language | Files | LOC | Percentage |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for lang, lsum in snap.languages.items():
        lines.append(
            f"| {lang} | {lsum.files_count} | {lsum.lines_code:,} | {lsum.percentage:.1f}% |"
        )
    lines.extend(
        [
            "",
            "## Key Modules",
            "",
            "| Module Path | Language | LOC | Fan-In | Fan-Out | Instability | Hub | In Cycle |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for m in sorted(snap.modules, key=lambda x: (x.is_hub, x.lines_code), reverse=True)[:15]:
        hub_str = "Yes" if m.is_hub else "No"
        cyc_str = "Yes" if m.in_cycle else "No"
        lines.append(
            f"| `{m.path}` | {m.language} | {m.lines_code} | {m.fan_in} | {m.fan_out} | {m.instability:.2f} | {hub_str} | {cyc_str} |"
        )
    return "\n".join(lines)


def _format_snapshots_table(cache: HistoricalCache) -> str:
    stats = cache.get_stats()
    lines = [
        "=" * 76,
        f"RepoDNA Historical Snapshots Cache — {stats['total_entries']} Entry(ies) ({stats['total_size_bytes'] / 1024:.1f} KB)",
        "=" * 76,
        f"{'CACHE KEY':<32} | {'COMMIT SHA':<14} | {'TIMESTAMP':<20}",
        "-" * 76,
    ]
    for key in sorted(cache.list_keys()):
        snap = cache.get(key)
        if snap:
            lines.append(
                f"{key[:32]:<32} | {snap.commit_sha[:10]:<14} | {snap.commit_timestamp[:19]:<20}"
            )
        else:
            lines.append(f"{key[:32]:<32} | {'(invalid)':<14} | {'N/A':<20}")
    lines.append("=" * 76)
    return "\n".join(lines)


def _format_summary_table(result: AnalysisResult) -> str:
    hr = result.health_report
    gm = result.graph_metrics
    tr = result.transparency

    if hr.overall_score is not None:
        score_str = (
            f"{hr.overall_score:.1f} / 100 (Grade {hr.grade}, Confidence: {hr.confidence.upper()})"
        )
    elif hr.status == "insufficient_dependency_coverage":
        score_str = f"Not evaluated — Insufficient dependency coverage (Grade {hr.grade}, Confidence: {hr.confidence.upper()})"
    else:
        score_str = f"N/A — Insufficient Data ({hr.grade})"

    lines = [
        "=" * 76,
        f"RepoDNA Architectural Analysis — {result.repo_name}",
        "=" * 76,
        f"Target         : {result.target_display} ({result.source_type.value})",
        f"Duration       : {result.duration_ms} ms",
        f"Files Scanned  : {result.total_files:,} ({result.total_lines_code:,} LOC / {result.total_size_bytes:,} bytes)",
        f"Health Score   : {score_str}",
        f"AST Coverage   : {tr.ast_loc_coverage_pct:.1f}% of LOC ({tr.ast_file_coverage_pct:.1f}% of files) | Confidence: {hr.confidence.upper()}",
        f"Graph Metrics  : {gm.total_nodes} nodes, {gm.total_edges} internal edges, {gm.scc_count} cyclic SCCs, {gm.cycle_count} cycles, avg instability {gm.average_instability:.2f}",
        f"Supported AST  : {', '.join(tr.supported_languages_detected) or 'None'}",
        f"Partial Static : {', '.join(tr.partial_static_languages_detected) or 'None'} ({tr.partial_static_files_count} files / {tr.partial_static_loc_coverage_pct:.1f}% LOC — static using/include scan only, no AST graph)",
        f"Unsupported    : {', '.join(tr.unsupported_languages_detected) or 'None'} ({tr.unsupported_files_count} files / {tr.unsupported_loc_coverage_pct:.1f}% LOC)",
        "-" * 76,
        "Language Distribution:",
    ]
    for lg in result.languages:
        lines.append(
            f"  - {lg.language:<18} | {lg.support_level.value:<14} | {lg.file_count:>4} files | {lg.lines_code:>7,} LOC ({lg.percentage_of_code:>5.1f}%)"
        )

    lines.append("-" * 76)
    if result.cycles:
        lines.append(f"Circular Dependencies ({len(result.cycles)}):")
        for c in result.cycles[:10]:
            lines.append(f"  [{c.id}] ({c.length} hops): {' -> '.join(c.nodes)}")
    else:
        lines.append(f"Circular Dependencies: {hr.cycle_analysis_summary}")

    lines.append("-" * 76)
    if hr.findings:
        lines.append(f"Architecture Health Findings ({len(hr.findings)}):")
        for fn in hr.findings:
            lines.append(
                f"  [{fn.rule_id}] {fn.title} ({fn.severity.value.upper()}, -{fn.score_deduction:.1f} pts)"
            )
            lines.append(f"      Remediation: {fn.remediation}")
    elif hr.status == "insufficient_dependency_coverage":
        lines.append(
            "Architecture Health Findings: 0 triggered in evaluated rules (Dependency-graph rules not evaluated)"
        )
    else:
        lines.append("Architecture Health Findings: 0 (All rules passed)")

    if hr.unverified_rules:
        lines.append(f"Unverified / Not Evaluated Rules ({len(hr.unverified_rules)}):")
        for ur in hr.unverified_rules:
            lines.append(f"  - {ur}")

    lines.append("=" * 76)
    return "\n".join(lines)


def _format_advisor_table(report: RefactoringAdvisorReport) -> str:
    lines = [
        "=" * 78,
        f"RepoDNA Architecture Refactoring Advisor — {report.repo_name}",
        "=" * 78,
        f"Evaluated Modules    : {report.total_modules_analyzed}",
        f"Recommendations      : {report.total_recommendations}",
        f"Critical Cycles      : {report.critical_cycles_detected}",
        f"High Coupling Targets: {report.high_coupling_modules}",
        f"Layer Violations     : {report.layer_boundary_violations}",
        f"Oversized Hubs       : {report.oversized_hubs}",
        "-" * 78,
    ]
    if not report.recommendations:
        lines.append("No actionable architectural refactoring recommendations found.")
        lines.append("Architecture health meets all configured thresholds.")
    for idx, rec in enumerate(report.recommendations, 1):
        lines.append(f"{idx}. [{rec.severity.upper()}] {rec.title}")
        lines.append(f"   Category : {rec.category.value}")
        lines.append(f"   Target(s): {', '.join(rec.target_modules)}")
        lines.append(f"   Impact   : {rec.impact_description}")
        lines.append("   Action Steps:")
        for step in rec.action_steps:
            lines.append(f"     * {step}")
        lines.append(f"   Benefit  : {rec.expected_benefit}")
        lines.append("-" * 78)
    lines.append(report.summary)
    lines.append("=" * 78)
    return "\n".join(lines)


def _format_advisor_markdown(report: RefactoringAdvisorReport) -> str:
    lines = [
        f"# RepoDNA Refactoring Advisor — {report.repo_name}",
        "",
        f"- **Analyzed Modules**: {report.total_modules_analyzed}",
        f"- **Total Recommendations**: {report.total_recommendations}",
        f"- **Critical Cycles**: {report.critical_cycles_detected}",
        f"- **High Coupling Modules**: {report.high_coupling_modules}",
        f"- **Layer Violations**: {report.layer_boundary_violations}",
        f"- **Oversized Hubs**: {report.oversized_hubs}",
        "",
        "## Recommendations",
        "",
    ]
    if not report.recommendations:
        lines.append("No actionable refactoring recommendations detected. Architecture is clean.")
    for rec in report.recommendations:
        lines.append(f"### [{rec.severity.upper()}] {rec.title}")
        lines.append(f"- **Category**: `{rec.category.value}`")
        lines.append(f"- **Target(s)**: `{', '.join(rec.target_modules)}`")
        lines.append(f"- **Impact**: {rec.impact_description}")
        lines.append("- **Action Steps**:")
        for step in rec.action_steps:
            lines.append(f"  - {step}")
        lines.append(f"- **Expected Benefit**: {rec.expected_benefit}")
        lines.append("")
    lines.append("## Executive Summary")
    lines.append("")
    lines.append(report.summary)
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repodna",
        description="RepoDNA — AI-Native Repository Intelligence Platform CLI",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. analyze
    analyze_p = sub.add_parser(
        "analyze", help="Analyze a local directory, public HTTPS GitHub URL, or 'demo'."
    )
    analyze_p.add_argument(
        "target", help="Local directory path, https://github.com/<owner>/<repo>, or 'demo'."
    )
    analyze_p.add_argument(
        "--format",
        choices=["table", "json", "html"],
        default="table",
        help="Output report format (default: table).",
    )
    analyze_p.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Optional file path to write the report output.",
    )
    analyze_p.add_argument(
        "--branch", type=str, default=None, help="Optional GitHub branch or tag name."
    )
    analyze_p.add_argument(
        "--max-files", type=int, default=2500, help="Maximum number of files to scan."
    )
    analyze_p.add_argument(
        "--max-file-size",
        type=int,
        default=1_048_576,
        help="Maximum single file size in bytes (default: 1048576).",
    )
    analyze_p.add_argument(
        "--timeout", type=float, default=60.0, help="Scan timeout in seconds (default: 60)."
    )
    analyze_p.add_argument(
        "--mode",
        choices=["auto", "full", "incremental"],
        default="auto",
        help="Analysis strategy: auto (default), full, or incremental.",
    )
    analyze_p.add_argument(
        "--no-cache",
        action="store_true",
        default=False,
        help="Bypass persistent content-addressable cache for this run.",
    )
    analyze_p.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Optional bounded worker limit for parallel file I/O and parsing.",
    )

    # 2. diff
    diff_p = sub.add_parser(
        "diff", help="Compare architecture between two Git revisions or working tree."
    )
    diff_p.add_argument("base_ref", help="Base Git revision (e.g. HEAD~1, main, commit SHA).")
    diff_p.add_argument(
        "head_ref",
        nargs="?",
        default="HEAD",
        help="Head Git revision or 'working_tree' (default: HEAD).",
    )
    diff_p.add_argument("--target", default=".", help="Local Git repository path (default: .).")
    diff_p.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help="Output diff format (default: table).",
    )
    diff_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional file path to write diff."
    )

    # 3. context
    ctx_p = sub.add_parser("context", help="Generate token-budgeted context for AI coding agents.")
    ctx_p.add_argument("--target", default=".", help="Local directory path or 'demo' (default: .).")
    ctx_p.add_argument(
        "--mode",
        choices=["compact", "focused", "deep"],
        default="compact",
        help="Context density mode (default: compact).",
    )
    ctx_p.add_argument(
        "--query", type=str, default=None, help="Search query for focused context mode."
    )
    ctx_p.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Context format (default: markdown).",
    )
    ctx_p.add_argument("--max-tokens", type=int, default=None, help="Approximate token budget cap.")
    ctx_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional file path to write context."
    )

    # 4. mcp
    mcp_p = sub.add_parser("mcp", help="Run the local Model Context Protocol (MCP) stdio server.")
    mcp_p.add_argument(
        "--allowed-root",
        action="append",
        dest="allowed_roots",
        help="Authorized workspace root directory (can be specified multiple times).",
    )

    # 5. setup
    setup_p = sub.add_parser("setup", help="Configure RepoDNA Skill and MCP server in AI agents.")
    setup_p.add_argument(
        "--agent",
        choices=["codex", "claude", "antigravity", "auto"],
        default="auto",
        help="Target AI coding agent (default: auto).",
    )
    setup_p.add_argument(
        "--scope",
        choices=["project", "user"],
        default="project",
        help="Installation scope (default: project).",
    )
    setup_p.add_argument(
        "--dry-run", action="store_true", help="Preview planned changes without writing."
    )
    setup_p.add_argument(
        "--verify", action="store_true", help="Check current agent integration status."
    )
    setup_p.add_argument(
        "--repair", action="store_true", help="Repair or refresh corrupted agent integrations."
    )
    setup_p.add_argument(
        "--uninstall", action="store_true", help="Remove RepoDNA integration from agent."
    )

    # 6. doctor
    doc_p = sub.add_parser(
        "doctor", help="Run comprehensive diagnostic of environment, parsers, and agent tools."
    )
    doc_p.add_argument("--format", choices=["table", "json"], default="table")
    doc_p.add_argument("--check-docker", action="store_true", default=False)

    # 7. contract
    contract_p = sub.add_parser(
        "contract", help="Define and evaluate declarative Architecture Contracts."
    )
    c_sub = contract_p.add_subparsers(dest="contract_action", required=True)

    c_init = c_sub.add_parser(
        "init", help="Create starter .repodna/architecture.yml in target repository."
    )
    c_init.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    c_init.add_argument(
        "--force", "-f", action="store_true", help="Overwrite existing architecture.yml."
    )

    c_val = c_sub.add_parser(
        "validate", help="Validate architecture contract YAML syntax and schema."
    )
    c_val.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Path to architecture.yml or repository root (default: .).",
    )

    c_check = c_sub.add_parser(
        "check", help="Evaluate repository against architecture contract rules."
    )
    c_check.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    c_check.add_argument(
        "--contract", "-c", type=str, default=None, help="Explicit path to architecture.yml."
    )
    c_check.add_argument(
        "--baseline", "-b", type=str, default=None, help="Path to baseline violations JSON."
    )
    c_check.add_argument(
        "--mode", choices=["advisory", "enforce"], default=None, help="Evaluation mode override."
    )
    c_check.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help="Output format (default: table).",
    )
    c_check.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # 8. guardian
    guardian_p = sub.add_parser("guardian", help="Continuous pull request architecture assessment.")
    g_sub = guardian_p.add_subparsers(dest="guardian_action", required=True)

    g_check = g_sub.add_parser(
        "check", help="Evaluate architectural regression between Git revisions."
    )
    g_check.add_argument(
        "target", nargs="?", default=".", help="Target Git repository directory (default: .)."
    )
    g_check.add_argument(
        "--base", type=str, required=True, help="Base Git revision (e.g. main, HEAD~1, commit SHA)."
    )
    g_check.add_argument(
        "--head", type=str, default="HEAD", help="Head Git revision (default: HEAD)."
    )
    g_check.add_argument(
        "--contract", "-c", type=str, default=None, help="Explicit path to architecture.yml."
    )
    g_check.add_argument(
        "--baseline", "-b", type=str, default=None, help="Path to baseline violations JSON."
    )
    g_check.add_argument(
        "--mode", choices=["advisory", "enforce"], default=None, help="Enforce or advisory mode."
    )
    g_check.add_argument(
        "--format", choices=["table", "markdown", "json"], default="table", help="Output format."
    )
    g_check.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # 9. passport
    pass_p = sub.add_parser(
        "passport", help="Manage and verify portable Repository Passport manifests."
    )
    p_sub = pass_p.add_subparsers(dest="passport_action", required=True)

    p_gen = p_sub.add_parser(
        "generate", help="Generate .repodna/passport.json for AI coding agents."
    )
    p_gen.add_argument("target", nargs="?", default=".", help="Target directory (default: .).")
    p_gen.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Output file path (default: .repodna/passport.json or stdout).",
    )
    p_gen.add_argument(
        "--format",
        choices=["json", "markdown"],
        default="json",
        help="Output format (default: json).",
    )
    p_gen.add_argument(
        "--max-modules", type=int, default=150, help="Maximum modules in inventory (default: 150)."
    )
    p_gen.add_argument(
        "--contract", "-c", type=str, default=None, help="Optional path to architecture.yml."
    )

    p_val = p_sub.add_parser("validate", help="Validate passport.json schema and integrity.")
    p_val.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Path to passport.json (default: .repodna/passport.json).",
    )

    # 10. search
    search_p = sub.add_parser(
        "search", help="Smart Context Retrieval across code and architecture."
    )
    search_p.add_argument("query", help="Natural language or technical code search query.")
    search_p.add_argument("target", nargs="?", default=".", help="Target directory (default: .).")
    search_p.add_argument(
        "--kind",
        choices=["class", "function", "method", "interface", "type"],
        default=None,
        help="Filter by symbol kind.",
    )
    search_p.add_argument(
        "--limit", type=int, default=10, help="Max results to return (default: 10)."
    )
    search_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format."
    )
    search_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # 11. symbols
    symbols_p = sub.add_parser("symbols", help="Query Tree-sitter symbol index.")
    symbols_p.add_argument("target", nargs="?", default=".", help="Target directory (default: .).")
    symbols_p.add_argument("--name", type=str, default=None, help="Symbol name.")
    symbols_p.add_argument(
        "--kind",
        choices=["class", "function", "method", "interface", "type", "struct"],
        default=None,
        help="Symbol kind.",
    )
    symbols_p.add_argument("--file", type=str, default=None, help="Filter by file path.")
    symbols_p.add_argument(
        "--container", type=str, default=None, help="Filter by container class name."
    )
    symbols_p.add_argument("--limit", type=int, default=50, help="Max symbols to return.")
    symbols_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format."
    )
    symbols_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # 12. evidence
    evidence_p = sub.add_parser("evidence", help="Inspect and verify Evidence Ledger records.")
    evidence_p.add_argument("target", nargs="?", default=".", help="Target directory (default: .).")
    evidence_p.add_argument("--id", type=str, default=None, help="Evidence ID.")
    evidence_p.add_argument("--file", type=str, default=None, help="Filter by file path.")
    evidence_p.add_argument("--symbol", type=str, default=None, help="Filter by symbol name.")
    evidence_p.add_argument(
        "--limit", type=int, default=50, help="Max citations to list (default: 50)."
    )
    evidence_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format."
    )
    evidence_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # 13. benchmark
    benchmark_p = sub.add_parser("benchmark", help="Run Code Intelligence retrieval benchmarks.")
    bench_sub = benchmark_p.add_subparsers(dest="benchmark_action", required=True)
    bench_run_p = bench_sub.add_parser("run", help="Execute retrieval and intelligence benchmark.")
    bench_run_p.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    bench_run_p.add_argument(
        "--dataset", type=str, default="benchmarks/retrieval-v1.jsonl", help="Dataset path."
    )
    bench_run_p.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output format (markdown or json).",
    )
    bench_run_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )
    bench_run_p.add_argument(
        "--timeout", type=float, default=60.0, help="Timeout in seconds (default: 60s)."
    )
    bench_run_p.add_argument(
        "--include-baselines",
        action="store_true",
        default=True,
        help="Include Filename and Symbol baselines.",
    )
    bench_run_p.add_argument(
        "--profile-memory",
        action="store_true",
        default=True,
        help="Profile memory with tracemalloc.",
    )
    bench_run_p.add_argument(
        "--skip-scalability",
        action="store_true",
        default=False,
        help="Skip multi-scale stress benchmark.",
    )
    bench_run_p.add_argument(
        "--skip-budget",
        action="store_true",
        default=False,
        help="Skip token budget compliance matrix.",
    )

    # 14. history
    history_p = sub.add_parser(
        "history", help="Historical Architecture Snapshot Engine & Time Machine."
    )
    hist_sub = history_p.add_subparsers(dest="history_action", required=True)

    # history analyze
    hist_analyze_p = hist_sub.add_parser(
        "analyze", help="Extract and analyze immutable architectural snapshot for a Git commit."
    )
    hist_analyze_p.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    hist_analyze_p.add_argument(
        "--rev", type=str, required=True, help="Git commit SHA or reference."
    )
    hist_analyze_p.add_argument(
        "--format", choices=["table", "json", "markdown"], default="table", help="Output format."
    )
    hist_analyze_p.add_argument(
        "--no-cache", action="store_true", default=False, help="Bypass disk cache."
    )
    hist_analyze_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # history diff
    hist_diff_p = hist_sub.add_parser(
        "diff", help="Compute architectural evolution diff between two historical commits."
    )
    hist_diff_p.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    hist_diff_p.add_argument("--base", type=str, required=True, help="Base Git commit SHA.")
    hist_diff_p.add_argument("--head", type=str, required=True, help="Head Git commit SHA.")
    hist_diff_p.add_argument(
        "--format", choices=["table", "json", "markdown"], default="table", help="Output format."
    )
    hist_diff_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # history snapshots
    hist_snaps_p = hist_sub.add_parser(
        "snapshots", help="List cached historical architecture snapshots."
    )
    hist_snaps_p.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    hist_snaps_p.add_argument(
        "--limit", type=int, default=50, help="Max entries to list (default: 50)."
    )
    hist_snaps_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format."
    )

    # history timeline
    hist_time_p = hist_sub.add_parser(
        "timeline", help="Build historical architecture evolution timeline across commit sequence."
    )
    hist_time_p.add_argument(
        "target", nargs="?", default=".", help="Target repository directory (default: .)."
    )
    hist_time_p.add_argument(
        "--limit", type=int, default=30, help="Number of recent commits to analyze (default: 30)."
    )
    hist_time_p.add_argument(
        "--format", choices=["table", "json", "markdown"], default="table", help="Output format."
    )
    hist_time_p.add_argument(
        "--output", "-o", type=str, default=None, help="Optional output file path."
    )

    # advisor
    advisor_p = sub.add_parser(
        "advisor",
        help="Generate deterministic, evidence-grounded architectural refactoring recommendations.",
    )
    advisor_p.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Repository directory or remote URL (default: current directory).",
    )
    advisor_p.add_argument(
        "--category",
        choices=[c.value for c in AdvisorCategory],
        default=None,
        help="Filter by specific refactoring category.",
    )
    advisor_p.add_argument(
        "--min-severity",
        choices=["low", "medium", "high", "critical"],
        default=None,
        help="Filter by minimum severity level.",
    )
    advisor_p.add_argument(
        "--format",
        choices=["table", "json", "markdown"],
        default="table",
        help="Output format (default: table).",
    )
    advisor_p.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output file path (prints to stdout if omitted).",
    )

    # start
    start_p = sub.add_parser(
        "start",
        help="Launch the RepoDNA local intelligence server and workstation.",
    )
    start_p.add_argument(
        "--host",
        default="127.0.0.1",
        help="Server host bind address (default: 127.0.0.1).",
    )
    start_p.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Server port number (default: 8000).",
    )
    start_p.add_argument(
        "--open-browser",
        action="store_true",
        default=False,
        help="Automatically open default browser to the Workstation UI.",
    )

    # cache
    cache_p = sub.add_parser(
        "cache",
        help="Inspect and manage the persistent content-addressable performance cache.",
    )
    cache_sub = cache_p.add_subparsers(dest="cache_action", required=True)
    cache_stats_p = cache_sub.add_parser("stats", help="Display persistent cache size, quota, and workspace stats.")
    cache_stats_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format (default: table)."
    )
    cache_clear_p = cache_sub.add_parser("clear", help="Safely purge global or workspace-scoped cache entries.")
    cache_clear_p.add_argument(
        "--workspace",
        type=str,
        default=None,
        help="Optional repo_identity to clear only a single workspace.",
    )
    cache_clear_p.add_argument(
        "--format", choices=["table", "json"], default="table", help="Output format (default: table)."
    )

    # performance
    perf_p = sub.add_parser(
        "performance",
        help="Run performance diagnostics and inspect incremental/cache telemetry.",
    )
    perf_sub = perf_p.add_subparsers(dest="perf_action", required=True)
    perf_rep_p = perf_sub.add_parser("report", help="Analyze target and print detailed performance diagnostics.")
    perf_rep_p.add_argument(
        "target", nargs="?", default=".", help="Repository directory or 'demo' (default: .)."
    )
    perf_rep_p.add_argument(
        "--mode",
        choices=["auto", "full", "incremental"],
        default="auto",
        help="Analysis strategy (default: auto).",
    )
    perf_rep_p.add_argument(
        "--no-cache",
        action="store_true",
        default=False,
        help="Bypass persistent cache for this measurement.",
    )
    perf_rep_p.add_argument(
        "--workers", type=int, default=None, help="Optional worker count cap."
    )
    perf_rep_p.add_argument(
        "--format",
        choices=["table", "json", "markdown"],
        default="table",
        help="Output format (default: table).",
    )
    perf_rep_p.add_argument(
        "-o", "--output", type=str, default=None, help="Optional output file path."
    )

    # watch (Live Architecture Engine v0.9.0)
    watch_p = sub.add_parser(
        "watch",
        help="Continuously monitor a local repository for verified architectural deltas and alerts.",
    )
    watch_p.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local repository directory to watch (default: current directory).",
    )
    watch_p.add_argument(
        "--debounce-ms",
        type=int,
        default=350,
        help="Event debounce window in milliseconds (default: 350).",
    )
    watch_p.add_argument(
        "--max-wait-ms",
        type=int,
        default=2000,
        help="Maximum batch wait cap in milliseconds under continuous edits (default: 2000).",
    )
    watch_p.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Optional bounded worker limit for parallel file I/O and parsing.",
    )
    watch_p.add_argument(
        "--format",
        choices=["table", "jsonl"],
        default="table",
        help="Output stream format: human-readable 'table' or machine-readable 'jsonl' (default: table).",
    )
    watch_p.add_argument(
        "--polling",
        action="store_true",
        default=False,
        help="Use pure-Python polling fallback instead of native filesystem notifications.",
    )
    watch_p.add_argument(
        "--reconcile-interval",
        type=float,
        default=60.0,
        help="Periodic authoritative SHA-256 reconciliation interval in seconds (default: 60).",
    )
    watch_p.add_argument(
        "--max-files",
        type=int,
        default=2500,
        help="Maximum number of files to scan (default: 2500).",
    )
    watch_p.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Per-analysis timeout in seconds (default: 60).",
    )
    watch_p.add_argument(
        "--no-cache",
        action="store_true",
        default=False,
        help="Bypass persistent SQLite WAL cache.",
    )
    watch_p.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Optional bounded watch duration in seconds before clean exit.",
    )
    watch_p.add_argument(
        "--max-events",
        type=int,
        default=None,
        help="Optional maximum number of streamed events before clean exit.",
    )

    # --- Deep Code Intelligence Quality Commands (v0.10.0) ---
    qual_p = sub.add_parser(
        "quality",
        help="Run Deep Code Intelligence quality analysis (complexity, duplicates, unused candidates, test mapping, security signals).",
    )
    qual_p.add_argument("target", nargs="?", default=".", help="Local repository directory.")
    qual_p.add_argument("--format", choices=["table", "json", "sarif"], default="table")
    qual_p.add_argument("--no-cache", action="store_true", default=False)
    qual_p.add_argument("--fail-on-severity", choices=["critical", "warning", "info"], default=None)
    qual_p.add_argument("-o", "--output", type=str, default=None, help="Optional output file path.")

    cc_p = sub.add_parser("complexity", help="Report per-symbol cyclomatic and nesting-weighted complexity.")
    cc_p.add_argument("target", nargs="?", default=".")
    cc_p.add_argument("--limit", type=int, default=30)
    cc_p.add_argument("--format", choices=["table", "json"], default="table")
    cc_p.add_argument("--no-cache", action="store_true", default=False)

    dup_p = sub.add_parser("duplicates", help="Detect verified Type-1 and Type-2 structural code clones.")
    dup_p.add_argument("target", nargs="?", default=".")
    dup_p.add_argument("--min-tokens", type=int, default=50)
    dup_p.add_argument("--format", choices=["table", "json"], default="table")
    dup_p.add_argument("--no-cache", action="store_true", default=False)

    un_p = sub.add_parser("unused", help="List conservative unused-code review candidates.")
    un_p.add_argument("target", nargs="?", default=".")
    un_p.add_argument("--limit", type=int, default=50)
    un_p.add_argument("--format", choices=["table", "json"], default="table")
    un_p.add_argument("--no-cache", action="store_true", default=False)

    tm_p = sub.add_parser("test-map", help="Display static test-to-source relationship mapping (NOT runtime coverage).")
    tm_p.add_argument("target", nargs="?", default=".")
    tm_p.add_argument("--limit", type=int, default=50)
    tm_p.add_argument("--format", choices=["table", "json"], default="table")
    tm_p.add_argument("--no-cache", action="store_true", default=False)

    register_agent_subcommands(sub)
    register_plugin_subcommands(sub)
    register_workspace_subparser(sub)

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.command == "agent":
        return handle_agent_command(args)

    if args.command == "plugin":
        return handle_plugin_command(args)

    if args.command == "workspace":
        return handle_workspace_command(args)

    if args.command == "analyze":
        source_type = _detect_source_type(args.target)
        try:
            limits = ScanLimits(
                max_files=args.max_files,
                max_file_size_bytes=args.max_file_size,
                timeout_seconds=args.timeout,
            )
            req = ScanRequest(
                source_type=source_type,
                target=args.target,
                branch=args.branch,
                limits=limits,
                analysis_mode=args.mode,
                use_cache=not args.no_cache,
                workers=args.workers,
            )
            result = run_repository_analysis(req)
        except SecurityValidationError as exc:
            print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"[ERROR] Analysis failed: {exc}", file=sys.stderr)
            return 1

        if args.format == "json":
            output_text = export_analysis_to_json(result, indent=2)
        elif args.format == "html":
            output_text = export_analysis_to_html(result)
        else:
            output_text = _format_summary_table(result)

        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output_text, encoding="utf-8")
            print(f"Report written to {out_path}")
        else:
            print(output_text)
        return 0

    if args.command == "diff":
        try:
            mgr = SnapshotManager(args.target)
            base_analysis, base_sha, base_is_wt = mgr.create_snapshot(args.base_ref)
            head_analysis, head_sha, head_is_wt = mgr.create_snapshot(args.head_ref)
            git_renames = mgr.find_git_renames(args.base_ref, args.head_ref)
            diff_res = ArchitectureDiffEngine.compare_analyses(
                base=base_analysis,
                head=head_analysis,
                base_ref=args.base_ref,
                head_ref=args.head_ref,
                base_commit_sha=base_sha,
                head_commit_sha=head_sha,
                base_is_working_tree=base_is_wt,
                head_is_working_tree=head_is_wt,
                git_renames=git_renames,
            )
        except Exception as exc:
            print(f"[ERROR] Architecture diff failed: {exc}", file=sys.stderr)
            return 1

        output_text = (
            diff_res.model_dump_json(indent=2) if args.format == "json" else diff_res.summary_text
        )
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output_text, encoding="utf-8")
            print(f"Diff written to {out_path}")
        else:
            print(output_text)
        return 0

    if args.command == "context":
        try:
            source_type = _detect_source_type(args.target)
            req = ScanRequest(source_type=source_type, target=args.target)
            analysis = run_repository_analysis(req)
            ctx = AgentContextBuilder.build_context(
                analysis=analysis,
                mode=args.mode,
                query=args.query,
                max_tokens=args.max_tokens,
            )
        except Exception as exc:
            print(f"[ERROR] Context generation failed: {exc}", file=sys.stderr)
            return 1

        output_text = ctx.as_json(indent=2) if args.format == "json" else ctx.as_markdown()
        if args.output:
            out_path = Path(args.output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(output_text, encoding="utf-8")
            print(f"Context written to {out_path}")
        else:
            print(output_text)
        return 0

    if args.command == "mcp":
        roots = [Path(r) for r in args.allowed_roots] if args.allowed_roots else None
        server = RepoDNAMCPServer(allowed_roots=roots)
        server.run_stdio()
        return 0

    if args.command == "setup":
        installer = AgentInstaller(
            agent=args.agent,
            scope=args.scope,
            dry_run=args.dry_run,
        )
        if args.verify:
            res = installer.verify()
            print(json.dumps(res, indent=2))
            return 0
        if args.repair:
            res = installer.repair()
            print(json.dumps(res, indent=2))
            return 0
        if args.uninstall:
            res = installer.uninstall()
            print(json.dumps(res, indent=2))
            return 0
        res = installer.install()
        print(json.dumps(res, indent=2))
        return 0

    if args.command == "doctor":
        if getattr(args, "format", "table") == "json" or getattr(args, "check_docker", False):
            from repodna.ecosystem.doctor import run_ecosystem_doctor

            doc_rep = run_ecosystem_doctor(check_docker=bool(getattr(args, "check_docker", False)))
            if getattr(args, "format", "table") == "json":
                print(doc_rep.model_dump_json(indent=2))
            else:
                print(
                    f"RepoDNA Ecosystem Doctor — v{doc_rep.product_version} "
                    f"(protocol v{doc_rep.protocol_version}, status={doc_rep.overall_status.upper()})"
                )
                for chk in doc_rep.checks:
                    print(f"  [{chk.status.upper():11s}] {chk.name}: {chk.detail}")
                    if chk.remediation:
                        print(f"                -> {chk.remediation}")
            return 0 if doc_rep.overall_status != "unhealthy" else 1
        return run_doctor()

    if args.command == "contract":
        if args.contract_action == "init":
            try:
                target_p = init_starter_contract(args.target, overwrite=args.force)
                print(f"Created starter Architecture Contract at: {target_p}")
                return 0
            except Exception as exc:
                print(f"[ERROR] Failed to init architecture contract: {exc}", file=sys.stderr)
                return 1

        if args.contract_action == "validate":
            try:
                target_path = Path(args.path).resolve()
                c_file = target_path if target_path.is_file() else find_contract_file(target_path)
                if not c_file:
                    print(
                        f"[ERROR] No architecture contract file found at '{target_path}'",
                        file=sys.stderr,
                    )
                    return 1
                contract = load_contract_file(c_file)
                print(
                    f"Valid Architecture Contract: '{c_file}' (Schema v{contract.version}, {len(contract.rules)} rules, "
                    f"Policy: mode={contract.policy.mode.value}, unknown_behavior={contract.policy.unknown_behavior.value})"
                )
                return 0
            except Exception as exc:
                print(f"[ERROR] Contract validation failed: {exc}", file=sys.stderr)
                return 1

        if args.contract_action == "check":
            try:
                target_path = Path(args.target).resolve()
                if args.contract:
                    c_file = Path(args.contract).resolve()
                else:
                    c_file = find_contract_file(target_path)

                if not c_file or not c_file.exists():
                    print(
                        f"[ERROR] No architecture contract found for '{target_path}'. Run 'repodna contract init' to create one.",
                        file=sys.stderr,
                    )
                    return 1

                contract = load_contract_file(c_file)
                stype = _detect_source_type(str(target_path))
                analysis = run_repository_analysis(
                    ScanRequest(source_type=stype, target=str(target_path))
                )
                mode_override = ContractMode(args.mode) if args.mode else None
                evaluator = ContractEvaluator(
                    contract=contract,
                    baseline=args.baseline,
                    mode_override=mode_override,
                )
                report = evaluator.evaluate(analysis)
            except Exception as exc:
                print(f"[ERROR] Contract check failed: {exc}", file=sys.stderr)
                return 1

            output_text = (
                report.model_dump_json(indent=2) if args.format == "json" else report.summary_text
            )
            if args.output:
                out_p = Path(args.output)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Report written to {out_p}")
            else:
                print(output_text)

            return (
                0
                if (report.verdict in ("PASS", "WARNING") and report.mode == ContractMode.ADVISORY)
                or report.verdict == "PASS"
                else 1
            )

    if args.command == "guardian":
        if args.guardian_action == "check":
            try:
                target_path = Path(args.target).resolve()
                snap_mgr = SnapshotManager(target_path)
                base_analysis, base_sha, base_is_wt = snap_mgr.create_snapshot(args.base)
                head_analysis, head_sha, head_is_wt = snap_mgr.create_snapshot(args.head)
                git_renames = snap_mgr.find_git_renames(args.base, args.head)

                guardian_contract: ArchitectureContract | None = None
                c_file = (
                    Path(args.contract).resolve()
                    if args.contract
                    else find_contract_file(target_path)
                )
                if c_file and c_file.exists():
                    guardian_contract = load_contract_file(c_file)

                mode_override = ContractMode(args.mode) if args.mode else None
                guardian = PRArchitectureGuardian(
                    contract=guardian_contract,
                    baseline=args.baseline,
                    mode_override=mode_override,
                )
                guardian_report = guardian.assess(
                    base_analysis=base_analysis,
                    head_analysis=head_analysis,
                    base_ref=args.base,
                    head_ref=args.head,
                    base_commit_sha=base_sha,
                    head_commit_sha=head_sha,
                    base_is_working_tree=base_is_wt,
                    head_is_working_tree=head_is_wt,
                    git_renames=git_renames,
                )
            except Exception as exc:
                print(f"[ERROR] PR Guardian evaluation failed: {exc}", file=sys.stderr)
                return 2

            if args.format == "json":
                output_text = guardian_report.model_dump_json(indent=2)
            elif args.format == "markdown":
                output_text = guardian_report.summary_markdown
            else:
                output_text = guardian_report.summary_markdown

            if args.output:
                out_p = Path(args.output)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Guardian report written to {out_p}")
            else:
                print(output_text)

            return guardian_report.exit_code

    if args.command == "passport":
        if args.passport_action == "generate":
            try:
                target_path = Path(args.target).resolve()
                stype = _detect_source_type(str(target_path))
                analysis = run_repository_analysis(
                    ScanRequest(source_type=stype, target=str(target_path))
                )
                c_file = (
                    Path(args.contract).resolve()
                    if args.contract
                    else find_contract_file(target_path)
                )
                passport_contract: ArchitectureContract | None = (
                    load_contract_file(c_file) if c_file and c_file.exists() else None
                )

                git_rev = "HEAD"
                try:
                    snap_mgr = SnapshotManager(target_path)
                    git_rev, _, _ = snap_mgr.resolve_commit_metadata("HEAD")
                except Exception:
                    git_rev = "working_tree"

                passport = generate_repository_passport(
                    analysis=analysis,
                    git_revision=git_rev,
                    contract=passport_contract,
                    max_modules=args.max_modules,
                )
            except Exception as exc:
                print(f"[ERROR] Failed to generate passport: {exc}", file=sys.stderr)
                return 1

            if args.format == "markdown":
                output_text = export_passport_to_markdown(passport)
            else:
                output_text = export_passport_to_json(passport)

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Repository passport written to {out_p}")
            elif args.format == "json":
                default_p = target_path / ".repodna" / "passport.json"
                default_p.parent.mkdir(parents=True, exist_ok=True)
                default_p.write_text(output_text, encoding="utf-8")
                print(f"Repository passport generated at: {default_p}")
            else:
                print(output_text)
            return 0

        if args.passport_action == "validate":
            try:
                target_p = Path(args.path or (Path.cwd() / ".repodna" / "passport.json")).resolve()
                validated_passport = validate_passport_file(target_p)
                print(
                    f"Valid Repository Passport: '{target_p}' (Schema v{validated_passport.schema_version}, "
                    f"Repo='{validated_passport.repo_name}', Revision='{validated_passport.git_revision}', "
                    f"Modules={len(validated_passport.module_inventory)}, Health={validated_passport.architecture_health.score} "
                    f"Grade {validated_passport.architecture_health.grade})"
                )
                return 0
            except Exception as exc:
                print(f"[ERROR] Passport validation failed: {exc}", file=sys.stderr)
                return 1

    if args.command == "search":
        target_path = Path(args.target).resolve()
        stype = _detect_source_type(str(target_path))
        analysis = run_repository_analysis(ScanRequest(source_type=stype, target=str(target_path)))
        indexer = SymbolIndexer(root_path=target_path, revision="HEAD", analysis=analysis)
        indexer.index_all()
        retrieval = SmartRetrievalEngine(indexer=indexer, analysis=analysis)
        search_res = retrieval.search(query=args.query, limit=args.limit, kind=args.kind)
        output_text = (
            search_res.model_dump_json(indent=2)
            if args.format == "json"
            else _format_search_table(search_res)
        )
        if args.output:
            out_p = Path(args.output).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(output_text, encoding="utf-8")
            print(f"Search results written to {out_p}")
        else:
            print(output_text)
        return 0

    if args.command == "symbols":
        target_path = Path(args.target).resolve()
        indexer = SymbolIndexer(root_path=target_path, revision="HEAD")
        indexer.index_all()
        if args.name:
            matched = indexer.find_by_name(
                args.name,
                kind=args.kind,
                file_path=args.file,
                container=args.container,
                exact=False,
            )
            sym_res = SymbolQueryResponse(
                total_symbols=len(matched),
                symbols=matched[: args.limit],
                summary_text=f"Found {len(matched)} symbol(s) matching '{args.name}'.",
                filter_criteria={
                    "name": args.name,
                    "kind": args.kind,
                    "file": args.file,
                    "container": args.container,
                },
            )
        else:
            sym_res = indexer.list_symbols(
                kind=args.kind,
                file_path=args.file,
                container=args.container,
                limit=args.limit,
            )
        output_text = (
            sym_res.model_dump_json(indent=2)
            if args.format == "json"
            else _format_symbols_table(sym_res)
        )
        if args.output:
            out_p = Path(args.output).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(output_text, encoding="utf-8")
            print(f"Symbols written to {out_p}")
        else:
            print(output_text)
        return 0

    if args.command == "evidence":
        target_path = Path(args.target).resolve()
        indexer = SymbolIndexer(root_path=target_path, revision="HEAD")
        indexer.index_all()
        ledger = indexer.ledger
        if args.id:
            ev = ledger.get_by_id(args.id)
            ev_list = [ev] if ev else []
            ev_res = EvidenceLedgerResponse(
                total_evidence=len(ev_list),
                evidence_items=ev_list,
                summary_text=f"Evidence ID '{args.id}': {'Found' if ev else 'Not found'}",
            )
        elif args.file:
            ev_list = ledger.find_by_file(args.file)
            ev_res = EvidenceLedgerResponse(
                total_evidence=len(ev_list),
                evidence_items=ev_list[: args.limit],
                summary_text=f"Found {len(ev_list)} evidence citation(s) for file '{args.file}'.",
            )
        elif args.symbol:
            ev_list = ledger.find_by_symbol(args.symbol)
            ev_res = EvidenceLedgerResponse(
                total_evidence=len(ev_list),
                evidence_items=ev_list[: args.limit],
                summary_text=f"Found {len(ev_list)} evidence citation(s) for symbol '{args.symbol}'.",
            )
        else:
            ev_res = ledger.to_response(limit=args.limit)

        output_text = (
            ev_res.model_dump_json(indent=2)
            if args.format == "json"
            else _format_evidence_table(ev_res)
        )
        if args.output:
            out_p = Path(args.output).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(output_text, encoding="utf-8")
            print(f"Evidence written to {out_p}")
        else:
            print(output_text)
        return 0

    if args.command == "benchmark":
        if args.benchmark_action == "run":
            target_path = Path(args.target).resolve()
            dataset_path = Path(args.dataset).resolve() if args.dataset else None
            engine = BenchmarkEngine(repo_path=target_path, dataset_path=dataset_path)
            bench_report = engine.run(
                include_baselines=args.include_baselines,
                include_scalability=not args.skip_scalability,
                include_budget=not args.skip_budget,
            )
            if args.format == "json":
                output_text = bench_report.model_dump_json(indent=2)
            else:
                output_text = BenchmarkEngine.generate_markdown_report(bench_report)

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Benchmark report written to {out_p}")
            else:
                print(output_text)
            return 0

    if args.command == "history":
        target_path = Path(args.target).resolve()
        try:
            hist_engine = HistoricalSnapshotEngine(repo_path=target_path)
        except Exception as exc:
            print(f"[ERROR] Failed to initialize history engine: {exc}", file=sys.stderr)
            return 1

        if args.history_action == "analyze":
            try:
                snap = hist_engine.create_snapshot(git_ref=args.rev, use_cache=not args.no_cache)
            except SecurityValidationError as exc:
                print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
                return 2
            except Exception as exc:
                print(f"[ERROR] Historical snapshot analysis failed: {exc}", file=sys.stderr)
                return 1

            if args.format == "json":
                output_text = snap.model_dump_json(indent=2)
            elif args.format == "markdown":
                output_text = _format_historical_snapshot_markdown(snap)
            else:
                output_text = _format_historical_snapshot_table(snap)

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Historical snapshot written to {out_p}")
            else:
                print(output_text)
            return 0

        if args.history_action == "diff":
            try:
                base_snap = hist_engine.create_snapshot(git_ref=args.base)
                head_snap = hist_engine.create_snapshot(git_ref=args.head)
                hist_diff_res = EvolutionDiffEngine.compare_snapshots(
                    base=base_snap,
                    head=head_snap,
                    repo_path=target_path,
                )
            except SecurityValidationError as exc:
                print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
                return 2
            except Exception as exc:
                print(f"[ERROR] Historical diff failed: {exc}", file=sys.stderr)
                return 1

            if args.format == "json":
                output_text = hist_diff_res.model_dump_json(indent=2)
            else:
                output_text = hist_diff_res.summary_text

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Historical diff written to {out_p}")
            else:
                print(output_text)
            return 0

        if args.history_action == "snapshots":
            cache = hist_engine.cache
            if args.format == "json":
                keys = cache.list_keys()[: args.limit]
                items = []
                for k in keys:
                    s = cache.get(k)
                    if s:
                        items.append(
                            {
                                "key": k,
                                "commit_sha": s.commit_sha,
                                "timestamp": s.commit_timestamp,
                                "author": s.commit_author,
                            }
                        )
                output_text = json.dumps({"total": len(items), "snapshots": items}, indent=2)
            else:
                output_text = _format_snapshots_table(cache)

            print(output_text)
            return 0

        if args.history_action == "timeline":
            try:
                timeline_eng = TimelineEngine(engine=hist_engine)
                timeline_res = timeline_eng.build_timeline(limit=args.limit)
            except SecurityValidationError as exc:
                print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
                return 2
            except Exception as exc:
                print(f"[ERROR] Historical timeline failed: {exc}", file=sys.stderr)
                return 1

            if args.format == "json":
                output_text = timeline_res.model_dump_json(indent=2)
            elif args.format == "markdown":
                lines = [
                    f"# Architecture Evolution Timeline — `{timeline_res.repo_identity}`",
                    "",
                    f"Total analyzed commits: **{timeline_res.total_commits}**",
                    "",
                    "| Commit | Date | Author | Files | LOC | Health Score | Grade | Cycles | AST Cov |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                ]
                for e in timeline_res.entries:
                    h_str = f"{e.health_score:.1f}" if e.health_score is not None else "N/A"
                    lines.append(
                        f"| `{e.commit_sha[:10]}` | {e.commit_timestamp[:10]} | {e.commit_author} | "
                        f"{e.total_files} | {e.total_lines_code:,} | {h_str} | {e.health_grade} | "
                        f"{e.cycles_count} | {e.ast_coverage_pct:.1f}% |"
                    )
                output_text = "\n".join(lines)
            else:
                output_text = timeline_res.summary_text

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Historical timeline written to {out_p}")
            else:
                print(output_text)
            return 0

    if args.command == "advisor":
        source_type = _detect_source_type(args.target)
        try:
            req = ScanRequest(
                source_type=source_type,
                target=args.target,
            )
            analysis = run_repository_analysis(req)
        except SecurityValidationError as exc:
            print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"[ERROR] Repository analysis for advisor failed: {exc}", file=sys.stderr)
            return 1

        contract_opt: ArchitectureContract | None = None
        target_path = Path(args.target)
        if target_path.exists() and target_path.is_dir():
            c_file = find_contract_file(target_path)
            if c_file and c_file.exists():
                try:
                    contract_opt = load_contract_file(c_file)
                except Exception:
                    pass

        cat_filter = None
        if args.category:
            try:
                cat_filter = AdvisorCategory(args.category)
            except ValueError:
                print(f"[ERROR] Invalid category '{args.category}'", file=sys.stderr)
                return 1

        advisor_engine = RefactoringAdvisorEngine(analysis=analysis, contract=contract_opt)
        advisor_report = advisor_engine.generate_report(
            category_filter=cat_filter, min_severity=args.min_severity
        )

        if args.format == "json":
            output_text = advisor_report.model_dump_json(indent=2)
        elif args.format == "markdown":
            output_text = _format_advisor_markdown(advisor_report)
        else:
            output_text = _format_advisor_table(advisor_report)

        if args.output:
            out_p = Path(args.output).resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(output_text, encoding="utf-8")
            print(f"Refactoring recommendations written to {out_p}")
        else:
            print(output_text)
        return 0

    if args.command == "start":
        import os
        import secrets

        import uvicorn

        if not os.environ.get("REPODNA_API_TOKEN") and os.environ.get("REPODNA_DISABLE_AUTH") != "1":
            os.environ["REPODNA_API_TOKEN"] = secrets.token_urlsafe(32)

        host = args.host
        port = args.port
        print(f"Starting RepoDNA Intelligence Server at http://{host}:{port} ...")
        if args.open_browser:
            import threading
            import webbrowser

            def _open() -> None:
                import time

                time.sleep(1.2)
                webbrowser.open(f"http://{host}:{port}")

            threading.Thread(target=_open, daemon=True).start()

        uvicorn.run("repodna.api.app:app", host=host, port=port, reload=False)
        return 0

    if args.command == "cache":
        perf_cache = get_performance_cache()
        if args.cache_action == "stats":
            perf_stats: CacheStatsReport = perf_cache.get_stats()
            if args.format == "json":
                print(perf_stats.model_dump_json(indent=2))
            else:
                phys_mb = (perf_stats.physical_disk_bytes or perf_stats.total_size_bytes) / (1024 * 1024)
                logical_mb = perf_stats.logical_payload_bytes / (1024 * 1024)
                wal_kb = perf_stats.wal_size_bytes / 1024
                quota_mb = perf_stats.quota_bytes / (1024 * 1024)
                lines = [
                    "=" * 76,
                    "RepoDNA Persistent Performance Cache — Status",
                    "=" * 76,
                    f"Cache Directory      : {perf_stats.cache_dir}",
                    f"Database File        : {perf_stats.db_path}",
                    f"Schema Version       : v{perf_stats.schema_version}",
                    f"File Artifacts (L1)  : {perf_stats.total_file_artifacts:,}",
                    f"Brain Artifacts (L1) : {perf_stats.total_brain_artifacts:,}",
                    f"Repo Snapshots (L2)  : {perf_stats.total_repo_snapshots:,}",
                    f"Tracked Workspaces   : {perf_stats.total_workspaces:,}",
                    f"Physical Disk / Quota: {phys_mb:.2f} MB / {quota_mb:.1f} MB ({perf_stats.usage_pct:.1f}%) [WAL: {wal_kb:.1f} KB]",
                    f"Logical Payload Size : {logical_mb:.2f} MB (compressed artifacts)",
                    f"Recovered Corruptions: {perf_stats.corrupted_entries_recovered}",
                    "=" * 76,
                ]
                print("\n".join(lines))
            return 0

        if args.cache_action == "clear":
            clear_res = perf_cache.clear(repo_identity=args.workspace)
            if args.format == "json":
                print(json.dumps(clear_res, indent=2))
            else:
                print(
                    f"Cache cleared (scope={clear_res['scope']}, deleted_entries={clear_res['deleted_entries']})."
                )
            return 0 if clear_res.get("cleared") else 1

    if args.command == "performance":
        if args.perf_action == "report":
            source_type = _detect_source_type(args.target)
            try:
                req = ScanRequest(
                    source_type=source_type,
                    target=args.target,
                    analysis_mode=args.mode,
                    use_cache=not args.no_cache,
                    workers=args.workers,
                )
                analysis = run_repository_analysis(req)
            except SecurityValidationError as exc:
                print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
                return 2
            except Exception as exc:
                print(f"[ERROR] Performance report failed: {exc}", file=sys.stderr)
                return 1

            cache_stats = get_performance_cache().get_stats()
            perf = analysis.performance
            report_payload = {
                "repo_name": analysis.repo_name,
                "target": analysis.target_display,
                "duration_ms": analysis.duration_ms,
                "total_files": analysis.total_files,
                "total_lines_code": analysis.total_lines_code,
                "performance": perf.model_dump(mode="json") if perf else None,
                "cache_stats": cache_stats.model_dump(mode="json"),
            }
            if args.format == "json":
                output_text = json.dumps(report_payload, indent=2)
            elif args.format == "markdown":
                p_mode = perf.analysis_mode_executed if perf else "full"
                c_stat = perf.cache_status if perf else "miss"
                reused = perf.reused_files if perf else 0
                reparsed = perf.reparsed_files if perf else analysis.total_files
                hit_pct = (perf.cache_hit_ratio * 100.0) if perf else 0.0
                md_lines = [
                    f"# RepoDNA Performance Report — {analysis.repo_name}",
                    "",
                    f"- **Target:** `{analysis.target_display}`",
                    f"- **Execution Mode:** `{p_mode}` (requested: `{args.mode}`)",
                    f"- **Cache Status:** `{c_stat}` ({hit_pct:.1f}% hit ratio)",
                    f"- **Duration:** `{analysis.duration_ms} ms`",
                    f"- **Files:** `{analysis.total_files}` total (`{reused}` reused, `{reparsed}` reparsed)",
                    f"- **Workers:** `{perf.workers_used if perf else 1}` ({perf.parallel_mode if perf else 'sequential'})",
                ]
                if perf and perf.fallback_reason:
                    md_lines.append(f"- **Fallback Reason:** `{perf.fallback_reason}` — {perf.fallback_detail}")
                output_text = "\n".join(md_lines)
            else:
                p_mode = perf.analysis_mode_executed if perf else "full"
                c_stat = perf.cache_status if perf else "miss"
                reused = perf.reused_files if perf else 0
                reparsed = perf.reparsed_files if perf else analysis.total_files
                hit_pct = (perf.cache_hit_ratio * 100.0) if perf else 0.0
                tbl_lines = [
                    "=" * 76,
                    f"RepoDNA Performance Report — {analysis.repo_name}",
                    "=" * 76,
                    f"Execution Mode : {p_mode} (requested: {args.mode})",
                    f"Cache Status   : {c_stat} ({hit_pct:.1f}% hit ratio)",
                    f"Duration       : {analysis.duration_ms} ms",
                    f"Files          : {analysis.total_files:,} total | {reused:,} reused | {reparsed:,} reparsed",
                    f"Workers        : {perf.workers_used if perf else 1} ({perf.parallel_mode if perf else 'sequential'})",
                    f"Peak RSS       : {perf.peak_memory_mb if perf else 0.0:.2f} MB",
                    f"Snapshot ID    : {perf.snapshot_identity if perf else 'N/A'}",
                ]
                if perf and perf.fallback_reason:
                    tbl_lines.append(f"Fallback       : {perf.fallback_reason} ({perf.fallback_detail})")
                if perf and perf.phase_timings_ms:
                    tbl_lines.append("-" * 76)
                    tbl_lines.append("Phase Timings (ms):")
                    for k, v in perf.phase_timings_ms.items():
                        tbl_lines.append(f"  - {k:<22}: {v:.2f} ms")
                tbl_lines.append("=" * 76)
                output_text = "\n".join(tbl_lines)

            if args.output:
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(output_text, encoding="utf-8")
                print(f"Performance report written to {out_p}", file=sys.stderr)
            else:
                print(output_text)
            return 0

    if args.command == "watch":
        import queue
        import signal
        import time

        from repodna.live import (
            LiveEventType,
            LiveResourceLimits,
            LiveSessionCreateRequest,
            LiveSessionManager,
        )

        if _detect_source_type(args.target) != SourceType.LOCAL:
            print(
                "[SECURITY ERROR] (REMOTE_WATCH_UNSUPPORTED): Live watch supports local directories only.",
                file=sys.stderr,
            )
            return 2

        try:
            watch_req = LiveSessionCreateRequest(
                target=args.target,
                limits=ScanLimits(max_files=args.max_files, timeout_seconds=args.timeout),
                live_limits=LiveResourceLimits(
                    debounce_ms=args.debounce_ms,
                    max_batch_wait_ms=args.max_wait_ms,
                    reconcile_interval_seconds=args.reconcile_interval,
                    workers=args.workers,
                ),
                force_polling=bool(args.polling),
                use_cache=not args.no_cache,
            )
        except Exception as exc:
            print(f"[ERROR] Invalid watch configuration: {exc}", file=sys.stderr)
            return 1

        live_mgr = LiveSessionManager(max_concurrent_sessions=1)
        try:
            session = live_mgr.create_session(watch_req, wait_initial_seconds=0.0)
        except SecurityValidationError as exc:
            print(f"[SECURITY ERROR] ({exc.code}): {exc.message}", file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"[ERROR] Failed to start live watch session: {exc}", file=sys.stderr)
            return 1

        sub_id, ev_queue = session.event_bus.subscribe_sync()
        stop_requested = False

        def _handle_sig(_signum: int, _frame: object) -> None:
            nonlocal stop_requested
            stop_requested = True

        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
        try:
            signal.signal(signal.SIGINT, _handle_sig)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, _handle_sig)
        except (ValueError, OSError):
            pass

        info0 = session.get_info()
        print(
            f"[repodna watch] Monitoring {info0.canonical_root} "
            f"(session={info0.session_id}, backend={info0.watcher_backend.value}, "
            f"debounce={args.debounce_ms}ms) — press Ctrl+C to stop.",
            file=sys.stderr,
            flush=True,
        )

        # Replay initial session_started / buffered events so JSONL consumers never miss startup
        replayed, _, _ = session.event_bus.get_replay_since("0")
        last_seq = 0
        emitted_count = 0
        start_mono = time.monotonic()

        def _emit(env: Any) -> None:
            nonlocal emitted_count
            emitted_count += 1
            if args.format == "jsonl":
                print(env.model_dump_json(), flush=True)
                return

            etype = env.event_type
            p = env.payload
            ts_short = env.timestamp.strftime("%H:%M:%S")
            if etype == LiveEventType.ANALYSIS_COMPLETED:
                print(
                    f"[{ts_short}] VERIFIED ({p.get('analysis_mode_executed', 'auto')}, "
                    f"{p.get('duration_ms', 0)} ms) | files={p.get('total_files', 0)} "
                    f"(reused={p.get('reused_files', 0)}, reparsed={p.get('reparsed_files', 0)}) | "
                    f"edges={p.get('total_edges', 0)} | cycles={p.get('cycle_count', 0)} | "
                    f"health={p.get('health_score', 'N/A')} ({p.get('health_grade', 'N/A')})",
                    flush=True,
                )
            elif etype == LiveEventType.ARCHITECTURE_DELTA:
                if p.get("summary_text"):
                    print(f"[{ts_short}] DELTA: {p['summary_text']}", flush=True)
            elif etype == LiveEventType.ALERT_CREATED:
                print(
                    f"[{ts_short}] ALERT [{str(p.get('severity', 'warning')).upper()}] "
                    f"{p.get('category', '')}: {p.get('title', '')} — {p.get('explanation', '')}",
                    flush=True,
                )
            elif etype == LiveEventType.ALERT_RESOLVED:
                print(
                    f"[{ts_short}] RESOLVED {p.get('category', '')}: {p.get('title', '')}",
                    flush=True,
                )
            elif etype == LiveEventType.ANALYSIS_SUPERSEDED:
                print(
                    f"[{ts_short}] SUPERSEDED: {p.get('reason', 'newer edits detected')} (re-converging)",
                    file=sys.stderr,
                    flush=True,
                )
            elif etype == LiveEventType.ANALYSIS_FAILED:
                print(
                    f"[{ts_short}] ERROR: {p.get('message', 'analysis failed')}",
                    file=sys.stderr,
                    flush=True,
                )

        try:
            for env in replayed:
                if env.sequence > last_seq:
                    last_seq = env.sequence
                    _emit(env)
                    if args.max_events is not None and emitted_count >= args.max_events:
                        stop_requested = True
                        break

            while not stop_requested:
                if args.duration is not None and (time.monotonic() - start_mono) >= args.duration:
                    break
                if args.max_events is not None and emitted_count >= args.max_events:
                    break
                try:
                    item = ev_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if item.sequence <= last_seq:
                    continue
                last_seq = item.sequence
                _emit(item)
        except KeyboardInterrupt:
            pass
        finally:
            session.event_bus.unsubscribe_sync(sub_id)
            session.stop(timeout=4.0)
            try:
                signal.signal(signal.SIGINT, prev_sigint)
                if prev_sigterm is not None and hasattr(signal, "SIGTERM"):
                    signal.signal(signal.SIGTERM, prev_sigterm)
            except (ValueError, OSError):
                pass
            print(
                f"[repodna watch] Stopped cleanly (session={session.session_id}).",
                file=sys.stderr,
                flush=True,
            )
        return 0

    if args.command in ("quality", "complexity", "duplicates", "unused", "test-map"):
        from repodna.quality import (
            FindingStatus,
            QualityIntelligenceEngine,
            export_quality_to_json,
            export_quality_to_sarif,
        )
        from repodna.schemas.models import SeverityLevel

        target_dir = Path(args.target).resolve()
        scan_req = ScanRequest(
            source_type=SourceType.LOCAL,
            target=str(target_dir),
            use_cache=not getattr(args, "no_cache", False),
        )
        analysis = run_repository_analysis(scan_req)
        q_report = QualityIntelligenceEngine.analyze(
            root_path=target_dir,
            analysis=analysis,
            use_cache=not getattr(args, "no_cache", False),
        )

        if args.command == "quality":
            if args.format == "sarif":
                q_out = json.dumps(export_quality_to_sarif(q_report), indent=2)
            elif args.format == "json":
                q_out = export_quality_to_json(q_report, deterministic=False)
            else:
                active = [f for f in q_report.findings if f.status == FindingStatus.ACTIVE]
                q_lines = [
                    f"RepoDNA Deep Code Intelligence — {q_report.repo_name} "
                    f"(ruleset={q_report.ruleset_fingerprint}, cache_hit={q_report.cache_hit}, {q_report.duration_ms} ms)",
                    f"  Findings: {len(active)} active | Complexity symbols: {len(q_report.complexity_metrics)} | "
                    f"Clone groups: {q_report.duplicates.total_clone_groups} | "
                    f"Unused candidates: {len(q_report.unused_candidates)} | "
                    f"Security signals: {len(q_report.security_signals)}",
                ]
                for f in active[:25]:
                    q_lines.append(f"  [{f.severity.value.upper():8s}] {f.rule_id} {f.file_path}:{f.line_start} — {f.explanation}")
                q_out = "\n".join(q_lines)

            if getattr(args, "output", None):
                out_p = Path(args.output).resolve()
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(q_out, encoding="utf-8")
                print(f"Quality report written to {out_p}")
            else:
                print(q_out)

            fail_sev = getattr(args, "fail_on_severity", None)
            if fail_sev:
                rank = {SeverityLevel.CRITICAL: 0, SeverityLevel.WARNING: 1, SeverityLevel.INFO: 2}
                thresh = rank[SeverityLevel(fail_sev)]
                if any(
                    f.status == FindingStatus.ACTIVE and rank.get(f.severity, 3) <= thresh
                    for f in q_report.findings
                ):
                    return 1
            return 0

        if args.command == "complexity":
            c_items = q_report.complexity_metrics[: max(1, int(args.limit))]
            if args.format == "json":
                print(json.dumps([m.model_dump(mode="json") for m in c_items], indent=2))
            else:
                print(f"Complexity Hotspots ({len(c_items)}/{len(q_report.complexity_metrics)}):")
                for m in c_items:
                    cc_str = str(m.cyclomatic_complexity) if m.cyclomatic_complexity is not None else "UNKNOWN"
                    print(
                        f"  CC={cc_str:>4s}  NW={str(m.nesting_weighted_complexity):>4s}  "
                        f"nest={str(m.max_nesting_depth):>2s}  {m.file_path}:{m.line_start}  {m.qualified_name or m.symbol_name}"
                    )
            return 0

        if args.command == "duplicates":
            if args.format == "json":
                print(json.dumps(q_report.duplicates.model_dump(mode="json"), indent=2))
            else:
                print(
                    f"Duplicate Groups: {q_report.duplicates.total_clone_groups} "
                    f"(min_tokens={q_report.duplicates.min_tokens_threshold}, incomplete={q_report.duplicates.incomplete_coverage})"
                )
                for g in q_report.duplicates.groups[:30]:
                    locs_str = ", ".join(f"{loc.file_path}:{loc.line_start}-{loc.line_end}" for loc in g.locations[:4])
                    print(f"  [{g.clone_type.value}] {g.clone_group_id} ({g.token_count} toks x {g.occurrence_count}) -> {locs_str}")
            return 0

        if args.command == "unused":
            u_items = q_report.unused_candidates[: max(1, int(args.limit))]
            if args.format == "json":
                print(json.dumps([u.model_dump(mode="json") for u in u_items], indent=2))
            else:
                print(f"Conservative Unused Code Candidates ({len(u_items)}/{len(q_report.unused_candidates)}):")
                for u in u_items:
                    print(f"  [{u.confidence.value.upper():6s}] {u.file_path}:{u.line_start} {u.qualified_name or u.symbol_name} ({u.category.value})")
            return 0

        if args.command == "test-map":
            tm = q_report.test_mapping
            t_items = tm.entries[: max(1, int(args.limit))]
            if args.format == "json":
                print(json.dumps(tm.model_dump(mode="json"), indent=2))
            else:
                print(
                    f"Static Test Mapping (NOT runtime coverage): tests={tm.total_test_files}, "
                    f"direct={tm.direct_mapped_count}, indirect={tm.indirect_mapped_count}, "
                    f"naming={tm.naming_candidate_count}, none={tm.no_observed_relationship_count}"
                )
                for tm_entry in t_items:
                    print(
                        f"  [{tm_entry.relationship_kind.value:26s}] {tm_entry.production_file} -> "
                        f"{', '.join(tm_entry.mapped_test_files[:3]) or '-'}"
                    )
            return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
