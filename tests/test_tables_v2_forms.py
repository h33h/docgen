"""TDD tests for Tables 2.0, DatasetTable column_formats, and extended FormBlock (v1.4.0 Feature 5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pydantic import ValidationError

from docgen.checks import check
from docgen.config.document import DocumentConfig
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_doc(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_tables_booktabs_zebra_padding_and_custom_grid_borders(tmp_path):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "tables": {
                    "borders": "booktabs",
                    "border_color": "#223344",
                    "border_width_pt": 1.0,
                    "header_fill_color": "#EEF2F7",
                    "zebra_fill_color": "#F8FAFC",
                    "cell_padding_cm": 0.15,
                },
            },
            "resources": {
                "tables": [
                    {
                        "id": "t1",
                        "headers": ["Model", "Score"],
                        "rows": [["A", "0.91"], ["B", "0.94"], ["C", "0.97"]],
                        "caption": "Results",
                    }
                ]
            },
            "sections": [{"type": "content", "content": [{"type": "table", "ref": "t1"}]}],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    tbl = doc.tables[0]
    tbl_pr = tbl._tbl.tblPr

    # Booktabs: top & bottom single with border_color & sz=8; left/right/insideH/insideV none.
    assert tbl_pr.xpath("./w:tblBorders/w:top/@w:val") == ["single"]
    assert tbl_pr.xpath("./w:tblBorders/w:top/@w:color") == ["223344"]
    assert tbl_pr.xpath("./w:tblBorders/w:top/@w:sz") == ["8"]
    assert tbl_pr.xpath("./w:tblBorders/w:bottom/@w:val") == ["single"]
    for side in ("left", "right", "insideH", "insideV"):
        assert tbl_pr.xpath(f"./w:tblBorders/w:{side}/@w:val") == ["none"]

    # Header bottom midrule on header row cells.
    assert tbl.cell(0, 0)._tc.xpath("./w:tcPr/w:tcBorders/w:bottom/@w:val") == ["single"]
    assert tbl.cell(0, 0)._tc.xpath("./w:tcPr/w:tcBorders/w:bottom/@w:color") == ["223344"]

    # Header fill and alternating zebra fill on body rows (row 1 unshaded, row 2 zebra, row 3 unshaded).
    assert tbl.cell(0, 0)._tc.xpath("./w:tcPr/w:shd/@w:fill") == ["EEF2F7"]
    assert tbl.cell(1, 0)._tc.xpath("./w:tcPr/w:shd/@w:fill") == []
    assert tbl.cell(2, 0)._tc.xpath("./w:tcPr/w:shd/@w:fill") == ["F8FAFC"]
    assert tbl.cell(3, 0)._tc.xpath("./w:tcPr/w:shd/@w:fill") == []

    # Cell padding present in tblCellMar.
    assert tbl_pr.xpath("./w:tblCellMar/w:left/@w:type") == ["dxa"]
    assert int(tbl_pr.xpath("./w:tblCellMar/w:left/@w:w")[0]) > 0

    # HTML CSS includes booktabs rules, zebra fill, and padding.
    html = render_html(loaded, lambda _: "")
    assert "#223344" in html
    assert "#F8FAFC" in html
    assert 'class="table-header-last"' in html
    assert 'class="zebra"' in html
    assert "0.15cm" in html


def test_tables_grid_with_custom_border_color_and_width(tmp_path):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "tables": {"borders": "grid", "border_color": "#556677", "border_width_pt": 0.75},
            },
            "resources": {"tables": [{"id": "t1", "rows": [["a", "b"], ["c", "d"]]}]},
            "sections": [{"type": "content", "content": [{"type": "table", "ref": "t1"}]}],
        },
    )
    doc = Document(DocumentGenerator(load_project(source)).generate())
    tbl_pr = doc.tables[0]._tbl.tblPr
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        assert tbl_pr.xpath(f"./w:tblBorders/w:{side}/@w:color") == ["556677"]
        assert tbl_pr.xpath(f"./w:tblBorders/w:{side}/@w:sz") == ["6"]


def test_dataset_table_column_formats_preserve_raw_dataset_for_metrics_and_charts(tmp_path):
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text("quarter,revenue,delta\nQ1,12500.5,4.25\nQ2,15000,-1.5\n", encoding="utf-8")
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "datasets": {"sales": {"path": "sales.csv"}},
            "metrics": {"total_rev": {"operation": "sum", "source": "sales.revenue"}},
            "resources": {
                "tables": [
                    {
                        "id": "sales_tbl",
                        "dataset": "sales",
                        "columns": ["quarter", "revenue", "delta"],
                        "headers": ["Квартал", "Выручка", "Δ"],
                        "column_formats": {
                            "revenue": {"precision": 2, "comma": True, "space": True, "suffix": " ₽"},
                            "delta": {"precision": 1, "plus": True, "comma": True, "prefix": "(", "suffix": "%)"},
                        },
                    }
                ],
                "figures": [
                    {
                        "id": "sales_chart",
                        "type": "bar",
                        "dataset": "sales",
                        "labels": "quarter",
                        "values": "revenue",
                    }
                ],
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Итого: {{metric:total_rev}}"},
                        {"type": "table", "ref": "sales_tbl"},
                        {"type": "figure", "ref": "sales_chart"},
                    ],
                }
            ],
        },
    )
    loaded = load_project(source)
    # Underlying dataset and metrics remain raw numeric values!
    assert loaded.metrics["total_rev"] == 27500.5
    tbl_res = loaded.config.resources.tables[0]
    assert tbl_res.rows == [
        ["Q1", "12\u00a0500,50 ₽", "(+4,2%)"],
        ["Q2", "15\u00a0000,00 ₽", "(-1,5%)"],
    ]
    # Chart still uses raw numeric values from dataset.
    fig_res = loaded.config.resources.figures[0]
    assert fig_res.values == [12500.5, 15000.0]

    # Unknown column in column_formats fails validation before rendering.
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
            {
                "kind": "document",
                "datasets": {"d": {"columns": ["a", "b"], "rows": [["x", 1]]}},
                "resources": {
                    "tables": [
                        {
                            "id": "t",
                            "dataset": "d",
                            "column_formats": {"missing_col": {"precision": 1}},
                        }
                    ]
                },
                "sections": [{"type": "content", "content": [{"type": "table", "ref": "t"}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="missing_col"):
        load_project(bad)


def test_form_block_row_span_markup_math_and_images(tmp_path):
    stamp = tmp_path / "stamp.png"
    logo = tmp_path / "logo.png"
    Image.new("RGB", (80, 80), color=(200, 40, 40)).save(stamp)
    Image.new("RGB", (100, 40), color=(40, 80, 160)).save(logo)

    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "references": [{"id": "r1", "text": "Ref 1"}],
            "resources": {
                "figures": [{"id": "org_logo", "type": "image", "path": "logo.png"}]
            },
            "rules": [{"forbid_unused": ["figures"]}],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "form",
                            "borders": "grid",
                            "markup": "markdown",
                            "widths": [1, 2, 1],
                            "rows": [
                                [
                                    {"image": "org_logo", "image_width_cm": 2.0, "row_span": 2, "vertical_alignment": "center"},
                                    {"text": "**УТВЕРЖДАЮ** {{cite:r1}}", "alignment": "center"},
                                    {"image": "stamp.png", "image_height_cm": 1.2, "text": "Печать"},
                                ],
                                [
                                    {"text": "Формула \\(a + b\\)", "math": "unicode", "column_span": 2},
                                ],
                            ],
                        }
                    ],
                },
                {"type": "bibliography", "title": None},
            ],
        },
    )
    loaded = load_project(source)
    assert stamp.resolve() in loaded.dependencies
    # org_logo referenced by FormCell.image counts as used!
    assert [i for i in check(loaded) if i.code == "unused_resource"] == []

    doc = Document(DocumentGenerator(loaded).generate())
    tbl = doc.tables[0]
    assert len(tbl.rows) == 2 and len(tbl.columns) == 3

    # (0, 0) merged vertically across rows 0..1.
    assert tbl.cell(0, 0)._tc is tbl.cell(1, 0)._tc
    # (1, 1) merged horizontally across cols 1..2.
    assert tbl.cell(1, 1)._tc is tbl.cell(1, 2)._tc

    # Images inserted in (0, 0) and (0, 2).
    assert tbl.cell(0, 0)._tc.xpath(".//w:drawing")
    assert tbl.cell(0, 2)._tc.xpath(".//w:drawing")

    # Markdown bold & citation resolved in (0, 1).
    cell_01 = tbl.cell(0, 1).paragraphs[0]
    assert cell_01.text == "УТВЕРЖДАЮ [1]"
    assert any(r.bold for r in cell_01.runs)

    # Inline math rendered as OMML in (1, 1).
    assert tbl.cell(1, 1)._tc.xpath(".//*[local-name()='oMath']")

    # HTML preview renders rowspan, colspan, bold, images.
    html = render_html(loaded, lambda ref: f"data:image/png;base64,{ref}")
    assert 'rowspan="2"' in html
    assert 'colspan="2"' in html
    assert "<strong>УТВЕРЖДАЮ</strong>" in html
    assert "data:image/png;base64," in html


@pytest.mark.parametrize(
    "rows,match",
    [
        # row_span exceeds table height
        (
            [[{"text": "A", "row_span": 3}, {"text": "B"}], [{"text": "C"}]],
            "row_span",
        ),
        # overlapping cells: row 0 col 1 spans down, row 1 col 0 tries column_span=2
        (
            [
                [{"text": "A"}, {"text": "B", "row_span": 2}, {"text": "C"}],
                [{"text": "D", "column_span": 2}],
            ],
            "overlapping",
        ),
        # too few cells in row 1
        (
            [
                [{"text": "A", "row_span": 2}, {"text": "B"}, {"text": "C"}],
                [{"text": "D"}],
            ],
            "width",
        ),
    ],
)
def test_form_block_row_span_validation_errors(rows, match):
    with pytest.raises(ValidationError, match=match):
        DocumentConfig.model_validate(
            {"kind": "document", "sections": [{"type": "content", "content": [{"type": "form", "rows": rows}]}]}
        )


def test_form_cell_image_path_safety_and_preflight(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    outside = tmp_path / "outside.png"
    Image.new("RGB", (10, 10)).save(outside)
    (project_dir / "link.png").symlink_to(outside)
    (project_dir / "bad.png").write_bytes(b"corrupt")

    for bad_img in ("../outside.png", "link.png", "missing.png", "bad.png"):
        source = _write_doc(
            project_dir,
            {
                "kind": "document",
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "form", "rows": [[{"image": bad_img}]]}],
                    }
                ],
            },
        )
        with pytest.raises(ConfigLoadError):
            load_project(source)


def test_table_style_and_column_format_forbid_extra_fields():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DocumentStyleProfile.model_validate({"kind": "document_style", "tables": {"bad_key": 1}})
    with pytest.raises(ValidationError):
        DocumentStyleProfile.model_validate({"kind": "document_style", "tables": {"borders": "dashed"}})
