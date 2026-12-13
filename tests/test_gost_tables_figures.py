"""Tests for GOST-level tables (column numbering, continuation, notes) and composite figures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def _save_png(path: Path, color: str = "steelblue") -> None:
    Image.new("RGB", (120, 80), color).save(path)


def test_table_number_columns_repeat_column_numbers_and_note(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"headings": True, "tables": "chapter"},
                "references": [{"id": "s1", "text": "Reference 1."}],
                "resources": {
                    "tables": [
                        {
                            "id": "t1",
                            "headers": ["Показатель", "До", "После"],
                            "rows": [
                                ["Время, мс", "120", "45"],
                                ["Память, МБ", "512", "256"],
                                ["Ошибки, %", "2.1", "0.4"],
                                ["Нагрузка, %", "85", "40"],
                            ],
                            "caption": "Сравнение показателей",
                        }
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "title": "Эксперименты",
                        "content": [
                            {"type": "paragraph", "text": "Результаты в таблице {{ref:t1}}."},
                            {
                                "type": "table",
                                "ref": "t1",
                                "rows_per_page": 2,
                                "number_columns": True,
                                "repeat_column_numbers": True,
                                "note": "Примечание – Данные усреднены по 10 запускам {{cite:s1}}.",
                            },
                        ],
                    },
                    {"type": "bibliography", "title": None},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    assert len(doc.tables) == 2

    first_table, second_table = doc.tables
    # Part 1: header + column numbers (1, 2, 3) + 2 data rows = 4 rows
    assert [[c.text for c in r.cells] for r in first_table.rows] == [
        ["Показатель", "До", "После"],
        ["1", "2", "3"],
        ["Время, мс", "120", "45"],
        ["Память, МБ", "512", "256"],
    ]
    # Column numbers centered and marked as repeating header row
    assert all(c.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER for c in first_table.rows[1].cells)
    assert first_table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    assert first_table.rows[1]._tr.xpath("./w:trPr/w:tblHeader")

    # Part 2: ONLY column numbers (1, 2, 3) + 2 remaining data rows = 3 rows
    assert [[c.text for c in r.cells] for r in second_table.rows] == [
        ["1", "2", "3"],
        ["Ошибки, %", "2.1", "0.4"],
        ["Нагрузка, %", "85", "40"],
    ]
    assert second_table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    # Last row of second table kept with following note paragraph
    assert all(c.paragraphs[-1].paragraph_format.keep_with_next is True for c in second_table.rows[-1].cells)

    paragraphs = [p.text for p in doc.paragraphs]
    assert "Таблица 1.1 – Сравнение показателей" in paragraphs
    assert "Продолжение таблицы 1.1" in paragraphs
    note_para = next(p for p in doc.paragraphs if "Данные усреднены" in p.text)
    assert note_para.text == "Примечание – Данные усреднены по 10 запускам [1]."
    assert note_para.style.name == "Docgen Note"

    html = render(loaded, lambda _: "")
    assert "Продолжение таблицы 1.1" in html
    assert "<th>1</th>" in html or '<th class="col-number"' in html
    assert "Примечание – Данные усреднены по 10 запускам [1]." in html


def test_table_merges_align_correctly_with_number_columns_and_repeat_column_numbers(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {
                    "tables": [
                        {
                            "id": "tm",
                            "headers": ["Группа", "Значения", ""],
                            "rows": [
                                ["A", "1", "2"],
                                ["", "3", "4"],
                                ["B", "5", "6"],
                                ["", "7", "8"],
                            ],
                            "merges": [
                                {"row": 0, "column": 1, "column_span": 2},
                                {"row": 1, "column": 0, "row_span": 2},
                                {"row": 3, "column": 0, "row_span": 2},
                            ],
                        }
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "table",
                                "ref": "tm",
                                "rows_per_page": 2,
                                "number_columns": True,
                                "repeat_column_numbers": True,
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    t1, t2 = doc.tables
    # On t1: row 0 has header merge (cols 1-2), row 1 is "1,2,3", rows 2-3 have body merge on col 0 ("A").
    assert t1.cell(0, 1)._tc is t1.cell(0, 2)._tc
    assert t1.cell(1, 0).text == "1"
    assert t1.cell(2, 0)._tc is t1.cell(3, 0)._tc
    # On t2: row 0 is "1,2,3" (unmerged!), rows 1-2 have body merge on col 0 ("B").
    assert t2.cell(0, 1)._tc is not t2.cell(0, 2)._tc
    assert [t2.cell(0, i).text for i in range(3)] == ["1", "2", "3"]
    assert t2.cell(1, 0)._tc is t2.cell(2, 0)._tc


def test_repeat_column_numbers_without_number_columns_fails(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"tables": [{"id": "t", "headers": ["A"], "rows": [["1"], ["2"]]}]},
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "table", "ref": "t", "repeat_column_numbers": True}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="number_columns"):
        load_project(source)


def test_composite_figure_group_docx_html_refs_counts_and_notes(tmp_path):
    _save_png(tmp_path / "a.png", "red")
    _save_png(tmp_path / "b.png", "blue")
    _save_png(tmp_path / "c.png", "green")
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"headings": True, "figures": "chapter"},
                "references": [{"id": "src", "text": "Source."}],
                "resources": {
                    "figures": [
                        {"id": "img-a", "type": "image", "path": "a.png"},
                        {"id": "img-b", "type": "image", "path": "b.png"},
                        {"id": "img-c", "type": "image", "path": "c.png", "caption": "Одиночный"},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "title": "Анализ",
                        "content": [
                            {
                                "type": "paragraph",
                                "text": (
                                    "Всего рисунков: {{count:figures}}. "
                                    "См. рисунок {{ref:cmp}}, отдельно {{ref:sub-a}} и {{ref:sub-b}}, "
                                    "а также {{ref:img-c}}."
                                ),
                            },
                            {
                                "type": "figure_group",
                                "id": "cmp",
                                "columns": 2,
                                "caption": "Сравнение режимов",
                                "note": "Примечание – Измерения по методике {{cite:src}}.",
                                "subfigures": [
                                    {"id": "sub-a", "ref": "img-a", "caption": "До"},
                                    {"id": "sub-b", "ref": "img-b", "caption": "После"},
                                ],
                            },
                            {
                                "type": "figure",
                                "ref": "img-c",
                                "note": "Примечание к одиночному рисунку.",
                            },
                        ],
                    },
                    {"type": "bibliography", "title": None},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    intro = doc.paragraphs[1].text
    assert intro == "Всего рисунков: 2. См. рисунок 1.1, отдельно 1.1а и 1.1б, а также 1.2."

    # Composite figure rendered as a 1x2 grid table with 2 images + local captions + overall caption + note
    assert len(doc.tables) == 1
    grid = doc.tables[0]
    assert len(grid.rows) == 1 and len(grid.columns) == 2
    assert "а) До" in grid.cell(0, 0).text
    assert "б) После" in grid.cell(0, 1).text
    assert len(doc.inline_shapes) == 3

    texts = [p.text for p in doc.paragraphs]
    assert "Рисунок 1.1 – Сравнение режимов" in texts
    assert "Примечание – Измерения по методике [1]." in texts
    assert "Рисунок 1.2 – Одиночный" in texts
    assert "Примечание к одиночному рисунку." in texts

    # Caption above note has keep_with_next=True
    cap_para = next(p for p in doc.paragraphs if p.text == "Рисунок 1.1 – Сравнение режимов")
    assert cap_para.paragraph_format.keep_with_next is True

    # HTML preview includes subfigure grid, captions, and notes
    html = render(loaded, lambda ref: f"img://{ref}")
    assert "figure-group" in html
    assert "а) До" in html and "б) После" in html
    assert "Рисунок 1.1 – Сравнение режимов" in html
    assert "Примечание – Измерения по методике [1]." in html
    assert "Примечание к одиночному рисунку." in html

    # No unused_resource warnings for subfigure images!
    issues = check(loaded)
    assert not any(i.code == "unused_resource" for i in issues)


def test_figure_group_custom_alphabet_and_checks(tmp_path):
    _save_png(tmp_path / "a.png")
    _save_png(tmp_path / "b.png")
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"figures": "global", "subfigure_ref_separator": ", "},
                "rules": [{"mentions_before": True, "require_figure_captions": True}],
                "resources": {
                    "figures": [
                        {"id": "a", "type": "image", "path": "a.png"},
                        {"id": "b", "type": "image", "path": "b.png"},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "figure_group",
                                "id": "grp",
                                "alphabet": "abc",
                                "subfigures": [
                                    {"id": "sa", "ref": "a", "caption": "One"},
                                    {"id": "sb", "ref": "b", "caption": "Two"},
                                ],
                            },
                            {"type": "paragraph", "text": "Late mention {{ref:sa}} and {{ref:grp}}."},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    issues = check(loaded)
    codes = {i.code for i in issues}
    assert "late_mention" in codes
    assert "figure_caption" in codes

    doc = Document(DocumentGenerator(loaded).generate())
    assert "Late mention 1, a and 1." in [p.text for p in doc.paragraphs]


def test_figure_group_validation_errors(tmp_path):
    _save_png(tmp_path / "a.png")
    source = tmp_path / "document.json"

    # Fewer than 2 subfigures rejected
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "a", "type": "image", "path": "a.png"}]},
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "figure_group", "subfigures": [{"ref": "a"}]}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="subfigures"):
        load_project(source)

    # Unknown resource ref rejected
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {"figures": [{"id": "a", "type": "image", "path": "a.png"}]},
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "figure_group", "subfigures": [{"ref": "a"}, {"ref": "missing"}]}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="missing"):
        load_project(source)


def test_figure_group_2x2_grid_with_three_subfigures_and_native_chart(tmp_path):
    _save_png(tmp_path / "a.png")
    _save_png(tmp_path / "b.png")
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"figures": "global"},
                "resources": {
                    "figures": [
                        {"id": "a", "type": "image", "path": "a.png"},
                        {"id": "b", "type": "image", "path": "b.png"},
                        {"id": "c", "type": "bar", "labels": ["X", "Y"], "values": [1, 2]},
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "figure_group",
                                "id": "grid2x2",
                                "columns": 2,
                                "caption": "Три подрисунка",
                                "subfigures": [
                                    {"id": "s1", "ref": "a", "caption": "Первый"},
                                    {"id": "s2", "ref": "b", "caption": "Второй"},
                                    {"id": "s3", "ref": "c", "caption": "График", "native": True},
                                ],
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    grid = doc.tables[0]
    assert len(grid.rows) == 2 and len(grid.columns) == 2
    assert "а) Первый" in grid.cell(0, 0).text
    assert "б) Второй" in grid.cell(0, 1).text
    assert "в) График" in grid.cell(1, 0).text
    assert grid.cell(1, 1).text == ""
    html = render(loaded, lambda ref: f"img://{ref}")
    assert "grid-template-columns:repeat(2,1fr)" in html
    assert "Данные ·" in html

