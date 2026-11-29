"""Multilingual golden fixture tests for C#, Java, C, C++, capabilities, and safe project metadata."""

from __future__ import annotations

from pathlib import Path

import pytest

from repodna.brain.extractor import DeepSymbolExtractor
from repodna.brain.models import SymbolKind
from repodna.parsers.capabilities import CapabilityLevel, get_language_capability
from repodna.parsers.project_metadata import (
    UnsafeMetadataError,
    parse_compile_commands_metadata,
    parse_csproj_metadata,
    parse_gradle_metadata,
    parse_pom_xml_metadata,
)
from repodna.parsers.resolver import ImportResolver
from repodna.parsers.treesitter_parser import parse_source_file


def test_csharp_golden_ast_partial_winforms_and_syntax_error_recovery() -> None:
    cs_code = """
global using System;
using Alias = Acme.Domain;
namespace Acme.Desktop;

[ApiController]
public partial class MainForm : Form, IDisposable {
    public event EventHandler? Saved;
    public int Count { get; set; }
    private readonly string _id = "x";

    public MainForm() { InitializeComponent(); }

    public async Task<int> RunAsync<T>(T item) {
        return await ComputeAsync(item);
    }

    private void btnSave_Click(object sender, EventArgs e) {
        var svc = new OrderService();
        svc.Save();
    }
}

public record UserDto(string Name);
"""
    parsed = parse_source_file("MainForm.cs", ".cs", cs_code)
    assert parsed.parser_used == "tree-sitter-c-sharp"
    assert parsed.has_syntax_error is False
    assert any(imp.module_specifier == "Acme.Domain" and imp.imported_names == ["Alias"] for imp in parsed.raw_imports)

    syms, refs, evs = DeepSymbolExtractor.extract_file_symbols("MainForm.cs", cs_code, "rev1")
    by_key = {(s.name, s.kind): s for s in syms}
    assert ("MainForm", SymbolKind.CLASS) in by_key
    assert ("MainForm", SymbolKind.CONSTRUCTOR) in by_key
    main_form = by_key[("MainForm", SymbolKind.CLASS)]
    assert main_form.is_partial is True
    assert main_form.namespace_name == "Acme.Desktop"
    assert main_form.qualified_name == "Acme.Desktop.MainForm"
    assert "ApiController" in main_form.annotations
    assert ("RunAsync", SymbolKind.METHOD) in by_key
    assert ("Count", SymbolKind.PROPERTY) in by_key
    assert ("Saved", SymbolKind.EVENT) in by_key
    assert ("UserDto", SymbolKind.RECORD) in by_key
    assert any(r.symbol_name == "OrderService" for r in refs)
    assert any(r.symbol_name == "Form" for r in refs)
    assert len(evs) == len(syms)

    # Syntax-error broken C# file MUST disclose has_syntax_error=True honestly
    broken_cs = "namespace Broken; public class Bad { public void F( { return 1; }"
    parsed_bad = parse_source_file("Bad.cs", ".cs", broken_cs)
    assert parsed_bad.has_syntax_error is True
    syms_bad, _, _ = DeepSymbolExtractor.extract_file_symbols("Bad.cs", broken_cs, "rev1")
    assert all(s.has_syntax_error is True for s in syms_bad)


def test_java_golden_ast_annotations_records_and_resolver() -> None:
    java_code = """
package com.acme.orders;

import java.util.*;
import static com.acme.util.MathUtil.calc;

@RestController
public class OrderController extends BaseController implements ApiContract {
    private int count;

    public OrderController() {}

    public record LineItem(String sku, int qty) {}

    @Override
    public int handleOrder(int x) {
        var helper = new Helper();
        return calc(helper.run(x));
    }
}
"""
    parsed = parse_source_file("OrderController.java", ".java", java_code)
    assert parsed.parser_used == "tree-sitter-java"
    assert parsed.has_syntax_error is False

    syms, refs, _ = DeepSymbolExtractor.extract_file_symbols(
        "src/main/java/com/acme/orders/OrderController.java", java_code, "rev1"
    )
    by_key = {(s.name, s.kind): s for s in syms}
    ctrl = by_key[("OrderController", SymbolKind.CLASS)]
    assert ctrl.namespace_name == "com.acme.orders"
    assert ctrl.qualified_name == "com.acme.orders.OrderController"
    assert "RestController" in ctrl.annotations
    assert ("OrderController", SymbolKind.CONSTRUCTOR) in by_key
    assert ("LineItem", SymbolKind.RECORD) in by_key
    assert by_key[("handleOrder", SymbolKind.METHOD)].is_override is True
    assert any(r.symbol_name == "Helper" for r in refs)
    assert any(r.symbol_name == "BaseController" for r in refs)

    resolver = ImportResolver(
        all_file_ids={
            "src/main/java/com/acme/orders/OrderController.java",
            "src/main/java/com/acme/util/MathUtil.java",
        }
    )
    edges, ext_pkgs, _ = resolver.resolve_for_file(
        "src/main/java/com/acme/orders/OrderController.java", "Java", parsed.raw_imports
    )
    assert any(target == "src/main/java/com/acme/util/MathUtil.java" for target, _ in edges)
    assert "java.util" in ext_pkgs


