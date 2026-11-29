"""Deterministic Task Understanding Engine for RepoDNA v0.11.0.

Extracts structured search signals from English and Turkish developer task descriptions
using pure deterministic heuristics (zero LLM API dependency).
"""

from __future__ import annotations

import re
import unicodedata

from repodna.agent.models import (
    MAX_TASK_TEXT_CHARS,
    AgentTask,
    TaskConstraints,
    TaskIntent,
)
from repodna.agent.safety import detect_prompt_injection_signals, sha256_short

# Turkish character folding table (applied for search matching while preserving original identifiers)
_TR_FOLD_MAP = str.maketrans(
    {
        "ç": "c",
        "Ç": "c",
        "ğ": "g",
        "Ğ": "g",
        "ı": "i",
        "İ": "i",
        "I": "i",
        "ö": "o",
        "Ö": "o",
        "ş": "s",
        "Ş": "s",
        "ü": "u",
        "Ü": "u",
    }
)

_TURKISH_MARKERS = {
    "bul",
    "ara",
    "incele",
    "ekle",
    "duzelt",
    "iyilestir",
    "neden",
    "cagrilmiyor",
    "degisiklik",
    "etki",
    "etkisini",
    "hatasi",
    "hatasini",
    "hata",
    "sorun",
    "sorununu",
    "arastir",
    "modul",
    "modulun",
    "dosya",
    "sembol",
    "bagimlilik",
    "dongusel",
    "mimari",
    "guvenlik",
    "performans",
    "onbellek",
    "iliskilerini",
    "iliski",
    "olusturabilecek",
    "kimlik",
    "dogrulama",
}

# Bilingual Turkish -> English code domain bridge terms
_TR_TO_EN_DOMAIN: dict[str, list[str]] = {
    "hata": ["error", "bug", "exception"],
    "hatasi": ["error", "bug"],
    "hatasini": ["error", "bug"],
    "sorun": ["issue", "bug", "error"],
    "sorununu": ["issue", "bug", "error"],
    "kimlik": ["auth", "authentication", "identity"],
    "dogrulama": ["auth", "validation", "verify"],
    "onbellek": ["cache", "caching"],
    "dongusel": ["circular", "cycle", "scc"],
    "bagimlilik": ["dependency", "import", "coupling"],
    "mimari": ["architecture", "contract", "layer"],
    "guvenlik": ["security", "secret", "validator"],
    "performans": ["performance", "latency", "benchmark", "cache"],
    "degisiklik": ["change", "diff", "impact"],
    "degisikliginin": ["change", "impact"],
    "etki": ["impact", "blast", "dependents"],
    "etkisini": ["impact", "dependents"],
    "iliskilerini": ["relationship", "mapping", "dependencies"],
    "iliski": ["relationship", "mapping"],
    "cagrilmiyor": ["unused", "unreferenced", "caller"],
    "sembol": ["symbol"],
    "modul": ["module"],
    "modulun": ["module"],
    "dosya": ["file"],
    "cozumleme": ["resolution", "resolver", "parse"],
    "olay": ["event", "handler"],
    "yonetici": ["manager", "handler"],
    "temizleme": ["eviction", "cleanup"],
    "tahliye": ["eviction"],
}

