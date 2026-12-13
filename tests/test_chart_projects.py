"""Standalone chart export shares inputs and output safety with Office builds."""

import json
from pathlib import Path

import pytest
from PIL import Image

FLOW = """flowchart LR
   A[Input data] --> B{Validate}
   B -->|Yes| C((Render))
   B -->|No| D[Report]
"""


def write(source, config):
    source.write_text(json.dumps(config), encoding="utf-8")
    return source


def test_mermaid_loaded_as_editable_nodes_and_edges_from_external_file(tmp_path):
    from docgen.config.data import DataConfig
    from docgen.config.resources import ResourcesConfig
    from docgen.data import resolve_data

    (tmp_path / "process.mmd").write_text(FLOW)
    outputs, _ = resolve_data(
        DataConfig(),
        {
            "figures": [
                {"id": "m", "type": "mermaid", "path": "process.mmd", "title": "Flow"},
                {"id": "a", "type": "mermaid", "source": "graph TD; A --> B --> C; C --> D"},
            ]
        },
        tmp_path,
    )
    flow, chain = ResourcesConfig.model_validate(outputs).figures
    assert flow.type == "structure"
    assert flow.options.layout == "tree" and flow.options.layout_direction == "LR"
    assert [node.label for node in flow.nodes] == ["Input data", "Validate", "Render", "Report"]
    assert [node.shape for node in flow.nodes] == ["rect", "diamond", "circle", "rect"]
    assert flow.connections[-1].label == "No"
    assert chain.connections[1].from_id == "B" and chain.connections[1].to_id == "C"


@pytest.mark.parametrize(
    "source",
    [
        "classDiagram\nClass01 <|-- Class02",
        "flowchart LR\nA -->",
        "flowchart TD\nclick A example",
        "graph TD\nA[<script>]",
        "flowchart TD\n%%{init: bad}%%",
        "graph TD\nA[Start]\nA[Invalid]",
        "graph TD\nA[Missing bracket",
    ],
)
def test_unsupported_mermaid_does_not_run_external_code(tmp_path, source):
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data

    with pytest.raises(ValueError, match="Mermaid"):
        resolve_data(
            DataConfig(), {"figures": [{"id": "diagram", "type": "mermaid", "source": source}]}, tmp_path
        )


def test_batch_chart_project_exports_safe_ordered_paths_without_office(tmp_path):
    from docgen.charts import export_charts

    (tmp_path / "data.csv").write_text("name,time\nA,20\nB,10\n")
    write(tmp_path / "inputs.json", {"csv": {"path": "data.csv"}})
    source = write(
        tmp_path / "charts.json",
        {
            "kind": "charts",
            "output": "analysis",
            "datasets": "inputs.json",
            "metrics": {"average": {"operation": "mean", "source": "csv.time"}},
            "chart_style": {"dpi": 72, "figsize": [5, 3]},
            "resources": {
                "figures": [
                    {
                        "type": "line",
                        "id": "../escape",
                        "dataset": "csv",
                        "labels": "name",
                        "values": "time",
                        "title": "Average {{metric:average}}",
                    },
                    {"type": "mermaid", "id": "/absolute", "source": FLOW},
                ]
            },
        },
    )
    paths = export_charts(source, format="svg")
    assert [p.relative_to(tmp_path).as_posix() for p in paths] == [
        "analysis/chart-001.svg",
        "analysis/chart-002.svg",
    ]
    assert "Average 15" in paths[0].read_text()
    assert "Validate" in paths[1].read_text()
    assert not list(tmp_path.glob("*.docx"))
    with pytest.raises(ValueError, match="single"):
        export_charts(source, tmp_path / "one.png")


def test_office_and_manifest_chart_exports_skip_images(tmp_path):
    from docgen.charts import export_charts

    Image.new("RGB", (20, 20)).save(tmp_path / "photo.png")
    write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "content": []}],
            "resources": {
                "figures": [
                    {"type": "image", "id": "photo", "path": "photo.png"},
                    {"type": "line", "id": "value", "labels": ["A"], "values": [4]},
                ]
            },
        },
    )
    write(tmp_path / "project.json", {"kind": "project", "document": "document.json"})
    target = tmp_path / "saved.png"
    assert export_charts(tmp_path, target) == [target]
    with Image.open(target) as image:
        assert image.width > 100
    assert not list(tmp_path.glob("*.docx"))


def test_standalone_export_fails_before_change_or_escape(tmp_path):
    from docgen.charts import export_charts

    root = tmp_path / "safe"
    root.mkdir()
    target = tmp_path / "chart-001.png"
    target.write_bytes(b"keep")
    (root / "link").symlink_to(tmp_path, target_is_directory=True)
    (root / "chart-001.png").symlink_to(target)
    for output in ("..", "link", "."):
        source = write(
            root / "charts.json",
            {
                "kind": "charts",
                "output": output,
                "resources": {"figures": [{"type": "bar", "id": "x", "labels": ["A"], "values": [3]}]},
            },
        )
        with pytest.raises(ValueError, match="outside project root"):
            export_charts(source)
    (tmp_path / "outside.mmd").write_text(FLOW)
    source = write(
        root / "charts.json",
        {
            "kind": "charts",
            "resources": {
                "figures": [
                    {"type": "mermaid", "id": "graph", "path": "link/outside.mmd"},
                ]
            },
        },
    )
    with pytest.raises(ValueError, match="outside project root"):
        export_charts(source)
    assert target.read_bytes() == b"keep"


