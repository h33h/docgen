"""TDD tests for Charts 2.0, native area/combo charts, and vector SVG in Office."""

from __future__ import annotations

import json
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from docx import Document
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from pydantic import ValidationError

from docgen.chart_preview import chart_details
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.native_charts import NATIVE_CHARTS
from docgen.config.resources import (
    ComboFigure,
    HorizontalBarFigure,
    LineFigure,
    MultiSeriesFigure,
    ScatterFigure,
)
from docgen.config.schema import describe, schema
from docgen.diagrams import DiagramRegistry
from docgen.document import DocumentGenerator
from docgen.export import render_html
from docgen.presentation import PresentationGenerator

ASVG_NS = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
SIMPLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">
  <rect x="10" y="10" width="180" height="80" fill="#1B587C" stroke="#0B2D48" stroke-width="2"/>
  <circle cx="100" cy="50" r="24" fill="#E0F2FE"/>
</svg>"""


def test_chart_options_log_scales_rotation_annotations_and_bands(tmp_path):
    line = LineFigure.model_validate(
        {
            "id": "ci",
            "type": "line",
            "labels": ["Step 1", "Step 2", "Step 3", "Step 4"],
            "values": [10.0, 25.0, 60.0, 140.0],
            "options": {
                "yscale": "log",
                "ylim": [5.0, 200.0],
                "xtick_rotation": 35,
                "annotations": [
                    {"x": "Step 3", "y": 60.0, "text": "Inflection"},
                    {"x": 3, "y": 140.0, "text": "Peak", "dx": -15, "dy": -12},
                ],
                "bands": [{"lower": [8.0, 20.0, 48.0, 110.0], "upper": [12.0, 30.0, 75.0, 175.0], "label": "95% CI"}],
            },
        }
    )
    png = DiagramRegistry.export(line, tmp_path / "line_ci.png")
    svg = DiagramRegistry.export(line, tmp_path / "line_ci.svg")
    assert png.stat().st_size > 200
    assert "Inflection" in svg.read_text(encoding="utf-8")

    ml = MultiSeriesFigure.model_validate(
        {
            "id": "ml_ci",
            "type": "multi_line",
            "labels": ["T1", "T2", "T3"],
            "series": {"A": [10, 20, 30], "B": [15, 18, 25]},
            "options": {
                "bands": {
                    "A": {"lower": [8, 17, 26], "upper": [12, 23, 34], "label": "A CI"},
                },
            },
        }
    )
    assert DiagramRegistry.export(ml, tmp_path / "ml_ci.png").stat().st_size > 200

    scatter = ScatterFigure.model_validate(
        {
            "id": "sc_log",
            "type": "scatter",
            "x": [1, 10, 100],
            "y": [2, 20, 200],
            "options": {
                "xscale": "log",
                "yscale": "log",
                "xlim": [0.5, 200],
                "ylim": [1, 500],
                "annotations": [{"x": 10, "y": 20, "text": "Midpoint"}],
            },
        }
    )
    assert DiagramRegistry.export(scatter, tmp_path / "sc_log.svg").stat().st_size > 200


def test_chart_options_validation_errors():
    # Non-positive values with log scale
    with pytest.raises(ValidationError, match="log|positive"):
        LineFigure.model_validate(
            {"id": "l", "type": "line", "labels": ["A", "B"], "values": [0, 10], "options": {"yscale": "log"}}
        )
    # Log X on categorical axis
    with pytest.raises(ValidationError, match="xscale|log"):
        LineFigure.model_validate(
            {"id": "l", "type": "line", "labels": ["A", "B"], "values": [1, 10], "options": {"xscale": "log"}}
        )
    # Non-positive limits on log scale
    with pytest.raises(ValidationError, match="log|positive"):
        ScatterFigure.model_validate(
            {"id": "s", "type": "scatter", "x": [1, 10], "y": [1, 10], "options": {"xscale": "log", "xlim": [0, 20]}}
        )
    # Out-of-range rotation
    with pytest.raises(ValidationError):
        LineFigure.model_validate(
            {"id": "l", "type": "line", "labels": ["A"], "values": [1], "options": {"xtick_rotation": 120}}
        )
    # Band lower > upper
    with pytest.raises(ValidationError, match="lower|upper"):
        LineFigure.model_validate(
            {
                "id": "l",
                "type": "line",
                "labels": ["A", "B"],
                "values": [5, 6],
                "options": {"bands": [{"lower": [6, 5], "upper": [5, 7]}]},
            }
        )
    # Unknown category annotation label
    with pytest.raises(ValidationError, match="annotation"):
        LineFigure.model_validate(
            {
                "id": "l",
                "type": "line",
                "labels": ["A", "B"],
                "values": [5, 6],
                "options": {"annotations": [{"x": "Missing", "y": 5, "text": "Oops"}]},
            }
        )


def test_error_bars_for_horizontal_bar_and_combo(tmp_path):
    hbar = HorizontalBarFigure.model_validate(
        {
            "id": "hb",
            "type": "horizontal_bar",
            "labels": ["X", "Y"],
            "values": [10, 20],
            "options": {"error_bars": [1.0, 2.0]},
        }
    )
    assert DiagramRegistry.export(hbar, tmp_path / "hb.png").stat().st_size > 200

    combo = ComboFigure.model_validate(
        {
            "id": "cb",
            "type": "combo",
            "labels": ["Q1", "Q2", "Q3"],
            "bars": [100, 140, 180],
            "line": [2.5, 2.0, 1.5],
            "bar_label": "Volume",
            "line_label": "Rate",
            "options": {
                "secondary_ylabel": "Rate %",
                "error_bars": {"Volume": [5, 8, 6], "Rate": [0.2, 0.15, 0.1]},
            },
        }
    )
    assert DiagramRegistry.export(combo, tmp_path / "cb.png").stat().st_size > 200

    with pytest.raises(ValidationError, match="error_bars"):
        HorizontalBarFigure.model_validate(
            {"id": "hb", "type": "horizontal_bar", "labels": ["X", "Y"], "values": [10, 20], "options": {"error_bars": [1.0]}}
        )
    with pytest.raises(ValidationError, match="error_bars"):
        ComboFigure.model_validate(
            {
                "id": "cb",
                "type": "combo",
                "labels": ["Q1", "Q2"],
                "bars": [10, 20],
                "line": [1, 2],
                "options": {"error_bars": {"Unknown": [1, 1]}},
            }
        )


def test_new_chart_types_radar_stacked_and_multi_scatter(tmp_path):
    (tmp_path / "radar.csv").write_text("axis,model_a,model_b\nSpeed,8,6\nAccuracy,9,8\nMemory,7,9\nCost,6,8\n")
    (tmp_path / "scatter.csv").write_text("grp,x,y\nA,1,2.1\nA,2,4.0\nA,3,6.2\nB,1,3.0\nB,2,4.8\nB,3,6.9\n")
    source = tmp_path / "charts.json"
    source.write_text(
        json.dumps(
            {
                "kind": "charts",
                "output": "out",
                "datasets": {
                    "r": {"path": "radar.csv"},
                    "sc": {"path": "scatter.csv"},
                },
                "resources": {
                    "figures": [
                        {
                            "id": "rad_multi",
                            "type": "radar",
                            "dataset": "r",
                            "labels": "axis",
                            "series": {"Model A": "model_a", "Model B": "model_b"},
                            "title": "Radar comparison",
                        },
                        {
                            "id": "rad_single",
                            "type": "radar",
                            "labels": ["Speed", "Accuracy", "Cost"],
                            "values": [8, 9, 7],
                        },
                        {
                            "id": "shb",
                            "type": "stacked_horizontal_bar",
                            "dataset": "r",
                            "labels": "axis",
                            "series": {"Model A": "model_a", "Model B": "model_b"},
                            "options": {"grid": True},
                        },
                        {
                            "id": "sb100",
                            "type": "stacked_bar_100",
                            "dataset": "r",
                            "labels": "axis",
                            "series": {"Model A": "model_a", "Model B": "model_b"},
                        },
                        {
                            "id": "ms_group",
                            "type": "multi_scatter",
                            "dataset": "sc",
                            "x": "x",
                            "y": "y",
                            "group": "grp",
                            "trendline": True,
                            "title": "Regression",
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    assert main(["charts", "export", str(source), "--format", "png"]) == 0
    assert main(["charts", "export", str(source), "--format", "svg"]) == 0
    for idx in range(1, 6):
        assert (tmp_path / f"out/chart-00{idx}.png").stat().st_size > 200
        assert (tmp_path / f"out/chart-00{idx}.svg").stat().st_size > 200

    # Schema and describe support
    for name in ("radar", "stacked_horizontal_bar", "stacked_bar_100", "multi_scatter"):
        info = describe("chart", name)
        assert info
        assert name in DiagramRegistry.types()
    chart_schema = schema("chart")
    assert "radar" in chart_schema["discriminator"]["mapping"]
    assert "multi_scatter" in chart_schema["discriminator"]["mapping"]

    # Validation checks for new charts
    with pytest.raises(ValidationError):
        MultiSeriesFigure.model_validate(
            {"id": "bad100", "type": "stacked_bar_100", "labels": ["A"], "series": {"S": [-1]}}
        )
    with pytest.raises(ValidationError):
        MultiSeriesFigure.model_validate(
            {"id": "zero100", "type": "stacked_bar_100", "labels": ["A"], "series": {"S1": [0], "S2": [0]}}
        )


def test_native_area_and_combo_charts_in_docx_and_pptx(tmp_path):
    assert "area" in NATIVE_CHARTS
    assert "combo" in NATIVE_CHARTS

    figures = [
        {"id": "area1", "type": "area", "title": "Growth", "labels": ["Q1", "Q2", "Q3"], "values": [10, 25, 40]},
        {
            "id": "combo1",
            "type": "combo",
            "title": "Volume vs Rate",
            "labels": ["Q1", "Q2", "Q3"],
            "bars": [100, 150, 200],
            "line": [4.2, 3.1, 2.4],
            "bar_label": "Volume",
            "line_label": "Defect %",
            "options": {"ylabel": "Units", "secondary_ylabel": "Defect %", "secondary_ylim": [0, 6]},
        },
        {
            "id": "combo_single",
            "type": "combo",
            "labels": ["Q1", "Q2"],
            "bars": [10, 20],
            "line": [12, 18],
        },
    ]

    # DOCX native charts
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": figures},
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "area1", "native": True},
                            {"type": "figure", "ref": "combo1", "native": True},
                            {"type": "figure", "ref": "combo_single", "native": True},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    docx_out = DocumentGenerator(load_project(doc_path)).generate()
    with ZipFile(docx_out) as archive:
        assert not any(name.startswith("word/media/") for name in archive.namelist())
        c1 = ElementTree.fromstring(archive.read("word/charts/chart1.xml"))
        assert c1.find(".//{*}areaChart") is not None
        c2 = ElementTree.fromstring(archive.read("word/charts/chart2.xml"))
        assert c2.find(".//{*}barChart") is not None
        assert c2.find(".//{*}lineChart") is not None
        val_axes = c2.findall(".//{*}valAx")
        assert len(val_axes) == 2
        assert any(ax.find("{*}axPos") is not None and ax.find("{*}axPos").get("val") == "r" for ax in val_axes)
        c3 = ElementTree.fromstring(archive.read("word/charts/chart3.xml"))
        assert c3.find(".//{*}barChart") is not None
        assert c3.find(".//{*}lineChart") is not None
        assert len(c3.findall(".//{*}valAx")) == 1

    # PPTX native charts
    deck_path = tmp_path / "deck.json"
    deck_path.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Native Charts",
                "resources": {"figures": figures},
                "slides": [
                    {"type": "chart", "title": "Area", "ref": "area1"},
                    {"type": "chart", "title": "Combo Secondary", "ref": "combo1"},
                    {"type": "chart", "title": "Combo Single", "ref": "combo_single"},
                ],
            }
        ),
        encoding="utf-8",
    )
    pptx_out = PresentationGenerator(load_project(deck_path)).generate()
    deck = Presentation(pptx_out)
    assert len(deck.slides) == 3
    area_shape = next(s for s in deck.slides[0].shapes if s.has_chart)
    assert area_shape.chart.chart_type == XL_CHART_TYPE.AREA
    with ZipFile(pptx_out) as archive:
        p2 = ElementTree.fromstring(archive.read("ppt/charts/chart2.xml"))
        assert p2.find(".//{*}barChart") is not None
        assert p2.find(".//{*}lineChart") is not None
        val_axes = p2.findall(".//{*}valAx")
        assert len(val_axes) == 2
        assert any(ax.find("{*}axPos") is not None and ax.find("{*}axPos").get("val") == "r" for ax in val_axes)
        p3 = ElementTree.fromstring(archive.read("ppt/charts/chart3.xml"))
        assert p3.find(".//{*}barChart") is not None
        assert p3.find(".//{*}lineChart") is not None
        assert len(p3.findall(".//{*}valAx")) == 1


@pytest.mark.parametrize(
    "bad_svg",
    [
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10" onclick="alert(1)"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"><rect width="10" height="10"/></a></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image xlink:href="data:image/svg+xml;base64,PHN2Zz4="/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image xlink:href="https://evil.example/x.png"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject width="10" height="10"><div>x</div></foreignObject></svg>',
        '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg"><text>&xxe;</text></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(http://evil.example/a)"/></svg>',
        '<html><body>not svg</body></html>',
    ],
)
def test_svg_sanitizer_rejects_unsafe_inputs(bad_svg):
    from docgen.config.svg import sanitize_svg

    with pytest.raises(ValueError):
        sanitize_svg(bad_svg)


def test_svg_image_figure_and_vector_charts_in_docx_pptx_and_html(tmp_path):
    (tmp_path / "diagram.svg").write_text(SIMPLE_SVG, encoding="utf-8")
    figures = [
        {"id": "vec_img", "type": "image", "path": "diagram.svg", "caption": "Vector Logo"},
        {"id": "vec_bar", "type": "bar", "labels": ["A", "B"], "values": [5, 9], "caption": "Vector Bar"},
    ]

    # DOCX with SVG image + vector chart
    doc_path = tmp_path / "doc.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": figures},
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "vec_img"},
                            {"type": "figure", "ref": "vec_bar", "vector": True},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded_doc = load_project(doc_path)
    docx_out = DocumentGenerator(loaded_doc).generate()
    doc = Document(docx_out)
    assert len(doc.inline_shapes) == 2
    with ZipFile(docx_out) as archive:
        names = archive.namelist()
        svg_media = [n for n in names if n.startswith("word/media/") and n.endswith(".svg")]
        png_media = [n for n in names if n.startswith("word/media/") and n.endswith(".png")]
        assert len(svg_media) == 2
        assert len(png_media) == 2
        doc_xml = ElementTree.fromstring(archive.read("word/document.xml"))
        svg_blips = doc_xml.findall(f".//{{{ASVG_NS}}}svgBlip")
        assert len(svg_blips) == 2
        assert "image/svg+xml" in archive.read("[Content_Types].xml").decode("utf-8")

    # HTML preview embeds SVG data URI
    doc_html = render_html(loaded_doc)
    assert "data:image/svg+xml;base64," in doc_html

    # PPTX with SVG image + vector chart
    deck_path = tmp_path / "deck.json"
    deck_path.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Vector Deck",
                "resources": {"figures": figures},
                "slides": [
                    {"type": "figure", "title": "SVG Image", "ref": "vec_img"},
                    {"type": "figure", "title": "SVG Chart", "ref": "vec_bar", "vector": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded_deck = load_project(deck_path)
    pptx_out = PresentationGenerator(loaded_deck).generate()
    deck = Presentation(pptx_out)
    assert len(deck.slides) == 2
    with ZipFile(pptx_out) as archive:
        names = archive.namelist()
        svg_media = [n for n in names if n.startswith("ppt/media/") and n.endswith(".svg")]
        png_media = [n for n in names if n.startswith("ppt/media/") and n.endswith(".png")]
        assert len(svg_media) == 2
        assert len(png_media) == 2
        slide1_xml = ElementTree.fromstring(archive.read("ppt/slides/slide1.xml"))
        slide2_xml = ElementTree.fromstring(archive.read("ppt/slides/slide2.xml"))
        assert len(slide1_xml.findall(f".//{{{ASVG_NS}}}svgBlip")) == 1
        assert len(slide2_xml.findall(f".//{{{ASVG_NS}}}svgBlip")) == 1
        assert "image/svg+xml" in archive.read("[Content_Types].xml").decode("utf-8")

    deck_html = render_html(loaded_deck)
    assert "data:image/svg+xml;base64," in deck_html


def test_malicious_svg_and_native_vector_conflict_rejected(tmp_path):
    (tmp_path / "evil.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8"
    )
    bad_doc = tmp_path / "bad.json"
    bad_doc.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "e", "type": "image", "path": "evil.svg"}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "e"}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="SVG|script"):
        load_project(bad_doc)

    # native + vector conflict on FigureBlock
    conflict_doc = tmp_path / "conflict.json"
    conflict_doc.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "b", "type": "bar", "labels": ["A"], "values": [1]}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "b", "native": True, "vector": True}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="native|vector"):
        load_project(conflict_doc)

    # native + vector conflict on ChartPanel
    from docgen.config.presentation import ChartPanel

    with pytest.raises(ValidationError, match="native|vector"):
        ChartPanel.model_validate({"ref": "b", "native": True, "vector": True})


def test_chart_details_and_global_chart_style_vector_and_strict_rasterizer(tmp_path, monkeypatch):
    from docgen.config import svg as svg_mod
    from docgen.config.resources import MultiScatterFigure, RadarFigure

    rad = RadarFigure.model_validate({"id": "r", "type": "radar", "labels": ["A", "B", "C"], "values": [1, 2, 3]})
    ms = MultiScatterFigure.model_validate(
        {"id": "ms", "type": "multi_scatter", "series": {"S1": {"x": [1, 2], "y": [3, 4]}}}
    )
    assert "Критерий" in chart_details(rad)
    assert "S1" in chart_details(ms)

    # Global chart_style.vector embeds SVG in DOCX and HTML without per-block vector flag
    doc_path = tmp_path / "vec_global.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "chart_style": {"vector": True},
                "resources": {"figures": [{"id": "b", "type": "bar", "labels": ["A", "B"], "values": [3, 7]}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "b"}]}],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(doc_path)
    docx_out = DocumentGenerator(loaded).generate()
    with ZipFile(docx_out) as archive:
        assert any(name.endswith(".svg") for name in archive.namelist())
    assert "data:image/svg+xml;base64," in render_html(loaded)

    # Strict rasterizer raises explicit diagnostic when no external tool is available
    monkeypatch.setattr(svg_mod, "svg_rasterizer", lambda: None)
    with pytest.raises(ValueError, match="SVG rasterizer required"):
        svg_mod.rasterize_svg_to_png(SIMPLE_SVG.encode("utf-8"), tmp_path / "out.png", strict=True)
