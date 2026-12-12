"""Public slide presets, shared geometry, and native Office rendering."""

import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_VERTICAL_ANCHOR
from pptx.util import Inches, Pt
from pydantic import ValidationError

from docgen.config.loader import load_project
from docgen.config.presentation import PresentationConfig, presentation_warnings
from docgen.export import render_html
from docgen.presentation import PresentationGenerator


def deck(*slides, **options):
    return {"kind": "presentation", "title": "Test", "slides": list(slides), **options}


def loaded(root, *slides, **options):
    source = root / "presentation.json"
    source.write_text(json.dumps(deck(*slides, **options)), encoding="utf-8")
    return load_project(source)


def build(project):
    return Presentation(PresentationGenerator(project).generate())


def shape(slide, text):
    return next(s for s in slide.shapes if getattr(s, "text", None) == text)


def test_metrics_grid_renders_editable_values_with_partial_profile_and_row_wrap(tmp_path):
    project = loaded(
        tmp_path,
        {
            "type": "metrics",
            "title": "Results",
            "columns": 2,
            "items": [
                {"value": "{{time}}", "label": "Duration", "detail": "<seconds>"},
                {"value": "90%", "label": "Success"},
                {"value": "24", "label": "Cases"},
            ],
        },
        variables={"time": 68},
        style_profile={
            "kind": "presentation_style",
            "slide_width_inches": 10,
            "styles": {"metric_value": {"font_size_pt": 30, "color": "#00705A"}},
            "layout": {"content": {"x": 0.1, "width": 0.8}, "presets": {"gap_x": 0.04}},
        },
    )
    slide = build(project).slides[0]
    value = shape(slide, "68")
    assert value.left == Inches(1)
    assert value.width == Inches(3.8)
    assert shape(slide, "90%").left == Inches(5.2)
    assert shape(slide, "24").top > shape(slide, "<seconds>").top
    assert shape(slide, "Duration").top > value.top
    font = value.text_frame.paragraphs[0].font
    assert font.size == Pt(30) and font.bold
    assert str(font.color.rgb) == "00705A"
    assert value.text_frame.vertical_anchor == MSO_VERTICAL_ANCHOR.BOTTOM
    html = render_html(project)
    assert "left:52%" in html and "color:#00705A" in html and "&lt;seconds&gt;" in html
    assert presentation_warnings(project.config) == []


def test_steps_and_timeline_have_editable_labels_and_rules_from_profile(tmp_path):
    project = loaded(
        tmp_path,
        {
            "type": "steps",
            "title": "Plan",
            "items": [
                {"title": "Collect", "detail": "Survey"},
                {"title": "Review"},
            ],
        },
        {
            "type": "timeline",
            "items": [
                {"label": "Q1", "title": "Pilot"},
                {"label": "Q3", "title": "Release"},
            ],
        },
        style_profile={
            "kind": "presentation_style",
            "accent_color": "#AA5522",
            "styles": {"step_title": {"font_size_pt": 17}},
        },
    )
    steps, timeline = build(project).slides
    assert shape(steps, "01").left == shape(steps, "Collect").left
    assert shape(steps, "02").left > shape(steps, "01").left
    assert shape(steps, "Survey").top > shape(steps, "Collect").top
    assert shape(timeline, "Q1").top < shape(timeline, "Pilot").top
    assert shape(timeline, "Release").text_frame.paragraphs[0].font.size == Pt(17)
    assert str(shape(steps, "01").text_frame.paragraphs[0].font.color.rgb) == "AA5522"
    assert (
        len(
            [
                s
                for s in timeline.shapes
                if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and str(s.fill.fore_color.rgb) == "AA5522"
            ]
        )
        == 2
    )
    assert all(value in render_html(project) for value in ("Q3", "Survey", "#AA5522"))


def test_quotes_and_nested_components_share_styles_and_stay_inside_their_slots(tmp_path):
    project = loaded(
        tmp_path,
        {
            "type": "quote",
            "text": "Less <more>",
            "attribution": "A & B",
        },
        {
            "type": "composition",
            "components": [
                {"type": "metric", "slot": "left", "value": "100", "label": "Count"},
                {"type": "quote", "slot": "right", "text": "Second"},
            ],
        },
        {
            "type": "composition",
            "layout": "single",
            "components": [
                {"type": "step", "slot": "content", "label": "B", "title": "Stage two"},
            ],
        },
        style_profile={"kind": "presentation_style", "styles": {"quote": {"font_size_pt": 27}}},
    )
    first, second, third = build(project).slides
    assert shape(first, "Less <more>").top < shape(first, "A & B").top
    assert shape(second, "100").left + shape(second, "100").width < shape(second, "Second").left
    assert shape(second, "Second").text_frame.paragraphs[0].font.size == Pt(27)
    assert shape(third, "B").top < shape(third, "Stage two").top
    assert "Less &lt;more&gt;" in render_html(project) and "A &amp; B" in render_html(project)
    assert not presentation_warnings(project.config)


