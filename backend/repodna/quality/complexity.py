"""Language-aware deterministic Cyclomatic & Nesting-Weighted Complexity Engine."""

from __future__ import annotations

from typing import Any

from repodna.brain.models import SymbolDefinition, SymbolKind
from repodna.parsers.capabilities import CapabilityLevel, get_language_capability
from repodna.parsers.treesitter_parser import _TS_PARSERS, _init_treesitter_parsers, _node_text
from repodna.quality.models import ComplexityContributor, SymbolComplexityMetric

_PARSER_KEY_BY_LANG: dict[str, str] = {
    "Python": "python",
    "TypeScript": "typescript",
    "TypeScript (TSX)": "tsx",
    "JavaScript": "javascript",
    "JavaScript (JSX)": "javascript",
    "Go": "go",
    "Rust": "rust",
    "C#": "c_sharp",
    "Java": "java",
    "C": "c",
    "C++": "cpp",
    "C/C++ Header": "cpp",
    "C++ Header": "cpp",
}

_FUNCTION_NODE_TYPES: dict[str, frozenset[str]] = {
    "python": frozenset({"function_definition"}),
    "typescript": frozenset({"function_declaration", "method_definition", "arrow_function", "function_expression"}),
    "tsx": frozenset({"function_declaration", "method_definition", "arrow_function", "function_expression"}),
    "javascript": frozenset({"function_declaration", "method_definition", "arrow_function", "function_expression"}),
    "go": frozenset({"function_declaration", "method_declaration"}),
    "rust": frozenset({"function_item"}),
    "c_sharp": frozenset({"method_declaration", "constructor_declaration", "destructor_declaration", "local_function_statement"}),
    "java": frozenset({"method_declaration", "constructor_declaration"}),
    "c": frozenset({"function_definition"}),
    "cpp": frozenset({"function_definition"}),
}

_BRANCH_NODE_TYPES: dict[str, frozenset[str]] = {
    "python": frozenset({
        "if_statement", "elif_clause", "for_statement", "while_statement",
        "except_clause", "conditional_expression", "case_clause",
        "for_in_clause", "if_clause",
    }),
    "typescript": frozenset({
        "if_statement", "for_statement", "for_in_statement", "while_statement",
        "do_statement", "switch_case", "catch_clause", "ternary_expression",
    }),
    "tsx": frozenset({
        "if_statement", "for_statement", "for_in_statement", "while_statement",
        "do_statement", "switch_case", "catch_clause", "ternary_expression",
    }),
    "javascript": frozenset({
        "if_statement", "for_statement", "for_in_statement", "while_statement",
        "do_statement", "switch_case", "catch_clause", "ternary_expression",
    }),
    "go": frozenset({
        "if_statement", "for_statement", "expression_case", "type_case",
        "communication_case",
    }),
    "rust": frozenset({
        "if_expression", "for_expression", "while_expression", "loop_expression",
        "match_arm",
    }),
    "c_sharp": frozenset({
        "if_statement", "for_statement", "foreach_statement", "while_statement",
        "do_statement", "switch_section", "catch_clause", "conditional_expression",
        "switch_expression_arm",
    }),
    "java": frozenset({
        "if_statement", "for_statement", "enhanced_for_statement", "while_statement",
        "do_statement", "switch_block_statement_group", "switch_rule",
        "catch_clause", "ternary_expression",
    }),
    "c": frozenset({
        "if_statement", "for_statement", "while_statement", "do_statement",
        "case_statement", "conditional_expression",
    }),
    "cpp": frozenset({
        "if_statement", "for_statement", "for_range_loop", "while_statement",
        "do_statement", "case_statement", "catch_clause", "conditional_expression",
    }),
}

_NESTING_NODE_TYPES: frozenset[str] = frozenset({
    "if_statement", "if_expression", "for_statement", "for_in_statement",
    "for_range_loop", "foreach_statement", "enhanced_for_statement",
    "while_statement", "while_expression", "do_statement", "loop_expression",
    "switch_statement", "switch_expression", "match_expression",
    "try_statement", "catch_clause", "except_clause",
})

_RETURN_NODE_TYPES: frozenset[str] = frozenset({
    "return_statement", "return_expression", "yield", "throw_statement", "raise_statement",
})

