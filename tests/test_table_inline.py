"""Inline markup, links, citations, footnotes, and math inside table headers and cells."""

from __future__ import annotations

import json
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.oxml.ns import nsmap
from pptx import Presentation

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render
from docgen.presentation import PresentationGenerator


def _load(tmp_path, payload):
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return load_project(path)


def test_table_cells_render_inline_markup_math_citations_refs_and_footnotes(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"tables": "global", "formulas": "global"},
            "references": [
                {"id": "first", "text": "Header source"},
                {"id": "second", "text": "Footnote source"},
                {"id": "third", "text": "Cell source"},
                {"id": "fourth", "text": "After table source"},
            ],
            "footnotes": {"fn": "See {{cite:second}} and eq. ({{ref:eq1}})."},
            "resources": {
                "tables": [
                    {
                        "id": "metrics",
                        "caption": "Summary {{cite:first}}",
                        "markup": "markdown",
                        "math": "latex",
                        "headers": ["**Metric**", r"Formula \(\alpha\)"],
                        "rows": [
                            [
                                "*Speed* `v`{{footnote:fn}}",
                                r"\(\frac{x}{y}\) [doc](https://example.org/spec) {{cite:third}}",
                            ],
                            ["<raw>", "Ref ({{ref:eq1}})"],
                        ],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "table", "ref": "metrics", "column_alignments": ["left", "right"]},
                        {"type": "formula", "id": "eq1", "expression": "E = mc^2"},
                        {"type": "paragraph", "text": "Closing {{cite:fourth}}."},
                    ],
                },
                {"type": "bibliography", "title": None},
            ],
        },
    )
    target = DocumentGenerator(project).generate()
    doc = Document(target)

    # Reading-order citations: caption -> footnote in cell -> cell -> paragraph after table
    assert [p.text for p in doc.paragraphs[-4:]] == [
        "1 Header source",
        "2 Footnote source",
        "3 Cell source",
        "4 After table source",
    ]

    table = doc.tables[0]
    h0 = table.cell(0, 0).paragraphs[0]
    h1 = table.cell(0, 1).paragraphs[0]
    c00 = table.cell(1, 0).paragraphs[0]
    c01 = table.cell(1, 1).paragraphs[0]
    c10 = table.cell(2, 0).paragraphs[0]
    c11 = table.cell(2, 1).paragraphs[0]

    assert h0.style.name == "Docgen Table Header"
    assert h0.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert h0.text == "Metric" and h0.runs[0].bold is True

    assert h1.style.name == "Docgen Table Header"
    assert h1.alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert h1._p.xpath("./m:oMath//m:t/text()") == ["α"]

    assert c00.style.name == "Docgen Table Cell"
    assert c00.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert c00.runs[0].text == "Speed" and c00.runs[0].italic is True
    assert any(r.text == "v" and r.style.name == "Docgen Code" for r in c00.runs)
    assert c00._p.xpath("./w:r/w:footnoteReference/@w:id") == ["1"]

    assert c01.style.name == "Docgen Table Cell"
    assert c01.alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert c01._p.xpath("./m:oMath//m:f/m:num//m:t/text()") == ["x"]
    assert c01._p.xpath("./m:oMath//m:f/m:den//m:t/text()") == ["y"]
    assert [rel.target_ref for rel in doc.part.rels.values() if rel.reltype == RT.HYPERLINK] == [
        "https://example.org/spec"
    ]
    assert "[3]" in c01.text

    assert c10.text == "<raw>"
    assert c11.text == "Ref (1)"

    with ZipFile(target) as archive:
        notes_root = parse_xml(archive.read("word/footnotes.xml"))
    assert [x.text.strip() for x in notes_root.findall(".//w:t", nsmap)] == ["See [2] and eq. (1)."]

    html = render(project, lambda _: "")
    assert "<strong>Metric</strong>" in html
    assert "<em>Speed</em>" in html and "<code>v</code>" in html
    assert 'href="https://example.org/spec"' in html
    assert "<i>\\alpha</i>" in html or "<i>\\frac{x}{y}</i>" in html
    assert "Ref (1)" in html
    assert "&lt;raw&gt;" in html and "<raw>" not in html
    assert 'href="#footnote-1"' in html
    assert "See [2] and eq. (1)." in html


def test_table_block_inherits_and_overrides_resource_markup_and_math(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "resources": {
                "tables": [
                    {
                        "id": "plain",
                        "headers": ["**H**"],
                        "rows": [[r"**B** \(a+b\)"]],
                    },
                    {
                        "id": "with_unicode",
                        "math": "unicode",
                        "rows": [[r"\(\frac{1}{2}\)"]],
                    },
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "table", "ref": "plain", "id": "t_raw"},
                        {"type": "table", "ref": "plain", "id": "t_md", "markup": "markdown", "math": "unicode"},
                        {"type": "table", "ref": "with_unicode", "id": "t_latex", "math": "latex"},
                    ],
                }
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    t_raw, t_md, t_latex = doc.tables
    assert t_raw.cell(0, 0).text == "**H**"
    assert t_raw.cell(1, 0).text == r"**B** \(a+b\)"
    assert t_md.cell(0, 0).text == "H" and t_md.cell(0, 0).paragraphs[0].runs[0].bold is True
    assert t_md.cell(1, 0).paragraphs[0].runs[0].bold is True
    assert t_md.cell(1, 0).paragraphs[0]._p.xpath("./m:oMath/m:r/m:t/text()") == ["a+b"]
    assert t_latex.cell(0, 0).paragraphs[0]._p.xpath("./m:oMath//m:f/m:num//m:t/text()") == ["1"]


