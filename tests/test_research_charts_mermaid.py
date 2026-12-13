"""Tests for multi_line, combo, reference_lines, error_bars, and offline Mermaid sequence/ER diagrams."""

from __future__ import annotations

import json
from zipfile import ZipFile

import pytest
from matplotlib.figure import Figure
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE

from docgen.chart_preview import chart_details
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.resources import BarFigure, ComboFigure, MultiSeriesFigure
from docgen.config.schema import describe
from docgen.diagrams import DiagramRegistry
from docgen.document import DocumentGenerator
from docgen.presentation import PresentationGenerator


def test_multi_line_matplotlib_and_native_docx_and_pptx(tmp_path):
    chart = {
        "id": "trends",
        "type": "multi_line",
        "title": "Latency by Engine",
        "labels": ["v1", "v2", "v3"],
        "series": {"Engine A": [12.5, 9.8, 7.1], "Engine B": [15.0, 11.2, 8.9]},
        "colors": ["#1f77b4", "#d62728"],
        "options": {
            "ylabel": "ms",
            "grid": True,
            "legend": "upper right",
            "reference_lines": [{"axis": "y", "value": 10.0, "label": "SLA", "style": "dashed"}],
            "error_bars": {"Engine A": [0.5, 0.4, 0.3], "Engine B": [0.7, 0.6, 0.5]},
        },
    }
    doc_path = tmp_path / "document.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [chart]},
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "trends"},
                            {"type": "figure", "ref": "trends", "native": True},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded_doc = load_project(doc_path)
    docx_out = DocumentGenerator(loaded_doc).generate()
    with ZipFile(docx_out) as archive:
        chart_xml = archive.read("word/charts/chart1.xml").decode("utf-8")
    assert "lineChart" in chart_xml
    assert chart_xml.count("<c:ser>") == 2

    # Native PPTX chart slide
    deck_path = tmp_path / "presentation.json"
    deck_path.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Benchmarks",
                "resources": {"figures": [chart]},
                "slides": [{"type": "chart", "title": "Trends", "ref": "trends"}],
            }
        ),
        encoding="utf-8",
    )
    loaded_deck = load_project(deck_path)
    pptx_out = PresentationGenerator(loaded_deck).generate()
    deck = Presentation(pptx_out)
    chart_shapes = [s for s in deck.slides[0].shapes if s.has_chart]
    assert len(chart_shapes) == 1
    assert chart_shapes[0].chart.chart_type == XL_CHART_TYPE.LINE
    assert len(chart_shapes[0].chart.series) == 2

    # SVG export
    svg_path = DiagramRegistry.export(loaded_doc.config.resources.figures[0], tmp_path / "trends.svg")
    assert svg_path.read_text(encoding="utf-8").lstrip().startswith("<")
    assert "Engine A" in chart_details(loaded_doc.config.resources.figures[0])


