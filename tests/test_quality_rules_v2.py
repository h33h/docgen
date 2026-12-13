"""Tests for HeadingRules (min_subsections, forbid_consecutive) and RuleSet.forbid_unused."""

from __future__ import annotations

import json

import pytest
from PIL import Image

from docgen.checks import check
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project


def test_min_subsections_flags_single_child_at_any_depth(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"headings": {"min_subsections": 2}}],
                "sections": [
                    {
                        "type": "content",
                        "title": "Введение",
                        "content": [{"type": "paragraph", "text": "Без подразделов — допустимо."}],
                    },
                    {
                        "type": "content",
                        "title": "Глава 1",
                        "content": [
                            {"type": "paragraph", "text": "Вводный текст."},
                            {"type": "heading", "level": 2, "text": "Единственный подраздел 1.1"},
                            {"type": "paragraph", "text": "Текст 1.1."},
                        ],
                    },
                    {
                        "type": "content",
                        "title": "Глава 2",
                        "content": [
                            {"type": "paragraph", "text": "Вводный текст главы 2."},
                            {"type": "heading", "level": 2, "text": "Подраздел 2.1"},
                            {"type": "paragraph", "text": "Вводный текст 2.1."},
                            {"type": "heading", "level": 3, "text": "Единственный пункт 2.1.1"},
                            {"type": "paragraph", "text": "Текст 2.1.1."},
                            {"type": "heading", "level": 2, "text": "Подраздел 2.2"},
                            {"type": "paragraph", "text": "Текст 2.2."},
                        ],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    issues = [i for i in check(loaded) if i.code == "min_subsections"]
    assert len(issues) == 2
    assert {i.path for i in issues} == {"sections.1.title", "sections.2.content.1"}
    assert all(i.severity == "error" for i in issues)


@pytest.mark.parametrize("bad_value", [0, 1, -2])
def test_min_subsections_rejects_values_below_two(tmp_path, bad_value):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"headings": {"min_subsections": bad_value}}],
                "sections": [{"type": "content", "content": []}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError):
        load_project(source)


def test_forbid_consecutive_headings_flags_missing_prose_and_allows_generated_sections(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"headings": {"forbid_consecutive": True}}],
                "sections": [
                    {"type": "toc", "title": "Содержание"},
                    {
                        "type": "glossary",
                        "title": "Сокращения",
                        "entries": [{"term": "БД", "definition": "база данных"}],
                    },
                    {
                        "type": "content",
                        "title": "Глава 1",
                        "content": [
                            {"type": "heading", "level": 2, "text": "Сразу подраздел 1.1"},
                            {"type": "paragraph", "text": "Нормальный текст."},
                            {"type": "heading", "level": 2, "text": "Подраздел 1.2"},
                            {"type": "page_break"},
                            {"type": "heading", "level": 3, "text": "Сразу после разрыва"},
                            {"type": "paragraph", "text": "Текст."},
                        ],
                    },
                    {"type": "bibliography", "title": "Список источников"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    issues = [i for i in check(loaded) if i.code == "consecutive_headings"]
    assert [i.path for i in issues] == ["sections.2.content.0", "sections.2.content.4"]
    assert all(i.severity == "error" for i in issues)


def test_forbid_unused_promotes_unused_items_to_errors_and_detects_unused_footnotes(tmp_path):
    Image.new("RGB", (10, 10)).save(tmp_path / "used.png")
    Image.new("RGB", (10, 10)).save(tmp_path / "unused.png")
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"forbid_unused": ["references", "tables", "figures", "footnotes"]}],
                "references": [
                    {"id": "used_ref", "text": "Used"},
                    {"id": "unused_ref", "text": "Unused"},
                ],
                "footnotes": {
                    "used_fn": "Used footnote",
                    "unused_fn": "Unused footnote",
                },
                "resources": {
                    "tables": [
                        {"id": "used_tbl", "headers": ["A"], "rows": [["1"]]},
                        {"id": "unused_tbl", "headers": ["B"], "rows": [["2"]]},
                    ],
                    "figures": [
                        {"id": "used_fig", "type": "image", "path": "used.png"},
                        {"id": "unused_fig", "type": "image", "path": "unused.png"},
                    ],
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "paragraph", "text": "См. {{cite:used_ref}}{{footnote:used_fn}}."},
                            {"type": "table", "ref": "used_tbl"},
                            {"type": "figure", "ref": "used_fig"},
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    issues = check(loaded)
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]

    # No duplicate warning alongside promoted errors
    assert not any(i.code in {"unused_reference", "unused_resource", "unused_footnote"} for i in warnings)
    assert {(i.code, i.path) for i in errors} == {
        ("unused_reference", "references.1"),
        ("unused_resource", "resources.tables.1"),
        ("unused_resource", "resources.figures.1"),
        ("unused_footnote", "footnotes.unused_fn"),
    }
    assert main(["check", str(source)]) == 1


def test_forbid_unused_validation_and_presentation_support(tmp_path):
    # Duplicate items rejected
    doc = tmp_path / "document.json"
    doc.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"forbid_unused": ["figures", "figures"]}],
                "sections": [{"type": "content", "content": []}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="duplicate"):
        load_project(doc)

    # References/footnotes rejected on presentation
    deck = tmp_path / "presentation.json"
    deck.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Deck",
                "rules": [{"forbid_unused": ["references"]}],
                "slides": [{"type": "title"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="document"):
        load_project(deck)

    # Figures/tables work on presentation
    deck.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Deck",
                "rules": [{"forbid_unused": ["figures", "tables"]}],
                "resources": {
                    "tables": [{"id": "t_unused", "headers": ["A"], "rows": [["1"]]}],
                    "figures": [{"id": "f_unused", "type": "bar", "labels": ["X"], "values": [1]}],
                },
                "slides": [{"type": "title"}],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(deck)
    errors = [i for i in check(loaded) if i.severity == "error"]
    assert {(i.code, i.path) for i in errors} == {
        ("unused_resource", "resources.tables.0"),
        ("unused_resource", "resources.figures.0"),
    }
