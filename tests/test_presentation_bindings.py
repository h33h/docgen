"""Named PowerPoint placeholders retain their identity and constrain diagnostics."""

import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from docgen.config.loader import load_project
from docgen.config.presentation import presentation_warnings
from docgen.export import render_html
from docgen.presentation import PresentationGenerator


def load(root, *slides, **options):
    source = root / "presentation.json"
    data = {"kind": "presentation", "title": "Sample", "slides": list(slides), **options}
    source.write_text(json.dumps(data), encoding="utf-8")
    return load_project(source)


def build(project):
    return Presentation(PresentationGenerator(project).generate())


def test_composition_keeps_one_paragraph_per_bullet_with_or_without_a_placeholder(tmp_path):
    slide = {
        "type": "composition",
        "layout": "single",
        "components": [{"type": "bullets", "slot": "content", "items": ["First\ncontinued", "Second"]}],
    }
    bound = {**slide, "template_layout": "Title and Content", "template_bindings": {"content": 1}}
    project = load(tmp_path, slide, bound, style_profile={"kind": "presentation_style", "bullet": "–"})
    plain, template = build(project).slides
    for shape in (plain.shapes[0], template.placeholders[1]):
        assert [p.text for p in shape.text_frame.paragraphs] == ["– First\vcontinued", "– Second"]
    assert render_html(project).count("– First\ncontinued\n– Second") == 2


def test_layout_counts_paragraph_spacing_between_bullets_only(tmp_path):
    project = load(
        tmp_path,
        {"type": "bullets", "title": "One item", "items": ["A\nB\nC"]},
        {"type": "bullets", "title": "Three items", "items": ["A", "B", "C"]},
        style_profile={"kind": "presentation_style", "styles": {"bullets": {"space_after_pt": 180}}},
    )
    warnings = presentation_warnings(project.config)
    assert [path for path, _ in warnings] == ["slides.1.items"]


def test_slot_bindings_use_real_layout_geometry_by_name_and_index_in_both_outputs(tmp_path):
    base = Presentation()
    layout = base.slide_layouts[3]
    layout.name = "Results"
    left, right = list(layout.iter_cloneable_placeholders())[1:]
    left.name = "Observation"
    left.left, left.width = Inches(1), Inches(3)
    right.left, right.width = Inches(6), Inches(3)
    base.save(tmp_path / "layout.pptx")
    project = load(
        tmp_path,
        {
            "type": "composition",
            "title": "Measured",
            "template_layout": "Results",
            "template_bindings": {"left": 2, "right": "Observation"},
            "components": [
                {"type": "chart", "ref": "plot", "slot": "left"},
                {"type": "text", "slot": "right", "text": "Comment"},
            ],
        },
        base_template="layout.pptx",
        resources={"figures": [{"type": "bar", "id": "plot", "labels": ["A"], "values": [4]}]},
    )
    slide = build(project).slides[0]
    assert len(slide.shapes) == 3
    assert slide.shapes.title.text == "Measured"
    assert slide.placeholders[1].text == "Comment"
    assert slide.placeholders[1].left == Inches(1)
    assert slide.placeholders[2].left == Inches(6)
    assert list(slide.placeholders[2].chart.series[0].values) == [4]
    preview = render_html(project)
    assert "left:10%" in preview and "left:60%" in preview


def test_picture_placeholder_contains_complete_image_and_caption(tmp_path):
    Image.new("RGB", (240, 40)).save(tmp_path / "wide.png")
    project = load(
        tmp_path,
        {
            "type": "figure",
            "ref": "wide",
            "title": "Sunrise",
            "template_layout": "Picture with Caption",
            "template_bindings": {"ref": 1, "caption": 2},
        },
        resources={"figures": [{"id": "wide", "type": "image", "path": "wide.png", "caption": "Sun"}]},
    )
    slide = build(project).slides[0]
    pictured = slide.placeholders[1]
    assert pictured.width == pytest.approx(pictured.height * 6, abs=3)
    assert pictured.crop_left == pictured.crop_top == 0
    assert slide.placeholders[2].text == "Sun"
    assert slide.shapes.title.text == "Sunrise"


@pytest.mark.parametrize(
    ("layout", "bindings", "message"),
    [
        (None, {"text": 1}, "requires template_layout"),
        ("Title and Content", {"text": "Missing"}, "unknown or ambiguous placeholder"),
        ("Title and Content", {"unknown": 1}, "unknown region"),
        ("Two Content", {"title": 1, "text": "Content Placeholder 2"}, "already bound"),
        ("Picture with Caption", {"text": 1}, "incompatible"),
    ],
)
def test_bad_placeholder_contract_rejected_in_preflight(tmp_path, layout, bindings, message):
    with pytest.raises(ValueError, match=message):
        load(
            tmp_path,
            {
                "type": "text",
                "text": "Sample",
                "title": "Slide",
                "template_layout": layout,
                "template_bindings": bindings,
            },
        )
    assert not (tmp_path / "presentation.pptx").exists()


