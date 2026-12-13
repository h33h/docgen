"""Word section, layout, and equation behavior in generated files."""

import json

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def load(tmp_path, sections, **extra):
    path = tmp_path / "source.json"
    path.write_text(json.dumps({"kind": "document", "sections": sections, **extra}), encoding="utf-8")
    return load_project(path)


def section(text, **page):
    return {"type": "content", "page": page, "content": [{"type": "paragraph", "text": text}]}


def test_mixed_sections_restart_abstract_and_continue_to_landscape_appendix(tmp_path):
    project = load(tmp_path, [
        section("Cover", show_number=False, start=1),
        section("Assignment", show_number=False),
        section("Abstract", start=2),
        {"type": "toc", "title": "TOC", "page_break_before": True},
        section("Data", orientation="landscape", size="A3"),
        section("Back"),
    ], style_profile={"kind": "document_style", "page_number": {"position": "footer"}})
    doc = Document(DocumentGenerator(project).generate())
    assert len(doc.sections) == 5
    assert [s._sectPr.xpath('./w:pgNumType/@w:start') for s in doc.sections] == [["1"], [], ["2"], [], []]
    assert [s.footer._element.xml.count(" PAGE ") for s in doc.sections] == [0, 0, 1, 1, 1]
    assert doc.sections[3].page_width.cm == pytest.approx(42, abs=0.01)
    assert doc.sections[3].page_height.cm == pytest.approx(29.7, abs=0.01)
    assert doc.sections[4].page_width.cm == pytest.approx(21, abs=0.01)
    assert not any(s.different_first_page_header_footer for s in doc.sections)
    assert len(doc._element.xpath('.//w:br[@w:type="page"]')) == 1


def test_page_override_is_validated_against_profile_margins(tmp_path):
    with pytest.raises(ConfigLoadError, match="margin"):
        load(tmp_path, [section("Narrow", size="A4")], style_profile={
            "kind": "document_style", "page": {"size": "A3", "margins": {"left_cm": 12, "right_cm": 12}},
        })


def test_form_uses_proportional_columns_and_styles_independent_of_tables(tmp_path):
    project = load(tmp_path, [
        {"type": "content", "content": [
            {"type": "form", "widths": [1, 2], "rows": [
                [{"text": "Author"}, {"text": "Name", "bold": True, "font_size_pt": 14,
                                     "alignment": "right", "space_before_pt": 6}],
                [{"text": ""}, {"text": "Signature"}],
            ]}
        ]}
    ], style_profile={"kind": "document_style", "styles": {"form": {"font_size_pt": 10}}})
    form = Document(DocumentGenerator(project).generate()).tables[0]
    assert form.style.name == "Normal Table"
    assert form.columns[1].width / form.columns[0].width == pytest.approx(2, abs=0.01)
    assert form.cell(0, 0).paragraphs[0].style.font.size == Pt(10)
    name = form.cell(0, 1).paragraphs[0]
    assert name.text == "Name"
    assert name.style.font.size == Pt(14)
    assert name.style.font.bold is True
    assert name.style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert name.style.paragraph_format.space_before == Pt(6)
    assert name.runs[0].bold is None


@pytest.mark.parametrize("block,match", [
    ({"type": "form", "rows": [[{"text": "X"}], [{"text": "Y"}, {"text": "Z"}]]}, "width"),
    ({"type": "form", "rows": [[{"text": "X"}]], "widths": [2,3]}, "width"),
    ({"type": "form", "rows": [[]]}, "rows"),
    ({"type": "formula", "expression": ""}, "expression"),
])
def test_bad_layout_is_rejected_at_load_time(tmp_path, block, match):
    with pytest.raises(ConfigLoadError, match=match):
        load(tmp_path, [{"type": "content", "content": [block]}])


def test_formula_is_editable_office_math_with_number_and_explanations(tmp_path):
    project = load(tmp_path, [
        {"type": "content", "title": "Results", "content": [
            {"type": "paragraph", "text": "Equation ({{ref:kinetic}})."},
            {"type": "formula", "id": "kinetic", "expression": "E = mc²",
             "explanations": ["m — mass", "c — speed"]},
        ]}
    ], numbering={"headings": True, "formulas": "chapter"})
    doc = Document(DocumentGenerator(project).generate())
    assert [p.text.strip() for p in doc.paragraphs] == [
        "1 Results", "Equation (1.1).", "(1.1)", "m — mass", "c — speed",
    ]
    formula = doc.paragraphs[2]
    assert formula._p.xpath("./m:oMath/m:r/m:t/text()") == ["E = mc²"]
    assert formula._p.xpath("./w:pPr/w:tabs/w:tab/@w:val") == ["center", "right"]
    assert formula.style.name == "Docgen Formula"


def test_calendar_form_can_draw_editable_grid(tmp_path):
    project = load(tmp_path, [{"type": "content", "content": [
        {"type": "form", "borders": "grid", "rows": [[{"text": "Date"}, {"text": "Deliverable"}]]}
    ]}])
    table = Document(DocumentGenerator(project).generate()).tables[0]
    assert table.style.name == "Table Grid"
    assert table.cell(0, 1).text == "Deliverable"


def test_restarted_logical_and_physical_page_fields_target_last_table(tmp_path):
    project = load(tmp_path, [
        section("Cover", show_number=False), section("Skip", show_number=False),
        section("Pages {{field:page_count}} of {{field:pages}}.", start=2),
        {"type": "content", "page_break_before": True, "content": [
            {"type": "form", "rows": [[{"text": "Data"}]]}
        ]},
    ], style_profile={"kind": "document_style", "page_number": {"position": "footer"}})
    doc = Document(DocumentGenerator(project).generate())
    codes = doc._element.xpath(".//w:instrText/text()")
    assert len(codes) == 2
    assert codes[1].strip() == "NUMPAGES"
    name = doc.tables[0].cell(0, 0).paragraphs[0]._p.xpath("./w:bookmarkStart/@w:name")[0]
    assert codes[0].strip().split()[:2] == ["PAGEREF", name]
    assert doc.settings._element.xpath("./w:updateFields/@w:val") == ["true"]


def test_unknown_paragraph_fields_are_rejected(tmp_path):
    with pytest.raises(ConfigLoadError, match="field"):
        load(tmp_path, [section("{{field:invented}}")])


def test_appendix_title_alignment_overrides_heading_style_only_here(tmp_path):
    from docgen.document.preview import render

    project = load(tmp_path, [
        {"type": "content", "title": "Chapter", "content": []},
        {"type": "content", "role": "appendix", "title": "Data",
         "title_alignment": "center", "content": []},
    ], numbering={"headings": True})
    chapter, label, title = Document(DocumentGenerator(project).generate()).paragraphs
    assert chapter.alignment is None
    assert label.text == "Приложение А"
    assert title.alignment == WD_ALIGN_PARAGRAPH.CENTER
    html = render(project, lambda _: "")
    assert '<p class="appendix-label">Приложение А</p>' in html
    assert 'style="text-align:center">Data</h1>' in html


def test_invalid_title_alignment_rejected(tmp_path):
    with pytest.raises(ConfigLoadError, match="title_alignment"):
        load(tmp_path, [{"type": "content", "title": "X", "title_alignment": "top", "content": []}])
