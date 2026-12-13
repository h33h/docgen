"""Tests for GlossarySection and RuleSet abbreviation checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import describe
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def test_glossary_section_list_and_table_layouts_and_sorting(tmp_path):
    source = tmp_path / "document.json"
    entries = [
        {"term": "СУБД", "definition": "система управления базами данных {{cite:s1}}"},
        {"term": "API", "definition": "программный интерфейс приложения"},
        {"term": "БД", "definition": "база данных"},
    ]
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "references": [{"id": "s1", "text": "Источник 1."}],
                "sections": [
                    {
                        "type": "glossary",
                        "title": "Перечень сокращений",
                        "entries": entries,
                        "sort": "alphabetical",
                        "layout": "list",
                    },
                    {
                        "type": "glossary",
                        "title": "Термины таблицей",
                        "entries": entries,
                        "sort": "none",
                        "layout": "table",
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

    # Section 1: alphabetical list layout
    texts = [p.text for p in doc.paragraphs]
    assert texts[0] == "Перечень сокращений"
    assert texts[1] == "API – программный интерфейс приложения"
    assert texts[2] == "БД – база данных"
    assert texts[3] == "СУБД – система управления базами данных [1]"

    # Section 2: unsorted table layout
    assert len(doc.tables) == 1
    rows = [[cell.text for cell in row.cells] for row in doc.tables[0].rows]
    assert rows == [
        ["СУБД", "система управления базами данных [1]"],
        ["API", "программный интерфейс приложения"],
        ["БД", "база данных"],
    ]

    html = render(loaded, lambda _: "")
    assert '<dl class="glossary">' in html
    assert "<dt>API</dt><dd>программный интерфейс приложения</dd>" in html
    assert "glossary-table" in html
    assert "entries" in describe("section", "glossary")["properties"]


def test_glossary_external_json_entries_dependencies_and_path_confinement(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    glossary_file = project_dir / "terms.json"
    glossary_file.write_text(
        json.dumps([{"term": "KPI", "definition": "Ключевой показатель для {{project}}"}], ensure_ascii=False),
        encoding="utf-8",
    )
    source = project_dir / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": {"project": "диплома"},
                "sections": [{"type": "glossary", "title": "Сокращения", "entries": "terms.json"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    assert glossary_file.resolve() in loaded.dependencies
    doc = Document(DocumentGenerator(loaded).generate())
    assert "KPI – Ключевой показатель для диплома" in [p.text for p in doc.paragraphs]

    # Outside path and symlink rejected
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps([{"term": "X", "definition": "Y"}]), encoding="utf-8")
    link = project_dir / "escape.json"
    link.symlink_to(outside)
    for bad in ("../outside.json", "escape.json"):
        source.write_text(
            json.dumps({"kind": "document", "sections": [{"type": "glossary", "entries": bad}]}),
            encoding="utf-8",
        )
        with pytest.raises(ConfigLoadError):
            load_project(source)


def test_glossary_validation_errors(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [
                    {
                        "type": "glossary",
                        "entries": [
                            {"term": "API", "definition": "One"},
                            {"term": "api", "definition": "Duplicate"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="duplicate glossary term"):
        load_project(source)


def test_check_abbreviations_rule_detects_undefined_and_respects_glossary_expansion_and_ignore(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [
                    {
                        "check_abbreviations": True,
                        "ignore_abbreviations": ["ГОСТ"],
                    }
                ],
                "sections": [
                    {
                        "type": "glossary",
                        "title": "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ",
                        "entries": [{"term": "СУБД", "definition": "система управления базами данных"}],
                    },
                    {
                        "type": "content",
                        "title": "ВВЕДЕНИЕ",
                        "content": [
                            {
                                "type": "paragraph",
                                "text": (
                                    "В главе IV используется СУБД по ГОСТ, а также программный интерфейс (API), "
                                    "интерфейс передачи состояния (далее — REST), "
                                    "ORM (Object-Relational Mapping) и "
                                    "SDK — комплект средств разработки. "
                                    "Далее упоминаются API, REST, ORM, SDK и нерасшифрованная JSON."
                                ),
                            },
                            {
                                "type": "paragraph",
                                "markup": "markdown",
                                "text": "В коде `YAML` игнорируется, а ссылка https://example.org/XML не считается. Повтор JSON не дублируется.",
                            },
                            {
                                "type": "paragraph",
                                "text": "Сначала GRPC без расшифровки, затем удалённый вызов процедур (GRPC).",
                            },
                        ],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    issues = [i for i in check(loaded) if i.code == "undefined_abbreviation"]
    flagged = [i.message for i in issues]
    assert len(issues) == 2
    assert any("JSON" in m for m in flagged)
    assert any("GRPC" in m for m in flagged)
    assert all(i.severity == "error" for i in issues)


def test_check_abbreviations_rejected_on_presentation(tmp_path):
    source = tmp_path / "presentation.json"
    source.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Deck",
                "rules": [{"check_abbreviations": True}],
                "slides": [{"type": "title"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="document"):
        load_project(source)