def test_svg_export_checks_only_the_requested_batch_paths(tmp_path):
    from docgen.charts import export_charts

    root = tmp_path / "project"
    root.mkdir()
    source = write(
        root / "charts.json",
        {
            "kind": "charts",
            "output": ".",
            "resources": {"figures": [{"type": "bar", "id": "x", "labels": ["A"], "values": [3]}]},
        },
    )
    outside = tmp_path / "original.png"
    outside.write_bytes(b"keep")
    (root / "chart-001.png").symlink_to(outside)

    (svg,) = export_charts(source, format="svg")
    assert svg == root / "chart-001.svg" and "<svg" in svg.read_text()
    svg.unlink()
    svg.symlink_to(outside)
    with pytest.raises(ValueError, match="outside project root"):
        export_charts(source, format="svg")
    assert outside.read_bytes() == b"keep"


def test_second_failed_export_preserves_originals(tmp_path, monkeypatch):
    from docgen.charts import export_charts
    from docgen.diagrams import DiagramRegistry

    source = write(
        tmp_path / "charts.json",
        {
            "kind": "charts",
            "output": ".",
            "resources": {
                "figures": [
                    {"type": "line", "id": "first", "labels": ["A"], "values": [1]},
                    {"type": "pie", "id": "second", "labels": ["B"], "values": [2]},
                ]
            },
        },
    )
    targets = [tmp_path / f"chart-{index:03d}.png" for index in (1, 2)]
    for target in targets:
        target.write_bytes(b"previous")

    def fail(_resource, _axes):
        raise RuntimeError("no pie")

    monkeypatch.setitem(DiagramRegistry._renderers, "pie", fail)
    with pytest.raises(RuntimeError, match="no pie"):
        export_charts(source)
    assert [p.read_bytes() for p in targets] == [b"previous", b"previous"]
    assert not list(tmp_path.glob(".docgen-*"))


def test_long_flows_keep_arrowheads_and_decision_nodes_inside_visible_bounds(tmp_path):
    from matplotlib.figure import Figure
    from matplotlib.patches import FancyArrowPatch, Polygon

    from docgen.config.data import DataConfig
    from docgen.config.resources import ResourcesConfig
    from docgen.data import resolve_data
    from docgen.diagrams.structure import render_structure

    data, _ = resolve_data(
        DataConfig(),
        {
            "figures": [
                {"id": "m", "type": "mermaid", "source": FLOW + "D --> E[Complete] --> F[Close]"},
            ]
        },
        tmp_path,
    )
    graph = ResourcesConfig.model_validate(data).figures[0]
    axes = Figure().subplots()
    render_structure(graph, axes)
    nodes = [shape for shape in axes.patches if not isinstance(shape, FancyArrowPatch)]
    arrows = [shape for shape in axes.patches if isinstance(shape, FancyArrowPatch)]
    assert len(arrows) == 5
    assert all(arrow.patchA in nodes and arrow.patchB in nodes for arrow in arrows)
    assert any(isinstance(shape, Polygon) for shape in nodes)
    for node in nodes:
        bounds = node.get_path().get_extents(node.get_patch_transform())
        assert axes.viewLim.contains(bounds.x0, bounds.y0)
        assert axes.viewLim.contains(bounds.x1, bounds.y1)


@pytest.mark.parametrize(
    ("guide", "title"),
    [
        ("REFERENCE.md", "Mean change -37.8%"),
        ("REFERENCE.ru.md", "Изменение среднего времени -37,8%"),
    ],
)
def test_reference_runs_from_cli_and_does_not_import_office_backends(tmp_path, guide, title):
    import subprocess
    import sys

    text = Path(f"docgen/data/{guide}").read_text(encoding="utf-8")
    config = json.loads(text.split("```json")[1].split("```")[0])
    write(tmp_path / "charts.json", config)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
sys.modules['docx'] = None
sys.modules['pptx'] = None
from docgen.cli import main
raise SystemExit(main(['charts', 'export', sys.argv[1], '--format', 'svg']))
""",
            str(tmp_path),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    chart = tmp_path / "output/charts/chart-001.svg"
    assert str(chart) in result.stdout
    assert title in chart.read_text(encoding="utf-8")


def test_standalone_chart_uses_resolved_output_and_numeric_metric_values(tmp_path):
    from docgen.charts import export_charts

    source = write(
        tmp_path / "source.json",
        {
            "kind": "charts",
            "output": "assets/{{name}}",
            "variables": {"name": "review"},
            "metrics": {"example": {"operation": "multiply", "source": 7, "other": 6}},
            "resources": {
                "figures": [
                    {"type": "bar", "id": "metric", "labels": ["A"], "values": ["{{metric:example}}"]},
                ]
            },
        },
    )
    (path,) = export_charts(source, format="svg")
    assert path == tmp_path / "assets/review/chart-001.svg"
    assert "42" in path.read_text()


def test_force_layout_does_not_change_callers_random_stream():
    import random

    from docgen.config.resources import StructureOptions
    from docgen.diagrams.layout import apply_layout

    before = random.getstate()
    apply_layout([{"id": "a"}], [], StructureOptions(layout="force"))
    assert random.getstate() == before