_BOOL_OPS = frozenset({"&&", "||", "and", "or", "??"})

_MAX_AST_DEPTH = 150


def _count_parameters(source_bytes: bytes, fn_node: Any, parser_key: str) -> int:
    params_node = fn_node.child_by_field_name("parameters")
    if params_node is None and parser_key in ("c", "cpp"):
        decl = fn_node.child_by_field_name("declarator")
        if decl is not None:
            params_node = decl.child_by_field_name("parameters")
    if params_node is None:
        return 0
    count = 0
    for ch in params_node.named_children:
        if ch.type in ("comment", "decorator"):
            continue
        txt = _node_text(source_bytes, ch).strip()
        if not txt or txt in ("self", "cls", "void"):
            continue
        count += 1
    return count


def _count_logical_sloc(lines: list[str], line_start: int, line_end: int) -> int:
    sloc = 0
    for ln in lines[max(0, line_start - 1) : min(len(lines), line_end)]:
        s = ln.strip()
        if not s or s.startswith(("//", "#", "/*", "*", "*/")):
            continue
        sloc += 1
    return sloc


def _measure_function_node(
    source_bytes: bytes,
    lines: list[str],
    fn_node: Any,
    parser_key: str,
) -> tuple[int, int, int, int, int, int, int, list[ComplexityContributor]]:
    """
    Compute (cyclomatic, nesting_weighted, max_nesting, logical_sloc, param_count,
    branch_count, return_count, contributors) for one AST function/method node.
    """
    branch_types = _BRANCH_NODE_TYPES.get(parser_key, frozenset())
    fn_types = _FUNCTION_NODE_TYPES.get(parser_key, frozenset())

    cyclomatic = 1
    nesting_weighted = 0
    max_nesting = 0
    branch_count = 0
    return_count = 0
    contributors: list[ComplexityContributor] = []

    # Iterative DFS with explicit (node, depth, ast_depth) to avoid Python RecursionError on hostile inputs
    stack: list[tuple[Any, int, int]] = [(ch, 0, 1) for ch in reversed(fn_node.children)]
    while stack:
        node, nest_depth, ast_depth = stack.pop()
        if ast_depth > _MAX_AST_DEPTH:
            continue
        ntype = node.type
        line_no = node.start_point[0] + 1

        # Do not double-count nested inner function bodies into outer function complexity
        if ntype in fn_types and node is not fn_node:
            continue

        if ntype in branch_types:
            cyclomatic += 1
            branch_count += 1
            nw_delta = 1 + nest_depth
            nesting_weighted += nw_delta
            if len(contributors) < 100:
                contributors.append(
                    ComplexityContributor(
                        construct_kind=ntype,
                        line=line_no,
                        cyclomatic_delta=1,
                        nesting_depth=nest_depth,
                        nesting_weighted_delta=nw_delta,
                    )
                )
        elif ntype in ("boolean_operator", "binary_expression"):
            op_node = node.child_by_field_name("operator")
            op_text = _node_text(source_bytes, op_node).strip() if op_node is not None else ""
            if op_text in _BOOL_OPS:
                cyclomatic += 1
                branch_count += 1
                nesting_weighted += 1
                if len(contributors) < 100:
                    contributors.append(
                        ComplexityContributor(
                            construct_kind=f"boolean_op({op_text})",
                            line=line_no,
                            cyclomatic_delta=1,
                            nesting_depth=nest_depth,
                            nesting_weighted_delta=1,
                        )
                    )

        if ntype in _RETURN_NODE_TYPES:
            return_count += 1

        next_nest = nest_depth + 1 if ntype in _NESTING_NODE_TYPES else nest_depth
        if next_nest > max_nesting:
            max_nesting = next_nest

        for ch in reversed(node.children):
            stack.append((ch, next_nest, ast_depth + 1))

    line_start = fn_node.start_point[0] + 1
    line_end = max(line_start, fn_node.end_point[0] + 1)
    logical_sloc = _count_logical_sloc(lines, line_start, line_end)
    param_count = _count_parameters(source_bytes, fn_node, parser_key)
    return (
        cyclomatic,
        nesting_weighted,
        max_nesting,
        logical_sloc,
        param_count,
        branch_count,
        return_count,
        contributors,
    )


