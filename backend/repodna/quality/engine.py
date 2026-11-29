"""Unified Deep Code Intelligence Orchestrator integrating v0.8.0 Cache & Repository Brain."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from repodna.brain.indexer import SymbolIndexer
from repodna.parsers.capabilities import (
    CapabilityLevel,
    get_full_capability_matrix,
    get_language_capability,
)
from repodna.parsers.treesitter_parser import _TS_AVAILABLE, _init_treesitter_parsers
from repodna.performance.cache import PersistentPerformanceCache, get_performance_cache
from repodna.performance.identity import get_parser_and_grammar_fingerprint
from repodna.performance.parallel import read_and_hash_files_parallel
from repodna.quality.complexity import analyze_file_complexity
from repodna.quality.config import get_rule_config, load_quality_config
from repodna.quality.debt import compute_technical_debt
from repodna.quality.duplicates import detect_duplicates
from repodna.quality.models import (
    QUALITY_ENGINE_VERSION,
    QUALITY_SCHEMA_VERSION,
    QualityReport,
    SecuritySignal,
    SymbolComplexityMetric,
)
from repodna.quality.rules import evaluate_quality_rules
from repodna.quality.security_signals import analyze_file_security_signals
from repodna.quality.test_mapping import build_static_test_mapping
from repodna.quality.unused import analyze_unused_candidates
from repodna.schemas.models import AnalysisResult


def _compute_quality_cache_key(
    *,
    snapshot_identity: str,
    parser_fp: str,
    ruleset_fingerprint: str,
) -> str:
    raw = f"qual|{QUALITY_SCHEMA_VERSION}|{QUALITY_ENGINE_VERSION}|{snapshot_identity}|{parser_fp}|{ruleset_fingerprint}"
    return f"qual_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]}"


class QualityIntelligenceEngine:
    """
    Runs Deep Code Intelligence (Complexity, Type-1/Type-2 Duplicates, Conservative Unused Candidates,
    Static Test Mapping, Bounded AST Security Signals, Configurable Rules, and Explainable Debt)
    reusing the existing `SymbolIndexer` and v0.8.0 `PersistentPerformanceCache`.
    """

    @classmethod
    def analyze(
        cls,
        *,
        root_path: Path | str,
        analysis: AnalysisResult,
        indexer: SymbolIndexer | None = None,
        use_cache: bool = True,
        cache: PersistentPerformanceCache | None = None,
    ) -> QualityReport:
        t0 = time.perf_counter()
        resolved_root = Path(root_path).resolve()
        config, ruleset_fp = load_quality_config(resolved_root)
        snap_id = analysis.performance.snapshot_identity if analysis.performance else None
        parser_fp = get_parser_and_grammar_fingerprint()

        active_cache: PersistentPerformanceCache | None = None
        cache_key: str | None = None
        if use_cache and snap_id:
            active_cache = cache if cache is not None else get_performance_cache()
            cache_key = _compute_quality_cache_key(
                snapshot_identity=snap_id,
                parser_fp=parser_fp,
                ruleset_fingerprint=ruleset_fp,
            )
            cached_raw = active_cache.get_quality_report(cache_key)
            if cached_raw is not None:
                try:
                    cached_report = QualityReport.model_validate_json(cached_raw)
                    return cached_report.model_copy(
                        update={
                            "analysis_id": analysis.analysis_id,
                            "cache_hit": True,
                            "duration_ms": max(1, int((time.perf_counter() - t0) * 1000)),
                        }
                    )
                except Exception:
                    pass

        phase_ms: dict[str, float] = {}

        # Phase 1: Reuse or build SymbolIndexer (single symbol index, never duplicated)
        t_idx = time.perf_counter()
        if indexer is None:
            indexer = SymbolIndexer(
                root_path=resolved_root,
                revision=analysis.git_insights.commit_sha if analysis.git_insights else "WORKING_TREE",
                analysis=analysis,
                use_cache=use_cache,
                cache=active_cache,
            )
            indexer.index_all()
        phase_ms["symbol_index"] = round((time.perf_counter() - t_idx) * 1000, 2)

        # Phase 2: Parallel bounded read of source files
        t_read = time.perf_counter()
        disk_files: list[tuple[Path, str, int]] = []
        lang_by_file: dict[str, str] = {}
        for fnode in analysis.files:
            lang_by_file[fnode.id] = fnode.language
            fp = resolved_root / fnode.id
            if fp.is_file():
                disk_files.append((fp, fnode.id, max(1, fnode.size_bytes)))
        read_res, _ = read_and_hash_files_parallel(disk_files, max_file_size_bytes=4 * 1024 * 1024)
        content_by_file: dict[str, str] = {}
        for rel_path, content, _enc, _sha, _sz, err in read_res:
            if err is None and content is not None:
                content_by_file[rel_path] = content
        phase_ms["file_read"] = round((time.perf_counter() - t_read) * 1000, 2)

        all_symbols = list(indexer._symbols_by_id.values())
        symbols_by_file = dict(indexer._symbols_by_file)
        all_refs = list(indexer._raw_references)

        # Phase 3: Complexity Engine
        t_cc = time.perf_counter()
        complexity_metrics: list[SymbolComplexityMetric] = []
        supported_cnt = 0
        unsupported_cnt = 0
        syntax_err_cnt = 0
        for fnode in analysis.files:
            cap = get_language_capability(fnode.language)
            if cap.parsing == CapabilityLevel.UNSUPPORTED:
                unsupported_cnt += 1
            else:
                supported_cnt += 1
            content = content_by_file.get(fnode.id)
            if content is None:
                continue
            fsyms = symbols_by_file.get(fnode.id, [])
            if any(s.has_syntax_error for s in fsyms):
                syntax_err_cnt += 1
            complexity_metrics.extend(
                analyze_file_complexity(
                    file_path=fnode.id,
                    content=content,
                    language=fnode.language,
                    symbols=fsyms,
                )
            )
        complexity_metrics.sort(
            key=lambda m: (-(m.cyclomatic_complexity or -1), m.file_path, m.line_start)
        )
        phase_ms["complexity"] = round((time.perf_counter() - t_cc) * 1000, 2)

        # Phase 4: Duplicate Detection (Type-1 & Type-2 Winnowing)
        t_dup = time.perf_counter()
        r5 = get_rule_config(config, "QUAL-005")
        min_toks = r5.min_clone_tokens if r5.min_clone_tokens is not None else 50
        dup_inputs = [
            (fnode.id, fnode.language, content_by_file[fnode.id])
            for fnode in analysis.files
            if fnode.id in content_by_file
            and get_language_capability(fnode.language).duplicates != CapabilityLevel.UNSUPPORTED
        ]
        duplicates = detect_duplicates(dup_inputs, min_tokens=min_toks)
        phase_ms["duplicates"] = round((time.perf_counter() - t_dup) * 1000, 2)

        # Phase 5: Conservative Unused-Code Candidates
        t_un = time.perf_counter()
        ast_incomplete = (
            analysis.transparency.ast_loc_coverage_pct < 80.0
            or analysis.transparency.truncated_by_limits
            or unsupported_cnt > 0
        )
        unused_candidates = analyze_unused_candidates(
            symbols=all_symbols,
            references=all_refs,
            all_file_paths=set(lang_by_file.keys()),
            ast_coverage_incomplete=ast_incomplete,
        )
        phase_ms["unused_candidates"] = round((time.perf_counter() - t_un) * 1000, 2)

        # Phase 6: Static Test Mapping
        t_tm = time.perf_counter()
        test_mapping = build_static_test_mapping(
            analysis=analysis,
            symbols_by_file=symbols_by_file,
            references=all_refs,
            content_by_file=content_by_file,
        )
        phase_ms["test_mapping"] = round((time.perf_counter() - t_tm) * 1000, 2)

        # Phase 7: Bounded AST Security Signals
        t_sec = time.perf_counter()
        security_signals: list[SecuritySignal] = []
        for fnode in analysis.files:
            content = content_by_file.get(fnode.id)
            if content is None:
                continue
            security_signals.extend(
                analyze_file_security_signals(
                    file_path=fnode.id,
                    content=content,
                    language=fnode.language,
                )
            )
        phase_ms["security_signals"] = round((time.perf_counter() - t_sec) * 1000, 2)

        # Phase 8: Quality Rule Evaluation & Explainable Technical Debt
        t_rules = time.perf_counter()
        findings = evaluate_quality_rules(
            analysis=analysis,
            config=config,
            ruleset_fingerprint=ruleset_fp,
            complexity_metrics=complexity_metrics,
            duplicates=duplicates,
            unused_candidates=unused_candidates,
            test_mapping=test_mapping,
            security_signals=security_signals,
        )
        debt = compute_technical_debt(
            findings=findings,
            supported_files_count=supported_cnt,
            total_files_count=len(analysis.files),
            lang_by_file=lang_by_file,
        )
        phase_ms["rules_and_debt"] = round((time.perf_counter() - t_rules) * 1000, 2)

        _init_treesitter_parsers()
        cap_matrix = get_full_capability_matrix(available_grammars=_TS_AVAILABLE)
        limitations = [
            "Static AST analysis only; no target repository code, compilers, or test runners were executed.",
            "Static test mapping does not measure runtime code coverage.",
            "Unused code candidates are conservative review suggestions, not proof of dead code.",
            "Security signals are structural AST patterns without interprocedural taint/dataflow proof.",
        ]
        if duplicates.incomplete_coverage:
            limitations.append(f"Duplicate detection reached resource cap: {duplicates.incomplete_reason}.")
        if syntax_err_cnt > 0:
            limitations.append(f"{syntax_err_cnt} file(s) contained syntax errors and underwent partial AST extraction.")

        total_ms = max(1, int((time.perf_counter() - t0) * 1000))
        report = QualityReport(
            analysis_id=analysis.analysis_id,
            repo_name=analysis.repo_name,
            snapshot_identity=snap_id,
            ruleset_fingerprint=ruleset_fp,
            cache_hit=False,
            duration_ms=total_ms,
            supported_files_count=supported_cnt,
            unsupported_files_count=unsupported_cnt,
            syntax_error_files_count=syntax_err_cnt,
            language_capabilities=cap_matrix,
            findings=findings,
            complexity_metrics=complexity_metrics,
            duplicates=duplicates,
            unused_candidates=unused_candidates,
            test_mapping=test_mapping,
            security_signals=security_signals,
            technical_debt=debt,
            phase_durations_ms=phase_ms,
            limitations=limitations,
        )

        if active_cache is not None and cache_key is not None:
            try:
                active_cache.put_quality_report(
                    quality_key=cache_key,
                    repo_identity=analysis.repo_name,
                    snapshot_identity=snap_id or "",
                    ruleset_fingerprint=ruleset_fp,
                    payload_json=json.dumps(report.model_dump(mode="json")),
                )
            except Exception:
                pass

        return report
