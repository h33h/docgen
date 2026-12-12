"""Accessible local data inspection in both HTML previews."""

import json

import pytest

from docgen.config.loader import load_project
from docgen.export import render_html


@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_preview_exposes_original_values_negative_bars_and_escaped_labels_offline(tmp_path, kind):
    source = tmp_path / "report.json"
    data = {
        "kind": kind,
        "resources": {
            "figures": [
                {
                    "id": "sample",
                    "type": "grouped_bar",
                    "labels": ["<alpha>", "beta"],
                    "series": {"A & B": [-3, 5], "Compare": [7.0000001, 8]},
                    "caption": "<script>bad</script>",
                }
            ]
        },
    }
    if kind == "document":
        data["sections"] = [{"type": "content", "content": [{"type": "figure", "ref": "sample"}]}]
    else:
        data.update(title="Deck", slides=[{"type": "charts", "items": [{"ref": "sample"}]}])
    source.write_text(json.dumps(data))
    html = render_html(load_project(source))
    assert '<details class="dg-chart"' in html
    assert "<script>" not in html and "&lt;script&gt;bad&lt;/script&gt;" in html
    assert "&lt;alpha&gt;" in html and "A &amp; B" in html
    assert "7.0000001" in html and "-3" in html
    assert 'type="checkbox"' in html and "37.5%" in html
    assert "data:image/png;base64" in html


@pytest.mark.parametrize(
    ("resource", "cells"),
    [
        ({"type": "scatter", "x": [30, 42], "y": [-1, 3]}, ["30", "42", "-1"]),
        ({"type": "gantt", "labels": ["R&D"], "starts": [2], "durations": [5]}, ["R&amp;D", "2", "5"]),
        ({"type": "histogram", "values": [0.2, 0.6]}, ["0.2", "0.6"]),
        ({"type": "heatmap", "rows": ["A"], "columns": ["C"], "values": [[13]]}, ["A", "C", "13"]),
        ({"type": "boxplot", "series": {"Blue": [4], "Red": [8, 10]}}, ["Blue", "Red", "4", "8", "10"]),
        ({"type": "donut", "labels": ["A", "B"], "values": [1, 3]}, ["25%", "75%"]),
        (
            {
                "type": "structure",
                "nodes": [
                    {"id": "q", "label": "Start", "x": 1, "y": 2},
                    {"id": "a", "label": "End", "x": 2, "y": 2},
                ],
                "connections": [{"from": "q", "to": "a", "label": "Continue"}],
            },
            ["Start", "End", "Continue"],
        ),
    ],
)
def test_chart_preview_does_not_drop_non_category_data(tmp_path, resource, cells):
    from docgen.presentation.preview import render

    source = tmp_path / "presentation.json"
    source.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Deck",
                "resources": {"figures": [{"id": "r", **resource}]},
                "slides": [{"type": "figure", "ref": "r"}],
            }
        )
    )
    output = render(load_project(source), lambda ref: "data:image/png;base64,abc")
    assert '<details class="dg-chart"' in output
    assert all(f">{cell}<" in output for cell in cells)
