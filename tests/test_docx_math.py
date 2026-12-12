"""Checked LaTeX and linear inline equations with true editable Office nodes."""

import json

import pytest
from docx import Document

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def load(tmp_path, block):
    path = tmp_path / "source.json"
    path.write_text(json.dumps({"kind": "document", "sections": [{"type": "content", "content": [block]}]}))
    return load_project(path)


def test_latex_fraction_root_and_power_generate_math_nodes(tmp_path):
    project = load(tmp_path, {"type": "formula", "expression": r"\frac{a}{b} = \sqrt{x^2+y^2}", "format": "latex"})
    equation = Document(DocumentGenerator(project).generate()).paragraphs[0]._p
    assert equation.xpath("./m:oMath//m:f/m:num//m:t/text()") == ["a"]
    assert equation.xpath("./m:oMath//m:f/m:den//m:t/text()") == ["b"]
    assert equation.xpath("./m:oMath//m:rad//m:sSup/m:sup/m:r/m:t/text()") == ["2", "2"]


def test_inline_math_mixes_runs_and_expressions(tmp_path):
    project = load(tmp_path, {"type": "paragraph", "text": r"If \(a < b\) then \(b > a\).",
                              "math": "unicode", "italic": True})
    line = Document(DocumentGenerator(project).generate()).paragraphs[0]
    assert line._p.xpath("./m:oMath/m:r/m:t/text()") == ["a < b", "b > a"]
    assert [r.text for r in line.runs] == ["If ", " then ", "."]
    assert all(r.italic is True for r in line.runs)


@pytest.mark.parametrize("expression", [
    r"\frac{a}", r"\newcommand{\a}{a}\a", r"\unknown{x}", r"\input{other}", r"\text{<span>}",
])
def test_bad_latex_is_rejected_during_load(tmp_path, expression):
    with pytest.raises(ConfigLoadError, match="LaTeX"):
        load(tmp_path, {"type": "formula", "expression": expression, "format": "latex"})


def test_inline_math_needs_two_markers(tmp_path):
    with pytest.raises(ConfigLoadError, match="inline math"):
        load(tmp_path, {"type": "paragraph", "text": r"Partial \(x.", "math": "latex"})


def test_square_roots_use_hidden_empty_degree_while_nth_roots_keep_degree(tmp_path):
    project = load(tmp_path, {"type": "formula", "expression": r"\sqrt{x} + \sqrt[3]{y}", "format": "latex"})
    equation = Document(DocumentGenerator(project).generate()).paragraphs[0]._p
    square, cube = equation.xpath("./m:oMath//m:rad")
    assert square.find("{*}deg") is not None
    assert square.find("{*}radPr/{*}degHide") is not None
    assert cube.find("{*}radPr/{*}degHide") is None
    assert cube.find("{*}deg/{*}r/{*}t").text == "3"
