"""New chart contracts are shared by both Office backends and standalone exports."""

import json

import pytest
from PIL import Image
from pydantic import TypeAdapter, ValidationError

from docgen.config.resources import FigureResource
from docgen.diagrams import DiagramRegistry

SAMPLES = {
    "line": {"labels": ["A", "B"], "values": [2, 4]},
    "donut": {"labels": ["A", "B"], "values": [2, 4]},
    "grouped_bar": {"labels": ["A", "B"], "series": {"One": [1, 2], "Two": [-2, 3]}},
    "stacked_bar": {"labels": ["A", "B"], "series": {"One": [1, 2], "Two": [-2, 3]}},
    "scatter": {"x": [1, 2], "y": [-1, 4]},
    "histogram": {"values": [0, 0, 2, 4], "bins": 3},
    "boxplot": {"series": {"Left": [0, 1, 2], "Right": [2, 5, 6, 8]}},
    "heatmap": {"columns": ["A", "B"], "rows": ["c", "d"], "values": [[1, 3], [2, 4]]},
    "gantt": {"labels": ["Plan", "Build"], "starts": [0, 2], "durations": [2, 1]},
}


@pytest.mark.parametrize("kind", list(SAMPLES))
def test_chart_creates_real_png_and_svg(tmp_path, kind):
    item = TypeAdapter(FigureResource).validate_python(
        {
            "id": "../chart",
            "type": kind,
            "title": "Chart",
            "options": {"figsize": [4, 3], "dpi": 72},
            **SAMPLES[kind],
        }
    )
    path = DiagramRegistry.render(item, tmp_path)
    assert path.parent == tmp_path
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.convert("L").getextrema()[0] < 100
    svg = DiagramRegistry.export(item, tmp_path / "exports" / f"{kind}.svg")
    assert svg.parent == tmp_path / "exports"
    text = svg.read_text(encoding="utf-8")
    assert "<svg" in text and "Chart" in text


@pytest.mark.parametrize(
    ("kind", "override"),
    [
        ("line", {"values": [1]}),
        ("grouped_bar", {"series": {"A": [1, 2], "B": [0]}}),
        ("stacked_bar", {"colors": ["red"]}),
        ("boxplot", {"series": {"a": []}}),
        ("heatmap", {"values": [[1, 2]]}),
        ("histogram", {"bins": 0}),
        ("scatter", {"x": [0]}),
        ("gantt", {"durations": [-1, 1]}),
        ("donut", {"values": [0, 0]}),
        ("line", {"options": {"palette": ["invalid-color"]}}),
        ("line", {"options": {"foreground_color": "invalid-color"}}),
        ("line", {"options": {"figsize": [float("inf"), 1]}}),
    ],
)
def test_bad_charts_fail_before_render(kind, override):
    with pytest.raises(ValidationError):
        TypeAdapter(FigureResource).validate_python({"id": "test", "type": kind, **SAMPLES[kind], **override})


def test_color_profile_override_and_monochrome_change_real_pixels(tmp_path):
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data

    profile = DataConfig(
        chart_style={
            "palette": ["#008800"],
            "foreground_color": "#a2136e",
            "dpi": 72,
            "figsize": [3, 2],
        }
    )
    resources, _ = resolve_data(
        profile,
        {
            "figures": [
                {"id": "green", "type": "bar", **SAMPLES["line"]},
                {"id": "blue", "type": "bar", "options": {"palette": ["#0000ff"]}, **SAMPLES["line"]},
                {"id": "gray", "type": "bar", "options": {"monochrome": True}, **SAMPLES["line"]},
            ]
        },
        tmp_path,
    )
    for raw, color in zip(resources["figures"], [(0, 136, 0), (0, 0, 255), None]):
        resource = TypeAdapter(FigureResource).validate_python(raw)
        image = DiagramRegistry.export(resource, tmp_path / f"{resource.id}.png")
        with Image.open(image) as rendered:
            assert rendered.width < 300
            pixels = rendered.convert("RGB")
            colors = {value: count for count, value in pixels.getcolors(pixels.width * pixels.height)}
            if color:
                assert colors[color] > 100
                assert (162, 19, 110) in colors
            else:
                assert all(r == g == b for r, g, b in colors)


def test_wrong_export_format_preserves_existing_file(tmp_path):
    item = TypeAdapter(FigureResource).validate_python({"id": "x", "type": "bar", **SAMPLES["line"]})
    target = tmp_path / "result.pdf"
    target.write_bytes(b"untouched")
    with pytest.raises(ValueError, match="png"):
        DiagramRegistry.export(item, target)
    assert target.read_bytes() == b"untouched"


