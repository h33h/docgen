"""Formatted formula explanations: punctuation, aligned prefix, inline math/markup/citations/footnotes."""

from __future__ import annotations

import json
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import parse_xml
from docx.oxml.ns import nsmap
from docx.shared import Cm, Pt

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def _load(tmp_path, payload):
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return load_project(path)


def test_formula_punctuation_aligned_prefix_and_inline_explanations(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"formulas": "global", "tables": "global"},
            "style_profile": {
                "kind": "document_style",
                "styles": {
                    "body": {"font_size_pt": 14, "first_line_indent_cm": 1.25},
                    "formula_explanation": {"font_size_pt": 12, "italic": False},
                },
            },
            "references": [
                {"id": "r1", "text": "Note source"},
                {"id": "r2", "text": "Second line source"},
            ],
            "footnotes": {"fn": "Defined in {{cite:r1}} and Table {{ref:t1}}."},
            "resources": {"tables": [{"id": "t1", "rows": [["1"]]}]},
            "rules": [{"mentions_before": True, "require_mentions": True}],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "formula",
                            "id": "energy",
                            "format": "latex",
                            "expression": r"E = m c^2",
                            "punctuation": ",",
                            "explanations_prefix": "где ",
                            "explanations_markup": "markdown",
                            "explanations_math": "latex",
                            "explanations": [
                                r"\(m\) — **масса** тела{{footnote:fn}}, кг;",
                                r"\(c\) — *скорость* света {{cite:r2}}, м/с.",
                            ],
                        },
                        {"type": "table", "ref": "t1"},
                    ],
                },
                {"type": "bibliography", "title": None},
            ],
        },
    )

    assert [i for i in check(project) if i.severity == "error"] == []

    target = DocumentGenerator(project).generate()
    doc = Document(target)

    assert doc.styles["Docgen Formula Explanation"].font.size == Pt(12)
    assert doc.styles["Docgen Formula Explanation"].paragraph_format.first_line_indent == Cm(0)

    formula_p = doc.paragraphs[0]
    assert formula_p.style.name == "Docgen Formula"
    assert [r.text for r in formula_p.runs] == ["\t", ",", "\t(1)"]

    exp1, exp2 = doc.paragraphs[1], doc.paragraphs[2]
    assert exp1.style.name == "Docgen Formula Explanation"
    assert exp2.style.name == "Docgen Formula Explanation"

    # First explanation uses hanging indent with tab stop; second aligns at the exact same left_indent
    assert exp1.paragraph_format.left_indent is not None
    assert exp1.paragraph_format.left_indent > 0
    assert exp1.paragraph_format.first_line_indent == -exp1.paragraph_format.left_indent
    assert exp2.paragraph_format.left_indent == exp1.paragraph_format.left_indent
    assert exp2.paragraph_format.first_line_indent == 0
    assert any(
        tab.alignment == WD_TAB_ALIGNMENT.LEFT and tab.position == exp1.paragraph_format.left_indent
        for tab in exp1.paragraph_format.tab_stops
    )

    assert exp1.runs[0].text == "где\t"
    assert exp1._p.xpath("./m:oMath//m:t/text()") == ["m"]
    assert any(r.text == "масса" and r.bold is True for r in exp1.runs)
    assert exp1._p.xpath("./w:r/w:footnoteReference/@w:id") == ["1"]

    assert exp2._p.xpath("./m:oMath//m:t/text()") == ["c"]
    assert any(r.text == "скорость" and r.italic is True for r in exp2.runs)
    assert "[2]" in exp2.text

    # Bibliography reading order: footnote citation first, then second explanation citation
    assert [p.text for p in doc.paragraphs[-2:]] == ["1 Note source", "2 Second line source"]

    with ZipFile(target) as archive:
        notes_root = parse_xml(archive.read("word/footnotes.xml"))
    assert [x.text.strip() for x in notes_root.findall(".//w:t", nsmap)] == ["Defined in [1] and Table 1."]

    html = render(project, lambda _: "")
    assert "E = m c^2,<span>(1)</span>" in html
    assert 'class="formula-explanations"' in html
    assert 'class="formula-prefix">где</span>' in html
    assert 'class="formula-explanation"' in html
    assert "<strong>масса</strong>" in html
    assert "<em>скорость</em>" in html
    assert "<i>m</i>" in html and "<i>c</i>" in html
    assert 'href="#footnote-1"' in html
    assert "Defined in [1] and Table 1." in html


def test_formula_explanations_without_prefix_use_explanation_style(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "formula",
                            "expression": "a + b = c",
                            "punctuation": ".",
                            "explanations": ["a — first term;"],
                        }
                    ],
                }
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    formula_p, exp_p = doc.paragraphs
    assert [r.text for r in formula_p.runs] == ["\t", "."]
    assert exp_p.style.name == "Docgen Formula Explanation"
    assert exp_p.paragraph_format.left_indent is None
    assert exp_p.text == "a — first term;"


@pytest.mark.parametrize(
    "extra,match",
    [
        ({"punctuation": "!"}, "punctuation"),
        ({"explanations": [r"\(\frac{1}\)"], "explanations_math": "latex"}, "LaTeX"),
        ({"explanations": [r"\(unclosed"], "explanations_math": "unicode"}, "inline math"),
        ({"explanations": ["[ftp](ftp://example.org/x)"], "explanations_markup": "markdown"}, "link"),
        ({"explanations": [r"\(x {{footnote:fn}}\)"], "explanations_math": "unicode"}, "footnote"),
        ({"explanations": ["{{cite:missing}}"]}, "unknown citation"),
        ({"explanations": ["{{ref:missing}}"]}, "unknown or unnumbered reference"),
        ({"explanations": ["{{footnote:missing}}"]}, "unknown footnote"),
        ({"unknown_field": True}, "Extra inputs"),
    ],
)
def test_bad_formula_explanation_options_rejected_before_render(tmp_path, extra, match):
    with pytest.raises(ConfigLoadError, match=match):
        _load(
            tmp_path,
            {
                "kind": "document",
                "footnotes": {"fn": "Note."},
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "formula", "expression": "x = 1", **extra}],
                    }
                ],
            },
        )
