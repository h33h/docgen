import json
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from docgen.config.loader import load_project
from docgen.presentation import PresentationGenerator


def build_styled_presentation(tmp_path: Path):
    Image.new("RGB", (100, 100)).save(tmp_path / "image.png")
    profile = {
        "kind": "presentation_style", "slide_width_inches": 10, "slide_height_inches": 7.5,
        "font_name": "Verdana", "background_color": "#112233", "text_color": "#445566", "title_color": "#778899",
        "table_header_fill_color": "#ABCDEF", "table_cell_fill_color": "#FFFFFF", "bullet": "–",
        "text_margin_inches": 0.02,
        "styles": {
            "title": {"font_size_pt": 28, "alignment": "right"},
            "body": {"font_size_pt": 18, "bold": True, "italic": True, "alignment": "justify", "line_spacing": 1.3, "space_after_pt": 4},
            "bullets": {"font_size_pt": 17, "space_after_pt": 7},
            "column_title": {"font_size_pt": 19},
            "caption": {"font_size_pt": 11},
            "table_header": {"font_size_pt": 14, "color": "#FFFFFF"},
            "table_cell": {"font_size_pt": 13, "color": "#333333"},
            "cover_title": {"font_size_pt": 32}, "closing_title": {"font_size_pt": 30},
        },
        "layout": {
            "title": {"x": 0.05, "y": 0.02, "width": 0.9, "height": 0.12},
            "content": {"x": 0.1, "y": 0.25, "width": 0.8, "height": 0.5},
            "content_with_subtitle": {"x": 0.1, "y": 0.35, "width": 0.8, "height": 0.4},
            "caption": {"x": 0.1, "y": 0.8, "width": 0.8, "height": 0.06},
        },
    }
    (tmp_path / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    source = tmp_path / "presentation.json"
    source.write_text(json.dumps({
        "kind": "presentation", "title": "Cover", "author": "Author", "style_profile": "profile.json",
        "resources": {
            "tables": [{"id": "t", "headers": ["A", "B"], "rows": [["1", "2"]], "column_widths_cm": [1, 3]}],
            "figures": [{"id": "f", "type": "image", "path": "image.png"}],
        },
        "slides": [
            {"type": "title"},
            {"type": "text", "title": "Text", "text": "Body"},
            {"type": "text", "title": "Text", "text": "Second body", "subtitle": "Subtitle"},
            {"type": "bullets", "title": "Bullets", "items": ["One", "Two"]},
            {"type": "two_column", "title": "Compare", "left_title": "Left", "right_title": "Right", "left": ["L"], "right": ["R"]},
            {"type": "table", "ref": "t"},
            {"type": "figure", "ref": "f", "caption": "Caption"},
            {"type": "contents", "items": ["Entry"]},
            {"type": "sources", "items": ["Source"]},
            {"type": "thanks"},
        ],
    }), encoding="utf-8")
    return Presentation(PresentationGenerator(load_project(source)).generate())


def text_shape(slide, text):
    return next(shape for shape in slide.shapes if hasattr(shape, "text") and shape.text == text)


def test_pptx_profile_controls_typography_palette_and_relative_geometry(tmp_path: Path):
    prs = build_styled_presentation(tmp_path)
    assert prs.slide_width == Inches(10)
    assert prs.slide_height == Inches(7.5)
    assert prs.slides[1].background.fill.fore_color.rgb == RGBColor.from_string("112233")
    title = text_shape(prs.slides[1], "Text")
    assert title.left == Inches(0.5)
    assert title.top == Inches(0.15)
    assert title.text_frame.paragraphs[0].font.size == Pt(28)
    assert title.text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT
    assert title.text_frame.paragraphs[0].font.color.rgb == RGBColor.from_string("778899")
    body = text_shape(prs.slides[1], "Body")
    assert (body.left, body.top, body.width, body.height) == (Inches(1), Inches(1.875), Inches(8), Inches(3.75))
    paragraph = body.text_frame.paragraphs[0]
    assert paragraph.font.name == "Verdana"
    assert paragraph.font.size == Pt(18)
    assert paragraph.font.bold is True
    assert paragraph.font.italic is True
    assert paragraph.font.color.rgb == RGBColor.from_string("445566")
    assert paragraph.alignment == PP_ALIGN.JUSTIFY
    assert paragraph.line_spacing == 1.3
    assert paragraph.space_after == Pt(4)
    assert body.text_frame.margin_left == Inches(0.02)
    assert text_shape(prs.slides[2], "Second body").top == Inches(2.625)
    assert text_shape(prs.slides[0], "Cover").text_frame.paragraphs[0].font.size == Pt(32)
    assert text_shape(prs.slides[9], "Thank you").text_frame.paragraphs[0].font.size == Pt(30)


def test_pptx_profile_controls_lists_columns_tables_and_figures(tmp_path: Path):
    prs = build_styled_presentation(tmp_path)
    bullets = text_shape(prs.slides[3], "– One\n– Two")
    assert bullets.text_frame.paragraphs[0].font.size == Pt(17)
    assert bullets.text_frame.paragraphs[1].space_after == Pt(7)
    assert text_shape(prs.slides[4], "Left").left == Inches(1)
    assert text_shape(prs.slides[4], "Right").left == Inches(5.2)
    assert text_shape(prs.slides[4], "Left").text_frame.paragraphs[0].font.size == Pt(19)
    table = next(shape.table for shape in prs.slides[5].shapes if shape.has_table)
    assert table.columns[0].width == Inches(2)
    assert table.columns[1].width == Inches(6)
    assert table.cell(0, 0).fill.fore_color.rgb == RGBColor.from_string("ABCDEF")
    assert table.cell(0, 0).margin_left == Inches(0.02)
    assert table.cell(0, 0).text_frame.paragraphs[0].font.size == Pt(14)
    assert table.cell(1, 0).text_frame.paragraphs[0].font.size == Pt(13)
    assert table.cell(1, 0).text_frame.paragraphs[0].font.color.rgb == RGBColor.from_string("333333")
    picture = next(shape for shape in prs.slides[6].shapes if shape.shape_type == 13)
    assert picture.width == picture.height == Inches(3.75)
    assert picture.left == Inches(3.125)
    caption = text_shape(prs.slides[6], "Caption")
    assert caption.top == Inches(6)
    assert caption.text_frame.paragraphs[0].font.size == Pt(11)
    assert "– Entry" in text_shape(prs.slides[7], "– Entry").text
    assert "– Source" in text_shape(prs.slides[8], "– Source").text
