"""Tests for automatic table break computation (--fix-tables)."""

from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from docgen.cli import main
from docgen.pdf import PdfRenderer


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class _SimulatedPaginator(PdfRenderer):
    """Deterministic fake PDF engine that paginates DOCX paragraphs and tables by line budget."""

    label = "Simulated"

    def __init__(self, max_lines_per_page: int = 8):
        self.max_lines = max_lines_per_page
        self.calls = 0

    def convert(self, source: Path, target: Path) -> list[str]:
        self.calls += 1
        doc = Document(source)
        pages: list[list[str]] = [[]]
        used = 0

        def new_page():
            nonlocal used
            if pages[-1]:
                pages.append([])
            used = 0

        for child in doc._element.body:
            tag = child.tag
            if tag == qn("w:p"):
                ppr = child.find(qn("w:pPr"))
                if ppr is not None and ppr.find(qn("w:pageBreakBefore")) is not None:
                    new_page()
                text = "".join(t.text or "" for t in child.iter(qn("w:t"))).strip()
                if text:
                    if used + 1 > self.max_lines:
                        new_page()
                    pages[-1].append(text)
                    used += 1
            elif tag == qn("w:tbl"):
                rows = child.findall(qn("w:tr"))
                if not rows:
                    continue
                header_texts = []
                body_rows = []
                for tr in rows:
                    trpr = tr.find(qn("w:trPr"))
                    is_hdr = trpr is not None and trpr.find(qn("w:tblHeader")) is not None
                    row_text = " ".join(
                        "".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
                        for tc in tr.findall(qn("w:tc"))
                    ).strip()
                    if is_hdr:
                        header_texts.append(row_text)
                    else:
                        body_rows.append(row_text)
                hdr_lines = len(header_texts)
                if used + hdr_lines + 1 > self.max_lines:
                    new_page()
                pages[-1].extend(header_texts)
                used += hdr_lines
                for row_text in body_rows:
                    if used + 1 > self.max_lines:
                        new_page()
                        pages[-1].extend(header_texts)
                        used += hdr_lines
                    pages[-1].append(row_text)
                    used += 1

        target.write_bytes(b"%PDF-1.4\n")
        return ["\n".join(lines) for lines in pages if lines]


def test_fix_tables_computes_minimal_breaks_and_clears_continuation(tmp_path, monkeypatch, capsys):
    rows = [[f"Row {i}", f"Val {i}"] for i in range(1, 16)]
    source = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"tables": "global"},
            "resources": {
                "tables": [
                    {
                        "id": "metrics",
                        "headers": ["Name", "Score"],
                        "rows": rows,
                        "caption": "Evaluation results",
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Results",
                    "content": [{"type": "table", "ref": "metrics"}],
                }
            ],
        },
    )
    paginator = _SimulatedPaginator(max_lines_per_page=8)
    monkeypatch.setattr("docgen.checks.layout.resolve", lambda ext, engine=None: paginator)
    monkeypatch.setattr("docgen.checks.tables.resolve", lambda ext, engine=None: paginator)

    # Before fix: table_continuation is reported
    assert main(["check", str(source), "--layout", "--json"]) == 0
    before = json.loads(capsys.readouterr().out)
    assert any(w["code"] == "table_continuation" for w in before["warnings"])

    # Run --layout --fix-tables
    assert main(["check", str(source), "--layout", "--fix-tables", "--json"]) == 0
    after = json.loads(capsys.readouterr().out)
    assert str(source.resolve()) in after["fixed"]
    assert not any(w["code"] == "table_continuation" for w in after["warnings"])

    updated = json.loads(source.read_text(encoding="utf-8"))
    breaks = updated["sections"][0]["content"][0]["break_before_rows"]
    # Page 1: title (1) + caption (1) + header (1) + 5 rows = 8 lines -> break at 5
    # Page 2: cont caption (1) + header (1) + 6 rows = 8 lines -> break at 11
    # Page 3: cont caption (1) + header (1) + 4 rows = 6 lines -> fits!
    assert breaks == [5, 11]


def test_fix_tables_respects_vertical_merges_and_external_content_file(tmp_path, monkeypatch, capsys):
    rows = [
        ["" if i in (4, 5, 6) else f"Row {i + 1}", f"Val {i + 1}"]
        for i in range(12)
    ]
    _write(
        tmp_path / "content/chapter.json",
        [{"type": "table", "ref": "merged_tbl", "rows_per_page": 10}],
    )
    source = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"tables": "global"},
            "resources": {
                "tables": [
                    {
                        "id": "merged_tbl",
                        "headers": ["Group", "Detail"],
                        "rows": rows,
                        "caption": "Grouped table",
                        # Header is row 0; body rows 3..6 are table rows 4..7 (merge spans body indices 3,4,5,6)
                        "merges": [{"row": 4, "column": 0, "row_span": 4, "column_span": 1}],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Analysis",
                    "content_file": "content/chapter.json",
                }
            ],
        },
    )
    paginator = _SimulatedPaginator(max_lines_per_page=8)
    monkeypatch.setattr("docgen.checks.layout.resolve", lambda ext, engine=None: paginator)
    monkeypatch.setattr("docgen.checks.tables.resolve", lambda ext, engine=None: paginator)

    assert main(["check", str(source), "--layout", "--fix-tables", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert not any(w["code"] == "table_continuation" for w in result["warnings"])
    chapter_path = (tmp_path / "content/chapter.json").resolve()
    assert str(chapter_path) in result["fixed"]

    chapter_data = json.loads(chapter_path.read_text(encoding="utf-8"))
    block = chapter_data[0]
    assert "rows_per_page" not in block
    breaks = block["break_before_rows"]
    # Natural break would be 5, which falls INSIDE body merge [3..7); must back off to 3!
    assert breaks[0] == 3
    assert all(not (3 < b < 7) for b in breaks)
    # Must remain valid under full loader
    assert main(["validate", str(source)]) == 0
