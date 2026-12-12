"""Contract tests for linked slides, template layouts and editable components."""

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from pydantic import ValidationError

from docgen.config.loader import load_project
from docgen.config.presentation import PresentationConfig
from docgen.presentation import PresentationGenerator


def deck(*slides, **kwargs):
    return {"kind": "presentation", "title": "Research", "slides": list(slides), **kwargs}


def save_project(root: Path, data: dict):
    source = root / "presentation.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    return source


def build(root: Path, data: dict):
    return Presentation(PresentationGenerator(load_project(save_project(root, data))).generate())


def test_each_slide_keeps_its_own_notes_and_timing(tmp_path):
    result = build(tmp_path, deck(
        {"type": "title", "notes": "Вводное слово\nSecond line", "duration_seconds": 25},
        {"type": "text", "title": "Goals", "text": "No notes"},
    ))
    cover, body = result.slides
    assert cover.notes_slide.notes_text_frame.text == "Вводное слово\nSecond line"
    assert cover.element.xpath("./p:transition")[0].get("advTm") == "25000"
    assert not body.has_notes_slide
    assert not body.element.xpath("./p:transition")


@pytest.mark.parametrize("seconds", [0, -1, 0.3, 5_000_000])
def test_invalid_slide_timing_cannot_reach_ooxml(seconds):
    with pytest.raises(ValidationError, match="duration_seconds"):
        PresentationConfig.model_validate(deck({"type": "title", "duration_seconds": seconds}))


def test_editable_chart_in_two_column_composition_has_its_own_workbook(tmp_path):
    result = build(tmp_path, deck(
        {"type": "composition", "title": "Results", "layout": "two-columns", "components": [
            {"type": "chart", "slot": "left", "ref": "speed"},
            {"type": "bullets", "slot": "right", "items": ["Faster", "Fewer failures"]},
        ]},
        {"type": "chart", "ref": "speed"},
        resources={"figures": [
            {"type": "bar", "id": "speed", "title": "Time", "labels": ["A", "B"],
             "values": [120, 80], "colors": ["red", "#22aa55"]},
        ]},
    ))
    first, second = result.slides
    chart = next(s for s in first.shapes if s.has_chart)
    bullets = next(s for s in first.shapes if getattr(s, "text", "").startswith("• Faster"))
    assert chart.left + chart.width < bullets.left
    assert list(chart.chart.series[0].values) == [120, 80]
    assert [c.label for c in chart.chart.plots[0].categories] == ["A", "B"]
    assert str(chart.chart.series[0].points[1].format.fill.fore_color.rgb) == "22AA55"
    assert any(getattr(s, "text", "") == "Time" for s in second.shapes)
    assert next(s for s in second.shapes if s.has_chart).width > chart.width
    with ZipFile(tmp_path / "presentation.pptx") as archive:
        assert len([name for name in archive.namelist() if name.endswith(".xlsx")]) == 2


def test_custom_slots_fit_table_image_and_text(tmp_path):
    Image.new("RGB", (200, 50)).save(tmp_path / "sample.png")
    result = build(tmp_path, deck(
        {"type": "composition", "title": "Samples", "layout": "stacked", "components": [
            {"type": "table", "slot": "data", "ref": "table"},
            {"type": "figure", "slot": "picture", "ref": "image"},
            {"type": "text", "slot": "label", "text": "Editable sample"},
        ]},
        style_profile={"kind": "presentation_style", "slide_width_inches": 10,
                       "layout": {"compositions": {"stacked": {
                           "data": {"x": .1, "y": .2, "width": .8, "height": .2},
                           "picture": {"x": .1, "y": .42, "width": .8, "height": .3},
                           "label": {"x": .1, "y": .75, "width": .8, "height": .15},
                       }}}},
        resources={
            "tables": [{"id": "table", "rows": [["Value"]]}],
            "figures": [{"type": "image", "id": "image", "path": "sample.png"}],
        },
    ))
    _, table, picture, label = result.slides[0].shapes
    assert table.table.cell(0, 0).text == "Value"
    assert table.left == label.left == Inches(1)
    assert table.width == picture.width == Inches(8)
    assert picture.height == Inches(2)
    assert picture.top > table.top + table.height
    assert label.top > picture.top + picture.height
    assert label.text == "Editable sample"


@pytest.mark.parametrize(("components", "error"), [
    ([{"type": "text", "slot": "other", "text": "Bad"}], "unknown slot"),
    ([{"type": "text", "slot": "left", "text": "duplicate"}] * 2, "duplicate slot"),
    ([{"type": "figure", "slot": "left", "ref": "missing"}], "unknown figure"),
    ([{"type": "chart", "slot": "left", "ref": "image"}], "native chart"),
    ([{"type": "text", "slot": "left", "text": "X", "typo": 1}], "extra_forbidden"),
])
def test_invalid_compositions_fail_preflight(components, error):
    with pytest.raises(ValidationError, match=error):
        PresentationConfig.model_validate(deck(
            {"type": "composition", "layout": "two-columns", "components": components},
            resources={"figures": [{"type": "image", "id": "image", "path": "unused.png"}]},
        ))


