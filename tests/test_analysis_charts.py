import json

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pydantic import TypeAdapter, ValidationError

from docgen.cli import main
from docgen.config.resources import FigureResource


@pytest.mark.parametrize("kind", ["waterfall", "pareto", "area"])
def test_share_new_chart_types_between_backends(tmp_path, kind):
    series = {"id": "chart", "type": kind, "dataset": "sample", "labels": "name", "values": "value"}
    rows = [["A", 8], ["B", 3 if kind == "pareto" else -3], ["C", 4]]
    doc = {
        "kind": "document",
        "datasets": {"sample": {"columns": ["name", "value"], "rows": rows}},
        "resources": {"figures": [series]},
        "sections": [{"type": "content", "content": [{"type": "figure", "ref": "chart"}]}],
    }
    deck = {
        "kind": "presentation",
        "title": "Test",
        "source_document": "document.json",
        "slides": [{"type": "figure", "ref": "chart"}],
    }
    project = {"kind": "project", "document": "document.json", "presentation": "presentation.json"}
    for name, obj in [("document", doc), ("presentation", deck), ("project", project)]:
        (tmp_path / f"{name}.json").write_text(json.dumps(obj))
    assert main(["build", str(tmp_path), "--charts", "--html"]) == 0
    assert Document(tmp_path / "document.docx").inline_shapes
    assert Presentation(tmp_path / "presentation.pptx").slides[0].shapes
    with Image.open(tmp_path / "charts/chart-001.png") as picture:
        assert picture.convert("L").getextrema()[0] < 100
    assert main(["charts", "export", str(tmp_path), "--format", "svg"]) == 0
    assert "<svg" in (tmp_path / "output/charts/chart-001.svg").read_text()


@pytest.mark.parametrize(
    ("kind", "values"),
    [
        ("pareto", [-1, 3]),
        ("pareto", [0, 0]),
        ("waterfall", [1e308, 1e308]),
        ("area", [2]),
        ("area", [1e308, -1e308]),
    ],
)
def test_reject_invalid_analytical_data(kind, values):
    with pytest.raises(ValidationError):
        TypeAdapter(FigureResource).validate_python(
            {"id": "x", "type": kind, "labels": ["A", "B"], "values": values}
        )


def test_validate_chart_file_without_rendering(tmp_path, capsys):
    path = tmp_path / "charts.json"
    cfg = {
        "kind": "charts",
        "resources": {"figures": [{"type": "area", "id": "a", "labels": ["a", "b"], "values": [1, 2]}]},
    }
    path.write_text(json.dumps(cfg))
    assert main(["validate", str(path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    assert not (tmp_path / "output").exists()
    cfg["output"] = "../external"
    path.write_text(json.dumps(cfg))
    assert main(["validate", str(path)]) == 1 and "outside" in capsys.readouterr().err
