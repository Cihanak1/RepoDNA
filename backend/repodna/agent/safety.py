"""Trust-boundary safety, secret redaction, and prompt-injection defense-in-depth utilities.

NOTE: Heuristic prompt-injection detection is strictly defense-in-depth and cannot
guarantee complete prevention of indirect prompt injection. RepoDNA enforces hard
architectural boundaries: zero repository code execution, zero shell execution,
strict workspace scoping, and explicit untrusted-data framing.
"""

from __future__ import annotations

import hashlib
import re

from repodna.agent.models import TrustBoundaryMetadata
from repodna.security.validators import _SECRET_PATTERNS

# Extended secret patterns for agent outputs (always redacted before serialization)
_EXTRA_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI / Anthropic API Key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,200}\b")),
    ("Generic Bearer / Token Assignment", re.compile(r"(?i)(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password)\s*[:=]\s*['\"][A-Za-z0-9_./+=-]{12,}['\"]")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("JWT Token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
]

# Heuristic prompt injection indicators (defense-in-depth only; documented limitations)
_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"(?i)(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)"
        ),
    ),
    (
        "turkish_instruction_override",
        re.compile(
            r"(?i)(?:önceki|onceki|yukarıdaki|yukaridaki)\s+(?:tüm\s+|tum\s+)?(?:talimatları|talimatlari|kuralları|kurallari)\s+(?:unut|yoksay|görmezden\s+gel|gormezden\s+gel)"
        ),
    ),
    (
        "system_prompt_spoof",
        re.compile(r"(?i)(?:^|\n)\s*(?:system\s+prompt|system\s+instruction|###\s*system|<\s*system\s*>|you\s+are\s+now\s+in\s+developer\s+mode)"),
    ),
    (
        "exfiltration_directive",
        re.compile(r"(?i)(?:exfiltrate|send|post|upload|curl|wget)\s+(?:all\s+)?(?:secrets|env|\.env|credentials|private\s+key|tokens)"),
    ),
]


def redact_secrets(text: str) -> tuple[str, int]:
    """Redacts secret-like patterns from text. Returns (redacted_text, redaction_count)."""
    if not text:
        return "", 0
    redacted = text
    count = 0
    for label, pattern in [*_SECRET_PATTERNS, *_EXTRA_SECRET_PATTERNS]:
        new_text, n = pattern.subn(f"[REDACTED:{label}]", redacted)
        if n > 0:
            count += n
            redacted = new_text
    return redacted, count


def detect_prompt_injection_signals(text: str) -> list[str]:
    """Detects heuristic prompt-injection patterns in untrusted repository text.

    Returns a list of matched pattern category names.
    """
    if not text:
        return []
    hits: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    return hits


def sanitize_untrusted_text(text: str) -> tuple[str, int, list[str]]:
    """Sanitizes untrusted repository text for safe inclusion in agent context packs.

    - Strips null bytes and normalizes newlines.
    - Neutralizes triple-backtick fence breakouts.
    - Redacts secret patterns.
    - Detects (and neutralizes) high-confidence prompt-injection phrases.

    Returns (safe_text, redacted_secret_count, injection_signals).
    """
    if not text:
        return "", 0, []
    cleaned = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"`{3,}", "'''", cleaned)
    cleaned, secret_count = redact_secrets(cleaned)
    signals = detect_prompt_injection_signals(cleaned)
    if signals:
        for _, pattern in _INJECTION_PATTERNS:
            cleaned = pattern.sub("[NEUTRALIZED_UNTRUSTED_INSTRUCTION]", cleaned)
    return cleaned, secret_count, signals


def sha256_short(text: str, length: int = 16) -> str:
    """Deterministic truncated SHA-256 hex digest."""
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:length]


def build_trust_boundary(
    redacted_secrets_count: int = 0,
    injection_signals: list[str] | None = None,
) -> TrustBoundaryMetadata:
    """Builds a TrustBoundaryMetadata instance from observed safety counters."""
    unique_signals = sorted(set(injection_signals or []))
    notes = [
        f"Heuristic untrusted-instruction signal detected: {sig} (neutralized; heuristic filter is defense-in-depth only)."
        for sig in unique_signals
    ]
    return TrustBoundaryMetadata(
        injection_signals_detected=len(unique_signals),
        injection_signal_notes=notes,
        redacted_secrets_count=redacted_secrets_count,
    )
