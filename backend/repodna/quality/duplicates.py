"""Bounded Type-1 & Type-2 Structural Duplicate Code Detector with Winnowing & Exact Verification.

Scope & Guarantees:
- Type-1 clones: identical token sequences ignoring whitespace and comments.
- Type-2 clones: identical normalized token sequences (identifiers -> ID, literals -> LIT,
  preserving language keywords, operators, and punctuation).
- Type-3 near-miss and Type-4 semantic clones are explicitly out of scope.
- Hash collisions are NEVER treated as clone proof: every candidate pair is verified
  token-for-token before grouping.
- Bounded bucket size and pair limits prevent O(N^2) candidate explosion; limit breaches
  explicitly set `incomplete_coverage=True`.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass

from repodna.quality.models import (
    CloneGroup,
    CloneLocation,
    CloneType,
    DuplicateAnalysisSummary,
    QualityConfidence,
)

_KEYWORDS = frozenset({
    # Shared C-family / Python / JS / TS / Go / Rust / C# / Java keywords
    "if", "else", "elif", "for", "foreach", "while", "do", "switch", "case", "default",
    "match", "break", "continue", "return", "yield", "try", "catch", "except", "finally",
    "throw", "raise", "class", "struct", "interface", "enum", "record", "trait", "impl",
    "def", "fn", "func", "function", "async", "await", "public", "private", "protected",
    "internal", "static", "const", "let", "var", "final", "readonly", "void", "null",
    "none", "nil", "true", "false", "new", "this", "self", "super", "import", "from",
    "using", "package", "namespace", "export", "extends", "implements", "override",
    "virtual", "abstract", "partial", "in", "out", "ref", "as", "is", "typeof", "sizeof",
    "int", "float", "double", "bool", "string", "char", "byte", "long", "short", "uint",
    "and", "or", "not", "with", "lambda", "pass", "go", "defer", "select", "chan", "pub",
    "mod", "use", "mut", "where", "template", "typename", "auto", "nullptr",
})

_TOKEN_RE = re.compile(
    r"""
      (?P<block_comment>/\*[\s\S]*?\*/)
    | (?P<line_comment>//[^\n]*|\#[^\n]*)
    | (?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)
    | (?P<number>\b0x[0-9a-fA-F]+\b|\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)
    | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op>===|!==|==|!=|<=|>=|&&|\|\||\?\?|=>|->|::|\+=|-=|\*=|/=|[+\-*/%&|^~!<>=?:;,.()\[\]{}])
    """,
    re.VERBOSE,
)

_GENERATED_PATH_HINTS = (
    ".designer.cs",
    ".g.cs",
    ".g.i.cs",
    ".generated.",
    "pb.go",
    "_pb2.py",
    "generated/",
    "vendor/",
    "third_party/",
)

_MAX_BUCKET_SIZE = 40
_MAX_VERIFIED_GROUPS = 150
_MAX_FILES_FOR_CLONES = 2000
_MAX_TOKENS_PER_FILE = 12000


@dataclass(frozen=True)
class _Tok:
    raw: str
    norm: str
    line: int


def _is_generated_or_excluded(rel_path: str) -> str | None:
    lower = rel_path.replace("\\", "/").lower()
    for hint in _GENERATED_PATH_HINTS:
        if hint in lower:
            return f"generated_or_vendored({hint})"
    return None


def tokenize_source(content: str, language: str) -> list[_Tok]:
    """
    Produce dual-stream (raw Type-1, normalized Type-2) tokens with 1-indexed line numbers,
    stripping all comments and whitespace.
    """
    tokens: list[_Tok] = []
    line_no = 1
    pos = 0
    is_hash_comment_lang = language == "Python"

    for m in _TOKEN_RE.finditer(content):
        if m.start() > pos:
            line_no += content.count("\n", pos, m.start())
        pos = m.end()
        kind = m.lastgroup
        text = m.group(0)
        tok_line = line_no
        if "\n" in text:
            line_no += text.count("\n")

        if kind == "block_comment":
            continue
        if kind == "line_comment":
            if text.startswith("#") and not is_hash_comment_lang:
                # Preserve C/C++/C# preprocessor directives like #include / #define as tokens
                pass
            else:
                continue

        if kind == "string":
            tokens.append(_Tok(raw=text, norm="LIT_STR", line=tok_line))
        elif kind == "number":
            tokens.append(_Tok(raw=text, norm="LIT_NUM", line=tok_line))
        elif kind == "ident":
            if text.lower() in _KEYWORDS:
                tokens.append(_Tok(raw=text, norm=text.lower(), line=tok_line))
            else:
                tokens.append(_Tok(raw=text, norm="ID", line=tok_line))
        elif kind == "op":
            tokens.append(_Tok(raw=text, norm=text, line=tok_line))

        if len(tokens) >= _MAX_TOKENS_PER_FILE:
            break

    return tokens


def _hash_kgram(norm_tokens: list[str], start: int, k: int) -> str:
    joined = "\x1f".join(norm_tokens[start : start + k])
    return hashlib.blake2b(joined.encode("utf-8"), digest_size=8).hexdigest()


def detect_duplicates(
    files: list[tuple[str, str, str]],  # (file_path, language, content)
    *,
    min_tokens: int = 50,
    exclude_generated: bool = True,
) -> DuplicateAnalysisSummary:
    """
    Detect verified Type-1 and Type-2 structural code clones using Winnowing k-gram indexing
    and exact token-by-token verification. Never compares all file pairs O(N^2).
    """
    k = max(15, int(min_tokens))
    window_size = max(4, min(16, k // 4))

    incomplete = False
    incomplete_reasons: list[str] = []

    if len(files) > _MAX_FILES_FOR_CLONES:
        incomplete = True
        incomplete_reasons.append(f"file_count_capped_at_{_MAX_FILES_FOR_CLONES}")
        files = files[:_MAX_FILES_FOR_CLONES]

    # Tokenize per file grouped by language (clones only compared within same language family)
    tokenized_by_file: dict[str, tuple[str, list[_Tok], list[str], list[str]]] = {}
    winnow_index: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)

    for rel_path, lang, content in files:
        if exclude_generated and _is_generated_or_excluded(rel_path) is not None:
            continue
        toks = tokenize_source(content, lang)
        if len(toks) < k:
            continue
        norms = [t.norm for t in toks]
        raws = [t.raw for t in toks]
        tokenized_by_file[rel_path] = (lang, toks, norms, raws)

        # Compute k-gram hashes and apply Winnowing sliding window selection
        num_kgrams = len(norms) - k + 1
        hashes = [_hash_kgram(norms, i, k) for i in range(num_kgrams)]
        if len(hashes) <= window_size:
            min_idx = min(range(len(hashes)), key=lambda idx: hashes[idx])
            winnow_index[(lang, hashes[min_idx])].append((rel_path, min_idx))
        else:
            last_selected = -1
            for w_start in range(0, len(hashes) - window_size + 1):
                w_end = w_start + window_size
                best_idx = w_start
                best_h = hashes[w_start]
                for idx in range(w_start + 1, w_end):
                    if hashes[idx] <= best_h:
                        best_h = hashes[idx]
                        best_idx = idx
                if best_idx != last_selected:
                    winnow_index[(lang, best_h)].append((rel_path, best_idx))
                    last_selected = best_idx

    # Exact verification & maximal span extension from winnowed candidate buckets
    verified_spans_by_sig: dict[str, tuple[CloneType, str, int, list[CloneLocation]]] = {}
    seen_location_keys: set[tuple[str, int, int]] = set()

    for (lang, _h), occurrences in sorted(winnow_index.items()):
        if len(occurrences) < 2:
            continue
        if len(occurrences) > _MAX_BUCKET_SIZE:
            incomplete = True
            if "bucket_size_cap_reached" not in incomplete_reasons:
                incomplete_reasons.append(f"bucket_size_cap_reached({_MAX_BUCKET_SIZE})")
            occurrences = occurrences[:_MAX_BUCKET_SIZE]

        # Group by exact k-gram normalized sequence (eliminates hash collisions completely!)
        exact_kgram_groups: dict[tuple[str, ...], list[tuple[str, int]]] = defaultdict(list)
        for fp, pos in occurrences:
            _, _, norms, _ = tokenized_by_file[fp]
            seq = tuple(norms[pos : pos + k])
            exact_kgram_groups[seq].append((fp, pos))

        for _seq, exact_occ in exact_kgram_groups.items():
            if len(exact_occ) < 2:
                continue

            # Filter out overlapping occurrences inside the exact same file
            dedup_occ: list[tuple[str, int]] = []
            by_file_last: dict[str, int] = {}
            for fp, pos in sorted(exact_occ):
                prev_pos = by_file_last.get(fp)
                if prev_pos is not None and pos - prev_pos < k:
                    continue
                by_file_last[fp] = pos
                dedup_occ.append((fp, pos))
            if len(dedup_occ) < 2:
                continue

            # Extend span maximally forward while all occurrences match normalized tokens
            anchor_fp, anchor_pos = dedup_occ[0]
            _, _, anchor_norms, anchor_raws = tokenized_by_file[anchor_fp]
            ext_len = k
            while True:
                if anchor_pos + ext_len >= len(anchor_norms):
                    break
                target_tok = anchor_norms[anchor_pos + ext_len]
                all_match = True
                for fp, pos in dedup_occ[1:]:
                    _, _, other_norms, _ = tokenized_by_file[fp]
                    if pos + ext_len >= len(other_norms) or other_norms[pos + ext_len] != target_tok:
                        all_match = False
                        break
                if not all_match:
                    break
                ext_len += 1

            # Determine if ALL occurrences are exact Type-1 (raw tokens identical) or Type-2 (normalized)
            anchor_raw_slice = anchor_raws[anchor_pos : anchor_pos + ext_len]
            is_type_1 = all(
                tokenized_by_file[fp][3][pos : pos + ext_len] == anchor_raw_slice
                for fp, pos in dedup_occ[1:]
            )
            ctype = CloneType.TYPE_1 if is_type_1 else CloneType.TYPE_2

            # Build locations and suppress duplicate sub-windows already covered by a larger clone
            locs: list[CloneLocation] = []
            already_covered = True
            for fp, pos in dedup_occ:
                _, toks, _, _ = tokenized_by_file[fp]
                l_start = toks[pos].line
                l_end = toks[pos + ext_len - 1].line
                key = (fp, l_start, l_end)
                if key not in seen_location_keys:
                    already_covered = False
                locs.append(
                    CloneLocation(
                        file_path=fp,
                        line_start=l_start,
                        line_end=l_end,
                        token_start=pos,
                        token_count=ext_len,
                        language=lang,
                    )
                )
            if already_covered:
                continue

            # Verify non-overlapping with any already-accepted span for same files
            sig_raw = f"{lang}|{ctype.value}|" + "\x1f".join(anchor_norms[anchor_pos : anchor_pos + ext_len])
            sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()[:16]
            if sig_hash in verified_spans_by_sig:
                continue

            for loc in locs:
                seen_location_keys.add((loc.file_path, loc.line_start, loc.line_end))

            verified_spans_by_sig[sig_hash] = (ctype, lang, ext_len, locs)
            if len(verified_spans_by_sig) >= _MAX_VERIFIED_GROUPS:
                incomplete = True
                if "max_clone_groups_reached" not in incomplete_reasons:
                    incomplete_reasons.append(f"max_clone_groups_reached({_MAX_VERIFIED_GROUPS})")
                break
        if len(verified_spans_by_sig) >= _MAX_VERIFIED_GROUPS:
            break

    groups: list[CloneGroup] = []
    for sig_hash, (ctype, lang, tok_len, locs) in sorted(
        verified_spans_by_sig.items(), key=lambda kv: (-kv[1][2], kv[0])
    ):
        groups.append(
            CloneGroup(
                clone_group_id=f"dup_{sig_hash}",
                clone_type=ctype,
                language=lang,
                occurrence_count=len(locs),
                token_count=tok_len,
                normalized_fingerprint=sig_hash,
                confidence=QualityConfidence.HIGH if ctype == CloneType.TYPE_1 else QualityConfidence.MEDIUM,
                locations=locs,
                explanation=(
                    f"Verified {'Type-1 exact' if ctype == CloneType.TYPE_1 else 'Type-2 normalized'} "
                    f"structural clone ({tok_len} tokens across {len(locs)} locations in {lang})."
                ),
            )
        )

    total_locs = sum(g.occurrence_count for g in groups)
    total_toks = sum(g.token_count * g.occurrence_count for g in groups)
    return DuplicateAnalysisSummary(
        total_clone_groups=len(groups),
        total_duplicated_locations=total_locs,
        total_duplicated_tokens=total_toks,
        min_tokens_threshold=k,
        incomplete_coverage=incomplete,
        incomplete_reason="; ".join(incomplete_reasons) if incomplete_reasons else None,
        groups=groups,
    )
