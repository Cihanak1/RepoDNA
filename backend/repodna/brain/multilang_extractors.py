"""Deep Tree-sitter AST symbol, scope, and reference extractors for C#, Java, C, and C++."""

from __future__ import annotations

import re
from typing import Any

from repodna.brain.evidence import extract_evidence_snippet
from repodna.brain.models import (
    EvidenceReference,
    EvidenceType,
    ReferenceKind,
    ResolutionStatus,
    SymbolDefinition,
    SymbolKind,
    SymbolReference,
)
from repodna.parsers.treesitter_parser import (
    _TS_PARSERS,
    _extract_c_declarator_name,
    _init_treesitter_parsers,
    _node_text,
)
from repodna.schemas.models import LanguageSupportLevel


def _extract_sig(lines: list[str], line_start: int) -> str:
    if 1 <= line_start <= len(lines):
        chunk = lines[line_start - 1 : min(len(lines), line_start + 2)]
        sig = " ".join(ln.strip() for ln in chunk)
        return sig[:157] + "..." if len(sig) > 160 else sig
    return ""


def _make_symbol_and_evidence(
    *,
    file_path: str,
    content: str,
    lines: list[str],
    revision: str,
    language: str,
    support_lvl: LanguageSupportLevel,
    name: str,
    kind: SymbolKind,
    node: Any,
    container_name: str | None,
    namespace_name: str | None,
    visibility: str,
    annotations: list[str],
    is_exported: bool,
    is_partial: bool = False,
    is_override: bool = False,
    has_syntax_error: bool = False,
    sep: str = ".",
) -> tuple[SymbolDefinition, EvidenceReference]:
    line_start = node.start_point[0] + 1
    line_end = max(line_start, node.end_point[0] + 1)
    col_start = node.start_point[1]
    col_end = node.end_point[1]

    q_parts = [p for p in (namespace_name, container_name, name) if p]
    qualified = sep.join(q_parts) if q_parts else name

    sym_id = SymbolDefinition.generate_id(file_path, name, kind, line_start, container_name)
    ev_id = EvidenceReference.generate_id(
        revision, file_path, line_start, line_end, EvidenceType.SYMBOL_DEFINITION, name
    )
    snippet, c_hash = extract_evidence_snippet(content, line_start, line_end, pre_split_lines=lines)
    err_note = " (partial extraction: file has syntax errors)" if has_syntax_error else ""
    ev = EvidenceReference(
        evidence_id=ev_id,
        repository_revision=revision,
        file_path=file_path,
        line_start=line_start,
        line_end=line_end,
        evidence_type=EvidenceType.SYMBOL_DEFINITION,
        symbol_name=name,
        symbol_kind=kind,
        support_level=support_lvl,
        confidence_reason=f"Tree-sitter {language} AST {kind.value} '{qualified}'{err_note}",
        code_snippet=snippet,
        content_hash=c_hash,
    )
    sym = SymbolDefinition(
        id=sym_id,
        name=name,
        kind=kind,
        file_path=file_path,
        line_start=line_start,
        line_end=line_end,
        column_start=col_start,
        column_end=col_end,
        language=language,
        container_name=container_name,
        qualified_name=qualified,
        namespace_name=namespace_name,
        visibility=visibility,
        annotations=annotations,
        is_exported=is_exported,
        is_partial=is_partial,
        is_override=is_override,
        has_syntax_error=has_syntax_error,
        signature=_extract_sig(lines, line_start),
        evidence_id=ev_id,
    )
    return sym, ev


