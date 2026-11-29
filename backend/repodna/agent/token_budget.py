"""Token counting and strict budget enforcement for RepoDNA v0.11.0.

Key guarantees:
- Strict separation of EXACT vs. ESTIMATED token counts.
- `tiktoken` counts are marked EXACT ONLY when the requested target model / encoding
  genuinely uses that BPE vocabulary; for models whose native tokenizer is unavailable
  (including Neon Argon, Gemini, Claude, generic), counts are honestly labeled ESTIMATED.
- Conservative safety margin (10%) applied for estimated tokenizers during packing.
- Final serialized payload is always verified; if the minimum valid response exceeds the
  requested budget, `budget_compliant` is honestly reported as False along with
  `required_minimum_budget`.
"""

from __future__ import annotations

import importlib.metadata
import math
import re
from dataclasses import dataclass
from typing import Any

from repodna.agent.models import (
    MAX_TOKEN_BUDGET,
    MIN_TOKEN_BUDGET,
    ContextBudget,
    ExactOrEstimated,
)

# Encodings for which tiktoken provides an exact BPE count
_EXACT_TIKTOKEN_MODELS: dict[str, str] = {
    "cl100k_base": "cl100k_base",
    "o200k_base": "o200k_base",
    "gpt-4": "cl100k_base",
    "gpt-4-turbo": "cl100k_base",
    "gpt-3.5-turbo": "cl100k_base",
    "gpt-4o": "o200k_base",
    "gpt-4o-mini": "o200k_base",
    "o1": "o200k_base",
    "o3": "o200k_base",
}

_CODE_TOKEN_SPLIT_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[^\sA-Za-z0-9_]+|\s+"
)


@dataclass(frozen=True)
class TokenCountResult:
    """Result of counting tokens on a serialized string."""

    tokens: int
    tokenizer_name: str
    tokenizer_version: str
    count_method: str
    exact_or_estimated: ExactOrEstimated
    safety_margin_pct: float


class TokenCounter:
    """Offline-safe deterministic token counter with honest exact/estimated semantics."""

    _tiktoken_cache: dict[str, Any] = {}
    _tiktoken_version: str | None = None
    _tiktoken_checked: bool = False

    @classmethod
    def _get_tiktoken_encoding(cls, encoding_name: str) -> tuple[Any | None, str]:
        if encoding_name in cls._tiktoken_cache:
            return cls._tiktoken_cache[encoding_name], cls._tiktoken_version or "unknown"
        try:
            import tiktoken

            if not cls._tiktoken_checked:
                try:
                    cls._tiktoken_version = importlib.metadata.version("tiktoken")
                except Exception:
                    cls._tiktoken_version = "unknown"
                cls._tiktoken_checked = True
            enc = tiktoken.get_encoding(encoding_name)
            cls._tiktoken_cache[encoding_name] = enc
            return enc, cls._tiktoken_version or "unknown"
        except Exception:
            cls._tiktoken_cache[encoding_name] = None
            return None, "unavailable"

    @classmethod
    def available_exact_encodings(cls) -> list[str]:
        """Returns encodings that are locally available without network failure."""
        available: list[str] = []
        for enc_name in ("cl100k_base", "o200k_base"):
            enc, _ = cls._get_tiktoken_encoding(enc_name)
            if enc is not None:
                available.append(enc_name)
        return available

    @classmethod
    def heuristic_count(cls, text: str) -> int:
        """Deterministic code-aware heuristic token estimator (never claimed as exact)."""
        if not text:
            return 0
        # Blend character-based estimate (code averages ~3.5 chars/token) with lexical chunking
        char_est = math.ceil(len(text.encode("utf-8")) / 3.6)
        parts = _CODE_TOKEN_SPLIT_RE.findall(text)
        lex_est = 0
        for p in parts:
            if p.isspace():
                if "\n" in p:
                    lex_est += p.count("\n")
                continue
            # Long identifiers/paths split into ~1 token per 5 chars
            lex_est += max(1, math.ceil(len(p) / 5.0))
        return max(1, math.ceil((char_est + lex_est) / 2.0))

    @classmethod
    def count(
        cls,
        text: str,
        target_model: str = "generic",
        tokenizer_pref: str = "auto",
    ) -> TokenCountResult:
        """Counts tokens for `text`, distinguishing EXACT vs ESTIMATED honestly."""
        if not text:
            return TokenCountResult(
                tokens=0,
                tokenizer_name="empty",
                tokenizer_version="0.11.0",
                count_method="empty",
                exact_or_estimated=ExactOrEstimated.EXACT,
                safety_margin_pct=0.0,
            )

        norm_model = (target_model or "generic").strip().lower()
        norm_pref = (tokenizer_pref or "auto").strip().lower()

        if norm_pref != "heuristic":
            desired_enc = _EXACT_TIKTOKEN_MODELS.get(norm_pref) or _EXACT_TIKTOKEN_MODELS.get(
                norm_model
            )
            if desired_enc:
                enc, ver = cls._get_tiktoken_encoding(desired_enc)
                if enc is not None:
                    exact_match = norm_model in _EXACT_TIKTOKEN_MODELS and (
                        _EXACT_TIKTOKEN_MODELS[norm_model] == desired_enc
                    )
                    return TokenCountResult(
                        tokens=len(enc.encode(text, disallowed_special=())),
                        tokenizer_name=f"tiktoken:{desired_enc}",
                        tokenizer_version=ver,
                        count_method=f"tiktoken_{desired_enc}",
                        exact_or_estimated=(
                            ExactOrEstimated.EXACT if exact_match else ExactOrEstimated.ESTIMATED
                        ),
                        safety_margin_pct=0.0 if exact_match else 10.0,
                    )

        return TokenCountResult(
            tokens=cls.heuristic_count(text),
            tokenizer_name="heuristic_code_v1",
            tokenizer_version="0.11.0",
            count_method="heuristic_code_chars_lexical",
            exact_or_estimated=ExactOrEstimated.ESTIMATED,
            safety_margin_pct=10.0,
        )


