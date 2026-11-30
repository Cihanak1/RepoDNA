"""Bounded, alias-safe YAML loader protecting against YAML Billion Laughs and nesting DoS (SEC-07)."""

from __future__ import annotations

from typing import Any

import yaml

from repodna.security.validators import SecurityValidationError


class _BoundedSafeLoader(yaml.SafeLoader):
    """YAML SafeLoader that bounds node count, nesting depth, and alias expansion during composition."""

    def __init__(
        self,
        stream: str,
        *,
        max_nodes: int = 25_000,
        max_depth: int = 32,
        max_aliases: int = 0,
    ) -> None:
        super().__init__(stream)
        self._max_nodes = max_nodes
        self._max_depth = max_depth
        self._max_aliases = max_aliases
        self._node_count = 0
        self._alias_count = 0
        self._current_depth = 0

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            self._alias_count += 1
            if self._alias_count > self._max_aliases:
                raise SecurityValidationError(
                    "YAML_ALIAS_DISALLOWED",
                    f"YAML alias expansion exceeded maximum allowed ({self._max_aliases}).",
                )
        self._node_count += 1
        if self._node_count > self._max_nodes:
            raise SecurityValidationError(
                "YAML_NODE_LIMIT_EXCEEDED",
                f"YAML document exceeded maximum allowed node count ({self._max_nodes}).",
            )
        self._current_depth += 1
        if self._current_depth > self._max_depth:
            raise SecurityValidationError(
                "YAML_DEPTH_EXCEEDED",
                f"YAML document exceeded maximum allowed nesting depth ({self._max_depth}).",
            )
        try:
            return super().compose_node(parent, index)
        finally:
            self._current_depth -= 1


def safe_load_bounded_yaml(
    raw_text: str,
    *,
    max_bytes: int = 2 * 1024 * 1024,
    max_nodes: int = 25_000,
    max_depth: int = 32,
    max_aliases: int = 0,
) -> Any:
    """Safely parses YAML with hard pre-expansion limits on bytes, nodes, depth, and aliases."""
    encoded_len = len(raw_text.encode("utf-8", errors="replace"))
    if encoded_len > max_bytes:
        raise SecurityValidationError(
            "YAML_SIZE_LIMIT_EXCEEDED",
            f"YAML input ({encoded_len:,} bytes) exceeds maximum allowed ({max_bytes:,} bytes).",
        )
    loader = _BoundedSafeLoader(
        raw_text,
        max_nodes=max_nodes,
        max_depth=max_depth,
        max_aliases=max_aliases,
    )
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()
