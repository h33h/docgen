"""Merged cells, explicit continuation pages, and shared resource integrity."""

import json

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def project(root, merges=(), *, headers=None, label=None, **options):
    source = root / "document.json"
    numbering = {"tables": "global"}
    if label is not None:
        numbering["table_continuation_label"] = label
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": numbering,
                "resources": {
                    "tables": [
                        {
                            "id": "data",
                            "caption": "Данные",
                            "headers": headers or ["Title", "", "N"],
                            "rows": [["A", "A1", "1"], ["", "A2", "2"], ["B", "", "3"], ["C", "C1", "4"]],
                            "merges": merges,
                        }
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "paragraph", "text": "См. таблицу {{ref:data}}."},
                            {"type": "table", "ref": "data", **options},
                        ],
                    }
                ],
            }
        )
    )
    return load_project(source)


def test_native_cell_merges_repeat_header_and_use_one_reference_number(tmp_path):
    p = project(
        tmp_path,
        [
            {"row": 0, "column": 0, "column_span": 2},
            {"row": 1, "column": 0, "row_span": 2},
            {"row": 3, "column": 0, "column_span": 2},
        ],
        rows_per_page=2,
        column_alignments=["left", "center", "right"],
    )
    doc = Document(DocumentGenerator(p).generate())
    assert [paragraph.text for paragraph in doc.paragraphs] == [
        "См. таблицу 1.",
        "Таблица 1 – Данные",
        "Продолжение таблицы 1",
    ]
    assert doc.paragraphs[-1].paragraph_format.page_break_before is True
    assert [len(table.rows) for table in doc.tables] == [3, 3]
    assert doc.tables[0].cell(2, 0).text == "A"
    assert doc.tables[1].cell(1, 1).text == "B"
    for table in doc.tables:
        assert table.cell(0, 1).text == "Title"
        assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
        assert table.cell(1, 2).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    html = render(p, lambda _: "")
    assert html.count('colspan="2"') == 3
    assert html.count('rowspan="2"') == 1
    assert "Продолжение таблицы 1" in html
    assert "{{ref:" not in html


def test_manual_row_breaks_keep_all_data_and_translate_continuation(tmp_path):
    p = project(tmp_path, label="Continued", break_before_rows=[1, 3])
    doc = Document(DocumentGenerator(p).generate())
    assert [len(table.rows) for table in doc.tables] == [2, 3, 2]
    assert [t.cell(1, 2).text for t in doc.tables] == ["1", "2", "4"]
    assert [p.text for p in doc.paragraphs].count("Continued 1") == 2


@pytest.mark.parametrize(
    "merges,options,match",
    [
        ([{"row": 0, "column": 0}], {}, "span"),
        ([{"row": 4, "column": 0, "row_span": 2}], {}, "outside"),
        ([{"row": 0, "column": 0, "row_span": 2}], {}, "header"),
        ([{"row": 1, "column": 0, "column_span": 2}], {}, "empty"),
        ([{"row": 0, "column": 0, "column_span": 2}] * 2, {}, "overlap"),
        ([{"row": 1, "column": 0, "row_span": 2}], {"rows_per_page": 1}, "cross"),
        ([], {"break_before_rows": [2, 1]}, "increasing"),
        ([], {"break_before_rows": [4]}, "outside"),
        ([], {"break_before_rows": [2], "rows_per_page": 3}, "cannot combine"),
        ([], {"column_alignments": ["center"]}, "width"),
    ],
)
def test_bad_geometry_fails_before_render(tmp_path, merges, options, match):
    with pytest.raises(ConfigLoadError, match=match):
        project(tmp_path, merges, **options)


def test_appendix_tables_do_not_disable_the_single_main_table_number(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"tables": "chapter", "headings": True, "single_global": True},
                "resources": {"tables": [{"id": "data", "rows": [["a"]]}]},
                "sections": [
                    {
                        "type": "content",
                        "role": "chapter",
                        "title": "Main",
                        "content": [{"type": "table", "ref": "data", "id": "one", "caption": "First"}],
                    },
                    {
                        "type": "content",
                        "role": "appendix",
                        "title": "Extra",
                        "content": [{"type": "table", "ref": "data", "id": "two", "caption": "Second"}],
                    },
                ],
            }
        )
    )
    doc = Document(DocumentGenerator(load_project(source)).generate())
    captions = [p.text for p in doc.paragraphs if p.style.name == "Docgen Table Caption"]
    assert captions == ["Таблица 1 – First", "Таблица А.1 – Second"]
