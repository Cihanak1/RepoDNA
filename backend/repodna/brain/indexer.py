"""Repository-wide Symbol Indexer and Cross-Reference Engine for RepoDNA Repository Brain."""

from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path, PurePosixPath

from pydantic import TypeAdapter

from repodna.brain.evidence import EvidenceLedger
from repodna.brain.extractor import DeepSymbolExtractor
from repodna.brain.models import (
    EvidenceReference,
    EvidenceType,
    ReferenceKind,
    ResolutionStatus,
    SymbolDefinition,
    SymbolKind,
    SymbolQueryResponse,
    SymbolReference,
)
from repodna.performance.cache import PersistentPerformanceCache, get_performance_cache
from repodna.performance.identity import (
    CACHE_SCHEMA_VERSION,
    compute_brain_artifact_key,
    get_parser_and_grammar_fingerprint,
)
from repodna.performance.models import CachedBrainFileArtifact
from repodna.performance.parallel import read_and_hash_files_parallel
from repodna.schemas.models import AnalysisResult

_SYM_LIST_ADAPTER: TypeAdapter[list[SymbolDefinition]] = TypeAdapter(list[SymbolDefinition])
_REF_LIST_ADAPTER: TypeAdapter[list[SymbolReference]] = TypeAdapter(list[SymbolReference])
_EV_LIST_ADAPTER: TypeAdapter[list[EvidenceReference]] = TypeAdapter(list[EvidenceReference])