def test_presentation_diagnostics_flag_overlapping_slots_and_likely_overflow():
    config = PresentationConfig.model_validate(deck(
        {"type": "composition", "layout": "custom", "components": [
            {"type": "text", "slot": "summary", "text": "Unlikely to fit. " * 100},
            {"type": "text", "slot": "label", "text": "A"},
        ]},
        style_profile={"kind": "presentation_style", "layout": {"compositions": {"custom": {
            "summary": {"x": .2, "y": .4, "width": .4, "height": .1},
            "label": {"x": .5, "y": .4, "width": .4, "height": .1},
        }}}},
    ))
    from docgen.config.presentation import presentation_warnings

    warnings = presentation_warnings(config)
    assert any("slides.0" in path and "overlap" in message for path, message in warnings)
    assert any("slides.0" in path and "overflow" in message for path, message in warnings)


def test_reuse_template_master_dimensions_and_named_layout_without_modifying_input(tmp_path):
    source = Presentation()
    source.slide_width = Inches(10)
    source.slide_height = Inches(6)
    source.slide_layouts[1].name = "Research body"
    source.slides.add_slide(source.slide_layouts[0]).shapes.title.text = "Existing slide"
    template = tmp_path / "theme.pptx"
    source.save(template)
    original = template.read_bytes()
    result = build(tmp_path, deck(
        {"type": "text", "title": "New", "text": "Message", "template_layout": "Research body"},
        base_template=template.name,
    ))
    assert len(result.slides) == 2
    assert result.slides[0].shapes.title.text == "Existing slide"
    assert result.slides[1].slide_layout.name == "Research body"
    assert result.slides[1].shapes.title.text == "New"
    assert result.slides[1].placeholders[1].text == "Message"
    assert (result.slide_width, result.slide_height) == (Inches(10), Inches(6))
    assert result.slides[1].follow_master_background
    assert template.read_bytes() == original


def test_invalid_template_and_unknown_layout_fail_before_render(tmp_path):
    template = tmp_path / "theme.pptx"
    template.write_bytes(b"not pptx")
    source = save_project(tmp_path, deck(
        {"type": "title", "template_layout": "Nonexistent"}, base_template=template.name,
    ))
    with pytest.raises(ValueError, match="base_template"):
        load_project(source)
    Presentation().save(template)
    with pytest.raises(ValueError, match="Nonexistent"):
        load_project(source)
    assert not (tmp_path / "presentation.pptx").exists()


