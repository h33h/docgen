"""Lettered and per-level list styles, block format overrides, and list punctuation checks."""

from __future__ import annotations

import json

import pytest
from docx import Document

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def _load(tmp_path, payload):
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return load_project(path)


def _markers(doc: Document, paragraphs):
    numbering = doc.part.numbering_part.element
    result = []
    for paragraph in paragraphs:
        num_pr = paragraph._p.pPr.numPr
        num_id = num_pr.numId.val
        ilvl = num_pr.ilvl.val
        abstract_id = numbering.xpath(f'./w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')[0]
        marker = numbering.xpath(
            f'./w:abstractNum[@w:abstractNumId="{abstract_id}"]/w:lvl[@w:ilvl="{ilvl}"]/w:lvlText/@w:val'
        )[0]
        result.append(marker)
    return result


def test_letter_numbered_list_uses_custom_russian_alphabet_and_start(tmp_path):
    gost_alphabet = "абвгдежиклмнпрстуфхцшщэюя"
    items = [f"пункт {i}" for i in range(1, 10)]
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "lists": {
                    "letter_alphabet": gost_alphabet,
                    "letter_suffix": ")",
                },
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "numbered_list", "format": "letter", "items": items},
                        {"type": "numbered_list", "format": "letter", "start": 8, "items": ["восьмой", "девятый"]},
                    ],
                }
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    assert [p.text for p in doc.paragraphs[:9]] == items
    # Skips ё and з -> 8th item is и), 9th is к)
    assert _markers(doc, doc.paragraphs[:9]) == ["а)", "б)", "в)", "г)", "д)", "е)", "ж)", "и)", "к)"]
    assert _markers(doc, doc.paragraphs[9:11]) == ["и)", "к)"]

    html = render(project, lambda _: "")
    assert 'class="letter-list"' in html
    assert 'data-marker="а)"' in html
    assert 'data-marker="и)"' in html
    assert 'data-marker="з)"' not in html


def test_per_level_list_styles_control_markers_formats_and_block_override(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "lists": {
                    "bullet": "•",
                    "number_suffix": ".",
                    "letter_alphabet": "абвгдеж",
                    "letter_suffix": ")",
                    "levels": {
                        "0": {"bullet": "–", "number_format": "letter", "letter_suffix": ")"},
                        "1": {"bullet": "◦", "number_format": "decimal", "number_suffix": ")"},
                    },
                },
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "bullet_list", "level": 0, "items": ["B0"]},
                        {"type": "bullet_list", "level": 1, "items": ["B1"]},
                        {"type": "bullet_list", "level": 2, "items": ["B2"]},
                        {"type": "numbered_list", "level": 0, "items": ["L0a", "L0b"]},
                        {"type": "numbered_list", "level": 1, "items": ["N1"]},
                        {"type": "numbered_list", "level": 0, "format": "decimal", "items": ["Override0"]},
                    ],
                }
            ],
        },
    )
    doc = Document(DocumentGenerator(project).generate())
    by_text = {p.text: p for p in doc.paragraphs}
    assert _markers(doc, [by_text["B0"], by_text["B1"], by_text["B2"]]) == ["–", "◦", "•"]
    assert _markers(doc, [by_text["L0a"], by_text["L0b"]]) == ["а)", "б)"]
    assert _markers(doc, [by_text["N1"]]) == ["%2)"]
    assert _markers(doc, [by_text["Override0"]]) == ["%1."]

    html = render(project, lambda _: "")
    assert 'ul[data-level="0"]' in html and 'ul[data-level="1"]' in html
    assert 'data-marker="а)"' in html and 'data-marker="б)"' in html
    assert 'ol[data-level="1"]' in html


def test_list_punctuation_rule_checks_case_semicolons_period_and_nesting(tmp_path):
    valid = _load(
        tmp_path,
        {
            "kind": "document",
            "references": [{"id": "s", "text": "Source"}],
            "footnotes": {"n": "Detail."},
            "rules": [{"list_punctuation": True}],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "bullet_list", "level": 0, "items": ["первый пункт {{cite:s}};", "HTTP-протокол:"]},
                        {"type": "numbered_list", "level": 1, "items": ["подпункт один;", "подпункт два;"]},
                        {"type": "bullet_list", "level": 0, "items": ["финальный пункт{{footnote:n}}."]},
                    ],
                }
            ],
        },
    )
    assert [i for i in check(valid) if i.severity == "error"] == []

    invalid = _load(
        tmp_path,
        {
            "kind": "document",
            "rules": [{"list_punctuation": True}],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "bullet_list",
                            "items": ["Заглавная без точки с запятой", "строчная в конце;"],
                        }
                    ],
                }
            ],
        },
    )
    errors = [(i.code, i.path) for i in check(invalid) if i.severity == "error"]
    assert ("list_case", "sections.0.content.0.items.0") in errors
    assert ("list_punctuation", "sections.0.content.0.items.0") in errors
    assert ("list_punctuation", "sections.0.content.0.items.1") in errors

    # Granular object can turn off lowercase_start while still checking ; and .
    granular = _load(
        tmp_path,
        {
            "kind": "document",
            "rules": [{"list_punctuation": {"lowercase_start": False, "item_semicolon": True, "final_period": True}}],
            "sections": [
                {
                    "type": "content",
                    "content": [{"type": "numbered_list", "items": ["Первый;", "Второй."]}],
                }
            ],
        },
    )
    assert [i for i in check(granular) if i.severity == "error"] == []


@pytest.mark.parametrize(
    "payload,match",
    [
        (
            {
                "kind": "document",
                "style_profile": {"kind": "document_style", "lists": {"letter_alphabet": "aba"}},
                "sections": [{"type": "content", "content": []}],
            },
            "letter_alphabet",
        ),
        (
            {
                "kind": "document",
                "style_profile": {"kind": "document_style", "lists": {"letter_alphabet": "a1"}},
                "sections": [{"type": "content", "content": []}],
            },
            "letter_alphabet",
        ),
        (
            {
                "kind": "document",
                "style_profile": {"kind": "document_style", "lists": {"levels": {"9": {"bullet": "-"}}}},
                "sections": [{"type": "content", "content": []}],
            },
            "less than or equal to 8",
        ),
        (
            {
                "kind": "document",
                "style_profile": {"kind": "document_style", "lists": {"letter_alphabet": "ab"}},
                "sections": [
                    {"type": "content", "content": [{"type": "numbered_list", "format": "letter", "items": ["1", "2", "3"]}]}
                ],
            },
            "letter_alphabet",
        ),
        (
            {
                "kind": "document",
                "sections": [
                    {"type": "content", "content": [{"type": "numbered_list", "format": "roman", "items": ["1"]}]}
                ],
            },
            "format",
        ),
        (
            {
                "kind": "document",
                "rules": [{"list_punctuation": {"unknown": True}}],
                "sections": [{"type": "content", "content": []}],
            },
            "Extra inputs",
        ),
        (
            {
                "kind": "presentation",
                "title": "Deck",
                "slides": [{"type": "title"}],
                "rules": [{"list_punctuation": True}],
            },
            "document",
        ),
    ],
)
def test_bad_list_options_and_rules_rejected(tmp_path, payload, match):
    with pytest.raises(ConfigLoadError, match=match):
        _load(tmp_path, payload)