def test_gallery_and_multi_chart_panels_fit_media_and_preserve_editability(tmp_path):
    Image.new("RGB", (240, 80)).save(tmp_path / "wide.png")
    project = loaded(
        tmp_path,
        {
            "type": "gallery",
            "title": "Samples",
            "columns": 1,
            "items": [{"ref": "sample"}, {"ref": "sample", "caption": "Repeat"}],
        },
        {
            "type": "charts",
            "title": "Figures",
            "items": [{"ref": "before", "caption": "Measured"}, {"ref": "after"}],
        },
        resources={
            "figures": [
                {"id": "sample", "type": "image", "path": "wide.png", "caption": "Wide"},
                {"id": "before", "type": "line", "labels": ["A", "B"], "values": [4, 3]},
                {"id": "after", "type": "bar", "title": "After", "labels": ["A", "B"], "values": [2, 1]},
            ]
        },
    )
    gallery, charts = build(project).slides
    pictures = [s for s in gallery.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(pictures) == 2
    assert pictures[0].width == pytest.approx(3 * pictures[0].height, abs=2)
    assert pictures[0].top < shape(gallery, "Wide").top < pictures[1].top < shape(gallery, "Repeat").top
    first, second = [s for s in charts.shapes if s.has_chart]
    assert list(first.chart.series[0].values) == [4, 3]
    assert list(second.chart.series[0].values) == [2, 1]
    assert first.left + first.width < second.left
    assert shape(charts, "Measured").top > first.top
    assert shape(charts, "After").left == second.left
    assert "Repeat" in render_html(project)


@pytest.mark.parametrize(
    ("slide", "error"),
    [
        ({"type": "metrics", "items": [{"value": "1"}]}, "label"),
        ({"type": "steps", "items": [{"title": "Test", "unknown": 42}]}, "extra_forbidden"),
        ({"type": "timeline", "items": [{"title": "No date"}]}, "label"),
        ({"type": "quote", "text": ""}, "string_too_short"),
        ({"type": "gallery", "items": [{"ref": "missing"}]}, "unknown figure"),
        ({"type": "gallery", "items": [{"ref": "photo"}], "columns": 0}, "greater_than_equal"),
        ({"type": "charts", "items": [{"ref": "heat"}]}, "native chart"),
        ({"type": "charts", "items": [{"ref": "photo", "native": False}]}, "chart resource"),
    ],
)
def test_bad_preset_fails_at_project_validation(slide, error):
    with pytest.raises(ValidationError, match=error):
        PresentationConfig.model_validate(
            deck(
                slide,
                resources={
                    "figures": [
                        {"type": "image", "id": "photo", "path": "image.png"},
                        {"type": "heatmap", "id": "heat", "columns": ["C"], "rows": ["R"], "values": [[4]]},
                    ]
                },
            )
        )


def test_grid_gaps_cannot_hide_items(tmp_path):
    with pytest.raises(ValueError, match="grid gaps"):
        loaded(
            tmp_path,
            {"type": "metrics", "items": [{"value": "1", "label": "Test"}] * 3},
            style_profile={"kind": "presentation_style", "layout": {"presets": {"gap_x": 0.5}}},
        )


def test_optional_static_chart_panel_accepts_matplotlib_only_resource(tmp_path):
    project = loaded(
        tmp_path,
        {"type": "charts", "items": [{"ref": "hist", "native": False}]},
        resources={"figures": [{"type": "histogram", "id": "hist", "values": [1, 2, 3]}]},
    )
    assert next(iter(build(project).slides[0].shapes)).shape_type == MSO_SHAPE_TYPE.PICTURE


def test_step_rule_does_not_inherit_master_shadow(tmp_path):
    project = loaded(tmp_path, {"type": "steps", "items": [{"title": "Check"}]})
    steps = build(project).slides[0]
    rule = next(s for s in steps.shapes if s.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE)
    assert not rule.element.xpath("p:style/a:effectRef[@idx!='0']")


def test_native_chart_labels_do_not_cover_line(tmp_path):
    from pptx.enum.chart import XL_DATA_LABEL_POSITION

    project = loaded(
        tmp_path,
        {"type": "chart", "ref": "plot"},
        resources={
            "figures": [
                {"type": "line", "id": "plot", "labels": ["A", "B"], "values": [4, 5]},
            ]
        },
    )
    line = build(project).slides[0]
    plot = next(s for s in line.shapes if s.has_chart).chart.plots[0]
    assert plot.data_labels.position == XL_DATA_LABEL_POSITION.ABOVE


def test_metric_accepts_finite_json_numbers_without_forcing_a_string_in_the_source(tmp_path):
    project = loaded(tmp_path, {"type": "metrics", "items": [{"value": -12.5, "label": "Change"}]})
    assert shape(build(project).slides[0], "-12.5").has_text_frame
    assert "-12.5" in render_html(project)
    for invalid in [True, float("inf"), float("nan")]:
        with pytest.raises(ValidationError):
            PresentationConfig.model_validate(
                deck({"type": "metrics", "items": [{"value": invalid, "label": "Change"}]})
            )