@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_office_build_embeds_chart_from_dataset(tmp_path, kind):
    from docx import Document
    from pptx import Presentation

    from docgen.cli import main

    source = tmp_path / f"{kind}.json"
    figure = {"type": "figure", "ref": "chart"}
    body = (
        {"sections": [{"type": "content", "content": [figure]}]}
        if kind == "document"
        else {"title": "Review", "slides": [figure]}
    )
    source.write_text(
        json.dumps(
            {
                "kind": kind,
                "datasets": {"samples": {"columns": ["id", "amount"], "rows": [["A", 2], ["B", 3]]}},
                "resources": {
                    "figures": [
                        {
                            "type": "line",
                            "id": "chart",
                            "dataset": "samples",
                            "labels": "id",
                            "values": "amount",
                        }
                    ]
                },
                **body,
            }
        )
    )
    assert main(["build", str(source)]) == 0
    if kind == "document":
        assert len(Document(tmp_path / "document.docx").inline_shapes) == 1
    else:
        presentation = Presentation(tmp_path / "presentation.pptx")
        assert any(hasattr(shape, "image") for shape in presentation.slides[0].shapes)


def test_axis_number_labels_color_alpha_and_legend_are_exported(tmp_path):
    item = TypeAdapter(FigureResource).validate_python(
        {
            "id": "m",
            "type": "grouped_bar",
            "labels": ["A", "B"],
            "series": {"South": [1.25, 2.25], "North": [3.25, 4.25]},
            "options": {
                "figsize": [5, 3],
                "dpi": 72,
                "value_decimals": 2,
                "value_suffix": " ms",
                "legend": "off",
                "ylim": [-1, 5],
                "transparent": True,
            },
        }
    )
    svg = DiagramRegistry.export(item, tmp_path / "chart.svg").read_text()
    assert "1.25 ms" in svg and "4.25 ms" in svg
    assert "North" not in svg and "South" not in svg
    with Image.open(DiagramRegistry.render(item, tmp_path)) as img:
        assert img.convert("RGBA").getpixel((0, 0))[3] == 0


@pytest.mark.parametrize(
    "opts",
    [
        {"ylim": [4, 4]},
        {"xlim": [5, 0]},
        {"xlim": [2, float("inf")]},
        {"value_decimals": -1},
        {"value_decimals": 500},
    ],
)
def test_bad_axes_rejected(opts):
    with pytest.raises(ValidationError):
        TypeAdapter(FigureResource).validate_python(
            {
                "id": "m",
                "type": "line",
                "options": opts,
                **SAMPLES["line"],
            }
        )


@pytest.mark.parametrize(
    ("purpose", "expected"),
    [
        ("comparison", "grouped_bar"),
        ("trend", "line"),
        ("distribution", "histogram"),
        ("relationship", "scatter"),
        ("composition", "pie"),
    ],
)
def test_auto_chart_selects_valid_representation(tmp_path, purpose, expected):
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data

    config = DataConfig(datasets={"s": {"columns": ["x", "y", "z"], "rows": [[1, 1, 4], [2, 2, 5]]}})
    charts, _ = resolve_data(
        config,
        {
            "figures": [
                {"id": "auto", "type": "auto", "purpose": purpose, "dataset": "s"},
            ]
        },
        tmp_path,
    )
    assert charts["figures"][0]["type"] == expected


def test_dataset_mapping_for_matrix_histogram_and_time_axis(tmp_path):
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data

    config = DataConfig(datasets={"s": {"columns": ["task", "x", "y"], "rows": [["A", 0, 4], ["B", 2, 5]]}})
    charts, _ = resolve_data(
        config,
        {
            "figures": [
                {"id": "matrix", "type": "heatmap", "rows": "task", "columns": ["x", "y"], "dataset": "s"},
                {
                    "id": "when",
                    "type": "gantt",
                    "labels": "task",
                    "starts": "x",
                    "durations": "y",
                    "dataset": "s",
                },
                {"id": "hist", "type": "histogram", "dataset": "s", "values": "x"},
            ]
        },
        tmp_path,
    )
    heatmap, gantt, histogram = charts["figures"]
    assert heatmap["rows"] == ["A", "B"]
    assert heatmap["values"] == [[0, 4], [2, 5]]
    assert gantt["starts"] == [0, 2] and gantt["durations"] == [4, 5]
    assert histogram["values"] == [0, 2]


@pytest.mark.parametrize("prop", ["minimum_padding", "bounds_margin"])
def test_structure_limits_reject_nonfinite_geometry(prop):
    with pytest.raises(ValidationError):
        TypeAdapter(FigureResource).validate_python(
            {
                "id": "s",
                "type": "structure",
                "nodes": [{"id": "a", "label": "A", "x": 0.5, "y": 0.5}],
                "options": {prop: float("inf")},
            }
        )


def test_pareto_curve_and_labels_use_chart_style(tmp_path):
    resource = TypeAdapter(FigureResource).validate_python(
        {
            "id": "p",
            "type": "pareto",
            **SAMPLES["line"],
            "options": {
                "palette": ["#675FB2", "#EB8D73"],
                "foreground_color": "#DDEEFF",
                "background_color": "#19242D",
            },
        }
    )
    svg = DiagramRegistry.export(resource, tmp_path / "pareto.svg").read_text().lower()
    assert all(color in svg for color in ("#675fb2", "#eb8d73", "#ddeeff", "#19242d"))