def test_c_and_cpp_golden_ast_macros_templates_and_header_resolver(tmp_path: Path) -> None:
    cpp_code = """
#include "core/math.hpp"
#include <vector>
#define MAX_ITEMS 256

namespace acme {
template<typename T>
class Buffer {
public:
    Buffer() {}
    ~Buffer() {}
    int size() const { return helper_len(); }
};
}

static int helper_len() { return MAX_ITEMS; }
"""
    parsed = parse_source_file("buffer.cpp", ".cpp", cpp_code)
    assert parsed.parser_used == "tree-sitter-cpp"
    assert parsed.has_syntax_error is False

    syms, refs, _ = DeepSymbolExtractor.extract_file_symbols("src/buffer.cpp", cpp_code, "rev1")
    by_key = {(s.name, s.kind): s for s in syms}
    assert ("MAX_ITEMS", SymbolKind.MACRO) in by_key
    buf = by_key[("Buffer", SymbolKind.CLASS)]
    assert buf.namespace_name == "acme"
    assert buf.qualified_name == "acme::Buffer"
    assert by_key[("helper_len", SymbolKind.FUNCTION)].visibility == "static"
    assert by_key[("helper_len", SymbolKind.FUNCTION)].is_exported is False
    assert any(r.symbol_name == "helper_len" for r in refs)

    # compile_commands.json safe data-only parsing + external path escape blocking
    (tmp_path / "include" / "core").mkdir(parents=True)
    (tmp_path / "include" / "core" / "math.hpp").write_text("int add(int a, int b);\n", encoding="utf-8")
    cc_json = (
        '[{"directory": "'
        + tmp_path.as_posix()
        + '", "arguments": ["clang++", "-I", "include", "-I", "../../etc", "-c", "src/buffer.cpp"]}]'
    )
    meta = parse_compile_commands_metadata(tmp_path, "compile_commands.json", cc_json)
    assert "include" in meta.include_dirs
    assert meta.rejected_external_paths >= 1

    resolver = ImportResolver(
        all_file_ids={"src/buffer.cpp", "include/core/math.hpp"},
        cpp_include_dirs=meta.include_dirs,
    )
    edges, ext_pkgs, _ = resolver.resolve_for_file("src/buffer.cpp", "C++", parsed.raw_imports)
    assert any(t == "include/core/math.hpp" for t, _ in edges)
    assert "vector" in ext_pkgs


def test_project_metadata_xxe_blocking_and_capability_degradation() -> None:
    xxe_csproj = """<?xml version="1.0"?>
<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
<Project><PropertyGroup><RootNamespace>&xxe;</RootNamespace></PropertyGroup></Project>
"""
    with pytest.raises(UnsafeMetadataError):
        parse_csproj_metadata("App.csproj", xxe_csproj)

    with pytest.raises(UnsafeMetadataError):
        parse_pom_xml_metadata("pom.xml", xxe_csproj)

    valid_csproj = """
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <RootNamespace>Acme.App</RootNamespace>
    <TargetFramework>net8.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
  </PropertyGroup>
  <ItemGroup><ProjectReference Include="..\\Core\\Core.csproj" /></ItemGroup>
</Project>
"""
    cs_meta = parse_csproj_metadata("App/App.csproj", valid_csproj)
    assert cs_meta.root_namespace == "Acme.App"
    assert cs_meta.implicit_usings is True
    assert cs_meta.project_references == ["../Core/Core.csproj"]

    gr_meta = parse_gradle_metadata("build.gradle", "group = 'com.acme.demo'\n")
    assert gr_meta.group_id == "com.acme.demo"

    # Capability degradation when grammar is absent
    degraded = get_language_capability("C#", available_grammars={"python": "tree-sitter"})
    assert degraded.complexity == CapabilityLevel.UNSUPPORTED
    assert degraded.parsing == CapabilityLevel.PARTIAL
