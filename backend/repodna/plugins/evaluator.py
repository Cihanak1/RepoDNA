"""Bounded Zero-Execution Declarative Plugin Rule Evaluator for RepoDNA v0.12.0.

Evaluates validated DeclarativePluginManifest rules against AnalysisResult, SymbolIndexer,
and optional QualityReport without importing or executing any repository or plugin code.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable

from repodna.brain.indexer import SymbolIndexer
from repodna.plugins.models import (
    MAX_EVAL_TIME_MS,
    MAX_FINDINGS_PER_RULE,
    DeclarativePluginManifest,
    DeclarativeRule,
    PluginEvaluationResult,
    PluginFinding,
    PluginRuleKind,
)
from repodna.plugins.validator import compute_plugins_fingerprint, validate_safe_regex
from repodna.quality.models import QualityReport
from repodna.schemas.models import AnalysisResult, FileNode


def _make_finding_id(plugin_id: str, rule_id: str, file_path: str, symbol: str | None, line: int) -> str:
    raw = f"{plugin_id}|{rule_id}|{file_path}|{symbol or ''}|{line}"
    return f"pf_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:14]}"


def _lang_matches(rule: DeclarativeRule, file_lang: str) -> bool:
    if not rule.languages:
        return True
    fl = (file_lang or "").strip().lower()
    return any(rl.strip().lower() in fl or fl in rl.strip().lower() for rl in rule.languages)


def evaluate_declarative_plugins(
    manifests: list[DeclarativePluginManifest],
    analysis: AnalysisResult,
    indexer: SymbolIndexer | None = None,
    quality_report: QualityReport | None = None,
    *,
    max_eval_time_ms: int = MAX_EVAL_TIME_MS,
    is_cancelled: Callable[[], bool] | None = None,
) -> PluginEvaluationResult:
    """Evaluates declarative rule packs with strict time, finding-count, and isolation bounds."""
    t0 = time.perf_counter()
    fingerprint = compute_plugins_fingerprint(manifests)
    findings: list[PluginFinding] = []
    truncated_rules: list[str] = []
    errors: list[str] = []
    evaluated_ids: list[str] = []

    # Reject duplicate plugin_ids safely
    seen_plugins: set[str] = set()
    files_by_id = {f.id: f for f in analysis.files}

    for manifest in manifests:
        if manifest.plugin_id in seen_plugins:
            errors.append(f"Duplicate plugin_id '{manifest.plugin_id}' skipped.")
            continue
        seen_plugins.add(manifest.plugin_id)
        evaluated_ids.append(f"{manifest.plugin_id}@{manifest.plugin_version}")

        for rule in manifest.rules:
            if not rule.enabled:
                continue
            if is_cancelled and is_cancelled():
                errors.append("Plugin evaluation cancelled.")
                break
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if elapsed_ms > max_eval_time_ms:
                truncated_rules.append(f"{manifest.plugin_id}:{rule.rule_id} (time_limit)")
                break

            try:
                rule_hits = _eval_single_rule(
                    manifest, rule, analysis, files_by_id, indexer, quality_report
                )
                if len(rule_hits) > MAX_FINDINGS_PER_RULE:
                    truncated_rules.append(f"{manifest.plugin_id}:{rule.rule_id}")
                    rule_hits = rule_hits[:MAX_FINDINGS_PER_RULE]
                findings.extend(rule_hits)
            except Exception as exc:
                # Plugin failure MUST NEVER crash core analysis
                errors.append(f"Rule '{manifest.plugin_id}:{rule.rule_id}' failed safely: {exc}")

    # Deterministic ordering
    findings.sort(key=lambda f: (f.severity, f.plugin_id, f.rule_id, f.file_path, f.line_start, f.finding_id))
    return PluginEvaluationResult(
        plugins_evaluated=evaluated_ids,
        plugins_fingerprint=fingerprint,
        findings=findings,
        truncated_rules=sorted(set(truncated_rules)),
        errors=errors,
        duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
    )


def _eval_single_rule(
    manifest: DeclarativePluginManifest,
    rule: DeclarativeRule,
    analysis: AnalysisResult,
    files_by_id: dict[str, FileNode],
    indexer: SymbolIndexer | None,
    quality_report: QualityReport | None,
) -> list[PluginFinding]:
    hits: list[PluginFinding] = []
    params = rule.params

    if rule.kind == PluginRuleKind.PROHIBITED_DEPENDENCY_DIRECTION:
        src_prefix = str(params.get("from_prefix", "")).replace("\\", "/").strip("/")
        dst_prefix = str(params.get("to_prefix", "")).replace("\\", "/").strip("/")
        if not src_prefix or not dst_prefix:
            return hits
        for f in analysis.files:
            if not _lang_matches(rule, f.language):
                continue
            if f.id == src_prefix or f.id.startswith(src_prefix + "/"):
                for imp in sorted(f.imports_internal):
                    if imp == dst_prefix or imp.startswith(dst_prefix + "/"):
                        hits.append(
                            PluginFinding(
                                finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, f.id, imp, 1),
                                plugin_id=manifest.plugin_id,
                                plugin_version=manifest.plugin_version,
                                rule_id=rule.rule_id,
                                kind=rule.kind,
                                severity=rule.severity,
                                file_path=f.id,
                                line_start=1,
                                line_end=1,
                                message=f"Prohibited dependency direction: '{f.id}' imports '{imp}' ({src_prefix} -> {dst_prefix}).",
                                remediation=rule.remediation,
                            )
                        )

    elif rule.kind == PluginRuleKind.FORBIDDEN_IMPORT:
        pat_str = str(params.get("import_pattern", ""))
        if not pat_str:
            return hits
        rx = validate_safe_regex(pat_str)
        for f in analysis.files:
            if not _lang_matches(rule, f.language):
                continue
            all_imps = [*f.imports_internal, *f.imports_external]
            for imp in sorted(set(all_imps)):
                if rx.search(imp):
                    hits.append(
                        PluginFinding(
                            finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, f.id, imp, 1),
                            plugin_id=manifest.plugin_id,
                            plugin_version=manifest.plugin_version,
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            file_path=f.id,
                            line_start=1,
                            line_end=1,
                            message=f"Forbidden import '{imp}' matched pattern '{pat_str}' in '{f.id}'.",
                            remediation=rule.remediation,
                        )
                    )

    elif rule.kind == PluginRuleKind.REQUIRED_BOUNDARY:
        layer_prefix = str(params.get("layer_prefix", "")).replace("\\", "/").strip("/")
        allowed_targets = [str(p).replace("\\", "/").strip("/") for p in params.get("allowed_target_prefixes", [])]
        if not layer_prefix:
            return hits
        for f in analysis.files:
            if not _lang_matches(rule, f.language):
                continue
            if f.id == layer_prefix or f.id.startswith(layer_prefix + "/"):
                for imp in sorted(f.imports_internal):
                    if imp == layer_prefix or imp.startswith(layer_prefix + "/"):
                        continue
                    if not any(imp == a or imp.startswith(a + "/") for a in allowed_targets):
                        hits.append(
                            PluginFinding(
                                finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, f.id, imp, 1),
                                plugin_id=manifest.plugin_id,
                                plugin_version=manifest.plugin_version,
                                rule_id=rule.rule_id,
                                kind=rule.kind,
                                severity=rule.severity,
                                file_path=f.id,
                                line_start=1,
                                line_end=1,
                                message=f"Boundary violation: '{f.id}' imports '{imp}' outside allowed prefixes {allowed_targets}.",
                                remediation=rule.remediation,
                            )
                        )

    elif rule.kind == PluginRuleKind.NAMING_CONVENTION and indexer is not None:
        pat_str = str(params.get("required_pattern", ""))
        symbol_kinds = {str(k).lower() for k in params.get("symbol_kinds", [])}
        if not pat_str:
            return hits
        rx = validate_safe_regex(pat_str)
        for fid, syms in sorted(indexer._symbols_by_file.items()):
            for sym in syms:
                if not _lang_matches(rule, sym.language):
                    continue
                if symbol_kinds and sym.kind.value.lower() not in symbol_kinds:
                    continue
                if sym.name.startswith("__") and sym.name.endswith("__"):
                    continue
                if not rx.match(sym.name):
                    hits.append(
                        PluginFinding(
                            finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, fid, sym.name, sym.line_start),
                            plugin_id=manifest.plugin_id,
                            plugin_version=manifest.plugin_version,
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            file_path=fid,
                            line_start=sym.line_start,
                            line_end=sym.line_end,
                            symbol_name=sym.name,
                            message=f"Symbol '{sym.name}' ({sym.kind.value}) does not match naming pattern '{pat_str}'.",
                            remediation=rule.remediation,
                            evidence_id=sym.evidence_id,
                        )
                    )

    elif rule.kind == PluginRuleKind.SYMBOL_VISIBILITY and indexer is not None:
        max_public_per_file = int(params.get("max_exported_symbols_per_file", 50))
        for fid, syms in sorted(indexer._symbols_by_file.items()):
            exported = [s for s in syms if s.is_exported and _lang_matches(rule, s.language)]
            if len(exported) > max_public_per_file:
                hits.append(
                    PluginFinding(
                        finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, fid, None, 1),
                        plugin_id=manifest.plugin_id,
                        plugin_version=manifest.plugin_version,
                        rule_id=rule.rule_id,
                        kind=rule.kind,
                        severity=rule.severity,
                        file_path=fid,
                        line_start=1,
                        line_end=1,
                        message=f"File '{fid}' exports {len(exported)} symbols (threshold: {max_public_per_file}).",
                        remediation=rule.remediation,
                    )
                )

    elif rule.kind == PluginRuleKind.COMPLEXITY_THRESHOLD and quality_report is not None:
        max_cc = int(params.get("max_cyclomatic", 15))
        max_len = int(params.get("max_function_length", 120))
        for cm in quality_report.complexity_metrics:
            if not _lang_matches(rule, cm.language):
                continue
            cc = cm.cyclomatic_complexity
            if (cc is not None and cc > max_cc) or cm.function_length > max_len:
                hits.append(
                    PluginFinding(
                        finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, cm.file_path, cm.symbol_name, cm.line_start),
                        plugin_id=manifest.plugin_id,
                        plugin_version=manifest.plugin_version,
                        rule_id=rule.rule_id,
                        kind=rule.kind,
                        severity=rule.severity,
                        file_path=cm.file_path,
                        line_start=cm.line_start,
                        line_end=cm.line_end,
                        symbol_name=cm.symbol_name,
                        message=(
                            f"Symbol '{cm.symbol_name}' exceeds plugin complexity threshold "
                            f"(CC={cc}/{max_cc}, length={cm.function_length}/{max_len})."
                        ),
                        remediation=rule.remediation,
                        evidence_id=cm.evidence_id,
                    )
                )

    elif rule.kind == PluginRuleKind.PROHIBITED_AST_CONSTRUCT and indexer is not None:
        pat_str = str(params.get("forbidden_pattern", ""))
        if not pat_str:
            return hits
        rx = validate_safe_regex(pat_str)
        for fid, syms in sorted(indexer._symbols_by_file.items()):
            for sym in syms:
                if not _lang_matches(rule, sym.language):
                    continue
                sig_text = sym.signature or sym.name
                if rx.search(sig_text):
                    hits.append(
                        PluginFinding(
                            finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, fid, sym.name, sym.line_start),
                            plugin_id=manifest.plugin_id,
                            plugin_version=manifest.plugin_version,
                            rule_id=rule.rule_id,
                            kind=rule.kind,
                            severity=rule.severity,
                            file_path=fid,
                            line_start=sym.line_start,
                            line_end=sym.line_end,
                            symbol_name=sym.name,
                            message=f"Prohibited AST signature pattern '{pat_str}' matched on '{sym.name}'.",
                            remediation=rule.remediation,
                            evidence_id=sym.evidence_id,
                        )
                    )

    elif rule.kind == PluginRuleKind.TEST_RELATIONSHIP and quality_report is not None:
        target_prefix = str(params.get("production_prefix", "")).replace("\\", "/").strip("/")
        for entry in quality_report.test_mapping.entries:
            if not _lang_matches(rule, entry.language):
                continue
            if target_prefix and not (entry.production_file == target_prefix or entry.production_file.startswith(target_prefix + "/")):
                continue
            if entry.relationship_kind.value == "no_observed_relationship":
                hits.append(
                    PluginFinding(
                        finding_id=_make_finding_id(manifest.plugin_id, rule.rule_id, entry.production_file, None, 1),
                        plugin_id=manifest.plugin_id,
                        plugin_version=manifest.plugin_version,
                        rule_id=rule.rule_id,
                        kind=rule.kind,
                        severity=rule.severity,
                        file_path=entry.production_file,
                        line_start=1,
                        line_end=1,
                        message=f"No static test relationship observed for '{entry.production_file}' (static check, not runtime coverage).",
                        remediation=rule.remediation,
                    )
                )

    _ = files_by_id
    return hits
