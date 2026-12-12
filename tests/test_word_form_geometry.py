"""Form geometry and page-specific formatting in actual generated Word files."""

import json

import pytest
from docx import Document
from docx.enum.table import (
    WD_CELL_VERTICAL_ALIGNMENT,
    WD_ROW_HEIGHT_RULE,
    WD_TABLE_ALIGNMENT,
)
from docx.shared import Cm

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def project(root, form, **page):
    source = root / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": {"author": "Alex"},
                "style_profile": {"kind": "document_style", "page": {"margins": {"right_cm": 3}}},
                "sections": [
                    {"type": "content", "page": page, "content": [{"type": "form", **form}]},
                    {"type": "content", "page": {}, "title": "Second page", "content": []},
                ],
            }
        )
    )
    return load_project(source)


def test_partial_margins_and_vertical_placement_do_not_leak_to_next_page(tmp_path):
    p = project(
        tmp_path, {"rows": [[{"text": "Test"}]]}, margins={"left_cm": 1.5}, vertical_alignment="center"
    )
    doc = Document(DocumentGenerator(p).generate())
    first, second = doc.sections
    assert first.left_margin.cm == pytest.approx(1.5, abs=0.01)
    assert first.right_margin.cm == pytest.approx(3, abs=0.01)
    assert first._sectPr.xpath("./w:vAlign/@w:val") == ["center"]
    assert second.left_margin.cm == pytest.approx(2, abs=0.01)
    assert second._sectPr.xpath("./w:vAlign/@w:val") in ([], ["top"])


def test_signature_form_respects_height_span_width_and_cell_margins(tmp_path):
    p = project(
        tmp_path,
        {
            "widths": [2, 1, 1],
            "width_cm": 12,
            "alignment": "right",
            "padding_cm": 0.1,
            "row_heights_cm": [1.25, None],
            "height_rule": "exact",
            "rows": [
                [
                    {
                        "text": "Approved",
                        "column_span": 3,
                        "alignment": "center",
                        "vertical_alignment": "bottom",
                    }
                ],
                [{"text": "{{author}}"}, {"text": "", "signature_line": True}, {"text": "Date"}],
            ],
        },
    )
    table = Document(DocumentGenerator(p).generate()).tables[0]
    assert table.alignment == WD_TABLE_ALIGNMENT.RIGHT
    assert [c.width.cm for c in table.columns] == pytest.approx([6, 3, 3], abs=0.01)
    assert table.rows[0].height.cm == pytest.approx(1.25, abs=0.01)
    assert table.rows[0].height_rule == WD_ROW_HEIGHT_RULE.EXACTLY
    assert table.rows[1].height is None
    assert table.cell(0, 0).text == "Approved"
    assert table.cell(0, 2).vertical_alignment == WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
    assert table.cell(1, 0).text == "Alex"
    assert table.cell(1, 1)._tc.xpath("./w:tcPr/w:tcBorders/w:bottom/@w:val") == ["single"]
    assert table._tbl.xpath("./w:tblPr/w:tblCellMar/w:left/@w:w") == [str(Cm(0.1).twips)]
    html = render(p, lambda _: "")
    assert 'colspan="3"' in html and "vertical-align:bottom" in html and "border-bottom:" in html


@pytest.mark.parametrize(
    "options,page,match",
    [
        ({"width_cm": 20}, {}, "form width"),
        ({"row_heights_cm": [1, 2]}, {}, "row_heights_cm"),
        ({"row_heights_cm": [35]}, {}, "form row"),
        ({"rows": [[{"text": "A", "column_span": 2}], [{"text": "B"}]]}, {}, "width"),
        ({"rows": [[{"text": "A", "column_span": 0}]]}, {}, "column_span"),
        ({"height_rule": "exact"}, {}, "row_heights_cm"),
        ({}, {"vertical_alignment": "sideways"}, "vertical_alignment"),
        ({}, {"margins": {"left_cm": 19}}, "positive content"),
    ],
)
def test_invalid_form_rejected_even_on_valid_page(tmp_path, options, page, match):
    with pytest.raises(ConfigLoadError, match=match):
        project(tmp_path, {"rows": [[{"text": "A"}]], **options}, **page)


def test_heading_hyphenation_style_is_used_for_unlisted_headings(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "style_profile": {
                    "kind": "document_style",
                    "styles": {
                        "heading_2": {"suppress_hyphenation": True},
                        "body": {"suppress_hyphenation": False},
                    },
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "heading", "level": 2, "text": "Contents", "include_in_toc": False}
                        ],
                    }
                ],
            }
        )
    )
    doc = Document(DocumentGenerator(load_project(source)).generate())
    for name in ("Docgen Unlisted Heading 2", "Heading 2"):
        assert doc.styles[name].element.xpath("./w:pPr/w:suppressAutoHyphens/@w:val") == ["1"]
    assert doc.styles["Normal"].element.xpath("./w:pPr/w:suppressAutoHyphens/@w:val") == ["0"]