def analyze_file_complexity(
    *,
    file_path: str,
    content: str,
    language: str,
    symbols: list[SymbolDefinition],
) -> list[SymbolComplexityMetric]:
    """
    Compute deterministic complexity metrics for all function/method/constructor symbols in `file_path`.
    Returns `cyclomatic_complexity=None` and `capability=UNSUPPORTED` for unsupported languages (never fake 0).
    """
    callable_syms = [
        s
        for s in symbols
        if s.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD, SymbolKind.CONSTRUCTOR, SymbolKind.DESTRUCTOR)
    ]
    if not callable_syms:
        return []

    cap = get_language_capability(language)
    parser_key = _PARSER_KEY_BY_LANG.get(language)
    _init_treesitter_parsers()
    ts_parser = _TS_PARSERS.get(parser_key) if parser_key else None

    if cap.complexity == CapabilityLevel.UNSUPPORTED or ts_parser is None or parser_key is None:
        return [
            SymbolComplexityMetric(
                symbol_id=s.id,
                symbol_name=s.name,
                qualified_name=s.qualified_name,
                file_path=file_path,
                language=language,
                line_start=s.line_start,
                line_end=s.line_end,
                cyclomatic_complexity=None,
                nesting_weighted_complexity=None,
                max_nesting_depth=None,
                logical_sloc=None,
                function_length=max(1, s.line_end - s.line_start + 1),
                parameter_count=None,
                branch_count=None,
                return_count=None,
                capability=CapabilityLevel.UNSUPPORTED,
                has_syntax_error=s.has_syntax_error,
                evidence_id=s.evidence_id,
            )
            for s in callable_syms
        ]

    source_bytes = content.encode("utf-8", errors="replace")
    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    tree = ts_parser.parse(source_bytes)
    file_has_error = bool(tree.root_node.has_error)

    # Index AST function nodes by starting line for O(1) symbol matching
    fn_types = _FUNCTION_NODE_TYPES.get(parser_key, frozenset())
    nodes_by_line: dict[int, list[Any]] = {}
    stack = [tree.root_node]
    while stack:
        n = stack.pop()
        if n.type in fn_types:
            ln = n.start_point[0] + 1
            nodes_by_line.setdefault(ln, []).append(n)
        stack.extend(reversed(n.children))

    results: list[SymbolComplexityMetric] = []
    for sym in callable_syms:
        fn_node = None
        # Match exact line or decorated definition (+1..+5 lines down)
        for offset in range(0, 6):
            cands = nodes_by_line.get(sym.line_start + offset)
            if cands:
                fn_node = cands[0]
                break

        if fn_node is None:
            results.append(
                SymbolComplexityMetric(
                    symbol_id=sym.id,
                    symbol_name=sym.name,
                    qualified_name=sym.qualified_name,
                    file_path=file_path,
                    language=language,
                    line_start=sym.line_start,
                    line_end=sym.line_end,
                    cyclomatic_complexity=None,
                    nesting_weighted_complexity=None,
                    max_nesting_depth=None,
                    logical_sloc=None,
                    function_length=max(1, sym.line_end - sym.line_start + 1),
                    parameter_count=None,
                    branch_count=None,
                    return_count=None,
                    capability=CapabilityLevel.PARTIAL,
                    has_syntax_error=file_has_error or sym.has_syntax_error,
                    evidence_id=sym.evidence_id,
                )
            )
            continue

        cc, nw, max_nest, sloc, params, branches, returns, contribs = _measure_function_node(
            source_bytes, lines, fn_node, parser_key
        )
        results.append(
            SymbolComplexityMetric(
                symbol_id=sym.id,
                symbol_name=sym.name,
                qualified_name=sym.qualified_name,
                file_path=file_path,
                language=language,
                line_start=sym.line_start,
                line_end=sym.line_end,
                cyclomatic_complexity=cc,
                nesting_weighted_complexity=nw,
                max_nesting_depth=max_nest,
                logical_sloc=sloc,
                function_length=max(1, sym.line_end - sym.line_start + 1),
                parameter_count=params,
                branch_count=branches,
                return_count=returns,
                capability=cap.complexity,
                has_syntax_error=file_has_error or bool(fn_node.has_error) or sym.has_syntax_error,
                contributors=contribs,
                evidence_id=sym.evidence_id,
            )
        )

    return results