def _parse_csharp_modifiers(source_bytes: bytes, node: Any) -> tuple[str, list[str], bool, bool]:
    """Return (visibility, annotations, is_partial, is_override) for a C# declaration node."""
    mods: set[str] = set()
    anns: list[str] = []
    for child in node.named_children:
        if child.type == "modifier":
            mods.add(_node_text(source_bytes, child).strip().lower())
        elif child.type == "attribute_list":
            for attr in child.named_children:
                if attr.type == "attribute":
                    aname = attr.child_by_field_name("name")
                    if aname is not None:
                        anns.append(_node_text(source_bytes, aname).strip())
                    else:
                        anns.append(_node_text(source_bytes, attr).strip().split("(")[0].strip())
    if "public" in mods:
        vis = "public"
    elif "internal" in mods:
        vis = "internal"
    elif "protected" in mods:
        vis = "protected"
    elif "private" in mods:
        vis = "private"
    else:
        vis = "private" if node.type not in (
            "class_declaration",
            "interface_declaration",
            "struct_declaration",
            "record_declaration",
            "enum_declaration",
        ) else "internal"
    is_partial = "partial" in mods
    is_override = bool(mods & {"override", "virtual", "abstract"})
    return vis, anns, is_partial, is_override


def extract_csharp_symbols(
    file_path: str,
    content: str,
    source_bytes: bytes,
    revision: str,
    support_lvl: LanguageSupportLevel,
) -> tuple[list[SymbolDefinition], list[SymbolReference], list[EvidenceReference]]:
    """Extract C# namespaces, types, members, attributes, partial flags, and references via Tree-sitter."""
    _init_treesitter_parsers()
    ts_parser = _TS_PARSERS.get("c_sharp")
    if ts_parser is None:
        return [], [], []

    symbols: list[SymbolDefinition] = []
    references: list[SymbolReference] = []
    evidence_items: list[EvidenceReference] = []
    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()

    tree = ts_parser.parse(source_bytes)
    has_err = bool(tree.root_node.has_error)

    # Detect file-scoped namespace once at compilation_unit level
    file_namespace: str | None = None
    for ch in tree.root_node.named_children:
        if ch.type == "file_scoped_namespace_declaration":
            n_node = ch.child_by_field_name("name")
            if n_node is not None:
                file_namespace = _node_text(source_bytes, n_node).strip()
            break

    _TYPE_KIND_MAP: dict[str, SymbolKind] = {
        "class_declaration": SymbolKind.CLASS,
        "interface_declaration": SymbolKind.INTERFACE,
        "struct_declaration": SymbolKind.STRUCT,
        "record_declaration": SymbolKind.RECORD,
        "enum_declaration": SymbolKind.ENUM,
    }

    def visit(node: Any, cur_ns: str | None, cur_container: str | None) -> None:
        ntype = node.type
        line_no = node.start_point[0] + 1
        col_no = node.start_point[1]

        if ntype == "using_directive":
            raw = _node_text(source_bytes, node).strip().rstrip(";").strip()
            cleaned = re.sub(r"^(?:global\s+)?using\s+(?:static\s+)?", "", raw).strip()
            alias_name: str | None = None
            if "=" in cleaned:
                left, right = cleaned.split("=", 1)
                alias_name = left.strip()
                cleaned = right.strip()
            if cleaned:
                references.append(
                    SymbolReference(
                        file_path=file_path,
                        line=line_no,
                        column=col_no,
                        symbol_name=cleaned.split(".")[-1],
                        reference_kind=ReferenceKind.IMPORT,
                        module_specifier=cleaned,
                        alias_name=alias_name,
                        source_symbol_name=cur_container,
                        resolution_status=ResolutionStatus.UNRESOLVED,
                        confidence_reason=f"C# using directive '{cleaned}'",
                    )
                )
            return

        if ntype in ("namespace_declaration", "file_scoped_namespace_declaration"):
            n_node = node.child_by_field_name("name")
            ns_name = _node_text(source_bytes, n_node).strip() if n_node is not None else cur_ns
            next_ns = f"{cur_ns}.{ns_name}" if cur_ns and ns_name and cur_ns != ns_name else ns_name
            for ch in node.named_children:
                if ch is not n_node:
                    visit(ch, next_ns, cur_container)
            return

        if ntype in _TYPE_KIND_MAP:
            kind = _TYPE_KIND_MAP[ntype]
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                tname = _node_text(source_bytes, name_node).strip()
                vis, anns, is_partial, is_override = _parse_csharp_modifiers(source_bytes, node)
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language="C#",
                    support_lvl=support_lvl,
                    name=tname,
                    kind=kind,
                    node=node,
                    container_name=cur_container,
                    namespace_name=cur_ns,
                    visibility=vis,
                    annotations=anns,
                    is_exported=(vis in ("public", "internal")),
                    is_partial=is_partial,
                    is_override=is_override,
                    has_syntax_error=has_err or bool(node.has_error),
                )
                symbols.append(sym)
                evidence_items.append(ev)

                # Extract base_list inheritance / interface implementations
                for ch in node.named_children:
                    if ch.type == "base_list":
                        for btype in ch.named_children:
                            btext = _node_text(source_bytes, btype).strip().split("<")[0].strip()
                            if btext:
                                references.append(
                                    SymbolReference(
                                        file_path=file_path,
                                        line=btype.start_point[0] + 1,
                                        column=btype.start_point[1],
                                        symbol_name=btext.split(".")[-1],
                                        qualifier=btext.rsplit(".", 1)[0] if "." in btext else None,
                                        reference_kind=ReferenceKind.INHERITANCE,
                                        source_symbol_name=tname,
                                        resolution_status=ResolutionStatus.CANDIDATE,
                                        confidence_reason=f"C# base type/interface '{btext}' on '{tname}'",
                                    )
                                )

                next_container = f"{cur_container}.{tname}" if cur_container else tname
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.named_children:
                        visit(ch, cur_ns, next_container)
                return

        if ntype in ("method_declaration", "constructor_declaration", "destructor_declaration", "property_declaration"):
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                mname = _node_text(source_bytes, name_node).strip()
                vis, anns, is_partial, is_override = _parse_csharp_modifiers(source_bytes, node)
                kind_map = {
                    "method_declaration": SymbolKind.METHOD,
                    "constructor_declaration": SymbolKind.CONSTRUCTOR,
                    "destructor_declaration": SymbolKind.DESTRUCTOR,
                    "property_declaration": SymbolKind.PROPERTY,
                }
                kind = kind_map[ntype]
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language="C#",
                    support_lvl=support_lvl,
                    name=mname,
                    kind=kind,
                    node=node,
                    container_name=cur_container,
                    namespace_name=cur_ns,
                    visibility=vis,
                    annotations=anns,
                    is_exported=(vis in ("public", "protected", "internal")),
                    is_partial=is_partial,
                    is_override=is_override,
                    has_syntax_error=has_err or bool(node.has_error),
                )
                symbols.append(sym)
                evidence_items.append(ev)

            # Traverse body for calls & creations
            for ch in node.named_children:
                visit(ch, cur_ns, cur_container)
            return

        if ntype in ("field_declaration", "event_field_declaration", "event_declaration"):
            vis, anns, is_partial, is_override = _parse_csharp_modifiers(source_bytes, node)
            kind = SymbolKind.EVENT if "event" in ntype else SymbolKind.FIELD
            for ch in node.named_children:
                if ch.type == "variable_declaration":
                    for vd in ch.named_children:
                        if vd.type == "variable_declarator":
                            vname_n = vd.child_by_field_name("name") or (
                                vd.named_children[0] if vd.named_children else None
                            )
                            if vname_n is not None:
                                vname = _node_text(source_bytes, vname_n).strip()
                                if vname:
                                    sym, ev = _make_symbol_and_evidence(
                                        file_path=file_path,
                                        content=content,
                                        lines=lines,
                                        revision=revision,
                                        language="C#",
                                        support_lvl=support_lvl,
                                        name=vname,
                                        kind=kind,
                                        node=vd,
                                        container_name=cur_container,
                                        namespace_name=cur_ns,
                                        visibility=vis,
                                        annotations=anns,
                                        is_exported=(vis in ("public", "protected", "internal")),
                                        is_partial=is_partial,
                                        is_override=is_override,
                                        has_syntax_error=has_err or bool(node.has_error),
                                    )
                                    symbols.append(sym)
                                    evidence_items.append(ev)
            return

        if ntype == "invocation_expression":
            fn = node.child_by_field_name("function")
            if fn is not None:
                ftext = _node_text(source_bytes, fn).strip()
                base_call = ftext.split("<")[0].strip()
                if "." in base_call:
                    qual, callee = base_call.rsplit(".", 1)
                else:
                    qual, callee = None, base_call
                if callee and callee.isidentifier():
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=callee,
                            qualifier=qual,
                            reference_kind=ReferenceKind.CALL,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.CANDIDATE,
                            confidence_reason=f"C# method invocation '{ftext}' (overload/virtual dispatch static candidate)",
                        )
                    )
        elif ntype == "object_creation_expression":
            tnode = node.child_by_field_name("type")
            if tnode is not None:
                ttext = _node_text(source_bytes, tnode).strip().split("<")[0].strip()
                tname = ttext.split(".")[-1]
                if tname and tname.isidentifier():
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=tname,
                            qualifier=ttext.rsplit(".", 1)[0] if "." in ttext else None,
                            reference_kind=ReferenceKind.TYPE_USAGE,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.CANDIDATE,
                            confidence_reason=f"C# object creation 'new {ttext}(...)'",
                        )
                    )

        for ch in node.named_children:
            visit(ch, cur_ns, cur_container)

    visit(tree.root_node, file_namespace, None)
    return symbols, references, evidence_items


