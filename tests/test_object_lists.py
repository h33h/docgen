"""TDD tests for list_of_figures, list_of_tables, and list_of_listings sections (v1.4.0 Feature 2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pydantic import ValidationError

from docgen.checks import check
from docgen.cli import main
from docgen.config.document import DocumentConfig
from docgen.config.loader import load_project
from docgen.config.schema import describe
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html
from docgen.document.sections.toc import prepare_for_pdf


def _make_project(tmp_path: Path, extra_rules: list[dict] | None = None) -> Path:
    img = tmp_path / "img.png"
    Image.new("RGB", (40, 40), color=(20, 100, 180)).save(img)
    payload = {
        "kind": "document",
        "numbering": {
            "headings": True,
            "figures": "global",
            "tables": "global",
            "listings": "global",
            "figure_label": "Рисунок",
            "table_label": "Таблица",
            "listing_label": "Листинг",
        },
        "resources": {
            "figures": [
                {"id": "f1", "type": "image", "path": "img.png", "caption": "Схема архитектуры"},
                {"id": "f2", "type": "image", "path": "img.png", "caption": "Подрисунок А"},
                {"id": "f3", "type": "image", "path": "img.png", "caption": "Подрисунок Б"},
            ],
            "tables": [
                {
                    "id": "t1",
                    "headers": ["Параметр", "Значение"],
                    "rows": [["A", "1"], ["B", "2"], ["C", "3"]],
                    "caption": "Основные показатели",
                }
            ],
        },
        "sections": [
            {"type": "toc", "title": "Содержание"},
            {"type": "list_of_figures", "title": "Список иллюстраций"},
            {"type": "list_of_tables", "title": "Список таблиц"},
            {"type": "list_of_listings", "title": "Список листингов"},
            {
                "type": "content",
                "role": "chapter",
                "title": "Основная часть",
                "content": [
                    {"type": "paragraph", "text": "См. {{ref:f1}}, {{ref:fg1}}, {{ref:t1}}, {{ref:c1}}."},
                    {"type": "figure", "ref": "f1"},
                    {
                        "type": "figure_group",
                        "id": "fg1",
                        "caption": "Сравнение вариантов",
                        "subfigures": [{"ref": "f2"}, {"ref": "f3"}],
                    },
                    {"type": "table", "ref": "t1", "rows_per_page": 2},
                    {
                        "type": "code",
                        "id": "c1",
                        "language": "python",
                        "caption": "Пример кода",
                        "code": "a = 1\nb = 2\nc = 3\n",
                        "lines_per_page": 2,
                    },
                ],
            },
        ],
    }
    if extra_rules:
        payload["rules"] = extra_rules
    source = tmp_path / "document.json"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return source


def test_lists_of_figures_tables_listings_docx_bookmarks_and_prepare_for_pdf(tmp_path):
    source = _make_project(tmp_path)
    loaded = load_project(source)
    target = DocumentGenerator(loaded).generate()
    doc = Document(target)

    # All 3 list sections have cached entries with dotted right tab stops and PAGEREF fields.
    contents = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    texts = [p.text.strip() for p in contents]
    # Figures list must contain figure 1 and figure group 2 (NOT subfigure captions).
    assert "Рисунок 1 – Схема архитектуры" in texts
    assert "Рисунок 2 – Сравнение вариантов" in texts
    assert not any("Подрисунок" in t for t in texts)
    # Tables list must contain table 1 (NOT continuation caption).
    assert "Таблица 1 – Основные показатели" in texts
    assert not any("Продолжение таблицы" in t for t in texts)
    # Listings list must contain listing 1 (NOT continuation caption).
    assert "Листинг 1 – Пример кода" in texts
    assert not any("Продолжение листинга" in t for t in texts)

    # Every bookmark referenced by a PAGEREF exists and has a unique name.
    names = doc._element.xpath(".//w:bookmarkStart/@w:name")
    assert len(names) == len(set(names))
    for p in contents:
        assert p._p.xpath("./w:pPr/w:tabs/w:tab/@w:leader") == ["dot"]
        refs = p._p.xpath('.//w:instrText[contains(text(),"PAGEREF")]/text()')
        assert len(refs) == 1
        assert refs[0].strip().split()[1] in names

    # TOC field instructions use distinct table identifiers (\f F, \f T, \f L).
    instrs = doc._element.xpath(".//w:instrText/text()")
    assert any("\\f F" in s for s in instrs)
    assert any("\\f T" in s for s in instrs)
    assert any("\\f L" in s for s in instrs)

    # prepare_for_pdf strips outer TOC wrappers cleanly while retaining all PAGEREF fields.
    pdf_copy = tmp_path / "pdf_input.docx"
    prepare_for_pdf(target, pdf_copy)
    copy_doc = Document(pdf_copy)
    copy_instrs = copy_doc._element.xpath(".//w:instrText/text()")
    assert not any(s.lstrip().startswith("TOC ") for s in copy_instrs)
    pagerefs = [s for s in copy_instrs if "PAGEREF " in s]
    assert len(pagerefs) == len(contents)


def test_lists_html_preview_and_tk_preview(tmp_path):
    source = _make_project(tmp_path)
    loaded = load_project(source)
    html = render_html(loaded, lambda ref: f"data:image/png;base64,{ref}")

    assert 'class="list-of-figures"' in html
    assert 'class="list-of-tables"' in html
    assert 'class="list-of-listings"' in html
    assert "Рисунок 1 – Схема архитектуры" in html
    assert "Рисунок 2 – Сравнение вариантов" in html
    assert "Таблица 1 – Основные показатели" in html
    assert "Листинг 1 – Пример кода" in html

    # Verify links point to actual anchors in the rendered HTML.
    import re

    for cls in ("list-of-figures", "list-of-tables", "list-of-listings"):
        nav = re.search(rf'<nav class="{cls}">(.*?)</nav>', html, re.DOTALL)
        assert nav is not None
        hrefs = re.findall(r'href="#([^"]+)"', nav[1])
        assert hrefs
        for anchor in hrefs:
            assert f'id="{anchor}"' in html

    tkinter = pytest.importorskip("tkinter")
    from docgen.interfaces.desktop_preview import Preview
    from docgen.interfaces.workspace import Workspace

    try:
        root = tkinter.Tk()
        root.withdraw()
    except tkinter.TclError:
        pytest.skip("no display available for Tk")
    try:
        canvas = Preview(root)
        ws = Workspace()
        ws.open(source)
        col = ws.collection("sections", loaded.target_name)
        for sec_idx, expected in ((1, "Схема архитектуры"), (2, "Основные показатели"), (3, "Пример кода")):
            canvas.show(col, loaded, sec_idx)
            texts = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
            assert any(expected in t for t in texts)
    finally:
        root.destroy()


def test_lists_rules_structure_inspect_and_schema(tmp_path, capsys):
    rules = [
        {
            "required_sections": ["list_of_figures", "list_of_tables", "list_of_listings"],
            "order": ["toc", "list_of_figures", "list_of_tables", "list_of_listings", "chapter"],
            "section_rules": {
                "list_of_figures": {"unique": True, "title": True},
                "list_of_tables": {"unique": True, "title": True},
                "list_of_listings": {"unique": True, "title": True},
            },
        }
    ]
    source = _make_project(tmp_path, extra_rules=rules)
    loaded = load_project(source)
    errors = [i for i in check(loaded) if i.severity == "error"]
    assert errors == []

    # Out-of-order list sections fail rule check.
    bad_source = _make_project(
        tmp_path,
        extra_rules=[{"order": ["list_of_tables", "list_of_figures"]}],
    )
    bad_errors = {i.code for i in check(load_project(bad_source)) if i.severity == "error"}
    assert "section_order" in bad_errors

    # Inspect CLI reports the new sections cleanly.
    capsys.readouterr()
    assert main(["inspect", str(source), "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)
    section_types = [s["type"] for s in inspected["document"]["config"]["sections"]]
    assert section_types[:4] == ["toc", "list_of_figures", "list_of_tables", "list_of_listings"]

    # describe works for all 3 new section types.
    for name in ("list_of_figures", "list_of_tables", "list_of_listings"):
        schema = describe("section", name)
        assert schema["properties"]["type"]["const"] == name


@pytest.mark.parametrize("sec_type", ["list_of_figures", "list_of_tables", "list_of_listings"])
def test_list_sections_forbid_extra_fields(sec_type):
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DocumentConfig.model_validate(
            {"kind": "document", "sections": [{"type": sec_type, "unknown_key": True}]}
        )
