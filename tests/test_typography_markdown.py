"""Extended Russian typography non-breaking spaces and safe Markdown fixing."""

from __future__ import annotations

import json

import pytest

from docgen.checks.spacing import normalize, normalize_markdown
from docgen.cli import main


@pytest.mark.parametrize(
    "source,expected",
    [
        ("А. А. Иванов предложил метод.", "А.\u00a0А.\u00a0Иванов предложил метод."),
        ("Иванов А. А. и Петров И. И.", "Иванов\u00a0А.\u00a0А. и Петров\u00a0И.\u00a0И."),
        ("А.А. Смирнов", "А.А.\u00a0Смирнов"),
        ("Схема А. Далее показаны итоги.", "Схема А. Далее показаны итоги."),
        ("На рис. 1 и рис. {{ref:f1}} показан график.", "На рис.\u00a01 и рис.\u00a0{{ref:f1}} показан график."),
        ("В табл. 2.3 и табл. {{ref:t1}} сведены данные.", "В табл.\u00a02.3 и табл.\u00a0{{ref:t1}} сведены данные."),
        ("См. с. 42 и с. 10–15.", "См. с.\u00a042 и с.\u00a010–15."),
        ("В 2026 г. и 2020–2025 гг. Результаты точны.", "В 2026\u00a0г. и 2020–2025\u00a0гг. Результаты точны."),
        ("В {{year}} г. в г. Минск.", "В {{year}}\u00a0г. в г.\u00a0Минск."),
        ("То есть, т. е. модель, и т. д., и др.", "То есть, т.\u00a0е. модель, и\u00a0т.\u00a0д., и\u00a0др."),
        ("Приказ № 12, № {{var:num}}, § 3 и § {{ref:s1}}.", "Приказ №\u00a012, №\u00a0{{var:num}}, §\u00a03 и §\u00a0{{ref:s1}}."),
        # Protected regions are untouched
        (
            r'Код `рис. 1 № 2` и \(А. А. Иванов - рис. 1\) и [рис. 1](https://example.org/a "№ 1") https://example.org/p?a=1',
            r'Код `рис. 1 № 2` и \(А. А. Иванов - рис. 1\) и [рис. 1](https://example.org/a "№ 1") https://example.org/p?a=1',
        ),
    ],
)
def test_typography_non_breaking_spaces_and_protection(source, expected):
    result = normalize(source, typography=True)
    assert result == expected
    # Strictly idempotent
    assert normalize(result, typography=True) == expected


def test_non_typography_mode_does_not_insert_nbsp():
    text = "А. А. Иванов, рис. 1, № 5, т. е. тест."
    assert normalize(text, typography=False) == text


def test_markdown_fix_preserves_fences_math_tables_urls_and_fixes_prose(tmp_path, capsys):
    original_md = """# Заголовок  главы

А. А. Иванов  показал  "метод" - на рис. {{ref:f1}} (в 2026 г.), т. е. № 5 и др.
См. [рис. 1](https://example.org/a "№ 1") и https://example.org/x?a=1 .

{{figure:f1}}

- Пункт  "один" - табл. 1, с. 10;
  - Вложенный  пункт  § 2  
    продолжение и т. д.
1. Первый  шаг `рис. 1  № 2`.

```python
# "quotes" - А. А. Иванов  рис. 1  № 5
x  =  "test"  -  10 кг
```

```math
a  -  b = "x"
```

| Колонка  1 | Колонка  2 |
|:-----------|-----------:|
| А. А. Иванов  | 10 кг - "raw" |
"""
    md_path = tmp_path / "chapter.md"
    md_path.write_text(original_md, encoding="utf-8")
    doc_path = tmp_path / "document.json"
    doc_path.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"figures": "global"},
                "resources": {"figures": [{"type": "bar", "id": "f1", "labels": ["A"], "values": [1]}]},
                "sections": [{"type": "content", "content_file": "chapter.md"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert main(["check", str(doc_path), "--typography", "--fix", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert str(md_path.resolve()) in report["fixed"]
    assert [w for w in report["warnings"] if w["code"] == "spacing"] == []

    updated = md_path.read_text(encoding="utf-8")
    # Prose and list items were fixed
    assert "А.\u00a0А.\u00a0Иванов показал «метод» — на рис.\u00a0{{ref:f1}} (в 2026\u00a0г.), т.\u00a0е. №\u00a05 и\u00a0др." in updated
    assert "- Пункт «один» — табл.\u00a01, с.\u00a010;" in updated
    assert "  - Вложенный пункт §\u00a02  \n" in updated
    assert "    продолжение и\u00a0т.\u00a0д." in updated
    assert "1. Первый шаг `рис. 1  № 2`." in updated

    # Protected blocks remained byte-for-byte intact
    assert "# Заголовок  главы" in updated
    assert '[рис. 1](https://example.org/a "№ 1")' in updated
    assert "https://example.org/x?a=1." in updated
    assert '```python\n# "quotes" - А. А. Иванов  рис. 1  № 5\nx  =  "test"  -  10 кг\n```' in updated
    assert '```math\na  -  b = "x"\n```' in updated
    assert '| Колонка  1 | Колонка  2 |\n|:-----------|-----------:|\n| А. А. Иванов  | 10 кг - "raw" |' in updated

    # Second pass is a no-op
    assert normalize_markdown(updated, typography=True) == updated
