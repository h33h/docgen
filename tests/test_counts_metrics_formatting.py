"""Tests for {{count:...|plural:...}} and extended {{metric:...}} formatting modifiers."""

from __future__ import annotations

import json

import pytest
from docx import Document

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.project.statistics import format_plural
from docgen.project.variables import expand_text


@pytest.mark.parametrize(
    "count,forms,expected",
    [
        (0, ("рисунок", "рисунка", "рисунков"), "0 рисунков"),
        (1, ("рисунок", "рисунка", "рисунков"), "1 рисунок"),
        (2, ("рисунок", "рисунка", "рисунков"), "2 рисунка"),
        (4, ("рисунок", "рисунка", "рисунков"), "4 рисунка"),
        (5, ("рисунок", "рисунка", "рисунков"), "5 рисунков"),
        (11, ("рисунок", "рисунка", "рисунков"), "11 рисунков"),
        (12, ("рисунок", "рисунка", "рисунков"), "12 рисунков"),
        (14, ("рисунок", "рисунка", "рисунков"), "14 рисунков"),
        (21, ("рисунок", "рисунка", "рисунков"), "21 рисунок"),
        (22, ("рисунок", "рисунка", "рисунков"), "22 рисунка"),
        (25, ("рисунок", "рисунка", "рисунков"), "25 рисунков"),
        (111, ("рисунок", "рисунка", "рисунков"), "111 рисунков"),
        (0, ("figure", "figures"), "0 figures"),
        (1, ("figure", "figures"), "1 figure"),
        (2, ("figure", "figures"), "2 figures"),
        (21, ("figure", "figures"), "21 figures"),
    ],
)
def test_plural_rules_for_slavic_and_english(count, forms, expected):
    assert format_plural(count, forms) == expected


def test_count_plural_modifier_in_document(tmp_path):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "resources": {
                    "tables": [{"id": "t", "headers": ["A"], "rows": [["1"]]}],
                    "figures": [{"id": "f", "type": "bar", "labels": ["X"], "values": [1]}],
                },
                "references": [
                    {"id": "r1", "text": "Ref 1"},
                    {"id": "r2", "text": "Ref 2"},
                    {"id": "r3", "text": "Ref 3"},
                    {"id": "r4", "text": "Ref 4"},
                    {"id": "r5", "text": "Ref 5"},
                ],
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "paragraph",
                                "text": (
                                    "Отчёт содержит {{count:figures|plural:рисунок,рисунка,рисунков}}, "
                                    "{{count:tables|plural:таблицу,таблицы,таблиц}}, "
                                    "{{count:references|plural:источник,источника,источников}} "
                                    "({{count:figures|plural:figure,figures}}, {{count:tables}}). "
                                    "{{cite:r1;r2;r3;r4;r5}}"
                                ),
                            },
                            {"type": "figure", "ref": "f"},
                            {"type": "figure", "ref": "f"},
                            {"type": "table", "ref": "t"},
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
    assert doc.paragraphs[0].text.startswith(
        "Отчёт содержит 2 рисунка, 1 таблицу, 5 источников (2 figures, 1)."
    )


@pytest.mark.parametrize(
    "bad_token",
    [
        "{{count:figures|plural:одна}}",
        "{{count:figures|plural:a,b,c,d}}",
        "{{count:figures|plural:a,}}",
        "{{count:figures|plural:}}",
        "{{count:figures|unknown:a,b}}",
        "{{count:figures|}}",
    ],
)
def test_count_plural_rejects_invalid_modifier_arguments(tmp_path, bad_token):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [{"type": "content", "content": [{"type": "paragraph", "text": bad_token}]}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError):
        load_project(source)


@pytest.mark.parametrize(
    "template,metrics,expected",
    [
        ("{{metric:x|comma}}", {"x": 1.5}, "1,5"),
        ("{{metric:x|comma}}", {"x": 2.0}, "2"),
        ("{{metric:x|.2f}}", {"x": 1.5}, "1.50"),
        ("{{metric:x|.2f}}", {"x": 5.0}, "5.00"),
        ("{{metric:x|.0f}}", {"x": 1.6}, "2"),
        ("{{metric:x|space}}", {"x": 1234567}, "1\u00a0234\u00a0567"),
        ("{{metric:x|space}}", {"x": 12345.67}, "12\u00a0345.67"),
        ("{{metric:x|space}}", {"x": -10000.0}, "-10\u00a0000"),
        ("{{metric:x|+}}", {"x": 1.5}, "+1.5"),
        ("{{metric:x|+}}", {"x": -1.5}, "-1.5"),
        ("{{metric:x|+}}", {"x": 5.0}, "+5"),
        ("{{metric:delta|+comma:.1f}}", {"delta": 12.34}, "+12,3"),
        ("{{metric:delta|+comma:.1f}}", {"delta": -4.56}, "-4,6"),
        ("{{metric:big|+space:comma:.2f}}", {"big": 12345.6}, "+12\u00a0345,60"),
        ("{{metric:big|comma:space:.0f}}", {"big": 12345.6}, "12\u00a0346"),
        ("{{metric:delta|+.2f}}", {"delta": 3.5}, "+3.50"),
        ("{{metric:tiny|.1f}}", {"tiny": -0.0001}, "0.0"),
    ],
)
def test_metric_safe_modifiers_and_combinations(template, metrics, expected):
    assert expand_text(template, {}, metrics) == expected


@pytest.mark.parametrize(
    "bad_template",
    [
        "{{metric:x|}}",
        "{{metric:x|typo}}",
        "{{metric:x|comma:comma}}",
        "{{metric:x|.1f:.2f}}",
        "{{metric:x|++comma}}",
        "{{metric:x|.20f}}",
        "{{metric:x|comma:}}",
        "{{var:name|.1f}}",
        "{{metric:label|.1f}}",
    ],
)
def test_metric_modifiers_reject_invalid_specs(bad_template):
    with pytest.raises(ValueError):
        expand_text(bad_template, {"name": 10}, {"x": 1.5, "label": "text"})


def test_metric_modifiers_work_in_document_and_word_template(tmp_path):
    tpl = Document()
    tpl.add_paragraph("Delta: {{metric:delta|+comma:.1f}} % | Total: {{metric:total|space:comma:.2f}}")
    tpl.add_paragraph("{{content}}")
    tpl.save(tmp_path / "base.docx")

    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "base_template": "base.docx",
                "datasets": {"d": {"columns": ["v", "a", "b"], "rows": [[10000, 15.24, 10.0], [15000, 15.24, 10.0]]}},
                "metrics": {
                    "total": {"operation": "sum", "source": "d.v"},
                    "mean_a": {"operation": "mean", "source": "d.a"},
                    "mean_b": {"operation": "mean", "source": "d.b"},
                    "delta": {"operation": "subtract", "source": "mean_a", "other": "mean_b"},
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "paragraph",
                                "text": "Рост {{metric:delta|+comma:.1f}}, сумма {{metric:total|space}}.",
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
    assert loaded.metrics["total"] == 25000
    doc = Document(DocumentGenerator(loaded).generate())
    assert doc.paragraphs[0].text == "Delta: +5,2 % | Total: 25\u00a0000,00"
    assert doc.paragraphs[1].text == "Рост +5,2, сумма 25\u00a0000."
