from pathlib import Path

import pytest
from pydantic import TypeAdapter
from PIL import Image

from docgen.config.document import FigureResource
from docgen.diagrams import DiagramRegistry
from docgen.diagrams.layout import apply_layout


@pytest.mark.parametrize("kind", ["bar", "horizontal_bar", "pie"])
def test_simple_diagram_creates_png(tmp_path: Path, kind: str):
    resource = TypeAdapter(FigureResource).validate_python(
        {
            "id": f"{kind}-1",
            "type": kind,
            "labels": ["A", "B"],
            "values": [1, 2],
            "title": "Chart",
        }
    )
    output = DiagramRegistry.render(resource, tmp_path)
    assert output.parent == tmp_path
    assert output.suffix == ".png"
    assert output.stat().st_size > 0


def test_diagram_registry_rejects_image_resources(tmp_path: Path):
    image = tmp_path / "source.png"
    image.write_bytes(b"not rendered")
    resource = TypeAdapter(FigureResource).validate_python(
        {"id": "image", "type": "image", "path": str(image)}
    )
    with pytest.raises(ValueError, match="unsupported diagram type"):
        DiagramRegistry.render(resource, tmp_path)


def test_structure_tree_layout_is_deterministic_and_renderable(tmp_path: Path):
    raw = {
        "id": "structure-1",
        "type": "structure",
        "nodes": [
            {"id": "root", "label": "Root"},
            {"id": "left", "label": "Left"},
            {"id": "right", "label": "Right"},
        ],
        "connections": [
            {"from": "root", "to": "left"},
            {"from": "root", "to": "right"},
        ],
        "options": {"layout": "tree"},
    }
    resource = TypeAdapter(FigureResource).validate_python(raw)
    nodes = [node.model_dump() for node in resource.nodes]
    connections = [connection.model_dump(by_alias=True) for connection in resource.connections]
    first = apply_layout(nodes, connections, resource.options)
    second = apply_layout(nodes, connections, resource.options)
    assert first == second
    assert all(node["x"] is not None and node["y"] is not None for node in first)
    output = DiagramRegistry.render(resource, tmp_path)
    assert output.stat().st_size > 0


def test_manual_structure_layout_requires_coordinates():
    with pytest.raises(Exception, match="manual structure layout requires x and y"):
        TypeAdapter(FigureResource).validate_python(
            {
                "id": "structure-1",
                "type": "structure",
                "nodes": [{"id": "root", "label": "Root"}],
                "options": {"layout": "manual"},
            }
        )


@pytest.mark.parametrize("resource_id", ["../escape", "/absolute", "a/b", "a\\b", "График №1"])
def test_chart_id_cannot_write_outside_output_directory(tmp_path: Path, resource_id: str):
    if resource_id == "/absolute":
        resource_id = str(tmp_path / "absolute")
    resource = TypeAdapter(FigureResource).validate_python(
        {"id": resource_id, "type": "bar", "labels": ["A"], "values": [1]}
    )
    directory = tmp_path / "charts"
    output = DiagramRegistry.render(resource, directory)
    assert output.resolve().parent == directory.resolve()
    assert output.suffix == ".png"
    assert output.stat().st_size > 0


def test_distinct_chart_ids_have_distinct_files(tmp_path: Path):
    outputs = []
    for resource_id in ("a/b", "a_b"):
        resource = TypeAdapter(FigureResource).validate_python(
            {"id": resource_id, "type": "bar", "labels": ["A"], "values": [1]}
        )
        outputs.append(DiagramRegistry.render(resource, tmp_path))
    assert outputs[0] != outputs[1]
    assert all(path.is_file() for path in outputs)


@pytest.mark.parametrize("magnitude", [1e308, 1e-308])
def test_pie_renders_extreme_finite_values_without_losing_slices(tmp_path: Path, magnitude):
    resource = TypeAdapter(FigureResource).validate_python({
        "id": "extreme-pie", "type": "pie", "labels": ["A", "B"],
        "values": [magnitude, magnitude], "colors": ["#ff0000", "#0000ff"],
        "options": {"figsize": [2, 2], "dpi": 72, "show_percentages": False},
    })
    output = DiagramRegistry.render(resource, tmp_path)
    with Image.open(output) as image:
        colors = {color: count for count, color in image.convert("RGB").getcolors(image.width * image.height)}
    assert colors.get((255, 0, 0), 0) > 100
    assert colors.get((0, 0, 255), 0) > 100
