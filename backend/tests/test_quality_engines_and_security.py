"""Unit & adversarial tests for complexity, duplicates, unused candidates, test mapping, security signals, and quality config."""

from __future__ import annotations

from pathlib import Path

import pytest

from repodna.brain.extractor import DeepSymbolExtractor
from repodna.brain.models import SymbolDefinition, SymbolKind
from repodna.core.analyzer import run_repository_analysis
from repodna.parsers.capabilities import CapabilityLevel
from repodna.quality import (
    CloneType,
    FindingStatus,
    QualityIntelligenceEngine,
    TestRelationshipKind,
    analyze_file_complexity,
    analyze_file_security_signals,
    analyze_unused_candidates,
    detect_duplicates,
    export_quality_to_sarif,
    load_quality_config,
)
from repodna.schemas.models import ScanRequest, SourceType
from repodna.security.validators import SecurityValidationError


def test_complexity_golden_metrics_unsupported_none_and_deep_nesting_guard() -> None:
    py_code = """
def evaluate(a, b, c):
    if a > 0 and b > 0:
        for i in range(c):
            if i % 2 == 0:
                return i
    elif a < 0:
        return -1
    return 0
"""
    syms, _, _ = DeepSymbolExtractor.extract_file_symbols("calc.py", py_code, "rev1")
    metrics = analyze_file_complexity(file_path="calc.py", content=py_code, language="Python", symbols=syms)
    assert len(metrics) == 1
    m = metrics[0]
    # Base 1 + if + and + for + inner if + elif = 6
    assert m.cyclomatic_complexity == 6
    assert m.max_nesting_depth == 3
    assert m.parameter_count == 3
    assert m.return_count == 3
    assert len(m.contributors) == 5

    # Unsupported language MUST return None (never fake 0!)
    fake_sym = SymbolDefinition(
        id="sym_rb",
        name="run",
        kind=SymbolKind.FUNCTION,
        file_path="app.rb",
        line_start=1,
        line_end=5,
        language="Ruby",
        evidence_id="ev_rb",
    )
    rb_metrics = analyze_file_complexity(
        file_path="app.rb", content="def run\n  1\nend\n", language="Ruby", symbols=[fake_sym]
    )
    assert rb_metrics[0].cyclomatic_complexity is None
    assert rb_metrics[0].capability == CapabilityLevel.UNSUPPORTED

    # Adversarial deep nesting (160 nested ifs) must NOT raise RecursionError
    deep = "def deep_fn(x):\n" + "".join("  " * (i + 1) + "if x:\n" for i in range(160)) + "  " * 161 + "return 1\n"
    deep_syms, _, _ = DeepSymbolExtractor.extract_file_symbols("deep.py", deep, "rev1")
    deep_m = analyze_file_complexity(file_path="deep.py", content=deep, language="Python", symbols=deep_syms)
    assert len(deep_m) == 1 and deep_m[0].cyclomatic_complexity is not None


def test_duplicate_type1_type2_positive_negative_and_bounded_explosion() -> None:
    block_a = """
def compute_invoice(items, tax_rate, discount):
    subtotal = 0
    for item in items:
        if item > 0:
            subtotal = subtotal + item * 2
        else:
            subtotal = subtotal + 1
    taxed = subtotal * tax_rate
    total = taxed - discount
    if total < 0:
        return 0
    return total
"""
    # Type-1: identical except comments/whitespace
    block_t1 = "# leading comment\n" + block_a.replace("    ", "        ")
    # Type-2: renamed identifiers & literals
    block_t2 = """
def calc_receipt(entries, vat, rebate):
    acc = 0
    for entry in entries:
        if entry > 10:
            acc = acc + entry * 5
        else:
            acc = acc + 9
    gross = acc * vat
    net = gross - rebate
    if net < 1:
        return 1
    return net
"""
    non_clone = "def unrelated(x):\n    return [v * v for v in range(x) if v % 3 == 0]\n"

    res_t1 = detect_duplicates(
        [("a.py", "Python", block_a), ("b.py", "Python", block_t1), ("c.py", "Python", non_clone)],
        min_tokens=25,
    )
    assert res_t1.total_clone_groups >= 1
    assert res_t1.groups[0].clone_type == CloneType.TYPE_1
    assert all(loc.file_path != "c.py" for loc in res_t1.groups[0].locations)

    res_t2 = detect_duplicates(
        [("a.py", "Python", block_a), ("d.py", "Python", block_t2)],
        min_tokens=25,
    )
    assert res_t2.total_clone_groups >= 1
    assert res_t2.groups[0].clone_type == CloneType.TYPE_2

    # Generated Designer.cs files must be excluded by default
    res_gen = detect_duplicates(
        [("Form1.Designer.cs", "C#", block_a), ("Form2.Designer.cs", "C#", block_a)],
        min_tokens=20,
        exclude_generated=True,
    )
    assert res_gen.total_clone_groups == 0