def test_table_cell_references_satisfy_mentions_before_and_require_mentions(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"tables": "global", "figures": "global"},
            "rules": [{"mentions_before": True, "require_mentions": True}],
            "footnotes": {"fn": "Details in fig. {{ref:fig1}}."},
            "resources": {
                "tables": [{"id": "t1", "rows": [["Look at {{ref:fig1}}{{footnote:fn}}"]]}],
                "figures": [{"type": "bar", "id": "fig1", "labels": ["A"], "values": [1], "caption": "C"}],
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Table {{ref:t1}} lists figures."},
                        {"type": "table", "ref": "t1"},
                        {"type": "figure", "ref": "fig1"},
                    ],
                }
            ],
        },
    )
    errors = [issue for issue in check(project) if issue.severity == "error"]
    assert errors == []


@pytest.mark.parametrize(
    "table_extra,block_extra,rows,match",
    [
        ({"markup": "markdown"}, {}, [["[ftp](ftp://example.org/path)"]], "link"),
        ({"math": "latex"}, {}, [[r"\(\frac{1}\)"]], "LaTeX"),
        ({"math": "unicode"}, {}, [[r"\(unclosed"]], "inline math"),
        ({}, {"math": "latex"}, [[r"\(\unknown{x}\)"]], "LaTeX"),
        ({}, {"markup": "markdown"}, [["![img](https://example.org/a.png)"]], "image"),
        ({}, {}, [["{{cite:missing}}"]], "unknown citation"),
        ({}, {}, [["{{ref:missing}}"]], "unknown or unnumbered reference"),
        ({}, {}, [["{{footnote:missing}}"]], "unknown footnote"),
        ({"math": "unicode"}, {}, [[r"\(x {{footnote:fn}}\)"]], "footnote"),
        ({"unknown_field": 1}, {}, [["ok"]], "Extra inputs"),
        ({}, {"unknown_field": 1}, [["ok"]], "Extra inputs"),
    ],
)
def test_bad_table_inline_syntax_and_refs_rejected_before_render(
    tmp_path, table_extra, block_extra, rows, match
):
    with pytest.raises(ConfigLoadError, match=match):
        _load(
            tmp_path,
            {
                "kind": "document",
                "footnotes": {"fn": "Note."},
                "resources": {"tables": [{"id": "t", "rows": rows, **table_extra}]},
                "sections": [{"type": "content", "content": [{"type": "table", "ref": "t", **block_extra}]}],
            },
        )


def test_markdown_table_preserves_inline_formatting_and_works_with_linked_slides(tmp_path):
    (tmp_path / "chapter.md").write_text(
        """| **Author** | *Days* |
|:-----------|-------:|
| **Ada** `v1` | [7](https://example.org/7) {{cite:ref1}} |
""",
        encoding="utf-8",
    )
    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "references": [{"id": "ref1", "text": "Source 1"}],
                "sections": [{"type": "content", "content_file": "chapter.md"}],
            }
        ),
        encoding="utf-8",
    )
    project = load_project(tmp_path / "document.json")
    table = project.config.resources.tables[0]
    assert table.markup == "markdown"
    assert table.headers == ["**Author**", "*Days*"]
    assert table.rows == [["**Ada** `v1`", "[7](https://example.org/7) {{cite:ref1}}"]]

    doc = Document(DocumentGenerator(project).generate())
    t = doc.tables[0]
    assert t.cell(0, 0).text == "Author" and t.cell(0, 0).paragraphs[0].runs[0].bold is True
    assert t.cell(0, 1).text == "Days" and t.cell(0, 1).paragraphs[0].runs[0].italic is True
    assert t.cell(1, 0).paragraphs[0].runs[0].text == "Ada" and t.cell(1, 0).paragraphs[0].runs[0].bold is True
    assert any(r.text == "v1" and r.style.name == "Docgen Code" for r in t.cell(1, 0).paragraphs[0].runs)
    assert "[1]" in t.cell(1, 1).text
    assert [rel.target_ref for rel in doc.part.rels.values() if rel.reltype == RT.HYPERLINK] == [
        "https://example.org/7"
    ]

    # Linked presentation renders visible text cleanly without raw markdown markers
    (tmp_path / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Deck",
                "source_document": "document.json",
                "slides": [{"type": "table", "ref": table.id}],
            }
        ),
        encoding="utf-8",
    )
    slides_project = load_project(tmp_path / "presentation.json")
    prs = Presentation(PresentationGenerator(slides_project).generate())
    slide_table = next(s.table for s in prs.slides[0].shapes if s.has_table)
    assert slide_table.cell(0, 0).text == "Author"
    assert "**" not in slide_table.cell(1, 0).text
