"""Tests for Surface (A): ``agentteams/hygiene.py`` (``--check-hygiene``) POS-1..3 and NEG-1..5."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentteams import hygiene
from agentteams.cli import app

REPO_ROOT = Path(__file__).resolve().parents[1]


_POS1_SOURCE = '''
class DocumentMetadata:
    def __init__(self, **kwargs): pass

class SectionNode:
    def __init__(self, title, children): pass

class ParagraphBlock:
    def __init__(self, spans): pass

class TextSpan:
    def __init__(self, text): pass

def build_document():
    meta = DocumentMetadata(
        title="Agentic Markets and Autonomous Coordination",
        abstract="This paper examines autonomous multi-agent market coordination across heterogeneous governance boundaries. Prior literature lacks empirical telemetry.",
    )
    sec1 = SectionNode(
        "Introduction",
        [
            ParagraphBlock([
                TextSpan(
                    "Autonomous software agents increasingly negotiate multi-step workflows across independent repositories. "
                    "When normative contracts exist solely in prose prompts, compliance degrades silently under long-context pressure. "
                    "Mechanized AST guards restore structural determinism without relying on model memory."
                )
            ]),
            ParagraphBlock([
                TextSpan(
                    "Empirical audits across thirty-nine workspaces uncovered recurring inversion defects where long manuscripts were embedded inside Python tuples. "
                    "Separate format converters duplicated empirical regression tables rather than computing statistics from canonical datasets. "
                    "These failures persisted until deterministic verifiers enforced provenance boundaries."
                )
            ]),
            ParagraphBlock([
                TextSpan(
                    "Our framework separates deliverable hygiene linting from cross-surface control-plane verification. "
                    "Each detector operates on parsed syntax trees with explicit docstring stripping and template emitter exclusions. "
                    "Consequently, legitimate code renderers pass cleanly while static content embedding fails fast."
                )
            ]),
        ],
    )
    return meta, sec1
'''


_POS2_LATEX_SOURCE = r'''
DYNAMIC_TABLES = {
    "ols_table": r"""
\begin{tabular}{lcccc}
\hline
Variable & Coef & StdErr & t-stat & p-value \\
\hline
Spread & 0.867 & 0.011 & 78.82 & 0.000 \\
Volatility & -0.241 & 0.034 & -7.09 & 0.000 \\
Liquidity & 0.118 & 0.022 & 5.36 & 0.001 \\
\hline
\end{tabular}
"""
}
'''


def test_pos1_static_prose_ast_flagged(tmp_path: Path) -> None:
    (tmp_path / "build_manuscript.py").write_text(_POS1_SOURCE, encoding="utf-8")
    report = hygiene.scan_hygiene(tmp_path)
    assert not report.ok
    assert any(
        f.detector == "static-prose-ast" and "CH-32" in f.rule_id and "BH-12" in f.rule_id
        and f.file == "build_manuscript.py"
        for f in report.findings
    )


def test_pos1b_ch30_zero_filename_glob_evasion(tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "sync_paper.py").write_text(_POS1_SOURCE, encoding="utf-8")
    report = hygiene.scan_hygiene(tmp_path)
    assert not report.ok
    assert any(f.detector == "static-prose-ast" and f.file == "src/sync_paper.py" for f in report.findings)


def test_pos2_static_tabular_literal_flagged(tmp_path: Path) -> None:
    (tmp_path / "html_to_latex.py").write_text(_POS2_LATEX_SOURCE, encoding="utf-8")
    report = hygiene.scan_hygiene(tmp_path)
    assert not report.ok
    assert any(
        f.detector == "static-tabular-literal" and "CH-32" in f.rule_id and f.file == "html_to_latex.py"
        for f in report.findings
    )


def test_pos2_static_html_table_flagged(tmp_path: Path) -> None:
    (tmp_path / "tables.py").write_text(
        'HTML = """<table><tr><th>K</th><th>V</th></tr>'
        '<tr><td>alpha</td><td>0.867</td></tr>'
        '<tr><td>beta</td><td>0.011</td></tr></table>"""\n',
        encoding="utf-8",
    )
    report = hygiene.scan_hygiene(tmp_path)
    assert any(f.detector == "static-tabular-literal" for f in report.findings)


def test_pos3_unlinked_sibling_store_flagged(tmp_path: Path) -> None:
    bib_dir = tmp_path / "assets" / "bibliography"
    bib_dir.mkdir(parents=True)
    (bib_dir / "references.json").write_text('{"entries": [{"id": "k1"}]}\n', encoding="utf-8")
    (bib_dir / "references.bib").write_text("@article{k1, title={Demo}}\n", encoding="utf-8")
    report = hygiene.scan_hygiene(tmp_path)
    assert not report.ok
    assert any(
        f.detector == "unlinked-sibling-store" and "CH-32" in f.rule_id and "CH-05" in f.rule_id
        and f.file == "assets/bibliography/references.json"
        for f in report.findings
    )