# Deterministic keyword rules for task intent classification
_INTENT_RULES: list[tuple[TaskIntent, tuple[str, ...], float]] = [
    (
        TaskIntent.BUG_FIX,
        (
            "bug",
            "fix",
            "broken",
            "crash",
            "exception",
            "traceback",
            "stack trace",
            "failing",
            "failure",
            "error",
            "regression",
            "hata",
            "hatasi",
            "hatasini",
            "duzelt",
            "sorun",
            "sorununu",
            "coz",
            "bozuk",
        ),
        0.78,
    ),
    (
        TaskIntent.SECURITY_REVIEW,
        (
            "security",
            "vulnerability",
            "injection",
            "xss",
            "ssrf",
            "traversal",
            "secret",
            "credential",
            "token leak",
            "sanitize",
            "guvenlik",
            "zafiyet",
            "sizinti",
        ),
        0.82,
    ),
    (
        TaskIntent.PERFORMANCE,
        (
            "performance",
            "latency",
            "slow",
            "memory",
            "rss",
            "cache",
            "eviction",
            "optimize",
            "bottleneck",
            "benchmark",
            "performans",
            "hizlandir",
            "onbellek",
            "iyilestir",
        ),
        0.76,
    ),
    (
        TaskIntent.ARCHITECTURE_REVIEW,
        (
            "architecture",
            "circular dependency",
            "cycle",
            "coupling",
            "layer",
            "boundary",
            "contract",
            "blast radius",
            "impact",
            "dongusel",
            "bagimlilik",
            "mimari",
            "etkisini",
            "etki",
        ),
        0.80,
    ),
    (
        TaskIntent.TESTING,
        (
            "test",
            "tests",
            "pytest",
            "vitest",
            "playwright",
            "unit test",
            "coverage",
            "test iliskilerini",
            "testleri",
        ),
        0.78,
    ),
    (
        TaskIntent.REFACTOR,
        (
            "refactor",
            "decouple",
            "extract",
            "decompose",
            "rename",
            "simplify",
            "clean up",
            "yeniden yapilandir",
            "ayristir",
        ),
        0.76,
    ),
    (
        TaskIntent.FEATURE,
        (
            "add ",
            "implement",
            "create ",
            "introduce",
            "new endpoint",
            "new feature",
            "support for",
            "ekle",
            "olustur",
            "yeni ",
        ),
        0.74,
    ),
    (
        TaskIntent.DOCUMENTATION,
        (
            "document",
            "documentation",
            "readme",
            "changelog",
            "docstring",
            "dokuman",
            "belgele",
        ),
        0.75,
    ),
    (
        TaskIntent.INVESTIGATION,
        (
            "why",
            "where",
            "how does",
            "investigate",
            "trace",
            "not called",
            "never called",
            "unused",
            "explain",
            "find",
            "locate",
            "neden",
            "nerede",
            "cagrilmiyor",
            "arastir",
            "incele",
            "bul",
        ),
        0.72,
    ),
]

_KNOWN_FRAMEWORKS = (
    "fastapi",
    "flask",
    "django",
    "express",
    "react",
    "vite",
    "vitest",
    "playwright",
    "pytest",
    "pydantic",
    "winforms",
    "wpf",
    "aspnet",
    "spring",
    "tree-sitter",
    "sqlite",
    "mcp",
    "zod",
    "chi",
    "dapper",
    "gson",
    "ripgrep",
)

_KNOWN_LAYERS = (
    "api",
    "cli",
    "ui",
    "frontend",
    "backend",
    "core",
    "graph",
    "cache",
    "storage",
    "security",
    "parser",
    "parsers",
    "quality",
    "live",
    "mcp",
    "brain",
    "context",
    "contract",
    "guardian",
    "advisor",
    "history",
    "test",
    "tests",
    "auth",
    "router",
    "middleware",
    "service",
    "model",
)

_LANGUAGE_ALIASES: dict[str, str] = {
    "python": "python",
    "py": "python",
    "typescript": "typescript",
    "ts": "typescript",
    "tsx": "typescript",
    "javascript": "javascript",
    "js": "javascript",
    "jsx": "javascript",
    "go": "go",
    "golang": "go",
    "rust": "rust",
    "rs": "rust",
    "c#": "csharp",
    "csharp": "csharp",
    "dotnet": "csharp",
    "java": "java",
    "c++": "cpp",
    "cpp": "cpp",
    "c/c++": "cpp",
}

_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "into",
    "about",
    "what",
    "where",
    "which",
    "when",
    "how",
    "why",
    "does",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "to",
    "of",
    "in",
    "on",
    "at",
    "by",
    "an",
    "a",
    "or",
    "not",
    "can",
    "should",
    "could",
    "would",
    "bu",
    "bir",
    "ve",
    "ile",
    "icin",
    "olan",
    "olarak",
    "nasil",
    "neden",
    "nerede",
    "bul",
    "incele",
    "arastir",
    "ekle",
    "yeni",
}