def _parse_java_modifiers(source_bytes: bytes, node: Any) -> tuple[str, list[str], bool]:
    vis = "package_private"
    anns: list[str] = []
    is_override = False
    for ch in node.named_children:
        if ch.type == "modifiers":
            raw_text = _node_text(source_bytes, ch)
            for mod_kw in ("public", "protected", "private"):
                if re.search(rf"\b{mod_kw}\b", raw_text):
                    vis = mod_kw
                    break
            if re.search(r"\babstract\b", raw_text):
                is_override = True
            for mchild in ch.named_children:
                if mchild.type in ("marker_annotation", "annotation"):
                    aname = mchild.child_by_field_name("name")
                    atxt = (
                        _node_text(source_bytes, aname).strip()
                        if aname is not None
                        else _node_text(source_bytes, mchild).lstrip("@").split("(")[0].strip()
                    )
                    if atxt:
                        anns.append(atxt)
                        if atxt == "Override":
                            is_override = True
    return vis, anns, is_override


def extract_java_symbols(
    file_path: str,
    content: str,
    source_bytes: bytes,
    revision: str,
    support_lvl: LanguageSupportLevel,
) -> tuple[list[SymbolDefinition], list[SymbolReference], list[EvidenceReference]]:
    """Extract Java packages, imports, types, annotations, members, and references via Tree-sitter."""
    _init_treesitter_parsers()
    ts_parser = _TS_PARSERS.get("java")
    if ts_parser is None:
        return [], [], []

    symbols: list[SymbolDefinition] = []
    references: list[SymbolReference] = []
    evidence_items: list[EvidenceReference] = []
    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()

    tree = ts_parser.parse(source_bytes)
    has_err = bool(tree.root_node.has_error)

    pkg_name: str | None = None
    for ch in tree.root_node.named_children:
        if ch.type == "package_declaration":
            raw_pkg = _node_text(source_bytes, ch).strip().removeprefix("package").rstrip(";").strip()
            if raw_pkg:
                pkg_name = raw_pkg
            break

    _TYPE_KIND_MAP: dict[str, SymbolKind] = {
        "class_declaration": SymbolKind.CLASS,
        "interface_declaration": SymbolKind.INTERFACE,
        "enum_declaration": SymbolKind.ENUM,
        "record_declaration": SymbolKind.RECORD,
        "annotation_type_declaration": SymbolKind.INTERFACE,
    }

    def visit(node: Any, cur_container: str | None) -> None:
        ntype = node.type
        line_no = node.start_point[0] + 1
        col_no = node.start_point[1]

        if ntype == "import_declaration":
            raw = _node_text(source_bytes, node).strip().rstrip(";").strip()
            is_static = "import static " in raw
            cleaned = re.sub(r"^import\s+(?:static\s+)?", "", raw).strip()
            if cleaned:
                references.append(
                    SymbolReference(
                        file_path=file_path,
                        line=line_no,
                        column=col_no,
                        symbol_name=cleaned.split(".")[-1],
                        reference_kind=ReferenceKind.IMPORT,
                        module_specifier=cleaned,
                        source_symbol_name=cur_container,
                        resolution_status=ResolutionStatus.UNRESOLVED,
                        confidence_reason=(
                            f"Java {'static ' if is_static else ''}import '{cleaned}'"
                            + (" (wildcard ambiguity)" if cleaned.endswith(".*") else "")
                        ),
                    )
                )
            return

        if ntype in _TYPE_KIND_MAP:
            kind = _TYPE_KIND_MAP[ntype]
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                tname = _node_text(source_bytes, name_node).strip()
                vis, anns, is_override = _parse_java_modifiers(source_bytes, node)
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language="Java",
                    support_lvl=support_lvl,
                    name=tname,
                    kind=kind,
                    node=node,
                    container_name=cur_container,
                    namespace_name=pkg_name,
                    visibility=vis,
                    annotations=anns,
                    is_exported=(vis in ("public", "protected", "package_private")),
                    is_override=is_override,
                    has_syntax_error=has_err or bool(node.has_error),
                )
                symbols.append(sym)
                evidence_items.append(ev)

                # Superclass / interfaces
                for ch in node.named_children:
                    if ch.type in ("superclass", "super_interfaces", "extends_interfaces"):
                        raw_inh = _node_text(source_bytes, ch)
                        raw_inh = re.sub(r"^\s*(extends|implements)\s+", "", raw_inh).strip()
                        for part in raw_inh.split(","):
                            btext = part.strip().split("<")[0].strip()
                            if btext:
                                references.append(
                                    SymbolReference(
                                        file_path=file_path,
                                        line=ch.start_point[0] + 1,
                                        column=ch.start_point[1],
                                        symbol_name=btext.split(".")[-1],
                                        reference_kind=ReferenceKind.INHERITANCE,
                                        source_symbol_name=tname,
                                        resolution_status=ResolutionStatus.CANDIDATE,
                                        confidence_reason=f"Java inheritance/interface '{btext}' on '{tname}'",
                                    )
                                )

                next_container = f"{cur_container}.{tname}" if cur_container else tname
                body = node.child_by_field_name("body")
                if body is not None:
                    for ch in body.named_children:
                        visit(ch, next_container)
                return

        if ntype in ("method_declaration", "constructor_declaration"):
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                mname = _node_text(source_bytes, name_node).strip()
                vis, anns, is_override = _parse_java_modifiers(source_bytes, node)
                kind = SymbolKind.CONSTRUCTOR if ntype == "constructor_declaration" else SymbolKind.METHOD
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language="Java",
                    support_lvl=support_lvl,
                    name=mname,
                    kind=kind,
                    node=node,
                    container_name=cur_container,
                    namespace_name=pkg_name,
                    visibility=vis,
                    annotations=anns,
                    is_exported=(vis in ("public", "protected")),
                    is_override=is_override,
                    has_syntax_error=has_err or bool(node.has_error),
                )
                symbols.append(sym)
                evidence_items.append(ev)

            for ch in node.named_children:
                visit(ch, cur_container)
            return

        if ntype == "field_declaration":
            vis, anns, _ = _parse_java_modifiers(source_bytes, node)
            for ch in node.named_children:
                if ch.type == "variable_declarator":
                    vn = ch.child_by_field_name("name")
                    if vn is not None:
                        vname = _node_text(source_bytes, vn).strip()
                        if vname:
                            sym, ev = _make_symbol_and_evidence(
                                file_path=file_path,
                                content=content,
                                lines=lines,
                                revision=revision,
                                language="Java",
                                support_lvl=support_lvl,
                                name=vname,
                                kind=SymbolKind.FIELD,
                                node=ch,
                                container_name=cur_container,
                                namespace_name=pkg_name,
                                visibility=vis,
                                annotations=anns,
                                is_exported=(vis in ("public", "protected")),
                                has_syntax_error=has_err or bool(node.has_error),
                            )
                            symbols.append(sym)
                            evidence_items.append(ev)
            return

        if ntype == "method_invocation":
            mname_n = node.child_by_field_name("name")
            obj_n = node.child_by_field_name("object")
            if mname_n is not None:
                callee = _node_text(source_bytes, mname_n).strip()
                qual = _node_text(source_bytes, obj_n).strip() if obj_n is not None else None
                if callee and callee.isidentifier():
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=callee,
                            qualifier=qual,
                            reference_kind=ReferenceKind.CALL,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.CANDIDATE,
                            confidence_reason=f"Java method invocation '{(qual + '.') if qual else ''}{callee}(...)'",
                        )
                    )
        elif ntype == "object_creation_expression":
            tnode = node.child_by_field_name("type")
            if tnode is not None:
                ttext = _node_text(source_bytes, tnode).strip().split("<")[0].strip()
                tname = ttext.split(".")[-1]
                if tname and tname.isidentifier():
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=tname,
                            reference_kind=ReferenceKind.TYPE_USAGE,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.CANDIDATE,
                            confidence_reason=f"Java object creation 'new {ttext}(...)'",
                        )
                    )

        for ch in node.named_children:
            visit(ch, cur_container)

    visit(tree.root_node, None)
    return symbols, references, evidence_items