def test_conservative_unused_candidates_protect_public_winforms_and_spring() -> None:
    cs_code = """
namespace Acme.UI;
public partial class MainForm {
    public void PublicApi() {}
    private void btnSave_Click(object sender, EventArgs e) {}
    private void _actuallyUnusedPrivateHelper() {}
}
"""
    java_code = """
package com.acme;
@RestController
public class UserController {
    @GetMapping("/users")
    private String listUsers() { return "ok"; }
    private void unusedPrivateJavaHelper() {}
}
"""
    cs_syms, cs_refs, _ = DeepSymbolExtractor.extract_file_symbols("MainForm.cs", cs_code, "rev1")
    jv_syms, jv_refs, _ = DeepSymbolExtractor.extract_file_symbols("UserController.java", java_code, "rev1")

    cands = analyze_unused_candidates(
        symbols=cs_syms + jv_syms,
        references=cs_refs + jv_refs,
        all_file_paths={"MainForm.cs", "MainForm.Designer.cs", "UserController.java"},
    )
    flagged = {c.symbol_name for c in cands}
    # Genuine private unreferenced helpers ARE flagged
    assert "_actuallyUnusedPrivateHelper" in flagged
    assert "unusedPrivateJavaHelper" in flagged
    # Public API, WinForms Designer event handler, and Spring @GetMapping are PROTECTED
    assert "PublicApi" not in flagged
    assert "btnSave_Click" not in flagged
    assert "listUsers" not in flagged


def test_security_signals_ast_only_and_secret_redaction(tmp_path: Path) -> None:
    py_code = '''
# Safe comment mentioning eval("x") and pickle.loads(y) — MUST NOT trigger!
DOC = "Example: os.system('ls') and hashlib.md5(b'a')"

api_key = "ghp_REALSUPERSECRETTOKEN999999999999"

def risky(data):
    return eval(data)
'''
    signals = analyze_file_security_signals(file_path="app.py", content=py_code, language="Python")
    rule_ids = {s.rule_id for s in signals}
    assert "SEC-AST-001" in rule_ids  # real AST eval(data)
    assert "SEC-AST-005" in rule_ids  # hardcoded credential
    assert "SEC-AST-002" not in rule_ids  # comment pickle.loads ignored!
    assert "SEC-AST-004" not in rule_ids  # string os.system ignored!

    # Verify raw secret NEVER appears in any signal or SARIF output
    for s in signals:
        assert "REALSUPERSECRETTOKEN" not in (s.redacted_snippet or "")
        assert "REALSUPERSECRETTOKEN" not in s.explanation

    (tmp_path / "app.py").write_text(py_code, encoding="utf-8")
    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(tmp_path), use_cache=False))
    report = QualityIntelligenceEngine.analyze(root_path=tmp_path, analysis=analysis, use_cache=False)
    sarif = export_quality_to_sarif(report)
    assert sarif["version"] == "2.1.0"
    assert "REALSUPERSECRETTOKEN" not in str(sarif)


def test_quality_config_validation_unknown_rule_rejection_and_suppressions(tmp_path: Path) -> None:
    cfg_dir = tmp_path / ".repodna"
    cfg_dir.mkdir()
    (cfg_dir / "quality.yml").write_text("rules:\n  FAKE-999:\n    enabled: true\n", encoding="utf-8")
    with pytest.raises(SecurityValidationError) as exc_info:
        load_quality_config(tmp_path)
    assert exc_info.value.code == "UNKNOWN_QUALITY_RULE"

    # Valid config with lower complexity threshold + explicit suppression
    (cfg_dir / "quality.yml").write_text(
        """
version: "1"
rules:
  QUAL-001:
    enabled: true
    max_cyclomatic: 2
suppressions:
  - rule_id: QUAL-001
    file_path: svc.py
    symbol_name: branchy
    reason: "Known legacy state machine"
""",
        encoding="utf-8",
    )
    (tmp_path / "svc.py").write_text(
        "def branchy(x):\n    if x == 1:\n        return 1\n    elif x == 2:\n        return 2\n    return 0\n",
        encoding="utf-8",
    )
    (tmp_path / "test_svc.py").write_text("import svc\ndef test_branchy():\n    assert svc.branchy(1) == 1\n", encoding="utf-8")

    analysis = run_repository_analysis(ScanRequest(source_type=SourceType.LOCAL, target=str(tmp_path), use_cache=False))
    report = QualityIntelligenceEngine.analyze(root_path=tmp_path, analysis=analysis, use_cache=False)
    q1 = [f for f in report.findings if f.rule_id == "QUAL-001"]
    assert len(q1) == 1
    assert q1[0].status == FindingStatus.SUPPRESSED
    assert q1[0].suppression_reason == "Known legacy state machine"

    # Verify static test mapping detects direct pytest relationship
    tm_svc = next(e for e in report.test_mapping.entries if e.production_file == "svc.py")
    assert tm_svc.relationship_kind == TestRelationshipKind.DIRECT_STATIC_REFERENCE
    assert "test_svc.py" in tm_svc.mapped_test_files