def clamp_token_budget(requested_budget: int) -> int:
    """Clamps a custom budget into safe bounded limits."""
    return max(MIN_TOKEN_BUDGET, min(MAX_TOKEN_BUDGET, int(requested_budget)))


def effective_packing_budget(
    requested_budget: int,
    target_model: str = "generic",
    tokenizer_pref: str = "auto",
) -> tuple[int, ExactOrEstimated, float]:
    """Computes the conservative packing budget after applying safety margin for estimated tokenizers."""
    probe = TokenCounter.count("probe", target_model=target_model, tokenizer_pref=tokenizer_pref)
    if probe.exact_or_estimated == ExactOrEstimated.EXACT:
        return requested_budget, ExactOrEstimated.EXACT, 0.0
    margin_pct = probe.safety_margin_pct
    effective = max(1, int(math.floor(requested_budget * (1.0 - margin_pct / 100.0))))
    return effective, ExactOrEstimated.ESTIMATED, margin_pct


def build_context_budget(
    serialized_payload: str,
    requested_budget: int,
    required_minimum_budget: int,
    target_model: str = "generic",
    tokenizer_pref: str = "auto",
    omitted_sections: list[str] | None = None,
    omitted_candidates: int = 0,
    total_candidates: int = 0,
) -> ContextBudget:
    """Builds a final verified ContextBudget from the actual serialized payload."""
    res = TokenCounter.count(
        serialized_payload,
        target_model=target_model,
        tokenizer_pref=tokenizer_pref,
    )
    eff_budget = (
        requested_budget
        if res.exact_or_estimated == ExactOrEstimated.EXACT
        else max(1, int(math.floor(requested_budget * (1.0 - res.safety_margin_pct / 100.0))))
    )
    compliant = res.tokens <= requested_budget
    truncated = bool(omitted_sections) or omitted_candidates > 0 or not compliant
    if total_candidates > 0:
        kept = max(0, total_candidates - omitted_candidates)
        completeness = round(kept / total_candidates, 3)
    else:
        completeness = 1.0 if not truncated else 0.5

    return ContextBudget(
        tokenizer_name=res.tokenizer_name,
        tokenizer_version=res.tokenizer_version,
        count_method=res.count_method,
        exact_or_estimated=res.exact_or_estimated,
        target_model=target_model,
        requested_budget=requested_budget,
        effective_budget=eff_budget,
        counted_tokens=res.tokens,
        safety_margin_pct=res.safety_margin_pct,
        budget_compliant=compliant,
        required_minimum_budget=required_minimum_budget,
        payload_bytes=len(serialized_payload.encode("utf-8")),
        omitted_sections=sorted(set(omitted_sections or [])),
        omitted_candidates=omitted_candidates,
        truncated=truncated,
        completeness=completeness,
    )
