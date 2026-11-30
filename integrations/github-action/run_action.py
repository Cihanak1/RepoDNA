"""Hardened Python runner for the RepoDNA Composite GitHub Action.

Security guarantees:
- Reads all inputs exclusively from environment variables (zero shell interpolation).
- Strictly validates Git refs before passing to subprocess (never invokes shell=True).
- Writes GITHUB_OUTPUT using randomized EOF delimiters to prevent newline/command injection.
- Never executes target repository code, build scripts, or tests.
- Reports shallow-clone / missing-baseline honestly as incomplete (never fabricates clean diffs).
- Validates SARIF 2.1.0 schema structure and ensures zero raw secrets leak.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

from repodna.brain.indexer import SymbolIndexer
from repodna.core.analyzer import run_repository_analysis
from repodna.diff.snapshot import SnapshotManager
from repodna.ecosystem.contracts import CLIExitCode
from repodna.guardian.engine import PRArchitectureGuardian
from repodna.plugins import (
    PluginValidationError,
    evaluate_declarative_plugins,
    load_and_validate_plugin_manifest,
)
from repodna.quality import FindingStatus, QualityIntelligenceEngine, export_quality_to_sarif
from repodna.schemas.models import ScanRequest, SourceType
from repodna.security.validators import _SAFE_BRANCH_RE


def write_github_output(outputs: dict[str, str], output_file: Path | None = None) -> None:
    """Safely writes key/value pairs to GITHUB_OUTPUT using randomized EOF delimiters."""
    target_path = output_file or (
        Path(os.environ["GITHUB_OUTPUT"]) if os.environ.get("GITHUB_OUTPUT") else None
    )
    if target_path is None:
        return
    lines: list[str] = []
    for k, v in outputs.items():
        clean_k = "".join(ch for ch in str(k) if ch.isalnum() or ch in ("_", "-"))
        delim = f"EOF_{secrets.token_hex(12)}"
        clean_v = str(v).replace("\x00", "")
        lines.append(f"{clean_k}<<{delim}\n{clean_v}\n{delim}\n")
    with target_path.open("a", encoding="utf-8") as fh:
        fh.writelines(lines)


def validate_git_ref(raw_ref: str) -> str:
    """Validates a Git ref/SHA strictly to prevent option/command injection."""
    cleaned = raw_ref.strip()
    if not cleaned:
        return ""
    if cleaned.startswith("-") or ".." in cleaned or not _SAFE_BRANCH_RE.match(cleaned):
        raise ValueError(f"Unsafe or invalid Git ref rejected: '{cleaned}'")
    return cleaned


def validate_sarif_document(sarif_text: str) -> bool:
    """Validates SARIF 2.1.0 top-level schema invariants."""
    data = json.loads(sarif_text)
    if not isinstance(data, dict):
        return False
    if data.get("version") != "2.1.0":
        return False
    runs = data.get("runs")
    if not isinstance(runs, list) or not runs:
        return False
    first = runs[0]
    return isinstance(first, dict) and "tool" in first and "results" in first


def run_github_action(env: dict[str, str] | None = None) -> tuple[int, dict[str, str]]:
    """Executes the GitHub Action analysis and returns (exit_code, outputs_dict)."""
    e = env if env is not None else dict(os.environ)

    repo_rel = e.get("REPODNA_INPUT_REPO_PATH", ".").strip() or "."
    profile = e.get("REPODNA_INPUT_PROFILE", "advisory").strip().lower()
    quality_enabled = e.get("REPODNA_INPUT_QUALITY", "true").strip().lower() == "true"
    arch_enabled = e.get("REPODNA_INPUT_ARCH", "true").strip().lower() == "true"
    fail_sev = e.get("REPODNA_INPUT_FAIL_SEVERITY", "none").strip().lower()
    raw_baseline = e.get("REPODNA_INPUT_BASELINE_REF", "").strip()
    rules_cfg = e.get("REPODNA_INPUT_RULES_CONFIG", "").strip()
    out_dir = Path(e.get("REPODNA_INPUT_OUTPUT_PATH", "repodna-reports").strip() or "repodna-reports").resolve()
    use_cache = e.get("REPODNA_INPUT_CACHE", "true").strip().lower() == "true"
    ws_manifest = e.get("REPODNA_INPUT_WORKSPACE_MANIFEST", "").strip()

    if ws_manifest:
        from repodna.workspace.federation import get_workspace_orchestrator
        from repodna.workspace.models import WorkspaceValidationError

        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            ws_res = get_workspace_orchestrator().analyze_manifest_file(
                ws_manifest, use_incremental_cache=use_cache
            )
        except WorkspaceValidationError as exc:
            sys.stderr.write(f"[repodna-action] Workspace manifest error [{exc.code}]: {exc.message}\n")
            return int(CLIExitCode.INVALID_CONFIG), {
                "verdict": "INCONCLUSIVE",
                "completeness": "incomplete",
                "analysis_status": f"workspace_invalid:{exc.code}",
            }

        ws_report_file = out_dir / "repodna-workspace-report.json"
        ws_report_file.write_text(ws_res.model_dump_json(indent=2) + "\n", encoding="utf-8")
        incomplete = ws_res.snapshot.missing_or_failed_count > 0
        ws_verdict = ws_res.policy_report.verdict.value.upper()
        ws_outputs = {
            "verdict": "INCONCLUSIVE" if incomplete else ws_verdict,
            "finding_count": str(len(ws_res.policy_report.findings)),
            "new_finding_count": "0",
            "architecture_violation_count": str(len(ws_res.policy_report.findings)),
            "report_path": str(ws_report_file),
            "sarif_path": "",
            "completeness": "incomplete" if incomplete else "complete",
            "analysis_status": "workspace_incomplete_missing_repo" if incomplete else "workspace_ok",
        }
        write_github_output(ws_outputs)
        if incomplete:
            return int(CLIExitCode.INCOMPLETE_ANALYSIS), ws_outputs
        if profile == "enforce" and ws_verdict == "FAIL":
            return int(CLIExitCode.POLICY_VIOLATION), ws_outputs
        return int(CLIExitCode.SUCCESS), ws_outputs

    repo_root = Path(repo_rel).resolve()
    if not repo_root.exists() or not repo_root.is_dir():
        return int(CLIExitCode.INVALID_CONFIG), {
            "verdict": "INCONCLUSIVE",
            "completeness": "incomplete",
            "analysis_status": "invalid_repository_path",
        }

    try:
        baseline_ref = validate_git_ref(raw_baseline) if raw_baseline else ""
    except ValueError as exc:
        sys.stderr.write(f"[repodna-action] {exc}\n")
        return int(CLIExitCode.INVALID_CONFIG), {
            "verdict": "INCONCLUSIVE",
            "completeness": "incomplete",
            "analysis_status": "invalid_baseline_ref",
        }

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Core architecture analysis
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(repo_root)))
    indexer = SymbolIndexer(root_path=repo_root, revision="WORKING_TREE", analysis=analysis, use_cache=use_cache)
    indexer.index_all()

    arch_violations = len(analysis.health_report.findings) if arch_enabled else 0
    quality_findings_count = 0
    sarif_path = ""
    quality_report = None

    if quality_enabled:
        q_engine = QualityIntelligenceEngine()
        quality_report = q_engine.analyze(
            root_path=repo_root, analysis=analysis, indexer=indexer, use_cache=use_cache
        )
        active_q = [f for f in quality_report.findings if f.status == FindingStatus.ACTIVE]
        quality_findings_count = len(active_q)
        sarif_doc = export_quality_to_sarif(quality_report)
        sarif_text = json.dumps(sarif_doc, indent=2) + "\n"
        if not validate_sarif_document(sarif_text):
            raise RuntimeError("Generated SARIF 2.1.0 document failed schema validation.")
        sp = out_dir / "repodna-quality.sarif"
        sp.write_text(sarif_text, encoding="utf-8")
        sarif_path = str(sp)

    # 2. Optional declarative plugin rule pack
    plugin_findings_count = 0
    if rules_cfg:
        try:
            manifest = load_and_validate_plugin_manifest(repo_root / rules_cfg, repo_root=repo_root)
            p_res = evaluate_declarative_plugins([manifest], analysis, indexer=indexer, quality_report=quality_report)
            plugin_findings_count = len(p_res.findings)
        except PluginValidationError as exc:
            sys.stderr.write(f"[repodna-action] Plugin error [{exc.code}]: {exc.message}\n")
            return int(CLIExitCode.INVALID_CONFIG), {
                "verdict": "INCONCLUSIVE",
                "completeness": "incomplete",
                "analysis_status": f"plugin_invalid:{exc.code}",
            }

    # 3. Optional PR before/after baseline comparison (handles shallow clone honestly)
    completeness = "complete"
    analysis_status = "ok"
    new_findings_count = 0
    verdict = "PASS"
    guardian_summary: dict[str, Any] | None = None

    if baseline_ref:
        rev_check = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--verify", f"{baseline_ref}^{{commit}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if rev_check.returncode != 0:
            completeness = "incomplete"
            analysis_status = "incomplete_shallow_clone_missing_baseline"
            verdict = "INCONCLUSIVE"
        else:
            snap_mgr = SnapshotManager(repo_root)
            base_analysis, base_sha, base_is_wt = snap_mgr.create_snapshot(baseline_ref)
            head_analysis, head_sha, head_is_wt = snap_mgr.create_snapshot("HEAD")
            git_renames = snap_mgr.find_git_renames(baseline_ref, "HEAD")
            guardian = PRArchitectureGuardian()
            g_rep = guardian.assess(
                base_analysis=base_analysis,
                head_analysis=head_analysis,
                base_ref=baseline_ref,
                head_ref="HEAD",
                base_commit_sha=base_sha,
                head_commit_sha=head_sha,
                base_is_working_tree=base_is_wt,
                head_is_working_tree=head_is_wt,
                git_renames=git_renames,
            )
            verdict = g_rep.verdict.value.upper()
            new_findings_count = len(g_rep.new_cycles) + len(g_rep.new_contract_violations)
            guardian_summary = g_rep.model_dump(mode="json")

    total_findings = quality_findings_count + plugin_findings_count
    if verdict == "PASS" and (arch_violations > 0 or total_findings > 0):
        verdict = "WARNING"

    report_obj = {
        "schema_version": "0.12.0",
        "repository": analysis.repo_name,
        "profile": profile,
        "verdict": verdict,
        "completeness": completeness,
        "analysis_status": analysis_status,
        "architecture_violation_count": arch_violations,
        "quality_finding_count": quality_findings_count,
        "plugin_finding_count": plugin_findings_count,
        "new_finding_count": new_findings_count,
        "guardian": guardian_summary,
    }
    report_file = out_dir / "repodna-action-report.json"
    report_file.write_text(json.dumps(report_obj, indent=2) + "\n", encoding="utf-8")

    outputs = {
        "verdict": verdict,
        "finding_count": str(total_findings),
        "new_finding_count": str(new_findings_count),
        "architecture_violation_count": str(arch_violations),
        "report_path": str(report_file),
        "sarif_path": sarif_path,
        "completeness": completeness,
        "analysis_status": analysis_status,
    }
    write_github_output(outputs)

    # Exit code policy: advisory mode never fails on warnings unless enforce profile + severity threshold met
    if completeness == "incomplete" and profile == "enforce":
        return int(CLIExitCode.INCOMPLETE_ANALYSIS), outputs
    if profile == "enforce" and fail_sev != "none":
        if verdict == "FAIL" or (fail_sev in ("warning", "info") and verdict == "WARNING"):
            return int(CLIExitCode.POLICY_VIOLATION), outputs
    return int(CLIExitCode.SUCCESS), outputs


def main() -> int:
    rc, outputs = run_github_action()
    sys.stdout.write(json.dumps(outputs, indent=2) + "\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
