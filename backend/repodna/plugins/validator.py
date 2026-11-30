"""Safe loader, schema validator, ReDoS guard, and cache-fingerprint generator for Declarative Plugins."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

from repodna.plugins.models import (
    MAX_MANIFEST_BYTES,
    MAX_REGEX_LEN,
    MAX_RULES_PER_PACK,
    MAX_YAML_DEPTH,
    PLUGIN_SCHEMA_VERSION,
    DeclarativePluginManifest,
    PluginValidationError,
)

# Structural ReDoS guard (SEC-10): enforces a safe linear-time regex subset without private APIs
_BACKREF_OR_LOOKAROUND_RE = re.compile(r"\\[1-9]|\(\?[=!<]")
_BOUNDED_QUANT_RE = re.compile(r"\{(\d+)(?:,(\d*))?\}")
_ADJACENT_UNBOUNDED_RE = re.compile(
    r"(?:\.\*|\.\+|\\w\+|\\w\*|\\S\+|\\S\*|\[[^\]]+\][+*])(?:\.\*|\.\+|\\w\+|\\w\*|\\S\+|\\S\*|\[[^\]]+\][+*])"
)
_MAX_BOUNDED_REPEAT = 32


def _has_unsafe_nested_or_alternation_quantifier(pattern: str) -> bool:
    """Walks the regex structure tracking group depth to reject nested quantifiers and quantified alternations."""
    # Stack frames: [has_inner_quantifier, has_alternation]
    stack: list[list[bool]] = []
    in_char_class = False
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if in_char_class:
            if ch == "]":
                in_char_class = False
            i += 1
            continue
        if ch == "[":
            in_char_class = True
            i += 1
            continue
        if ch == "(":
            stack.append([False, False])
            i += 1
            continue
        if ch == "|":
            if stack:
                stack[-1][1] = True
            i += 1
            continue
        if ch == ")":
            frame = stack.pop() if stack else [False, False]
            # Check if this group is followed by a quantifier (+, *, ?, or {m,n})
            next_idx = i + 1
            is_quantified = False
            if next_idx < n and pattern[next_idx] in "+*?{":
                # A bare single optional `?` on a non-nested group is safe; +, *, {n,m} with repeat > 1 are dangerous
                if pattern[next_idx] in "+*{":
                    is_quantified = True
                elif pattern[next_idx] == "?" and frame[0]:
                    is_quantified = True
            if is_quantified and (frame[0] or frame[1]):
                return True
            if stack and (frame[0] or is_quantified):
                stack[-1][0] = True
            i += 1
            continue
        if ch in "+*{" and stack:
            stack[-1][0] = True
        i += 1
    return False


def validate_safe_regex(pattern: str) -> re.Pattern[str]:
    """Validates and compiles a bounded regex while rejecting ReDoS-prone constructs (SEC-10)."""
    if not isinstance(pattern, str) or not pattern:
        raise PluginValidationError("INVALID_REGEX", "Regex pattern must be a non-empty string.")
    if len(pattern) > MAX_REGEX_LEN:
        raise PluginValidationError(
            "REGEX_TOO_LONG",
            f"Regex length {len(pattern)} exceeds maximum allowed length of {MAX_REGEX_LEN}.",
        )
    if _BACKREF_OR_LOOKAROUND_RE.search(pattern):
        raise PluginValidationError(
            "UNSAFE_REDOS_REGEX",
            f"Regex '{pattern}' rejected by ReDoS guard (backreferences and lookarounds are disallowed).",
        )
    for m in _BOUNDED_QUANT_RE.finditer(pattern):
        low = int(m.group(1))
        high = int(m.group(2)) if m.group(2) else low
        if low > _MAX_BOUNDED_REPEAT or high > _MAX_BOUNDED_REPEAT:
            raise PluginValidationError(
                "UNSAFE_REDOS_REGEX",
                f"Regex '{pattern}' rejected by ReDoS guard (bounded repetition exceeds {_MAX_BOUNDED_REPEAT}).",
            )
    if _ADJACENT_UNBOUNDED_RE.search(pattern) or _has_unsafe_nested_or_alternation_quantifier(pattern):
        raise PluginValidationError(
            "UNSAFE_REDOS_REGEX",
            f"Regex '{pattern}' rejected by ReDoS guard (nested/overlapping quantifiers or quantified alternation disallowed).",
        )
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise PluginValidationError("INVALID_REGEX", f"Invalid regex '{pattern}': {exc}") from exc


def _check_nesting_depth(obj: Any, current: int = 0) -> None:
    if current > MAX_YAML_DEPTH:
        raise PluginValidationError(
            "EXCESSIVE_NESTING",
            f"Plugin manifest nesting depth exceeds maximum allowed ({MAX_YAML_DEPTH}).",
        )
    if isinstance(obj, dict):
        for v in obj.values():
            _check_nesting_depth(v, current + 1)
    elif isinstance(obj, list):
        for item in obj:
            _check_nesting_depth(item, current + 1)


def load_and_validate_plugin_manifest(
    manifest_path: Path | str,
    *,
    repo_root: Path | None = None,
) -> DeclarativePluginManifest:
    """Safely loads and validates a YAML/JSON declarative plugin manifest.

    Enforces:
    - Repository boundary containment if `repo_root` is provided.
    - Maximum manifest size (`MAX_MANIFEST_BYTES`).
    - Safe YAML loading (`yaml.safe_load`, no Python object tags).
    - Nesting depth cap (`MAX_YAML_DEPTH`).
    - Schema version compatibility (`1.0`).
    - Duplicate rule_id rejection and safe regex validation.
    """
    p = Path(manifest_path).resolve()
    if repo_root is not None:
        root_res = repo_root.resolve()
        try:
            p.relative_to(root_res)
        except ValueError as exc:
            raise PluginValidationError(
                "PATH_OUTSIDE_REPO",
                f"Plugin manifest '{p}' escapes authorized repository root '{root_res}'.",
            ) from exc

    if not p.exists() or not p.is_file():
        raise PluginValidationError("MANIFEST_NOT_FOUND", f"Plugin manifest not found: '{p}'.")

    size = p.stat().st_size
    if size > MAX_MANIFEST_BYTES:
        raise PluginValidationError(
            "MANIFEST_TOO_LARGE",
            f"Plugin manifest size ({size:,} bytes) exceeds maximum ({MAX_MANIFEST_BYTES:,} bytes).",
        )

    raw_text = p.read_text(encoding="utf-8", errors="replace")
    try:
        if p.suffix.lower() == ".json":
            data = json.loads(raw_text)
        else:
            from repodna.security.safe_yaml import safe_load_bounded_yaml

            data = safe_load_bounded_yaml(raw_text, max_bytes=MAX_MANIFEST_BYTES, max_aliases=0)
    except Exception as exc:
        raise PluginValidationError("PARSE_ERROR", f"Failed to parse plugin manifest '{p.name}': {exc}") from exc

    if not isinstance(data, dict):
        raise PluginValidationError("INVALID_ROOT", "Plugin manifest root must be a YAML/JSON mapping.")

    _check_nesting_depth(data)

    # Reject unknown executable keys explicitly
    for forbidden_key in (
        "entrypoint",
        "python_module",
        "script",
        "command",
        "exec",
        "shell",
        "eval",
        "python",
        "hook",
    ):
        if forbidden_key in data:
            raise PluginValidationError(
                "EXECUTABLE_PLUGIN_DISALLOWED",
                f"Field '{forbidden_key}' is forbidden in zero-execution declarative plugins.",
            )

    try:
        manifest = DeclarativePluginManifest.model_validate(data)
    except Exception as exc:
        raise PluginValidationError("SCHEMA_INVALID", f"Manifest schema validation failed: {exc}") from exc

    if manifest.schema_version != PLUGIN_SCHEMA_VERSION:
        raise PluginValidationError(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"Unsupported plugin schema_version '{manifest.schema_version}'; expected '{PLUGIN_SCHEMA_VERSION}'.",
        )

    if len(manifest.rules) > MAX_RULES_PER_PACK:
        raise PluginValidationError(
            "TOO_MANY_RULES",
            f"Manifest defines {len(manifest.rules)} rules; maximum allowed is {MAX_RULES_PER_PACK}.",
        )

    seen_rule_ids: set[str] = set()
    for rule in manifest.rules:
        if rule.rule_id in seen_rule_ids:
            raise PluginValidationError("DUPLICATE_RULE_ID", f"Duplicate rule_id '{rule.rule_id}' in '{manifest.plugin_id}'.")
        seen_rule_ids.add(rule.rule_id)
        for regex_key in ("pattern", "regex", "import_pattern", "required_pattern", "forbidden_pattern"):
            val = rule.params.get(regex_key)
            if val is not None:
                validate_safe_regex(str(val))

    return manifest


def discover_local_plugin_manifests(repo_root: Path) -> list[Path]:
    """Discovers declarative plugin manifests under `.repodna/plugins/*.{yml,yaml,json}`."""
    plugins_dir = (repo_root.resolve() / ".repodna" / "plugins")
    if not plugins_dir.exists() or not plugins_dir.is_dir():
        return []
    found: list[Path] = []
    for item in sorted(plugins_dir.iterdir()):
        if item.is_file() and item.suffix.lower() in (".yml", ".yaml", ".json") and not item.is_symlink():
            found.append(item)
    return found[:25]


def compute_plugins_fingerprint(manifests: list[DeclarativePluginManifest]) -> str:
    """Computes a deterministic SHA-256 fingerprint across active plugin manifests for cache invalidation."""
    if not manifests:
        return "no_plugins"
    canonical = json.dumps(
        [m.model_dump(mode="json") for m in sorted(manifests, key=lambda x: (x.plugin_id, x.plugin_version))],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def export_plugin_json_schema() -> dict[str, Any]:
    """Exports the JSON Schema for DeclarativePluginManifest v1.0."""
    return DeclarativePluginManifest.model_json_schema()