def test_diagnostics_detect_master_overlap_and_overflow_without_explicit_mapping(tmp_path):
    base = Presentation()
    layout = base.slide_layouts[1]
    title, body = layout.iter_cloneable_placeholders()
    body.top, body.height, body.width = title.top, Inches(0.5), Inches(0.7)
    base.save(tmp_path / "source.pptx")
    project = load(
        tmp_path,
        {
            "type": "text",
            "title": "Intro",
            "text": "A full sentence",
            "template_layout": layout.name,
        },
        base_template="source.pptx",
    )
    warnings = presentation_warnings(project.config)
    assert any("overlap" in message for _, message in warnings)
    assert any(name == "slides.0.text" and "overflow" in message for name, message in warnings)


def test_diagnostics_measure_wide_and_narrow_glyphs_instead_of_character_count(tmp_path):
    project = load(
        tmp_path,
        {
            "type": "composition",
            "layout": "test",
            "components": [
                {"type": "text", "slot": "narrow", "text": "iiiiiiiii"},
                {"type": "text", "slot": "wide", "text": "WWWWW"},
            ],
        },
        style_profile={
            "kind": "presentation_style",
            "slide_width_inches": 10,
            "layout": {
                "compositions": {
                    "test": {
                        "wide": {"x": 0.2, "y": 0.3, "width": 0.11, "height": 0.08},
                        "narrow": {"x": 0.5, "y": 0.3, "width": 0.11, "height": 0.08},
                    }
                }
            },
        },
    )
    issues = presentation_warnings(project.config)
    assert len(issues) == 1
    assert issues[0][0] == "slides.0.components.1" and "overflow" in issues[0][1]


def test_merged_cells_match_pptx_and_html_and_use_full_combined_width(tmp_path):
    project = load(
        tmp_path,
        {"type": "table", "ref": "items"},
        resources={
            "tables": [
                {
                    "id": "items",
                    "headers": ["Across", "", "More"],
                    "rows": [["Units", "X", "1"], ["", "Y", "2"]],
                    "merges": [
                        {"row": 0, "column": 0, "column_span": 2},
                        {"row": 1, "column": 0, "row_span": 2},
                    ],
                }
            ]
        },
    )
    table = next(s.table for s in build(project).slides[0].shapes if s.has_table)
    assert table.cell(0, 0).span_width == 2 and table.cell(0, 1).is_spanned
    assert table.cell(1, 0).span_height == 2 and table.cell(2, 0).is_spanned
    assert table.cell(0, 0).text == "Across"
    html = render_html(project)
    assert 'colspan="2"' in html and 'rowspan="2"' in html
    assert html.count("<td ") == 5
    assert not presentation_warnings(project.config)


def test_layout_placeholder_clipped_to_smaller_base_deck_stays_on_slide(tmp_path):
    base = Presentation()
    base.slide_height = Inches(5)
    base.save(tmp_path / "short.pptx")
    project = load(
        tmp_path,
        {
            "type": "text",
            "title": "Intro",
            "text": "Simple",
            "template_layout": "Title and Content",
        },
        base_template="short.pptx",
    )
    deck = build(project)
    body = deck.slides[0].placeholders[1]
    assert body.top + body.height == deck.slide_height
    assert body.width == Inches(9)


def test_overflow_is_checked_per_row_and_merged_cells_use_their_combined_size(tmp_path):
    project = load(
        tmp_path,
        {"type": "table", "ref": "bad"},
        {"type": "table", "ref": "good"},
        resources={
            "tables": [
                {"id": "bad", "rows": [["W" * 22, ""], ["", ""], ["", ""]]},
                {
                    "id": "good",
                    "rows": [["W" * 22, ""], ["", ""], ["", ""]],
                    "merges": [{"row": 0, "column": 0, "column_span": 2}],
                },
            ]
        },
        style_profile={
            "kind": "presentation_style",
            "slide_width_inches": 10,
            "layout": {"content": {"height": 0.19}},
        },
    )
    issues = presentation_warnings(project.config)
    assert len(issues) == 1
    assert issues[0][0] == "slides.0.ref"
    assert "overflow" in issues[0][1] and "row 1" in issues[0][1]
