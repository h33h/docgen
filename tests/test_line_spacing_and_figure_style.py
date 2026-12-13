"""Tests for exact/at_least line spacing in points and dedicated figure paragraph style."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image
from pydantic import ValidationError

from docgen.cli import main
from docgen.config.document import DocumentConfig
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_json(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_exact_and_at_least_line_spacing_validation_and_defaults():
    # Setting line_spacing_pt on body replaces the default multiplier and defaults rule to exact.
    profile = DocumentStyleProfile.model_validate(
        {
            "kind": "document_style",
            "styles": {
                "body": {"font_name": "Times New Roman", "font_size_pt": 14, "line_spacing_pt": 18},
                "note": {"line_spacing_pt": 14, "line_spacing_rule": "at_least"},
            },
        }
    )
    assert profile.styles.body.line_spacing is None
    assert profile.styles.body.line_spacing_pt == 18
    assert profile.styles.body.line_spacing_rule == "exact"

    assert profile.styles.note.line_spacing is None
    assert profile.styles.note.line_spacing_pt == 14
    assert profile.styles.note.line_spacing_rule == "at_least"

    # Secondary role with default multiplier overrides body's exact spacing in resolved().
    resolved_figure = profile.styles.resolved("figure")
    assert resolved_figure.line_spacing == 1
    assert resolved_figure.line_spacing_pt is None
    assert resolved_figure.line_spacing_rule is None

    resolved_formula = profile.styles.resolved("formula")
    assert resolved_formula.line_spacing == 1
    assert resolved_formula.line_spacing_pt is None

    # Secondary role with no spacing override inherits body's exact spacing.
    resolved_bib = profile.styles.resolved("bibliography")
    assert resolved_bib.line_spacing is None
    assert resolved_bib.line_spacing_pt == 18
    assert resolved_bib.line_spacing_rule == "exact"


@pytest.mark.parametrize(
    "body_patch,match",
    [
        ({"line_spacing": 1.5, "line_spacing_pt": 18}, "combine"),
        ({"line_spacing_rule": "exact"}, "line_spacing_pt"),
        ({"line_spacing_pt": 0}, "greater than 0"),
        ({"line_spacing_pt": -18}, "greater than 0"),
        ({"line_spacing_pt": 18, "line_spacing_rule": "multiple"}, "Input should be"),
    ],
)
def test_invalid_line_spacing_combinations_rejected(body_patch, match):
    with pytest.raises(ValidationError, match=match):
        DocumentStyleProfile.model_validate({"kind": "document_style", "styles": {"body": body_patch}})


def test_exact_line_spacing_extends_override_switches_modes_cleanly(tmp_path):
    _write_json(
        tmp_path / "base.json",
        {
            "kind": "document_style",
            "styles": {"body": {"font_name": "Times New Roman", "line_spacing": 1.5}},
        },
    )
    _write_json(
        tmp_path / "exact.json",
        {
            "kind": "document_style",
            "extends": "base.json",
            "styles": {"body": {"line_spacing_pt": 18}},
        },
    )
    _write_json(
        tmp_path / "back_to_mult.json",
        {
            "kind": "document_style",
            "extends": "exact.json",
            "styles": {"body": {"line_spacing": 1.2}},
        },
    )

    doc_exact = _write_json(
        tmp_path / "doc_exact.json",
        {
            "kind": "document",
            "style_profile": "exact.json",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Text"}]}],
        },
    )
    loaded_exact = load_project(doc_exact)
    assert loaded_exact.config.style_profile.styles.body.line_spacing is None
    assert loaded_exact.config.style_profile.styles.body.line_spacing_pt == 18
    assert loaded_exact.config.style_profile.styles.body.line_spacing_rule == "exact"
    assert "styles.body.line_spacing" not in loaded_exact.style_sources

    doc_mult = _write_json(
        tmp_path / "doc_mult.json",
        {
            "kind": "document",
            "style_profile": "back_to_mult.json",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Text"}]}],
        },
    )
    loaded_mult = load_project(doc_mult)
    assert loaded_mult.config.style_profile.styles.body.line_spacing == 1.2
    assert loaded_mult.config.style_profile.styles.body.line_spacing_pt is None
    assert loaded_mult.config.style_profile.styles.body.line_spacing_rule is None


def test_docx_exact_spacing_figure_style_and_no_clipping(tmp_path):
    img = tmp_path / "fig.png"
    Image.new("RGB", (200, 120), color=(40, 90, 160)).save(img)
    logo = tmp_path / "logo.png"
    Image.new("RGB", (80, 40), color=(20, 40, 60)).save(logo)

    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "header": {"logo": {"path": "logo.png", "position": "left", "height_cm": 0.9}, "right": "Title"},
                "styles": {
                    "body": {
                        "font_name": "Times New Roman",
                        "font_size_pt": 14,
                        "line_spacing_pt": 18,
                    },
                    "note": {"line_spacing_pt": 15, "line_spacing_rule": "at_least"},
                    "figure": {"space_before_pt": 6, "space_after_pt": 6},
                },
            },
            "resources": {
                "figures": [
                    {"id": "f1", "type": "image", "path": "fig.png", "caption": "Main diagram"},
                    {"id": "f2", "type": "image", "path": "fig.png", "caption": "Sub A"},
                    {"id": "f3", "type": "image", "path": "fig.png", "caption": "Sub B"},
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Chapter",
                    "content": [
                        {"type": "paragraph", "text": "Body paragraph."},
                        {"type": "figure", "ref": "f1", "note": "Source: experiment."},
                        {
                            "type": "figure_group",
                            "caption": "Grouped figures",
                            "subfigures": [{"ref": "f2"}, {"ref": "f3"}],
                        },
                        {"type": "formula", "expression": "E = mc²"},
                    ],
                }
            ],
        },
    )

    loaded = load_project(source)
    out = DocumentGenerator(loaded).generate()
    doc = Document(out)

    # Body style has exact 18pt line spacing in OOXML.
    normal = doc.styles["Normal"]
    assert normal.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
    assert normal.paragraph_format.line_spacing == Pt(18)
    spacing = normal.element.find(f"./{qn('w:pPr')}/{qn('w:spacing')}")
    assert spacing is not None
    assert spacing.get(qn("w:lineRule")) == "exact"
    assert spacing.get(qn("w:line")) == "360"

    # Note style has atLeast 15pt line spacing.
    note_style = doc.styles["Docgen Note"]
    assert note_style.paragraph_format.line_spacing_rule == WD_LINE_SPACING.AT_LEAST
    assert note_style.paragraph_format.line_spacing == Pt(15)
    note_sp = note_style.element.find(f"./{qn('w:pPr')}/{qn('w:spacing')}")
    assert note_sp.get(qn("w:lineRule")) == "atLeast"
    assert note_sp.get(qn("w:line")) == "300"

    # Dedicated figure style exists with single/auto spacing (never exact!) so images are not clipped.
    fig_style = doc.styles["Docgen Figure"]
    assert fig_style.paragraph_format.line_spacing == 1.0
    assert fig_style.paragraph_format.space_before == Pt(6)
    assert fig_style.paragraph_format.space_after == Pt(6)
    fig_sp = fig_style.element.find(f"./{qn('w:pPr')}/{qn('w:spacing')}")
    assert fig_sp.get(qn("w:lineRule")) == "auto"

    # Both standalone figure and figure_group image paragraphs use Docgen Figure.
    pic_paras = [p for p in doc.paragraphs if p._p.xpath(".//w:drawing")]
    assert len(pic_paras) == 1
    assert pic_paras[0].style.name == "Docgen Figure"
    group_pic_paras = [
        cell.paragraphs[0]
        for row in doc.tables[0].rows
        for cell in row.cells
        if cell.paragraphs[0]._p.xpath(".//w:drawing")
    ]
    assert len(group_pic_paras) == 2
    assert all(p.style.name == "Docgen Figure" for p in group_pic_paras)

    # Formula style also defaults to auto/single line spacing so tall formulas are not clipped.
    formula_sp = doc.styles["Docgen Formula"].element.find(f"./{qn('w:pPr')}/{qn('w:spacing')}")
    assert formula_sp.get(qn("w:lineRule")) == "auto"

    # Header paragraph with logo overrides inherited exact spacing so logo is not clipped.
    hdr_para = doc.sections[0].header.paragraphs[0]
    assert hdr_para.paragraph_format.line_spacing_rule != WD_LINE_SPACING.EXACTLY
    assert hdr_para.paragraph_format.line_spacing == 1.0

    # HTML preview emits exact pt line-height for body and unitless 1 for figure/formula.
    html = render_html(loaded, lambda _: "data:image/png;base64,AA==")
    assert "line-height:18pt" in html
    assert "line-height:15pt" in html


def test_styles_figure_alignment_overrides_figures_alignment(tmp_path):
    img = tmp_path / "fig.png"
    Image.new("RGB", (40, 40)).save(img)
    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "figures": {"alignment": "right"},
                "styles": {"figure": {"alignment": "left"}},
            },
            "resources": {"figures": [{"id": "f1", "type": "image", "path": "fig.png"}]},
            "sections": [{"type": "content", "content": [{"type": "figure", "ref": "f1"}]}],
        },
    )
    doc = Document(DocumentGenerator(load_project(source)).generate())
    assert doc.styles["Docgen Figure"].paragraph_format.alignment == WD_ALIGN_PARAGRAPH.LEFT
    pic_para = next(p for p in doc.paragraphs if p._p.xpath(".//w:drawing"))
    assert pic_para.style.name == "Docgen Figure"
    assert pic_para.alignment in (None, WD_ALIGN_PARAGRAPH.LEFT)


def test_extract_style_preserves_exact_and_at_least_line_spacing_and_figure_style(tmp_path):
    tpl = tmp_path / "exact.docx"
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(14)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    normal.paragraph_format.line_spacing = Pt(18)

    h1 = doc.styles["Heading 1"]
    h1.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    h1.paragraph_format.line_spacing = Pt(20)

    from docx.enum.style import WD_STYLE_TYPE

    fig = doc.styles.add_style("Docgen Figure", WD_STYLE_TYPE.PARAGRAPH)
    fig.paragraph_format.line_spacing = 1.0
    fig.paragraph_format.space_before = Pt(8)
    doc.save(tpl)

    out = tmp_path / "style.json"
    assert main(["extract-style", str(tpl), "-o", str(out)]) == 0
    profile = DocumentStyleProfile.model_validate(json.loads(out.read_text(encoding="utf-8")))
    assert profile.styles.body.line_spacing is None
    assert profile.styles.body.line_spacing_pt == 18
    assert profile.styles.body.line_spacing_rule == "exact"
    assert profile.styles.heading_1.line_spacing is None
    assert profile.styles.heading_1.line_spacing_pt == 20
    assert profile.styles.heading_1.line_spacing_rule == "at_least"
    assert profile.styles.figure.line_spacing == 1.0
    assert profile.styles.figure.space_before_pt == 8