def test_native_chart_labels_are_literal_text_even_if_they_look_like_formulas(tmp_path):
    from io import BytesIO

    build(tmp_path, deck({"type": "chart", "ref": "chart"}, resources={"figures": [
        {"id": "chart", "type": "pie", "title": "=1+2", "values": [1, 2],
         "labels": ["=1+3", "https://example.org"]},
    ]}))
    with ZipFile(tmp_path / "presentation.pptx") as archive:
        workbook = archive.read(next(name for name in archive.namelist() if name.endswith(".xlsx")))
    with ZipFile(BytesIO(workbook)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml")
        assert b"<f>" not in sheet and b"<hyperlink" not in sheet
        assert b"=1+3" in archive.read("xl/sharedStrings.xml")


def test_html_preview_uses_layout_boxes_and_escapes_all_user_text(tmp_path):
    source = save_project(tmp_path, deck(
        {"type": "title", "title": "<script>cover</script>", "notes": "<notes>", "duration_seconds": 18},
        {"type": "composition", "layout": "two-columns", "components": [
            {"type": "chart", "slot": "left", "ref": "plot"},
            {"type": "bullets", "slot": "right", "items": ["A & B"]},
        ]},
        {"type": "two_column", "title": "Split", "left": ["First"], "right": ["Second"]},
        {"type": "table", "ref": "data"},
        {"type": "figure", "ref": "plot"},
        {"type": "text", "title": "Text", "text": "Simple text"},
        {"type": "thanks", "subtitle": "Questions?"},
        style_profile={"kind": "presentation_style", "font_name": "A';color:red;/*"},
        resources={"figures": [
            {"type": "bar", "id": "plot", "labels": ["A"], "values": [6], "caption": "Chart caption"},
        ], "tables": [{"id": "data", "headers": ["Header"], "rows": [["<cell>"]]}]},
    ))
    loaded = load_project(source)
    from docgen.presentation.preview import render

    html = render(loaded, {"plot": "data:image/png;base64,abc"}.__getitem__)
    assert "<script>" not in html and "color:red" not in html
    assert "&lt;script&gt;cover&lt;/script&gt;" in html
    assert "&lt;notes&gt;" in html and "18 s" in html
    assert "A &amp; B" in html and "&lt;cell&gt;" in html
    assert html.count("data:image/png;base64,abc") == 2
    assert all(text in html for text in ["First", "Second", "Chart caption", "Simple text", "Questions?"])
    assert "left:7.5%" in html


def test_regular_slide_diagnostics_use_actual_content_and_table_height():
    config = PresentationConfig.model_validate(deck(
        {"type": "title"},
        {"type": "bullets", "title": "Long", "items": ["Long"] * 30},
        {"type": "table", "ref": "data"},
        {"type": "thanks"},
        resources={"tables": [{"id": "data", "rows": [["A"]] * 40}]},
    ))
    from docgen.config.presentation import presentation_warnings

    warnings = presentation_warnings(config)
    assert len(warnings) == 2
    assert all("overflow" in message for _, message in warnings)
    assert warnings[0][0].startswith("slides.1.")
    assert warnings[1][0].startswith("slides.2.")


@pytest.mark.parametrize(("resource", "series_count"), [
    ({"type": "horizontal_bar", "labels": ["A", "B"], "values": [1, 2]}, 1),
    ({"type": "line", "labels": ["A", "B"], "values": [1, 2]}, 1),
    ({"type": "donut", "labels": ["A", "B"], "values": [1, 2]}, 1),
    ({"type": "scatter", "x": [1, 2], "y": [2, 4]}, 1),
    ({"type": "grouped_bar", "labels": ["A"], "series": {"One": [1], "Two": [2]}}, 2),
    ({"type": "stacked_bar", "labels": ["A"], "series": {"One": [1], "Two": [2]}}, 2),
])
def test_native_chart_types_embed_all_series(tmp_path, resource, series_count):
    result = build(tmp_path, deck(
        {"type": "chart", "ref": "r"}, resources={"figures": [{"id": "r", **resource}]},
    ))
    chart = next(s.chart for s in result.slides[0].shapes if s.has_chart)
    assert len(chart.series) == series_count


def test_chart_profile_palette_cycles_and_monochrome_overrides_data_colors(tmp_path):
    result = build(tmp_path, deck(
        {"type": "chart", "ref": "bar"},
        {"type": "chart", "ref": "line"},
        {"type": "chart", "ref": "print"},
        chart_style={"palette": ["#1e2b3c", "green"]},
        resources={"figures": [
            {"id": "bar", "type": "bar", "labels": ["A", "B", "C"], "values": [1, 2, 3]},
            {"id": "line", "type": "line", "labels": ["A", "B"], "values": [3, 5]},
            {"id": "print", "type": "pie", "labels": ["A", "B"], "values": [2, 6],
             "colors": ["red", "green"], "options": {"monochrome": True}},
        ]},
    ))
    bar, line, pie = [next(s.chart for s in slide.shapes if s.has_chart) for slide in result.slides]
    assert str(bar.series[0].points[2].format.fill.fore_color.rgb) == "1E2B3C"
    assert str(line.series[0].format.line.color.rgb) == "1E2B3C"
    assert len(set(pie.series[0].points[0].format.fill.fore_color.rgb)) == 1


def test_text_preview_needs_no_powerpoint_runtime(tmp_path):
    import subprocess
    import sys

    source = save_project(tmp_path, deck({"type": "title", "title": "Portable"}))
    result = subprocess.run([sys.executable, "-c", f"""
import sys
sys.modules['pptx'] = None
from docgen.config.loader import load_project
from docgen.presentation.preview import render
assert 'Portable' in render(load_project({str(source)!r}), lambda ref: '')
"""], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_native_chart_applies_axis_range_number_format_and_legend(tmp_path):
    result = build(tmp_path, deck(
        {"type": "chart", "ref": "r"},
        resources={"figures": [
            {"id": "r", "type": "grouped_bar", "labels": ["X"], "series": {"One": [3], "Two": [6]},
             "options": {"legend": "off", "ylim": [-1, 10], "value_decimals": 2, "value_suffix": " s"}},
        ]},
    ))
    chart = next(s.chart for s in result.slides[0].shapes if s.has_chart)
    assert not chart.has_legend
    assert (chart.value_axis.minimum_scale, chart.value_axis.maximum_scale) == (-1, 10)
    assert chart.plots[0].data_labels.number_format == '0.00" s"'


def test_reused_layout_disables_builtin_bullets_when_own_marker_is_rendered(tmp_path):
    result = build(tmp_path, deck(
        {"type": "bullets", "title": "Tasks", "items": ["One", "Two"],
         "template_layout": "Title and Content"},
    ))
    body = result.slides[0].placeholders[1]
    assert body.text == "• One\n• Two"
    assert len(body.element.xpath(".//a:buNone")) == 2
