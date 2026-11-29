# RepoDNA v0.10.0 — Complexity Engine

Implementation: `backend/repodna/quality/complexity.py`

## Methodology (`repodna_ast_complexity_v1`)

For every supported function, method, constructor, or destructor symbol whose Tree-sitter AST is available, RepoDNA computes:

1. **Cyclomatic Complexity (`cyclomatic`)**: Starts at `1` and increments by `+1` for each language-specific decision branch (`if`, `elif`/`else if`, `for`/`foreach`, `while`, `do`, `case`/switch arm, `catch`/`except`, ternary `?:`, short-circuit boolean operators `&&`, `||`, `and`, `or`, null-coalescing `??`).
2. **Nesting-Weighted Complexity (`nesting_weighted`)**: Accumulates `1 + current_nesting_depth` for nested control-flow constructs (cognitive-inspired readability weight).
3. **Max Nesting Depth (`max_nesting_depth`)**: Deepest control-flow nesting level inside the symbol body.
4. **Structural Metrics**: `line_count`, `parameter_count`, `return_count`, `branch_count`.
5. **Explainable Contributors (`contributors`)**: Exact list of `ComplexityContributor` records (`line`, `construct_kind`, `delta`, `nesting_depth`) so every score is auditable in the UI, CLI, API, and MCP.

## Safety & Honesty Guarantees

- **Iterative Depth-Capped AST Walk**: Uses an explicit stack (no Python recursion) capped at `_MAX_AST_DEPTH = 128` to prevent `RecursionError` or pathological AST exhaustion on adversarial deeply nested files.
- **No Fabricated Zeroes**: Unsupported languages or missing grammars return `None` (`UNKNOWN_UNSUPPORTED`), never `0` or `1`.
- **Syntax-Error Disclosure**: Symbols inside files with Tree-sitter `ERROR`/`MISSING` nodes are flagged with `has_syntax_error=True` and lower confidence.
