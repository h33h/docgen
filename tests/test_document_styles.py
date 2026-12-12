import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Inches, Pt
from PIL import Image

from docgen.config.loader import load_project
from docgen.document import DocumentGenerator


def build_styled_document(tmp_path: Path):
    Image.new("RGB", (100, 100)).save(tmp_path / "image.png")
    profile = {
        "kind": "document_style",
        "styles": {
            "body": {"font_name": "Times New Roman", "font_size_pt": 14, "alignment": "justify", "line_spacing": 1.5, "first_line_indent_cm": 1.25, "bold": True},
            "heading_1": {"font_size_pt": 16, "bold": False, "italic": True, "alignment": "center", "page_break_before": True},
            "figure_caption": {"font_size_pt": 10, "alignment": "right"},
            "table_caption": {"font_size_pt": 12, "alignment": "left"},
            "table_header": {"font_size_pt": 12},
            "table_cell": {"font_size_pt": 9, "italic": True},
            "bibliography": {"font_size_pt": 13, "first_line_indent_cm": 0},
            "list": {"font_size_pt": 11, "space_after_pt": 3},
            "page_number": {"font_size_pt": 9, "alignment": "right"},
        },
        "page_number": {"position": "footer", "show_on_first_page": False, "start": 5},
        "tables": {"header_fill_color": "#DDEEFF"},
        "figures": {"width_inches": 2, "alignment": "right"},
        "lists": {"indent_cm": 1, "level_indent_cm": 0.5, "hanging_cm": 0.3, "bullet": "–", "number_suffix": ")"},
    }
    (tmp_path / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    source = tmp_path / "document.json"
    source.write_text(json.dumps({
        "kind": "document", "style_profile": "profile.json",
        "references": [{"id": "s", "text": "Source entry"}],
        "resources": {
            "tables": [{"id": "t", "headers": ["Header"], "rows": [["Cell"]], "caption": "Table caption"}],
            "figures": [{"id": "f", "type": "image", "path": "image.png", "caption": "Figure caption"}],
        },
        "sections": [{"type": "content", "title": "Heading", "content": [
            {"type": "paragraph", "text": "Body {{cite:s}}"},
            {"type": "paragraph", "text": "Override", "alignment": "left", "bold": False, "italic": True, "space_after_pt": 7},
            {"type": "heading", "level": 1, "text": "Unlisted", "include_in_toc": False},
            {"type": "bullet_list", "level": 2, "items": ["Bullet"]},
            {"type": "numbered_list", "level": 2, "items": ["Number"]},
            {"type": "table", "ref": "t"},
            {"type": "figure", "ref": "f"},
            {"type": "figure", "ref": "f", "width_inches": 1},
        ]}, {"type": "bibliography"}],
    }), encoding="utf-8")
    return Document(DocumentGenerator(load_project(source)).generate())


def test_docx_profile_controls_styles_and_block_overrides(tmp_path: Path):
    doc = build_styled_document(tmp_path)
    paragraphs = {p.text: p for p in doc.paragraphs}
    body = paragraphs["Body [1]"]
    assert body.style.font.name == "Times New Roman"
    assert body.style.font.size == Pt(14)
    assert body.style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert body.style.paragraph_format.line_spacing == 1.5
    assert body.style.paragraph_format.first_line_indent.twips == 709
    assert body.runs[0].bold is None
    override = paragraphs["Override"]
    assert override.runs[0].bold is False
    assert override.runs[0].italic is True
    assert override.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert override.paragraph_format.space_after == Pt(7)
    heading = paragraphs["Heading"].style
    assert heading.font.size == Pt(16)
    assert heading.font.bold is False
    assert heading.font.italic is True
    assert heading.base_style.font.name == "Times New Roman"
    assert heading.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert heading.paragraph_format.page_break_before is True
    unlisted = paragraphs["Unlisted"].style
    assert unlisted.font.size == Pt(16)
    assert unlisted.element.xpath('./w:pPr/w:outlineLvl/@w:val') == ["9"]
    assert paragraphs["1 Source entry"].style.font.size == Pt(13)
    assert paragraphs["Bullet"].style.font.size == Pt(11)


def test_docx_profile_controls_tables_figures_and_page_numbers(tmp_path: Path):
    doc = build_styled_document(tmp_path)
    paragraphs = {p.text: p for p in doc.paragraphs}
    assert paragraphs["Table caption"].style.font.size == Pt(12)
    assert paragraphs["Figure caption"].style.font.size == Pt(10)
    assert paragraphs["Figure caption"].style.paragraph_format.first_line_indent == Cm(0)
    assert doc.tables[0].cell(0, 0).paragraphs[0].style.font.size == Pt(12)
    assert doc.tables[0].cell(1, 0).paragraphs[0].style.font.size == Pt(9)
    assert doc.tables[0].cell(1, 0).paragraphs[0].style.font.italic is True
    assert doc.tables[0].cell(0, 0)._tc.xpath('./w:tcPr/w:shd/@w:fill') == ["DDEEFF"]
    assert [shape.width for shape in doc.inline_shapes] == [Inches(2), Inches(1)]
    picture_paragraphs = [p for p in doc.paragraphs if p._p.xpath('.//w:drawing')]
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.RIGHT for p in picture_paragraphs)
    assert all(p.paragraph_format.first_line_indent == Cm(0) for p in picture_paragraphs)
    section = doc.sections[0]
    assert section.different_first_page_header_footer is True
    assert section._sectPr.xpath('./w:pgNumType/@w:start') == ["5"]
    assert "PAGE" in section.footer._element.xml
    assert "PAGE" not in section.first_page_footer._element.xml
    assert section.footer.paragraphs[0].style.font.size == Pt(9)


def test_docx_list_geometry_and_markers_come_from_profile(tmp_path: Path):
    doc = build_styled_document(tmp_path)
    numbering = doc.part.numbering_part.element
    for text, marker in [("Bullet", "–"), ("Number", "%3)")]:
        paragraph = next(p for p in doc.paragraphs if p.text == text)
        assert paragraph.paragraph_format.left_indent.twips == 1134
        assert paragraph.paragraph_format.first_line_indent.twips == -170
        num_id = paragraph._p.pPr.numPr.numId.val
        abstract = numbering.xpath(f'./w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')[0]
        assert numbering.xpath(f'./w:abstractNum[@w:abstractNumId="{abstract}"]/w:lvl[@w:ilvl="2"]/w:lvlText/@w:val') == [marker]
