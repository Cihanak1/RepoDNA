"""Bounded AST-only structural security signal detector with strict secret redaction.

Honesty & Security Invariants:
- RepoDNA is NOT a full SAST or taint-tracking engine; these are structural AST signals only.
- Uses Tree-sitter AST call/assignment nodes so comments, docstrings, and string literals
  do NOT trigger false positives for API calls.
- Severity and confidence are strictly separated.
- Raw secret values are NEVER stored in signals, evidence snippets, SSE, MCP, or exports.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from repodna.parsers.capabilities import CapabilityLevel, get_language_capability
from repodna.parsers.treesitter_parser import _TS_PARSERS, _init_treesitter_parsers, _node_text
from repodna.quality.complexity import _PARSER_KEY_BY_LANG
from repodna.quality.models import (
    QualityConfidence,
    SecuritySignal,
    SecuritySignalCategory,
)
from repodna.schemas.models import SeverityLevel

_CALL_NODE_TYPES = frozenset({
    "call", "call_expression", "invocation_expression", "method_invocation", "new_expression",
    "object_creation_expression",
})
_ASSIGN_NODE_TYPES = frozenset({
    "assignment", "assignment_expression", "variable_declarator", "init_declarator",
})

_SECRET_VAR_RE = re.compile(
    r"(?:^|_)(api_?key|secret_?key|access_?token|private_?key|auth_?token|password|passwd|client_?secret)$",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(
    r"^(?:changeme|example|dummy|test|fake|placeholder|your[_-]|xxx+|redacted|\$\{|<.*>|\s*)$",
    re.IGNORECASE,
)
_KNOWN_TOKEN_PREFIX_RE = re.compile(
    r"(?:ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA |EC )?PRIVATE KEY-----)"
)


def redact_secrets_in_text(text: str) -> str:
    """Redact high-confidence secret tokens and quoted credential assignments."""
    redacted = _KNOWN_TOKEN_PREFIX_RE.sub("[REDACTED_SECRET]", text)
    redacted = re.sub(
        r"""((?:api_?key|secret_?key|access_?token|private_?key|auth_?token|password|passwd|client_?secret)\s*[:=]\s*["'])([^"']{4,})(["'])""",
        r"\1[REDACTED]\3",
        redacted,
        flags=re.IGNORECASE,
    )
    return redacted


def _signal_id(file_path: str, rule_id: str, line: int, detail: str) -> str:
    h = hashlib.sha256(f"{file_path}|{rule_id}|{line}|{detail}".encode()).hexdigest()[:14]
    return f"sec_{h}"


def _classify_call_signal(
    fn_text: str, full_call_text: str, language: str
) -> tuple[str, SecuritySignalCategory, SeverityLevel, QualityConfidence, str | None, str] | None:
    fn = fn_text.strip()
    lower = fn.lower()

    # 1. Risky dynamic execution
    if language == "Python" and fn in ("eval", "exec", "compile"):
        return (
            "SEC-AST-001",
            SecuritySignalCategory.DYNAMIC_EXECUTION,
            SeverityLevel.WARNING,
            QualityConfidence.MEDIUM,
            "CWE-95",
            f"Dynamic code execution call '{fn}(...)' detected in AST.",
        )
    if language.startswith(("JavaScript", "TypeScript")) and fn in ("eval", "Function", "window.eval"):
        return (
            "SEC-AST-001",
            SecuritySignalCategory.DYNAMIC_EXECUTION,
            SeverityLevel.WARNING,
            QualityConfidence.MEDIUM,
            "CWE-95",
            f"Dynamic JavaScript execution call '{fn}(...)' detected in AST.",
        )

    # 2. Unsafe deserialization candidates
    if language == "Python" and fn in ("pickle.loads", "pickle.load", "marshal.loads", "yaml.load"):
        if fn == "yaml.load" and "SafeLoader" in full_call_text:
            return None
        return (
            "SEC-AST-002",
            SecuritySignalCategory.UNSAFE_DESERIALIZATION,
            SeverityLevel.CRITICAL if "pickle" in fn else SeverityLevel.WARNING,
            QualityConfidence.MEDIUM,
            "CWE-502",
            f"Potential unsafe deserialization call '{fn}(...)' detected in AST.",
        )
    if language == "C#" and ("BinaryFormatter" in fn or "TypeNameHandling.All" in full_call_text):
        return (
            "SEC-AST-002",
            SecuritySignalCategory.UNSAFE_DESERIALIZATION,
            SeverityLevel.CRITICAL,
            QualityConfidence.MEDIUM,
            "CWE-502",
            f"Potential unsafe .NET deserialization pattern '{fn}' detected in AST.",
        )
    if language == "Java" and ("ObjectInputStream" in fn or fn.endswith(".readObject")):
        return (
            "SEC-AST-002",
            SecuritySignalCategory.UNSAFE_DESERIALIZATION,
            SeverityLevel.WARNING,
            QualityConfidence.LOW,
            "CWE-502",
            f"Potential Java deserialization call '{fn}' detected in AST.",
        )

    # 3. Weak cryptographic primitives
    if any(
        tok in lower
        for tok in (
            "hashlib.md5",
            "hashlib.sha1",
            "md5.create",
            "sha1.create",
            "messagedigest.getinstance",
            "crypto.createhash",
        )
    ):
        if "getinstance" in lower or "createhash" in lower:
            if not re.search(r"""["'](?:md5|sha-?1)["']""", full_call_text, re.IGNORECASE):
                return None
        return (
            "SEC-AST-003",
            SecuritySignalCategory.WEAK_CRYPTO,
            SeverityLevel.INFO,
            QualityConfidence.MEDIUM,
            "CWE-328",
            f"Weak cryptographic hash primitive candidate '{fn}' detected (verify whether used for security vs non-crypto checksums).",
        )

    # 4. Unsafe command execution patterns
    if language == "Python" and (
        fn in ("os.system", "os.popen")
        or (fn.startswith("subprocess.") and "shell=True" in full_call_text.replace(" ", ""))
    ):
        return (
            "SEC-AST-004",
            SecuritySignalCategory.UNSAFE_COMMAND_EXEC,
            SeverityLevel.WARNING,
            QualityConfidence.MEDIUM,
            "CWE-78",
            f"Shell command execution pattern '{fn}(...)' detected in AST (verify input sanitization).",
        )
    if language == "Java" and fn.endswith(".exec") and "Runtime" in full_call_text:
        return (
            "SEC-AST-004",
            SecuritySignalCategory.UNSAFE_COMMAND_EXEC,
            SeverityLevel.WARNING,
            QualityConfidence.LOW,
            "CWE-78",
            "Runtime.exec() command execution pattern detected in AST.",
        )
    if language in ("C", "C++") and fn in ("system", "popen", "gets", "strcpy"):
        return (
            "SEC-AST-004",
            SecuritySignalCategory.UNSAFE_COMMAND_EXEC,
            SeverityLevel.WARNING,
            QualityConfidence.MEDIUM,
            "CWE-78" if fn in ("system", "popen") else "CWE-120",
            f"Risky C/C++ standard library call '{fn}(...)' detected in AST.",
        )

    return None


def analyze_file_security_signals(
    *,
    file_path: str,
    content: str,
    language: str,
) -> list[SecuritySignal]:
    """Extract bounded, AST-only structural security signals with strict secret redaction."""
    cap = get_language_capability(language)
    if cap.security_signals == CapabilityLevel.UNSUPPORTED:
        return []

    parser_key = _PARSER_KEY_BY_LANG.get(language)
    _init_treesitter_parsers()
    ts_parser = _TS_PARSERS.get(parser_key) if parser_key else None
    if ts_parser is None:
        return []

    source_bytes = content.encode("utf-8", errors="replace")
    tree = ts_parser.parse(source_bytes)
    signals: list[SecuritySignal] = []

    stack: list[tuple[Any, int]] = [(tree.root_node, 0)]
    while stack and len(signals) < 50:
        node, depth = stack.pop()
        if depth > 140:
            continue
        ntype = node.type
        line_start = node.start_point[0] + 1
        line_end = max(line_start, node.end_point[0] + 1)

        if ntype in _CALL_NODE_TYPES:
            fn_node = (
                node.child_by_field_name("function")
                or node.child_by_field_name("name")
                or node.child_by_field_name("type")
                or node.child_by_field_name("constructor")
            )
            if fn_node is not None:
                fn_text = _node_text(source_bytes, fn_node).strip()
                full_text = _node_text(source_bytes, node)[:300]
                matched = _classify_call_signal(fn_text, full_text, language)
                if matched is not None:
                    rid, cat, sev, conf, cwe, expl = matched
                    signals.append(
                        SecuritySignal(
                            signal_id=_signal_id(file_path, rid, line_start, fn_text),
                            rule_id=rid,
                            category=cat,
                            severity=sev,
                            confidence=conf,
                            language=language,
                            file_path=file_path,
                            line_start=line_start,
                            line_end=line_end,
                            symbol_name=fn_text[:80],
                            cwe_id=cwe,
                            redacted_snippet=redact_secrets_in_text(full_text)[:200],
                            explanation=expl,
                        )
                    )
        elif ntype in _ASSIGN_NODE_TYPES:
            left = node.child_by_field_name("left") or node.child_by_field_name("name") or node.child_by_field_name("declarator")
            right = node.child_by_field_name("right") or node.child_by_field_name("value")
            if left is not None and right is not None:
                var_name = _node_text(source_bytes, left).strip().split(".")[-1]
                rhs_text = _node_text(source_bytes, right).strip()
                is_str_lit = (
                    (rhs_text.startswith('"') and rhs_text.endswith('"'))
                    or (rhs_text.startswith("'") and rhs_text.endswith("'"))
                )
                if is_str_lit and _SECRET_VAR_RE.search(var_name):
                    unquoted = rhs_text[1:-1].strip()
                    if len(unquoted) >= 8 and not _PLACEHOLDER_RE.match(unquoted):
                        signals.append(
                            SecuritySignal(
                                signal_id=_signal_id(file_path, "SEC-AST-005", line_start, var_name),
                                rule_id="SEC-AST-005",
                                category=SecuritySignalCategory.HARDCODED_CREDENTIAL,
                                severity=SeverityLevel.CRITICAL,
                                confidence=QualityConfidence.MEDIUM,
                                language=language,
                                file_path=file_path,
                                line_start=line_start,
                                line_end=line_end,
                                symbol_name=var_name,
                                cwe_id="CWE-798",
                                redacted_snippet=f"{var_name} = \"[REDACTED]\"",
                                explanation=(
                                    f"Potential hardcoded credential assigned to '{var_name}'. "
                                    "Value has been redacted; verify whether this is a real secret or non-sensitive test literal."
                                ),
                            )
                        )

        for ch in reversed(node.children):
            stack.append((ch, depth + 1))

    return signals