def test_combo_chart_with_secondary_axis_and_dataset_binding(tmp_path):
    (tmp_path / "metrics.csv").write_text("quarter,requests,error_rate\nQ1,120,2.5\nQ2,180,1.8\nQ3,240,1.1\n")
    source = tmp_path / "charts.json"
    source.write_text(
        json.dumps(
            {
                "kind": "charts",
                "output": "out",
                "datasets": {"m": {"path": "metrics.csv"}},
                "resources": {
                    "figures": [
                        {
                            "id": "combo1",
                            "type": "combo",
                            "dataset": "m",
                            "labels": "quarter",
                            "bars": "requests",
                            "line": "error_rate",
                            "bar_label": "Requests",
                            "line_label": "Error %",
                            "options": {
                                "ylabel": "Requests",
                                "secondary_ylabel": "Error rate, %",
                                "secondary_ylim": [0, 5],
                                "grid": True,
                            },
                        },
                        {
                            "id": "ml_bound",
                            "type": "multi_line",
                            "dataset": "m",
                            "labels": "quarter",
                            "series": {"Req": "requests", "Err": "error_rate"},
                        },
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    assert main(["charts", "export", str(source), "--format", "svg"]) == 0
    svg1 = tmp_path / "out/chart-001.svg"
    svg2 = tmp_path / "out/chart-002.svg"
    assert svg1.is_file() and svg1.stat().st_size > 100
    assert svg2.is_file() and svg2.stat().st_size > 100
    assert "Error rate, %" in svg1.read_text(encoding="utf-8")


def test_reference_lines_and_error_bars_render_and_validate(tmp_path):
    bar = BarFigure.model_validate(
        {
            "id": "b",
            "type": "bar",
            "labels": ["A", "B", "C"],
            "values": [10, 20, 15],
            "options": {
                "error_bars": [1.5, 2.0, 1.0],
                "reference_lines": [
                    {"axis": "y", "value": 15, "label": "Target", "color": "#cc0000", "style": "dashed"},
                    {"axis": "x", "value": 1, "label": "Cut", "style": "dotted"},
                ],
            },
        }
    )
    png = DiagramRegistry.export(bar, tmp_path / "bar.png")
    assert png.stat().st_size > 100

    grouped = MultiSeriesFigure.model_validate(
        {
            "id": "g",
            "type": "grouped_bar",
            "labels": ["X", "Y"],
            "series": {"S1": [5, 8], "S2": [7, 6]},
            "options": {"error_bars": {"S1": [0.5, 0.8], "S2": [0.4, 0.6]}},
        }
    )
    assert DiagramRegistry.export(grouped, tmp_path / "grouped.png").stat().st_size > 100

    # Validation checks
    with pytest.raises(ValueError, match="error_bars"):
        BarFigure.model_validate(
            {"id": "b", "type": "bar", "labels": ["A", "B"], "values": [1, 2], "options": {"error_bars": [0.5]}}
        )
    with pytest.raises(ValueError):
        BarFigure.model_validate(
            {"id": "b", "type": "bar", "labels": ["A"], "values": [1], "options": {"error_bars": [-0.5]}}
        )
    with pytest.raises(ValueError, match="error_bars"):
        MultiSeriesFigure.model_validate(
            {
                "id": "g",
                "type": "grouped_bar",
                "labels": ["A"],
                "series": {"S1": [1]},
                "options": {"error_bars": {"Unknown": [0.1]}},
            }
        )
    with pytest.raises(ValueError, match="error_bars"):
        MultiSeriesFigure.model_validate(
            {
                "id": "s",
                "type": "stacked_bar",
                "labels": ["A"],
                "series": {"S1": [1]},
                "options": {"error_bars": {"S1": [0.1]}},
            }
        )
    with pytest.raises(ValueError, match="secondary_ylim"):
        ComboFigure.model_validate(
            {
                "id": "c",
                "type": "combo",
                "labels": ["A"],
                "bars": [1],
                "line": [2],
                "options": {"secondary_ylim": [5, 1]},
            }
        )


def test_offline_mermaid_sequence_and_er_diagrams_export_to_svg_and_docx(tmp_path):
    seq_src = """
sequenceDiagram
    actor U as User
    participant API as Gateway
    participant DB as Database
    U->>API: POST /orders
    Note right of API: Validate payload
    API->>API: Auth check
    API->>DB: INSERT order
    DB-->>API: order_id
    Note over U,API: Async notification
    API-->>U: 201 Created
"""
    er_src = """
erDiagram
    USER {
        int id PK
        string email UK
        string name "Full name"
    }
    ORDER {
        int id PK
        int user_id FK
        float total
    }
    ITEM {
        int id PK
        int order_id FK
    }
    USER ||--o{ ORDER : places
    ORDER ||..|{ ITEM : contains
"""
    (tmp_path / "er.mmd").write_text(er_src, encoding="utf-8")
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {
                    "figures": [
                        {"id": "seq", "type": "mermaid", "source": seq_src, "title": "Order Flow"},
                        {"id": "er", "type": "mermaid", "path": "er.mmd", "title": "Schema"},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "seq"},
                            {"type": "figure", "ref": "er"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    seq_fig, er_fig = loaded.config.resources.figures
    assert seq_fig.type == "sequence"
    assert er_fig.type == "er"
    assert (tmp_path / "er.mmd").resolve() in loaded.dependencies

    # Render PNG + SVG offline
    seq_svg = DiagramRegistry.export(seq_fig, tmp_path / "seq.svg")
    er_svg = DiagramRegistry.export(er_fig, tmp_path / "er.svg")
    assert "Gateway" in seq_svg.read_text(encoding="utf-8")
    assert "Validate payload" in seq_svg.read_text(encoding="utf-8")
    assert "ORDER" in er_svg.read_text(encoding="utf-8")
    assert "places" in er_svg.read_text(encoding="utf-8")

    # Build DOCX cleanly
    docx_out = DocumentGenerator(loaded).generate()
    assert docx_out.stat().st_size > 0

    # HTML preview data details
    assert "POST /orders" in chart_details(seq_fig)
    assert "places" in chart_details(er_fig)

    # Schema describe works for new chart types
    assert {"multi_line", "combo", "sequence", "er"} <= set(DiagramRegistry.types())
    assert "bars" in describe("chart", "combo")["properties"]


@pytest.mark.parametrize(
    "bad_mermaid",
    [
        "sequenceDiagram\n",
        "sequenceDiagram\n%%{init: bad}%%\nA->>B: Hi",
        "sequenceDiagram\nA->>B: <script>alert(1)</script>",
        "sequenceDiagram\ninvalid syntax here",
        "erDiagram\n",
        "erDiagram\nUSER {\n  int id PK",
        "erDiagram\nUSER ??--?? ORDER : bad",
        "erDiagram\nUSER ||--o{ ORDER : <script>",
    ],
)
def test_mermaid_sequence_and_er_reject_invalid_or_unsafe_syntax(tmp_path, bad_mermaid):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "m", "type": "mermaid", "source": bad_mermaid}]},
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "m"}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError):
        load_project(source)


def test_new_charts_export_svg_without_office_dependencies(tmp_path):
    import subprocess
    import sys

    (tmp_path / "charts.json").write_text(
        json.dumps(
            {
                "kind": "charts",
                "output": "svg_out",
                "resources": {
                    "figures": [
                        {
                            "id": "ml",
                            "type": "multi_line",
                            "labels": ["A", "B"],
                            "series": {"X": [1, 3], "Y": [2, 2.5]},
                            "options": {"monochrome": True, "error_bars": {"X": [0.2, 0.3]}},
                        },
                        {
                            "id": "cb",
                            "type": "combo",
                            "labels": ["A", "B"],
                            "bars": [10, 20],
                            "line": [0.4, 0.8],
                            "options": {"secondary_ylabel": "Rate"},
                        },
                        {
                            "id": "ln",
                            "type": "line",
                            "labels": ["A", "B"],
                            "values": [3, 5],
                            "options": {
                                "error_bars": [0.4, 0.5],
                                "reference_lines": [{"axis": "y", "value": 4, "label": "Mean"}],
                            },
                        },
                        {"id": "sq", "type": "mermaid", "source": "sequenceDiagram\nA->>B: Ping\nB-->>A: Pong"},
                        {"id": "er", "type": "mermaid", "source": "erDiagram\nNODE ||--o{ NODE : parent"},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    script = """
import sys
sys.modules.update({k: None for k in ('docx', 'pptx', 'docgen.document', 'docgen.presentation')})
from docgen.cli import main
sys.exit(main(['charts', 'export', sys.argv[1], '--format', 'svg']))
"""
    res = subprocess.run([sys.executable, "-c", script, str(tmp_path / "charts.json")], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    svgs = sorted((tmp_path / "svg_out").glob("*.svg"))
    assert len(svgs) == 5
    assert all(p.stat().st_size > 100 for p in svgs)

