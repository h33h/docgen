"""Structured references, grouped citations, language ordering and page locators."""

import json

import pytest
from docx import Document

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def load(tmp_path, text, **extra):
    path = tmp_path / "source.json"
    path.write_text(json.dumps({
        "kind": "document",
        "references": [
            {"id": "english", "text": "English source.", "language": "en"},
            {"id": "rus", "type": "book", "title": "Источник", "authors": ["Иванов И. И."],
             "city": "Минск", "publisher": "Книга", "year": 2024, "pages": 135, "language": "ru"},
            {"id": "web", "type": "web", "title": "Электронный ресурс",
             "url": "https://example.org/study", "accessed": "2025-01-21", "language": "ru"},
        ],
        "sections": [
            {"type": "bibliography", "title": None},
            {"type": "content", "content": [{"type": "paragraph", "text": text}]},
        ], **extra,
    }), encoding="utf-8")
    return load_project(path)


def test_language_order_preserves_first_mention_inside_groups_and_updates_numbers(tmp_path):
    project = load(tmp_path, "A {{cite:english;rus@45}} and {{cite:via:web@12–13}}. {{cite:english}}",
                   bibliography_style={"language_order": ["ru", "en"]})
    doc = Document(DocumentGenerator(project).generate())
    assert [p.text for p in doc.paragraphs] == [
        "1 Иванов И. И. Источник. – Минск : Книга, 2024. – 135 с.",
        "2 Электронный ресурс. – URL: https://example.org/study (дата обращения: 21.01.2025).",
        "3 English source.",
        "A [3; 1, с. 45] and [цит. по: 2, с. 12–13]. [3]",
    ]


def test_alphabetic_order_and_page_label(tmp_path):
    project = load(tmp_path, "A {{cite:web;english@27}}.",
                   bibliography_style={"order": "alphabetical", "page_label": "p. "})
    doc = Document(DocumentGenerator(project).generate())
    assert doc.paragraphs[0].text == "1 English source."
    assert doc.paragraphs[-1].text == "A [2; 1, p. 27]."


@pytest.mark.parametrize("text,match", [
    ("{{cite:english;not-here@42}}", "unknown citation.*not-here"),
    ("{{cite:english@}}", "invalid citation"),
    ("{{cite:english;;web}}", "invalid citation"),
    ("{{cite:english", "invalid citation"),
])
def test_invalid_citation_in_group_is_not_ignored(tmp_path, text, match):
    with pytest.raises(ConfigLoadError, match=match):
        load(tmp_path, text)


def test_forbidden_fields_on_structured_reference(tmp_path):
    with pytest.raises(ConfigLoadError, match="typo"):
        load(tmp_path, "{{cite:web}}", references=[
            {"type": "web", "id": "web", "title": "Test", "url": "https://example.org", "typo": 12}
        ])