def extract_c_cpp_symbols(
    file_path: str,
    content: str,
    source_bytes: bytes,
    revision: str,
    language: str,
    parser_key: str,
    support_lvl: LanguageSupportLevel,
) -> tuple[list[SymbolDefinition], list[SymbolReference], list[EvidenceReference]]:
    """Extract C/C++ includes, macros, namespaces, types, functions, methods, and calls via Tree-sitter."""
    _init_treesitter_parsers()
    ts_parser = _TS_PARSERS.get(parser_key)
    if ts_parser is None:
        return [], [], []

    symbols: list[SymbolDefinition] = []
    references: list[SymbolReference] = []
    evidence_items: list[EvidenceReference] = []
    lines = content.replace("\r\n", "\n").replace("\r", "\n").splitlines()

    tree = ts_parser.parse(source_bytes)
    has_err = bool(tree.root_node.has_error)

    def _is_static(node: Any) -> bool:
        for ch in node.named_children:
            if ch.type == "storage_class_specifier" and _node_text(source_bytes, ch).strip() == "static":
                return True
        return False

    def visit(node: Any, cur_ns: str | None, cur_container: str | None) -> None:
        ntype = node.type
        line_no = node.start_point[0] + 1
        col_no = node.start_point[1]

        if ntype == "preproc_include":
            pnode = node.child_by_field_name("path")
            if pnode is not None:
                raw_inc = _node_text(source_bytes, pnode).strip()
                is_local = raw_inc.startswith('"')
                header = raw_inc.strip('<>" ')
                if header:
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=header.rsplit("/", 1)[-1],
                            reference_kind=ReferenceKind.IMPORT,
                            module_specifier=header,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.UNRESOLVED,
                            confidence_reason=(
                                f"{language} local #include \"{header}\""
                                if is_local
                                else f"{language} system #include <{header}>"
                            ),
                        )
                    )
            return

        if ntype in ("preproc_def", "preproc_function_def"):
            n_node = node.child_by_field_name("name")
            if n_node is not None:
                mname = _node_text(source_bytes, n_node).strip()
                if mname:
                    sym, ev = _make_symbol_and_evidence(
                        file_path=file_path,
                        content=content,
                        lines=lines,
                        revision=revision,
                        language=language,
                        support_lvl=support_lvl,
                        name=mname,
                        kind=SymbolKind.MACRO,
                        node=node,
                        container_name=cur_container,
                        namespace_name=cur_ns,
                        visibility="unknown",
                        annotations=[],
                        is_exported=True,
                        has_syntax_error=has_err or bool(node.has_error),
                        sep="::",
                    )
                    symbols.append(sym)
                    evidence_items.append(ev)
            return

        if ntype == "namespace_definition":
            n_node = node.child_by_field_name("name")
            ns_seg = _node_text(source_bytes, n_node).strip() if n_node is not None else "<anonymous>"
            next_ns = f"{cur_ns}::{ns_seg}" if cur_ns else ns_seg
            body = node.child_by_field_name("body")
            if body is not None:
                for ch in body.named_children:
                    visit(ch, next_ns, cur_container)
            return

        if ntype in ("class_specifier", "struct_specifier", "enum_specifier"):
            name_node = node.child_by_field_name("name")
            body_node = node.child_by_field_name("body")
            if name_node is not None and body_node is not None:
                tname = _node_text(source_bytes, name_node).strip()
                kind = (
                    SymbolKind.CLASS
                    if ntype == "class_specifier"
                    else SymbolKind.STRUCT
                    if ntype == "struct_specifier"
                    else SymbolKind.ENUM
                )
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language=language,
                    support_lvl=support_lvl,
                    name=tname,
                    kind=kind,
                    node=node,
                    container_name=cur_container,
                    namespace_name=cur_ns,
                    visibility="public",
                    annotations=[],
                    is_exported=True,
                    has_syntax_error=has_err or bool(node.has_error),
                    sep="::",
                )
                symbols.append(sym)
                evidence_items.append(ev)
                next_container = f"{cur_container}::{tname}" if cur_container else tname
                for ch in body_node.named_children:
                    visit(ch, cur_ns, next_container)
                return

        if ntype == "type_definition":
            decl = node.child_by_field_name("declarator")
            td_name = _extract_c_declarator_name(source_bytes, decl)
            if td_name:
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language=language,
                    support_lvl=support_lvl,
                    name=td_name,
                    kind=SymbolKind.TYPE,
                    node=node,
                    container_name=cur_container,
                    namespace_name=cur_ns,
                    visibility="public",
                    annotations=[],
                    is_exported=True,
                    has_syntax_error=has_err or bool(node.has_error),
                    sep="::",
                )
                symbols.append(sym)
                evidence_items.append(ev)
            return

        if ntype == "function_definition":
            decl = node.child_by_field_name("declarator")
            raw_fname = _extract_c_declarator_name(source_bytes, decl)
            if raw_fname:
                eff_container: str | None = cur_container
                fname = raw_fname
                if "::" in raw_fname:
                    qual_part, fname = raw_fname.rsplit("::", 1)
                    eff_container = f"{cur_container}::{qual_part}" if cur_container else qual_part
                is_stat = _is_static(node)
                if fname.startswith("~"):
                    kind = SymbolKind.DESTRUCTOR
                elif eff_container and fname == eff_container.rsplit("::", 1)[-1]:
                    kind = SymbolKind.CONSTRUCTOR
                elif eff_container:
                    kind = SymbolKind.METHOD
                else:
                    kind = SymbolKind.FUNCTION
                sym, ev = _make_symbol_and_evidence(
                    file_path=file_path,
                    content=content,
                    lines=lines,
                    revision=revision,
                    language=language,
                    support_lvl=support_lvl,
                    name=fname,
                    kind=kind,
                    node=node,
                    container_name=eff_container,
                    namespace_name=cur_ns,
                    visibility="static" if is_stat else "public",
                    annotations=[],
                    is_exported=not is_stat,
                    has_syntax_error=has_err or bool(node.has_error),
                    sep="::",
                )
                symbols.append(sym)
                evidence_items.append(ev)

            body = node.child_by_field_name("body")
            if body is not None:
                for ch in body.named_children:
                    visit(ch, cur_ns, cur_container)
            return

        if ntype == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None:
                ftext = _node_text(source_bytes, fn).strip()
                clean = ftext.replace("->", ".").replace("::", ".")
                if "." in clean:
                    qual, callee = clean.rsplit(".", 1)
                else:
                    qual, callee = None, clean
                if callee and callee.isidentifier():
                    references.append(
                        SymbolReference(
                            file_path=file_path,
                            line=line_no,
                            column=col_no,
                            symbol_name=callee,
                            qualifier=qual,
                            reference_kind=ReferenceKind.CALL,
                            source_symbol_name=cur_container,
                            resolution_status=ResolutionStatus.CANDIDATE,
                            confidence_reason=f"{language} call expression '{ftext}' (macros/overloads not compiler-resolved)",
                        )
                    )

        for ch in node.named_children:
            visit(ch, cur_ns, cur_container)

    visit(tree.root_node, None, None)
    return symbols, references, evidence_items
