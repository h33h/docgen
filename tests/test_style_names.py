"""Tests for localized (style_locale) and custom (style_names) Word style names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Pt
from PIL import Image
from pydantic import ValidationError

from docgen.cli import main
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import load_project
from docgen.document import DocumentGenerator


def _write_json(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_style_locale_defaults_to_en_and_ru_preset_uses_russian_names():
    default = DocumentStyleProfile(kind="document_style")
    assert default.style_locale == "en"
    assert default.style_name("body") == "Normal"
    assert default.style_name("figure") == "Docgen Figure"
    assert default.style_name("figure_caption") == "Docgen Figure Caption"
    assert default.heading_style_name(1, True) == "Heading 1"
    assert default.heading_style_name(1, False) == "Docgen Unlisted Heading 1"
    assert default.inline_style_name(True, False) == "Docgen Code"

    ru = DocumentStyleProfile.model_validate({"kind": "document_style", "style_locale": "ru"})
    assert ru.style_name("body") == "Normal"
    assert ru.heading_style_name(1, True) == "Heading 1"
    assert ru.style_name("figure") == "Рисунок"
    assert ru.style_name("figure_caption") == "Подпись рисунка"
    assert ru.style_name("table_caption") == "Подпись таблицы"
    assert ru.heading_style_name(1, False) == "Заголовок без оглавления 1"
    assert ru.inline_style_name(True, False) == "Встроенный код"
    assert all(not name.startswith("Docgen") for key, name in ru.resolved_style_names().items())


def test_custom_style_names_validation_and_conflicts():
    custom = DocumentStyleProfile.model_validate(
        {
            "kind": "document_style",
            "style_locale": "ru",
            "style_names": {
                "figure": "Иллюстрация",
                "table_caption": "Название таблицы",
                "unlisted_heading_1": "Служебный заголовок 1",
                "inline_code": "Код",
            },
        }
    )
    assert custom.style_name("figure") == "Иллюстрация"
    assert custom.style_name("table_caption") == "Название таблицы"
    assert custom.heading_style_name(1, False) == "Служебный заголовок 1"
    assert custom.inline_style_name(True, False) == "Код"
    # Unchanged roles still come from the ru preset.
    assert custom.style_name("figure_caption") == "Подпись рисунка"

    # Unknown role key rejected.
    with pytest.raises(ValidationError):
        DocumentStyleProfile.model_validate({"kind": "document_style", "style_names": {"unknown_role": "X"}})

    # Built-in role key rejected.
    with pytest.raises(ValidationError):
        DocumentStyleProfile.model_validate({"kind": "document_style", "style_names": {"body": "Обычный"}})

    # Duplicate resolved style names rejected.
    with pytest.raises(ValidationError, match="duplicate"):
        DocumentStyleProfile.model_validate(
            {
                "kind": "document_style",
                "style_names": {"figure": "Общий стиль", "figure_caption": "общий стиль"},
            }
        )

    # Colliding with built-in Word style names rejected.
    with pytest.raises(ValidationError, match="reserved"):
        DocumentStyleProfile.model_validate(
            {"kind": "document_style", "style_names": {"figure": "Normal"}}
        )
    with pytest.raises(ValidationError, match="reserved"):
        DocumentStyleProfile.model_validate(
            {"kind": "document_style", "style_names": {"unlisted_heading_1": "Heading 1"}}
        )


def test_docx_generation_with_russian_locale_uses_zero_docgen_visible_styles(tmp_path):
    img = tmp_path / "img.png"
    Image.new("RGB", (60, 40), color=(50, 100, 150)).save(img)

    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "style_locale": "ru",
                "style_names": {"figure": "Иллюстрация"},
                "header": {"left": "Отчёт"},
                "footer": {"right": "Стр. {{field:page}}"},
            },
            "footnotes": {"fn1": "Пояснение в сноске."},
            "references": [{"id": "ref1", "text": "Иванов А. А. Книга. 2026."}],
            "resources": {
                "tables": [{"id": "t1", "headers": ["A"], "rows": [["1"]], "caption": "Таблица данных"}],
                "figures": [{"id": "f1", "type": "image", "path": "img.png", "caption": "Схема"}],
            },
            "sections": [
                {"type": "toc", "title": "Содержание"},
                {
                    "type": "content",
                    "title": "Введение",
                    "content": [
                        {
                            "type": "paragraph",
                            "markup": "markdown",
                            "text": "Текст с `кодом`, [ссылкой](https://example.org), цитатой {{cite:ref1}} и сноской{{footnote:fn1}}.",
                        },
                        {"type": "heading", "level": 2, "text": "Служебный подзаголовок", "include_in_toc": False},
                        {"type": "bullet_list", "items": ["Пункт"]},
                        {"type": "blockquote", "text": "Цитата", "attribution": "Автор"},
                        {"type": "callout", "variant": "note", "title": "Заметка", "text": "Содержимое"},
                        {"type": "table", "ref": "t1", "note": "Примечание к таблице"},
                        {"type": "figure", "ref": "f1"},
                        {"type": "code", "caption": "Пример кода", "code": "x = 1\n"},
                        {"type": "formula", "expression": "a + b", "explanations": ["a — слагаемое"]},
                        {
                            "type": "form",
                            "rows": [[{"text": "Подпись", "bold": True}]],
                        },
                    ],
                },
                {"type": "glossary", "title": "Термины", "entries": [{"term": "ИИ", "definition": "Интеллект"}]},
                {"type": "bibliography", "title": "Список источников"},
            ],
        },
    )

    out = DocumentGenerator(load_project(source)).generate()
    doc = Document(out)

    # Every visible style created by docgen has Russian names, never "Docgen ...".
    visible_names = [s.name for s in doc.styles if not s.hidden]
    assert not any(name.startswith("Docgen") for name in visible_names), [
        n for n in visible_names if n.startswith("Docgen")
    ]

    # Spot-check actual paragraphs and runs use the localized/custom styles.
    by_text = {p.text.strip(): p for p in doc.paragraphs if p.text.strip()}
    assert by_text["Содержание"].style.name == "Заголовок без оглавления 1"
    assert by_text["Служебный подзаголовок"].style.name == "Заголовок без оглавления 2"
    assert by_text["Пункт"].style.name == "Пункт списка"
    assert by_text["Цитата"].style.name == "Цитата (блок)"
    assert by_text["Автор"].style.name == "Источник цитаты"
    assert by_text["Заметка"].style.name == "Заголовок врезки"
    assert by_text["Таблица данных"].style.name == "Подпись таблицы"
    assert by_text["Примечание к таблице"].style.name == "Примечание"
    assert by_text["Схема"].style.name == "Подпись рисунка"
    assert by_text["Пример кода"].style.name == "Подпись листинга"
    assert by_text["x = 1"].style.name == "Блок кода"
    assert by_text["a — слагаемое"].style.name == "Пояснение к формуле"
    assert by_text["ИИ – Интеллект"].style.name == "Глоссарий"
    assert by_text["1 Иванов А. А. Книга. 2026."].style.name == "Запись библиографии"

    pic_para = next(p for p in doc.paragraphs if p._p.xpath(".//w:drawing"))
    assert pic_para.style.name == "Иллюстрация"

    assert doc.sections[0].header.paragraphs[0].style.name == "Колонтитул верхний"
    assert doc.sections[0].footer.paragraphs[0].style.name == "Колонтитул нижний"

    # Inline character styles and footnote styles also localized.
    assert "Встроенный код" in doc.styles
    assert "Гиперссылка текста" in doc.styles
    assert "Сноска (текст)" in doc.styles
    assert "Сноска (знак)" in doc.styles

    # Form cell override style uses localized base name.
    form_table = next(t for t in doc.tables if t.cell(0, 0).text == "Подпись")
    assert form_table.cell(0, 0).paragraphs[0].style.name.startswith("Бланк")


def test_extract_style_recognizes_russian_styles_and_sets_style_locale(tmp_path):
    tpl = tmp_path / "ru_template.docx"
    doc = Document()
    fig = doc.styles.add_style("Рисунок", WD_STYLE_TYPE.PARAGRAPH)
    fig.paragraph_format.space_before = Pt(6)
    cap = doc.styles.add_style("Подпись рисунка", WD_STYLE_TYPE.PARAGRAPH)
    cap.font.size = Pt(12)
    doc.save(tpl)

    out = tmp_path / "style.json"
    assert main(["extract-style", str(tpl), "-o", str(out)]) == 0
    profile = DocumentStyleProfile.model_validate(json.loads(out.read_text(encoding="utf-8")))
    assert profile.style_locale == "ru"
    assert profile.styles.figure.space_before_pt == 6
    assert profile.styles.figure_caption.font_size_pt == 12