class SymbolIndexer:
    """Maintains indexed symbols and verified cross-module call/import references."""

    def __init__(
        self,
        root_path: Path | str,
        revision: str | None = "WORKING_TREE",
        analysis: AnalysisResult | None = None,
        use_cache: bool = True,
        cache: PersistentPerformanceCache | None = None,
    ) -> None:
        self.root_path = Path(root_path).resolve()
        self.revision = revision or "WORKING_TREE"
        self.analysis = analysis
        self.use_cache = use_cache
        self._cache: PersistentPerformanceCache | None = cache

        self.ledger = EvidenceLedger(repository_revision=self.revision)
        self._symbols_by_id: dict[str, SymbolDefinition] = {}
        self._symbols_by_name: dict[str, list[SymbolDefinition]] = defaultdict(list)
        self._symbols_by_name_lower: dict[str, list[SymbolDefinition]] = defaultdict(list)
        self._symbols_by_file: dict[str, list[SymbolDefinition]] = defaultdict(list)
        self._imports_by_file: dict[str, list[SymbolReference]] = defaultdict(list)
        self._raw_references: list[SymbolReference] = []

        # O(1) stem/specifier lookup indexes (eliminates O(R * F) Path.stem scans)
        self._file_by_stem: dict[str, str] = {}
        self._py_file_by_stem: dict[str, str] = {}
        self._specifier_cache: dict[tuple[str, str], str | None] = {}
        self._brain_cache_hits: int = 0
        self._brain_cache_misses: int = 0

    def index_all(self, max_files: int = 2500) -> None:
        """Indexes all supported source files in the target repository."""
        if self.analysis is not None:
            self._index_from_analysis(self.analysis)
        else:
            self._index_from_filesystem(max_files=max_files)

        self._resolve_cross_references()

    def _hydrate_cached_brain_artifact(
        self,
        file_path: str,
        art: CachedBrainFileArtifact,
    ) -> tuple[list[SymbolDefinition], list[SymbolReference], list[EvidenceReference]]:
        """Reconstruct symbols, references, and revision-consistent evidence items via Rust TypeAdapter."""
        evs = _EV_LIST_ADAPTER.validate_python(art.evidence_items) if art.evidence_items else []
        ev_id_remap: dict[str, str] = {}
        for ev in evs:
            if ev.repository_revision != self.revision:
                old_id = ev.evidence_id
                new_id = EvidenceReference.generate_id(
                    self.revision,
                    ev.file_path,
                    ev.line_start,
                    ev.line_end,
                    ev.evidence_type,
                    ev.symbol_name,
                )
                ev.repository_revision = self.revision
                ev.evidence_id = new_id
                ev_id_remap[old_id] = new_id

        syms = _SYM_LIST_ADAPTER.validate_python(art.symbols) if art.symbols else []
        if ev_id_remap:
            for sym in syms:
                if sym.evidence_id and sym.evidence_id in ev_id_remap:
                    sym.evidence_id = ev_id_remap[sym.evidence_id]

        refs = _REF_LIST_ADAPTER.validate_python(art.references) if art.references else []
        return syms, refs, evs

    def _index_from_analysis(self, analysis: AnalysisResult) -> None:
        """Extracts deep symbols for every internal file discovered in analysis with optional Layer-1B caching."""
        disk_files: list[tuple[Path, str, int]] = []
        fallback_nodes = []
        for file_node in analysis.files:
            file_path = file_node.id
            full_path = self.root_path / file_path
            if full_path.is_file():
                disk_files.append((full_path, file_path, max(1, file_node.size_bytes)))
            else:
                fallback_nodes.append(file_node)

        # Graceful fallback for virtual/demo files not present on disk
        for file_node in fallback_nodes:
            file_path = file_node.id
            if file_node.symbols:
                fallback_syms: list[SymbolDefinition] = []
                fallback_evs: list[EvidenceReference] = []
                for s_item in file_node.symbols:
                    kind_val = s_item.kind.lower() if s_item.kind else "function"
                    try:
                        kind_enum = SymbolKind(kind_val)
                    except Exception:
                        kind_enum = SymbolKind.FUNCTION
                    sym_id = SymbolDefinition.generate_id(file_path, s_item.name, kind_enum.value, s_item.line)
                    ev_id = EvidenceReference.generate_id(
                        self.revision,
                        file_path,
                        s_item.line,
                        s_item.line,
                        "symbol_definition",
                        s_item.name,
                    )
                    ev = EvidenceReference(
                        evidence_id=ev_id,
                        repository_revision=self.revision,
                        file_path=file_path,
                        line_start=s_item.line,
                        line_end=s_item.line,
                        evidence_type=EvidenceType.SYMBOL_DEFINITION,
                        symbol_name=s_item.name,
                        symbol_kind=kind_enum,
                        confidence_reason="Analysis AST symbol node citation",
                    )
                    sym_def = SymbolDefinition(
                        id=sym_id,
                        name=s_item.name,
                        kind=kind_enum,
                        file_path=file_path,
                        line_start=s_item.line,
                        line_end=s_item.line,
                        language=file_node.language,
                        signature=f"{kind_enum.value} {s_item.name}",
                        docstring=None,
                        is_exported=True,
                        evidence_id=ev_id,
                    )
                    fallback_syms.append(sym_def)
                    fallback_evs.append(ev)
                self.add_file_symbols(file_path, fallback_syms, [], fallback_evs)

        if not disk_files:
            return

        # Parallel read + SHA-256 hash of source files
        read_results, _ = read_and_hash_files_parallel(
            discovered_files=disk_files,
            max_file_size_bytes=4 * 1024 * 1024,
        )

        active_cache: PersistentPerformanceCache | None = None
        if self.use_cache:
            active_cache = self._cache if self._cache is not None else get_performance_cache()

        parser_fp = get_parser_and_grammar_fingerprint()
        brain_keys_by_idx: dict[int, str] = {}
        valid_entries: list[tuple[int, str, str, str]] = []  # (idx, rel_path, content, sha256)

        for idx, (rel_path, content, _enc, content_sha, _sz, read_err) in enumerate(read_results):
            if read_err is not None or content is None:
                continue
            valid_entries.append((idx, rel_path, content, content_sha))
            if active_cache is not None:
                brain_keys_by_idx[idx] = compute_brain_artifact_key(
                    content_sha256=content_sha,
                    rel_path=rel_path,
                    parser_fp=parser_fp,
                )

        cached_by_key: dict[str, CachedBrainFileArtifact] = {}
        if active_cache is not None and brain_keys_by_idx:
            cached_by_key, _ = active_cache.get_brain_artifacts_many(brain_keys_by_idx.values())

        new_brain_artifacts: dict[str, CachedBrainFileArtifact] = {}
        for idx, rel_path, content, content_sha in valid_entries:
            bkey = brain_keys_by_idx.get(idx)
            cached_art = cached_by_key.get(bkey) if bkey else None
            if cached_art is not None:
                try:
                    syms, refs, evs = self._hydrate_cached_brain_artifact(rel_path, cached_art)
                    self.add_file_symbols(rel_path, syms, refs, evs)
                    self._brain_cache_hits += 1
                    continue
                except Exception:
                    pass

            try:
                syms, refs, evs = DeepSymbolExtractor.extract_file_symbols(
                    file_path=rel_path,
                    content=content,
                    revision=self.revision,
                )
                self.add_file_symbols(rel_path, syms, refs, evs)
                self._brain_cache_misses += 1
                if active_cache is not None and bkey:
                    new_brain_artifacts[bkey] = CachedBrainFileArtifact(
                        schema_version=CACHE_SCHEMA_VERSION,
                        content_sha256=content_sha,
                        file_path=rel_path,
                        symbols=[s.model_dump(mode="json") for s in syms],
                        references=[r.model_dump(mode="json") for r in refs],
                        evidence_items=[e.model_dump(mode="json") for e in evs],
                    )
            except Exception:
                continue

        if new_brain_artifacts and active_cache is not None:
            active_cache.put_brain_artifacts_many(new_brain_artifacts)

    def _index_from_filesystem(self, max_files: int = 2500) -> None:
        """Walks filesystem extracting symbols up to max_files."""
        count = 0
        ignored = {
            ".git", "node_modules", ".venv", "venv", "dist", "build",
            "__pycache__", ".pytest_cache", ".mypy_cache", "fixtures",
        }
        valid_exts = {
            ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
            ".go", ".rs", ".java", ".cs",
        }

        for root, dirs, files in os.walk(self.root_path):
            dirs[:] = [d for d in dirs if d not in ignored and not d.startswith(".")]
            for f in sorted(files):
                ext = Path(f).suffix.lower()
                if ext not in valid_exts:
                    continue

                full_path = Path(root) / f
                try:
                    rel_path = full_path.relative_to(self.root_path).as_posix()
                    content = full_path.read_text(encoding="utf-8", errors="replace")
                    syms, refs, evs = DeepSymbolExtractor.extract_file_symbols(
                        file_path=rel_path,
                        content=content,
                        revision=self.revision,
                    )
                    self.add_file_symbols(rel_path, syms, refs, evs)
                    count += 1
                    if count >= max_files:
                        return
                except Exception:
                    continue

    def add_file_symbols(
        self,
        file_path: str,
        symbols: list[SymbolDefinition],
        references: list[SymbolReference],
        evidence_items: list[EvidenceReference],
    ) -> None:
        norm_path = file_path.replace("\\", "/").lstrip("/")
        self.ledger.add_bulk(evidence_items)
        # Ensure file is tracked even if it defines no symbols (e.g. index.ts or __init__.py with only re-exports)
        if norm_path not in self._symbols_by_file:
            self._symbols_by_file[norm_path] = []
            stem = PurePosixPath(norm_path).stem
            self._file_by_stem.setdefault(stem, norm_path)
            if norm_path.endswith(".py") and "/" in norm_path:
                py_base = norm_path.rsplit("/", 1)[-1][:-3]
                self._py_file_by_stem.setdefault(py_base, norm_path)
            self._specifier_cache.clear()

        for sym in symbols:
            self._symbols_by_id[sym.id] = sym
            self._symbols_by_name[sym.name].append(sym)
            self._symbols_by_name_lower[sym.name.lower()].append(sym)
            self._symbols_by_file[norm_path].append(sym)

        for ref in references:
            if ref.reference_kind in (ReferenceKind.IMPORT, ReferenceKind.REEXPORT):
                self._imports_by_file[norm_path].append(ref)
            self._raw_references.append(ref)

    def _resolve_module_specifier(self, caller_file: str, specifier: str | None) -> str | None:
        """Resolves an import module specifier to a repo-relative file path in O(1) amortized time."""
        if not specifier:
            return None

        cache_key = (caller_file, specifier)
        if cache_key in self._specifier_cache:
            return self._specifier_cache[cache_key]

        result = self._resolve_module_specifier_uncached(caller_file, specifier)
        self._specifier_cache[cache_key] = result
        return result

    def _resolve_module_specifier_uncached(self, caller_file: str, specifier: str) -> str | None:
        norm_caller_dir = caller_file.rsplit("/", 1)[0] if "/" in caller_file else ""
        sym_files = self._symbols_by_file

        # 1. Relative import (e.g. "./utils", "../pkg/service", ".service")
        if specifier.startswith("."):
            dots = len(specifier) - len(specifier.lstrip("."))
            spec_rest = specifier.lstrip(".")
            dir_parts = norm_caller_dir.split("/") if norm_caller_dir else []
            up_steps = max(0, dots - 1)
            if up_steps > 0:
                dir_parts = dir_parts[:-up_steps] if up_steps <= len(dir_parts) else []
            base_rel = "/".join(dir_parts)

            cand_base = f"{base_rel}/{spec_rest}".strip("/") if base_rel else spec_rest.strip("/")
            for cand in (
                f"{cand_base}.py",
                f"{cand_base}/__init__.py",
                f"{cand_base}.ts",
                f"{cand_base}.tsx",
                f"{cand_base}.js",
                f"{cand_base}/index.ts",
                f"{cand_base}/index.js",
            ):
                norm_c = cand.lstrip("/")
                if norm_c in sym_files:
                    return norm_c

        # 2. Package-style or absolute import (e.g. "service", "app.models", "utils")
        spec_slash = specifier.replace(".", "/").strip("/")
        for cand in (
            f"{spec_slash}.py",
            f"{spec_slash}/__init__.py",
            f"{spec_slash}.ts",
            f"{spec_slash}.tsx",
            f"{spec_slash}.js",
            f"{spec_slash}/index.ts",
            f"{spec_slash}/index.js",
        ):
            if cand in sym_files:
                return cand

        if norm_caller_dir:
            for cand in (
                f"{norm_caller_dir}/{spec_slash}.py",
                f"{norm_caller_dir}/{spec_slash}/__init__.py",
                f"{norm_caller_dir}/{spec_slash}.ts",
                f"{norm_caller_dir}/{spec_slash}.tsx",
                f"{norm_caller_dir}/{spec_slash}.js",
            ):
                if cand in sym_files:
                    return cand

        # 3. O(1) indexed stem/suffix match (exact same first-insertion semantics as prior O(F) scan)
        target_name = spec_slash.rsplit("/", 1)[-1]
        matched_stem = self._file_by_stem.get(target_name)
        if matched_stem is not None:
            return matched_stem
        matched_py = self._py_file_by_stem.get(target_name)
        if matched_py is not None:
            return matched_py

        return None

    def _resolve_cross_references(self) -> None:
        """
        Cross-references raw AST calls and imports against known internal symbol definitions.
        Uses pre-built O(1) per-file symbol/import indexes to eliminate O(R * F) and O(R * S) scans
        while preserving exact 3-state semantics: VERIFIED, CANDIDATE, UNRESOLVED.
        """
        imports_internal_by_file: dict[str, set[str]] = (
            {f.id: set(f.imports_internal) for f in self.analysis.files}
            if self.analysis
            else {}
        )

        # Pre-build O(1) per-file symbol indexes (preserving exact first-occurrence semantics)
        file_first_sym: dict[str, dict[str, SymbolDefinition]] = {}
        file_syms_by_name: dict[str, dict[str, list[SymbolDefinition]]] = {}
        file_top_level_sym: dict[str, dict[str, SymbolDefinition]] = {}
        file_method_sym: dict[str, dict[tuple[str | None, str], SymbolDefinition]] = {}

        for fpath, syms in self._symbols_by_file.items():
            first_map: dict[str, SymbolDefinition] = {}
            by_name: dict[str, list[SymbolDefinition]] = {}
            top_map: dict[str, SymbolDefinition] = {}
            method_map: dict[tuple[str | None, str], SymbolDefinition] = {}
            for s in syms:
                sname = s.name
                if sname not in first_map:
                    first_map[sname] = s
                by_name.setdefault(sname, []).append(s)
                if s.container_name is None and sname not in top_map:
                    top_map[sname] = s
                mkey = (s.container_name, sname)
                if mkey not in method_map:
                    method_map[mkey] = s
            file_first_sym[fpath] = first_map
            file_syms_by_name[fpath] = by_name
            file_top_level_sym[fpath] = top_map
            file_method_sym[fpath] = method_map

        # Pre-build O(1) per-file import indexes (preserving exact first-match order)
        file_aliased_imp: dict[str, dict[str, SymbolReference]] = {}
        file_direct_imp: dict[str, dict[str, SymbolReference]] = {}
        file_qual_imp: dict[str, dict[str, SymbolReference]] = {}
        file_wildcard_imps: dict[str, list[SymbolReference]] = {}
        file_reexp_by_name: dict[str, dict[str, list[SymbolReference]]] = {}

        for fpath, imps in self._imports_by_file.items():
            alias_map: dict[str, SymbolReference] = {}
            direct_map: dict[str, SymbolReference] = {}
            qual_map: dict[str, SymbolReference] = {}
            wildcards: list[SymbolReference] = []
            reexp_map: dict[str, list[SymbolReference]] = {}
            for imp in imps:
                if imp.alias_name and imp.alias_name not in alias_map:
                    alias_map[imp.alias_name] = imp
                if not imp.alias_name and imp.symbol_name not in direct_map:
                    direct_map[imp.symbol_name] = imp
                qname = imp.alias_name or imp.symbol_name
                if qname not in qual_map:
                    qual_map[qname] = imp
                if imp.symbol_name == "*":
                    wildcards.append(imp)
                else:
                    reexp_map.setdefault(qname, []).append(imp)
            file_aliased_imp[fpath] = alias_map
            file_direct_imp[fpath] = direct_map
            file_qual_imp[fpath] = qual_map
            file_wildcard_imps[fpath] = wildcards
            file_reexp_by_name[fpath] = reexp_map

        def _find_reexported_symbol(target_file: str, symbol_name: str) -> SymbolDefinition | None:
            exact_reexps = file_reexp_by_name.get(target_file, {}).get(symbol_name)
            wild_reexps = file_wildcard_imps.get(target_file)
            if not exact_reexps and not wild_reexps:
                return None
            # Preserve exact ordering from self._imports_by_file[target_file] when both exist
            cands = (
                [
                    r
                    for r in self._imports_by_file[target_file]
                    if ((r.alias_name or r.symbol_name) == symbol_name or r.symbol_name == "*")
                ]
                if (exact_reexps and wild_reexps)
                else (exact_reexps or wild_reexps or [])
            )
            for reexp in cands:
                reexp_target = self._resolve_module_specifier(target_file, reexp.module_specifier)
                if reexp_target and reexp_target in file_first_sym:
                    reexp_orig = reexp.symbol_name if reexp.symbol_name != "*" else symbol_name
                    matched_re = file_first_sym[reexp_target].get(reexp_orig)
                    if matched_re is not None:
                        return matched_re
            return None

        symbols_by_name = self._symbols_by_name
        has_analysis = self.analysis is not None

        for ref in self._raw_references:
            rkind = ref.reference_kind

            # 1. Imports resolution
            if rkind in (ReferenceKind.IMPORT, ReferenceKind.REEXPORT):
                target_file = self._resolve_module_specifier(ref.file_path, ref.module_specifier)
                if target_file and target_file in file_first_sym:
                    matched = file_first_sym[target_file].get(ref.symbol_name)
                    if matched is None and ref.symbol_name != "*":
                        matched = _find_reexported_symbol(target_file, ref.symbol_name)

                    if matched is not None:
                        ref.is_verified = True
                        ref.resolution_status = ResolutionStatus.VERIFIED
                        ref.target_symbol_id = matched.id
                        ref.target_file_path = matched.file_path
                        ref.confidence_reason = (
                            f"Verified import from '{target_file}' (definition at line {matched.line_start})"
                        )
                        matched.verified_references.append(ref)
                    else:
                        ref.is_verified = False
                        ref.resolution_status = (
                            ResolutionStatus.CANDIDATE if ref.symbol_name == "*" else ResolutionStatus.UNRESOLVED
                        )
                        ref.confidence_reason = (
                            f"Wildcard import from '{target_file}'"
                            if ref.symbol_name == "*"
                            else f"Unresolved import: symbol '{ref.symbol_name}' not defined in '{target_file}'"
                        )
                else:
                    ref.is_verified = False
                    ref.resolution_status = ResolutionStatus.UNRESOLVED
                    ref.confidence_reason = (
                        f"Unresolved import: module '{ref.module_specifier}' could not be resolved internally"
                    )
                continue

            # 2. Calls resolution
            if rkind == ReferenceKind.CALL:
                # A. Local Shadowing Check
                if "shadows symbol" in ref.confidence_reason:
                    ref.is_verified = False
                    ref.resolution_status = ResolutionStatus.UNRESOLVED
                    continue

                fpath = ref.file_path
                sname = ref.symbol_name
                qual = ref.qualifier

                # B. Local definition in same file
                if qual is None:
                    top_level = file_top_level_sym.get(fpath, {}).get(sname)
                    if top_level is not None:
                        ref.is_verified = True
                        ref.resolution_status = ResolutionStatus.VERIFIED
                        ref.target_symbol_id = top_level.id
                        ref.target_file_path = top_level.file_path
                        ref.confidence_reason = f"Statically verified local call within '{fpath}'"
                        top_level.verified_references.append(ref)
                        continue
                elif qual in ("self", "cls"):
                    m = file_method_sym.get(fpath, {}).get((ref.source_symbol_name, sname))
                    if m is not None:
                        ref.is_verified = True
                        ref.resolution_status = ResolutionStatus.VERIFIED
                        ref.target_symbol_id = m.id
                        ref.target_file_path = m.file_path
                        ref.confidence_reason = f"Statically verified member call 'self.{sname}' in '{ref.source_symbol_name}'"
                        m.verified_references.append(ref)
                        continue

                # C1: Call by alias
                aliased_imp = file_aliased_imp.get(fpath, {}).get(sname)
                if aliased_imp is not None:
                    tgt_file = self._resolve_module_specifier(fpath, aliased_imp.module_specifier)
                    if tgt_file and tgt_file in file_first_sym:
                        orig_sym = file_first_sym[tgt_file].get(aliased_imp.symbol_name)
                        if orig_sym is not None:
                            ref.is_verified = True
                            ref.resolution_status = ResolutionStatus.VERIFIED
                            ref.target_symbol_id = orig_sym.id
                            ref.target_file_path = orig_sym.file_path
                            ref.confidence_reason = (
                                f"Statically verified aliased import ('{sname}' -> '{orig_sym.name}') from '{tgt_file}'"
                            )
                            orig_sym.verified_references.append(ref)
                            continue

                # C2: Direct import
                direct_imp = file_direct_imp.get(fpath, {}).get(sname)
                if direct_imp is not None:
                    tgt_file = self._resolve_module_specifier(fpath, direct_imp.module_specifier)
                    if tgt_file and tgt_file in file_first_sym:
                        tgt_sym = file_first_sym[tgt_file].get(sname)
                        if tgt_sym is None:
                            tgt_sym = _find_reexported_symbol(tgt_file, sname)
                        if tgt_sym is not None:
                            ref.is_verified = True
                            ref.resolution_status = ResolutionStatus.VERIFIED
                            ref.target_symbol_id = tgt_sym.id
                            ref.target_file_path = tgt_sym.file_path
                            ref.confidence_reason = f"Statically verified explicit import of '{sname}' from '{tgt_file}'"
                            tgt_sym.verified_references.append(ref)
                            continue

                # C3: Qualified namespace call
                if qual:
                    qual_imp = file_qual_imp.get(fpath, {}).get(qual)
                    if qual_imp is not None:
                        tgt_file = self._resolve_module_specifier(fpath, qual_imp.module_specifier or qual_imp.symbol_name)
                        if tgt_file and tgt_file in file_first_sym:
                            tgt_sym = file_first_sym[tgt_file].get(sname)
                            if tgt_sym is not None:
                                ref.is_verified = True
                                ref.resolution_status = ResolutionStatus.VERIFIED
                                ref.target_symbol_id = tgt_sym.id
                                ref.target_file_path = tgt_sym.file_path
                                ref.confidence_reason = f"Statically verified qualified call '{qual}.{sname}' from '{tgt_file}'"
                                tgt_sym.verified_references.append(ref)
                                continue

                # C4: Wildcard imports -> CANDIDATE (never VERIFIED)
                wildcard_imps = file_wildcard_imps.get(fpath)
                if wildcard_imps:
                    wildcard_resolved = False
                    for w_imp in wildcard_imps:
                        tgt_file = self._resolve_module_specifier(fpath, w_imp.module_specifier)
                        if tgt_file and tgt_file in file_first_sym:
                            tgt_sym = file_first_sym[tgt_file].get(sname)
                            if tgt_sym is not None:
                                ref.is_verified = False
                                ref.resolution_status = ResolutionStatus.CANDIDATE
                                ref.target_symbol_id = tgt_sym.id
                                ref.target_file_path = tgt_sym.file_path
                                ref.confidence_reason = (
                                    f"Candidate: matched symbol '{sname}' defined in wildcard-imported module '{tgt_file}', but lacks explicit static import"
                                )
                                tgt_sym.candidate_references.append(ref)
                                wildcard_resolved = True
                                break
                    if wildcard_resolved:
                        continue

                # D. Dependency Graph / Candidate Resolution
                candidates = symbols_by_name.get(sname)
                if not candidates:
                    ref.is_verified = False
                    ref.resolution_status = ResolutionStatus.UNRESOLVED
                    ref.confidence_reason = f"Unresolved: symbol '{sname}' not defined in repository"
                    continue

                if has_analysis:
                    internal_imps = imports_internal_by_file.get(fpath)
                    if internal_imps is not None:
                        if len(internal_imps) < len(candidates):
                            imported_cands: list[SymbolDefinition] = []
                            for imp_f in internal_imps:
                                sym_list = file_syms_by_name.get(imp_f, {}).get(sname)
                                if sym_list:
                                    imported_cands.extend(sym_list)
                        else:
                            imported_cands = [c for c in candidates if c.file_path in internal_imps]

                        if len(imported_cands) == 1:
                            c = imported_cands[0]
                            ref.is_verified = False
                            ref.resolution_status = ResolutionStatus.CANDIDATE
                            ref.target_symbol_id = c.id
                            ref.target_file_path = c.file_path
                            ref.confidence_reason = (
                                f"Candidate: module '{fpath}' imports '{c.file_path}' which defines '{sname}', but call is unqualified"
                            )
                            c.candidate_references.append(ref)
                        elif len(imported_cands) > 1:
                            ref.is_verified = False
                            ref.resolution_status = ResolutionStatus.CANDIDATE
                            ref.confidence_reason = f"Ambiguous candidate: multiple imported modules define '{sname}'"
                            for c in imported_cands:
                                c.candidate_references.append(ref)
                        else:
                            ref.is_verified = False
                            ref.resolution_status = ResolutionStatus.UNRESOLVED
                            ref.confidence_reason = (
                                f"Unresolved: module '{fpath}' has no import or dependency link to '{candidates[0].file_path}' defining '{sname}'"
                            )
                    else:
                        ref.is_verified = False
                        ref.resolution_status = ResolutionStatus.UNRESOLVED
                        ref.confidence_reason = f"Unresolved: module '{fpath}' not found in dependency graph"
                else:
                    if len(candidates) == 1:
                        c = candidates[0]
                        ref.is_verified = False
                        ref.resolution_status = ResolutionStatus.CANDIDATE
                        ref.target_symbol_id = c.id
                        ref.target_file_path = c.file_path
                        ref.confidence_reason = (
                            f"Candidate: unique repository symbol '{sname}' in '{c.file_path}', but no explicit import verified"
                        )
                        c.candidate_references.append(ref)
                    else:
                        ref.is_verified = False
                        ref.resolution_status = ResolutionStatus.UNRESOLVED
                        ref.confidence_reason = (
                            f"Ambiguous: {len(candidates)} definitions of '{sname}' exist without import linking"
                        )

    def get_by_id(self, symbol_id: str) -> SymbolDefinition | None:
        """Retrieves an exact symbol definition by its deterministic ID."""
        return self._symbols_by_id.get(symbol_id)

    def find_by_name(
        self,
        name: str,
        kind: SymbolKind | str | None = None,
        file_path: str | None = None,
        container: str | None = None,
        exact: bool = True,
    ) -> list[SymbolDefinition]:
        """Finds symbols matching name with optional filters."""
        kind_str = kind.value if isinstance(kind, SymbolKind) else kind
        norm_path = file_path.replace("\\", "/").lstrip("/") if file_path else None

        if exact:
            candidates = self._symbols_by_name.get(name, [])
        else:
            candidates = self._symbols_by_name_lower.get(name.lower(), [])
            if not candidates:
                n_low = name.lower()
                candidates = [s for s in self._symbols_by_id.values() if n_low in s.name.lower()]

        results: list[SymbolDefinition] = []
        for sym in candidates:
            if kind_str and sym.kind.value != kind_str:
                continue
            if norm_path and not (sym.file_path == norm_path or sym.file_path.endswith(norm_path)):
                continue
            if container and sym.container_name != container:
                continue
            results.append(sym)
        return results

    def find_by_file(self, file_path: str) -> list[SymbolDefinition]:
        norm_path = file_path.replace("\\", "/").lstrip("/")
        return list(self._symbols_by_file.get(norm_path, []))

    def get_references_in_file(self, file_path: str) -> list[SymbolReference]:
        """Returns all cross-references originating from the given file."""
        norm_path = file_path.replace("\\", "/").lstrip("/")
        return [r for r in self._raw_references if r.file_path == norm_path or r.file_path.endswith(f"/{norm_path}")]

    def list_symbols(
        self,
        kind: SymbolKind | str | None = None,
        language: str | None = None,
        file_path: str | None = None,
        container: str | None = None,
        limit: int = 50,
    ) -> SymbolQueryResponse:
        kind_str = kind.value if isinstance(kind, SymbolKind) else kind
        norm_path = file_path.replace("\\", "/").lstrip("/") if file_path else None

        matched: list[SymbolDefinition] = []
        for sym in self._symbols_by_id.values():
            if kind_str and sym.kind.value != kind_str:
                continue
            if language and sym.language.lower() != language.lower():
                continue
            if norm_path and not (sym.file_path == norm_path or sym.file_path.endswith(norm_path)):
                continue
            if container and sym.container_name != container:
                continue
            matched.append(sym)

        matched.sort(key=lambda s: (s.file_path, s.line_start, s.name))
        page = matched[:limit]
        return SymbolQueryResponse(
            total_symbols=len(matched),
            symbols=page,
            summary_text=f"Indexed {len(matched)} matching symbol(s) in repository.",
            filter_criteria={
                "kind": kind_str,
                "language": language,
                "file_path": file_path,
                "container": container,
                "limit": limit,
            },
        )
