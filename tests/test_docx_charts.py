"""Embedded Office chart parts and literal worksheet data for editable charts."""

from io import BytesIO
import json
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Inches

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def project(tmp_path, resource):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "kind": "document", "numbering": {"figures": "global"},
        "resources": {"figures": [{"id": "test", "caption": "Editable", **resource}]},
        "sections": [{"type": "content", "content": [
            {"type": "figure", "ref": "test", "native": True, "width_inches": 3},
            {"type": "figure", "ref": "test", "native": True, "width_inches": 4},
        ]}],
    }), encoding="utf-8")
    return load_project(source)


@pytest.mark.parametrize("kind,tag", [
    ("bar", "barChart"), ("horizontal_bar", "barChart"), ("grouped_bar", "barChart"),
    ("stacked_bar", "barChart"), ("pie", "pieChart"), ("donut", "doughnutChart"),
    ("line", "lineChart"), ("scatter", "scatterChart"),
])
def test_native_chart_is_editable_with_data_and_has_no_raster(tmp_path, kind, tag):
    resource = {"type": kind, "labels": ["A", "B"], "values": [7, 9], "title": "Chart"}
    if kind == "scatter":
        resource = {"type": kind, "x": [1, 2], "y": [7, 9]}
    if kind in {"grouped_bar", "stacked_bar"}:
        resource = {"type": kind, "labels": ["A", "B"], "series": {"One": [7, 9], "Two": [10, 11]}}
    path = DocumentGenerator(project(tmp_path, resource)).generate()
    doc = Document(path)
    assert [s.width for s in doc.inline_shapes] == [Inches(3), Inches(4)]
    assert [p.text for p in doc.paragraphs if p.text] == ["Рисунок 1 – Editable", "Рисунок 2 – Editable"]
    with ZipFile(path) as archive:
        assert not any(name.startswith("word/media/") for name in archive.namelist())
        assert len([name for name in archive.namelist() if name.endswith(".xlsx")]) == 2
        for index in (1, 2):
            chart = ElementTree.fromstring(archive.read(f"word/charts/chart{index}.xml"))
            assert chart.find(f".//{{*}}{tag}") is not None
            assert len(chart.findall(".//{*}ser")) == (2 if "series" in resource else 1)
            assert chart.find("{*}externalData") is not None
            values = [element.text for element in chart.findall(".//{*}v")]
            assert "7" in values and "9" in values
            assert ".xlsx" in archive.read(f"word/charts/_rels/chart{index}.xml.rels").decode()


def test_native_chart_cells_are_always_literal_strings(tmp_path):
    resource = {"type": "bar", "labels": ["=1+3", "https://example.org", "{=1+3}"], "values": [4, 9, 3],
                "title": "=Other!A1", "colors": ["red", "blue", "black"], "options": {"xlabel": "=Other!A3"}}
    path = DocumentGenerator(project(tmp_path, resource)).generate()
    with ZipFile(path) as archive:
        workbook = archive.read(next(name for name in archive.namelist() if name.endswith(".xlsx")))
        chart = ElementTree.fromstring(archive.read("word/charts/chart1.xml"))
        assert all("Other!" not in node.text for node in chart.findall(".//{*}f"))
        assert chart.find(".//{*}srgbClr[@val='FF0000']") is not None
    with ZipFile(BytesIO(workbook)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml")
        assert ElementTree.fromstring(sheet).find(".//{*}f") is None
        assert b"<hyperlink" not in sheet
        assert b"{=1+3}" in archive.read("xl/sharedStrings.xml")


def test_unsupported_chart_fails_preflight(tmp_path):
    with pytest.raises(ConfigLoadError, match="unsupported native chart"):
        project(tmp_path, {"type": "histogram", "values": [1, 2]})


def test_data_labels_hide_duplicate_categories_and_series_in_writer(tmp_path):
    path = DocumentGenerator(project(tmp_path, {
        "type": "bar", "title": "Name", "values": [42], "labels": ["A"]
    })).generate()
    with ZipFile(path) as archive:
        chart = ElementTree.fromstring(archive.read("word/charts/chart1.xml"))
        labels = chart.find(".//{*}dLbls")
        assert labels.find("{*}showVal").get("val") == "1"
        for name in ("showLegendKey", "showCatName", "showSerName", "showPercent"):
            assert labels.find("{*}" + name).get("val") == "0"