def test_neg1_dynamic_table_renderers_pass(tmp_path: Path) -> None:
    (tmp_path / "assets.py").write_text(
        'def _render_table_html(rows: str) -> str:\n'
        '    return f"<table>{rows}</table>"\n\n'
        'def _render_table_latex(colspec: str, body: str) -> str:\n'
        '    return f"\\\\begin{{tabular}}{{{colspec}}}\\n{body}\\n\\\\end{{tabular}}"\n\n'
        'def _render_pct(rows: str) -> str:\n'
        '    return "<table><tr><td>a</td></tr><tr><td>%s</td></tr></table>" % rows\n\n'
        'def _render_fmt(rows: str) -> str:\n'
        '    return "<table><tr><td>a</td></tr><tr><td>{}</td></tr></table>".format(rows)\n',
        encoding="utf-8",
    )
    report = hygiene.scan_hygiene(tmp_path)
    assert report.ok, report.findings


def test_neg2_agentteams_repo_zero_false_positives() -> None:
    report = hygiene.scan_hygiene(REPO_ROOT)
    assert report.scanned_py_files > 100
    assert report.ok, f"Unexpected hygiene findings on agentteams repo: {report.findings}"


def test_neg3_test_directories_and_pyproject_testpaths_excluded(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["spec_suite"]\n',
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_sample.py").write_text(_POS1_SOURCE + "\n" + _POS2_LATEX_SOURCE, encoding="utf-8")
    spec_dir = tmp_path / "spec_suite"
    spec_dir.mkdir()
    (spec_dir / "sample_case.py").write_text(_POS1_SOURCE, encoding="utf-8")
    report = hygiene.scan_hygiene(tmp_path)
    assert report.scanned_py_files == 0
    assert report.ok


def test_neg4_long_docstrings_stripped(tmp_path: Path) -> None:
    long_doc = " ".join(
        ["This sentence documents module behavior clearly for API readers across multi-paragraph blocks."] * 30
    )
    (tmp_path / "documented.py").write_text(
        f'"""{long_doc}"""\n\n'
        f'class Demo:\n    """{long_doc}"""\n\n'
        f'    def run(self):\n        """{long_doc}"""\n        return 1\n\n'
        f'async def arun():\n    """{long_doc}"""\n    return 2\n',
        encoding="utf-8",
    )
    report = hygiene.scan_hygiene(tmp_path)
    assert report.ok, report.findings


def test_neg5_sibling_store_with_parity_verifier_or_generator_passes(tmp_path: Path) -> None:
    bib_dir = tmp_path / "assets" / "bibliography"
    bib_dir.mkdir(parents=True)
    (bib_dir / "references.json").write_text('{"entries": [{"id": "k1"}]}\n', encoding="utf-8")
    (bib_dir / "references.bib").write_text("@article{k1, title={Demo}}\n", encoding="utf-8")
    (tmp_path / "verify_bib.py").write_text(
        'def _validate_bibliography_parity():\n'
        '    return ("references.json", "references.bib")\n',
        encoding="utf-8",
    )
    assert hygiene.scan_hygiene(tmp_path).ok

    # Also verify generator provenance contract works without a Python verifier
    (tmp_path / "verify_bib.py").unlink()
    (bib_dir / "references.bib").write_text(
        "% Generated from references.json — DO NOT EDIT\n@article{k1, title={Demo}}\n",
        encoding="utf-8",
    )
    assert hygiene.scan_hygiene(tmp_path).ok


def test_cli_check_hygiene_json_and_doctor_separation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "bad.py").write_text(_POS2_LATEX_SOURCE, encoding="utf-8")
    rc = app.main(["--check-hygiene", "--project", str(tmp_path), "--json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["finding_count"] == 1
    assert payload["findings"][0]["detector"] == "static-tabular-literal"

    with pytest.raises(SystemExit) as exc_info:
        app.main(["--doctor", "--check-hygiene", "--project", str(tmp_path)])
    assert exc_info.value.code == 2


def test_git_tracked_scope_used_when_git_repo(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "tracked_ok.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "untracked_draft.py").write_text(_POS2_LATEX_SOURCE, encoding="utf-8")
    subprocess.run(["git", "add", "tracked_ok.py"], cwd=tmp_path, check=True, capture_output=True)

    report = hygiene.scan_hygiene(tmp_path)
    assert report.scanned_py_files == 1
    assert report.ok