# Regex patterns for structured entity extraction
_FILE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,8}\b"
    r"|(?<![A-Za-z0-9_/])[A-Za-z0-9_-]+\.(?:py|ts|tsx|js|jsx|go|rs|cs|java|c|cpp|cc|h|hpp|yml|yaml|json|toml|md)\b"
)
_QUALIFIED_NAME_RE = re.compile(
    r"\b(?:[A-Za-z_][A-Za-z0-9_]*(?:\.|::)){1,5}[A-Za-z_][A-Za-z0-9_]*\b"
)
_STACK_TRACE_RE = re.compile(
    r'File\s+"([^"]+)",\s+line\s+(\d+)'
    r"|at\s+([A-Za-z0-9_.$<>]+)\s*\(([^:()]+):(\d+)\)"
    r"|([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,6}):(\d+)(?::\d+)?"
)
_ERROR_TOKEN_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9]*(?:Error|Exception|Fault|Failure|Panic|Warning)\b"
)
_BACKTICK_SYMBOL_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.:/-]{1,80})`")
_CAMEL_OR_SNAKE_SYMBOL_RE = re.compile(
    r"\b(?:[a-z]+_[a-z0-9_]+|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[a-z]+[A-Z][A-Za-z0-9]*)\b"
)


def normalize_turkish_fold(text: str) -> str:
    """Applies Unicode NFC normalization and folds Turkish diacritics to ASCII equivalents."""
    nfc = unicodedata.normalize("NFC", text)
    return nfc.translate(_TR_FOLD_MAP).lower()


def split_code_tokens(text: str) -> list[str]:
    """Splits camelCase, PascalCase, snake_case, and Unicode words into normalized tokens."""
    nfc = unicodedata.normalize("NFC", text)
    raw_parts = re.split(r"[^0-9A-Za-zçÇğĞıİöÖşŞüÜ]+", nfc)
    out: list[str] = []
    for part in raw_parts:
        if not part:
            continue
        # Split camelCase/PascalCase on ASCII letters
        sub = re.findall(
            r"[A-Z][a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\b)|[a-z]+[0-9]+|[0-9]+|[A-Za-zçÇğĞıİöÖşŞüÜ]+",
            part,
        )
        if sub:
            for s in sub:
                folded = normalize_turkish_fold(s)
                if folded:
                    out.append(folded)
        else:
            folded = normalize_turkish_fold(part)
            if folded:
                out.append(folded)
    return out


def parse_agent_task(
    task_text: str,
    constraints: TaskConstraints | None = None,
) -> AgentTask:
    """Deterministically normalizes a developer task into a structured AgentTask."""
    raw = (task_text or "").strip()
    truncated = False
    if len(raw) > MAX_TASK_TEXT_CHARS:
        raw = raw[:MAX_TASK_TEXT_CHARS]
        truncated = True

    nfc_text = unicodedata.normalize("NFC", raw)
    folded_text = normalize_turkish_fold(nfc_text)
    injection_hits = detect_prompt_injection_signals(nfc_text)

    # Language detection (en / tr / mixed / unknown)
    has_tr_chars = any(ch in nfc_text for ch in "çÇğĞıİöÖşŞüÜ")
    folded_words = set(re.findall(r"[a-z0-9_]+", folded_text))
    tr_marker_hits = len(folded_words & _TURKISH_MARKERS)
    en_word_hits = len(
        folded_words
        & {
            "find",
            "fix",
            "add",
            "bug",
            "error",
            "check",
            "refactor",
            "test",
            "module",
            "symbol",
            "dependency",
            "impact",
            "change",
            "why",
            "where",
            "how",
        }
    )
    if not folded_words:
        lang_detected = "unknown"
    elif (has_tr_chars or tr_marker_hits >= 1) and en_word_hits >= 2:
        lang_detected = "mixed"
    elif has_tr_chars or tr_marker_hits >= 1:
        lang_detected = "tr"
    else:
        lang_detected = "en"

    # Extract explicit file paths (normalized to forward slashes, rejecting traversal)
    explicit_paths: list[str] = []
    for m in _FILE_PATH_RE.finditer(nfc_text):
        cand = m.group(0).replace("\\", "/").lstrip("./")
        if ".." not in cand.split("/") and not cand.startswith("/"):
            if cand not in explicit_paths:
                explicit_paths.append(cand)

    # Extract stack trace references
    stack_refs: list[str] = []
    for m in _STACK_TRACE_RE.finditer(nfc_text):
        if m.group(1) and m.group(2):
            ref = f"{m.group(1)}:{m.group(2)}"
        elif m.group(4) and m.group(5):
            ref = f"{m.group(4)}:{m.group(5)}"
        elif m.group(6) and m.group(7):
            ref = f"{m.group(6)}:{m.group(7)}"
        else:
            continue
        if ref not in stack_refs:
            stack_refs.append(ref)

    # Extract error messages / exception names
    error_messages: list[str] = []
    for m in _ERROR_TOKEN_RE.finditer(nfc_text):
        err = m.group(0)
        if err not in error_messages:
            error_messages.append(err)

    # Extract qualified names (excluding file paths with known extensions)
    path_set = set(explicit_paths)
    qualified_names: list[str] = []
    for m in _QUALIFIED_NAME_RE.finditer(nfc_text):
        qn = m.group(0)
        if qn in path_set or qn.lower().endswith(
            (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".cs", ".java", ".c", ".cpp", ".h", ".md", ".json", ".yml", ".yaml", ".toml")
        ):
            continue
        if qn not in qualified_names:
            qualified_names.append(qn)

    # Extract symbol names (backticked + camelCase/PascalCase/snake_case + qualified tails)
    symbol_names: list[str] = []
    for m in _BACKTICK_SYMBOL_RE.finditer(nfc_text):
        val = m.group(1).strip()
        if "/" not in val and val not in path_set and val not in symbol_names:
            symbol_names.append(val)
    for qn in qualified_names:
        tail = re.split(r"\.|::", qn)[-1]
        if tail and tail not in symbol_names:
            symbol_names.append(tail)
    for m in _CAMEL_OR_SNAKE_SYMBOL_RE.finditer(nfc_text):
        sym = m.group(0)
        if sym not in symbol_names and sym not in error_messages:
            symbol_names.append(sym)

    # Framework, layer, and language hints
    framework_hints = [fw for fw in _KNOWN_FRAMEWORKS if re.search(rf"(?<![a-z0-9]){re.escape(fw)}(?![a-z0-9])", folded_text)]
    layer_hints = [ly for ly in _KNOWN_LAYERS if ly in folded_words]
    language_hints: list[str] = []
    for alias, canonical in _LANGUAGE_ALIASES.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9+#])", folded_text):
            if canonical not in language_hints:
                language_hints.append(canonical)

    # Deterministic heuristic intent classification
    intent_scores: list[tuple[TaskIntent, float, list[str]]] = []
    for intent_cat, keywords, base_conf in _INTENT_RULES:
        matched_kws = [kw for kw in keywords if kw in folded_text]
        if matched_kws:
            # Slight confidence bump for multiple corroborating keywords, capped at 0.88 (never 1.0 heuristic)
            score = min(0.88, base_conf + 0.04 * (len(matched_kws) - 1))
            intent_scores.append((intent_cat, score, matched_kws))

    if error_messages or stack_refs:
        # Strong structural cue for bug/investigation
        found_bug = False
        for idx, (cat, sc, kws) in enumerate(intent_scores):
            if cat == TaskIntent.BUG_FIX:
                intent_scores[idx] = (cat, min(0.90, sc + 0.08), [*kws, "error_or_stacktrace"])
                found_bug = True
                break
        if not found_bug:
            intent_scores.append((TaskIntent.BUG_FIX, 0.80, ["error_or_stacktrace"]))

    if not intent_scores:
        best_intent = TaskIntent.UNKNOWN
        best_conf = 0.0
        intent_reason = "No deterministic intent keywords matched; classified honestly as UNKNOWN."
    else:
        # Sort by score desc, then deterministic enum order
        intent_scores.sort(key=lambda item: (-item[1], item[0].value))
        best_intent, best_conf, matched_kws = intent_scores[0]
        # If top two intents are very close and overall confidence is modest, lower confidence honestly
        if len(intent_scores) > 1 and (best_conf - intent_scores[1][1]) <= 0.03:
            best_conf = round(max(0.45, best_conf - 0.12), 2)
            intent_reason = (
                f"Heuristic match ({', '.join(matched_kws[:3])}); closely tied with "
                f"{intent_scores[1][0].value} (deterministic heuristic, not LLM semantic understanding)."
            )
        else:
            best_conf = round(best_conf, 2)
            intent_reason = (
                f"Matched deterministic keywords: {', '.join(matched_kws[:4])} "
                "(heuristic classification, not LLM semantic understanding)."
            )

    # Build deduplicated search terms (code tokens + Turkish->English domain bridges)
    raw_tokens = split_code_tokens(nfc_text)
    search_terms: list[str] = []
    seen_terms: set[str] = set()
    for tok in raw_tokens:
        if len(tok) < 2 or tok in _STOP_WORDS:
            continue
        if tok not in seen_terms:
            seen_terms.add(tok)
            search_terms.append(tok)
        for en_term in _TR_TO_EN_DOMAIN.get(tok, []):
            if en_term not in seen_terms:
                seen_terms.add(en_term)
                search_terms.append(en_term)

    effective_constraints = constraints.model_copy(deep=True) if constraints else TaskConstraints()
    if language_hints and not effective_constraints.languages:
        effective_constraints.languages = list(language_hints)

    task_id = f"task_{sha256_short(f'{folded_text}|{effective_constraints.model_dump_json()}', 12)}"

    return AgentTask(
        task_id=task_id,
        raw_text=raw,
        normalized_text=folded_text,
        language_detected=lang_detected,
        intent=best_intent,
        intent_confidence=best_conf,
        intent_reason=intent_reason,
        classification_method="deterministic_heuristic",
        explicit_file_paths=explicit_paths,
        symbol_names=symbol_names[:30],
        qualified_names=qualified_names[:20],
        error_messages=error_messages[:10],
        stack_trace_refs=stack_refs[:10],
        framework_hints=framework_hints,
        layer_hints=layer_hints,
        language_hints=language_hints,
        search_terms=search_terms[:60],
        constraints=effective_constraints,
        truncated_input=truncated,
        injection_signals_detected=len(injection_hits),
    )
