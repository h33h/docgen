"""Heading all_caps, chapter_prefix, appendix_status, and appendix_in_toc in DOCX, TOC, and HTML."""

from __future__ import annotations

import json

import pytest
from docx import Document

from docgen.checks.layout import layout_issues
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def _load(tmp_path, payload):
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return load_project(path)


def test_all_caps_applies_ooxml_caps_and_css_uppercase(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "styles": {
                    "heading_1": {"all_caps": True},
                    "heading_2": {"all_caps": False},
                },
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Введение",
                    "content": [
                        {"type": "heading", "level": 1, "text": "Unlisted", "include_in_toc": False},
                        {"type": "heading", "level": 2, "text": "Subheading"},
                    ],
                }
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    h1 = doc.styles["Heading 1"]
    unlisted = doc.styles["Docgen Unlisted Heading 1"]
    h2 = doc.styles["Heading 2"]
    body = doc.styles["Normal"]

    assert h1.font.all_caps is True
    assert h1.element.xpath("./w:rPr/w:caps")
    assert unlisted.font.all_caps is True
    assert h2.font.all_caps is False
    assert h2.element.xpath('./w:rPr/w:caps[@w:val="0"]')
    assert body.font.all_caps is None

    html = render(project, lambda _: "")
    assert ".docgen-doc h1 {" in html and "text-transform:uppercase" in html
    assert ".docgen-doc h2 {" in html and "text-transform:none" in html


def test_chapter_prefix_appendix_status_and_appendix_in_toc(tmp_path):
    payload = {
        "kind": "document",
        "numbering": {
            "headings": True,
            "chapter_prefix": "ГЛАВА ",
            "appendix_in_toc": True,
        },
        "sections": [
            {"type": "toc", "title": "Содержание", "max_level": 2},
            {
                "type": "content",
                "role": "intro",
                "title": "Введение",
                "content": [{"type": "paragraph", "text": "См. главу {{ref:ch1}} и приложение {{ref:app1}}."}],
            },
            {
                "type": "content",
                "role": "chapter",
                "id": "ch1",
                "title": "Обзор методов",
                "content": [
                    {"type": "heading", "level": 2, "text": "Постановка задачи"},
                    {"type": "heading", "level": 1, "text": "Архитектура"},
                ],
            },
            {
                "type": "content",
                "role": "appendix",
                "id": "app1",
                "title": "Схема алгоритма",
                "appendix_status": "(обязательное)",
                "page_break_before": True,
                "content": [{"type": "paragraph", "text": "Содержимое приложения."}],
            },
        ],
    }
    project = _load(tmp_path, payload)
    doc = Document(DocumentGenerator(project).generate())

    toc_entries = [p.text.strip() for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert toc_entries == [
        "Введение",
        "ГЛАВА 1 Обзор методов",
        "1.1 Постановка задачи",
        "ГЛАВА 2 Архитектура",
        "Приложение А Схема алгоритма",
    ]
    assert any(r"\f" in value for value in doc._element.xpath('.//w:instrText[starts-with(text(),"TOC ")]/text()'))
    tc_fields = doc._element.xpath('.//w:instrText[contains(text(),"TC ")]/text()')
    assert len(tc_fields) == 1
    assert 'TC "Приложение А Схема алгоритма" \\l 1' in tc_fields[0]

    appendix_labels = [p.text for p in doc.paragraphs if p.style.name == "Docgen Appendix Label"]
    assert appendix_labels == ["Приложение А", "(обязательное)"]

    # Heading text itself does not leak TC instructions, and {{ref:...}} stays numeric/letter only
    non_toc = [p.text for p in doc.paragraphs if p.style.name != "Docgen Contents"]
    assert "См. главу 1 и приложение А." in non_toc
    assert "ГЛАВА 1 Обзор методов" in non_toc
    assert "1.1 Постановка задачи" in non_toc
    assert "ГЛАВА 2 Архитектура" in non_toc
    assert "Схема алгоритма" in non_toc

    html = render(project, lambda _: "")
    nav = html.split("<nav>", 1)[1].split("</nav>", 1)[0]
    assert "ГЛАВА 1 Обзор методов" in nav
    assert "1.1 Постановка задачи" in nav
    assert "Приложение А Схема алгоритма" in nav
    assert '<p class="appendix-label">(обязательное)</p>' in html

    # Layout page_limits locates prefixed chapter titles cleanly
    payload["rules"] = [{"limits": [{"measure": "pages", "role": "chapter", "minimum": 1, "maximum": 1}]}]
    checked = _load(tmp_path, payload)
    issues = list(layout_issues(checked, ["Содержание", "Введение", "ГЛАВА 1 Обзор методов\nТекст", "Схема алгоритма"]))
    assert [i for i in issues if i.code in {"page_boundary", "limit.pages"}] == []


def test_appendix_in_toc_false_keeps_default_toc_without_label(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"headings": True, "appendix_in_toc": False},
            "sections": [
                {"type": "toc", "title": "Содержание"},
                {
                    "type": "content",
                    "role": "appendix",
                    "title": "Исходные данные",
                    "appendix_status": "(справочное)",
                    "content": [],
                },
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    toc_entries = [p.text.strip() for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert toc_entries == ["Исходные данные"]
    assert not doc._element.xpath('.//w:instrText[contains(text(),"TC ")]')

    html = render(project, lambda _: "")
    nav = html.split("<nav>", 1)[1].split("</nav>", 1)[0]
    assert ">Исходные данные</a>" in nav
    assert "Приложение А Исходные данные" not in nav


@pytest.mark.parametrize(
    "section,match",
    [
        ({"type": "content", "role": "chapter", "title": "Ch", "appendix_status": "(обязательное)", "content": []}, "appendix"),
        ({"type": "content", "title": "Plain", "appendix_status": "(справочное)", "content": []}, "appendix"),
        ({"type": "content", "role": "appendix", "title": "App", "appendix_status": "   ", "content": []}, "empty"),
    ],
)
def test_appendix_status_validation(tmp_path, section, match):
    with pytest.raises(ConfigLoadError, match=match):
        _load(tmp_path, {"kind": "document", "sections": [section]})
