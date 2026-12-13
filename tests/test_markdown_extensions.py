"""TDD tests for extended inline Markdown (~~, ^, ~) and directive captions (v1.4.0 Feature 7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from docgen.checks.spacing import normalize, normalize_markdown
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html
from docgen.project.markdown import inline_spans, markdown_blocks, visible_text


def _write_doc(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_inline_markdown_strikethrough_superscript_subscript_docx_html_and_visible_text(tmp_path):
    text = "Старое ~~значение~~, вода H~2~O, площадь м^2^, **жирный ~~зачёркнутый~~**, `~~code~~ ^x^ ~y~`."
    spans = inline_spans(text, "markdown")
    assert any(s.text == "значение" and s.strike for s in spans)
    assert any(s.text == "2" and s.subscript for s in spans)
    assert any(s.text == "2" and s.superscript for s in spans)
    assert any(s.text == "зачёркнутый" and s.strong and s.strike for s in spans)
    assert any(s.text == "~~code~~ ^x^ ~y~" and s.code and not s.strike for s in spans)
    assert visible_text(text, "markdown") == (
        "Старое значение, вода H2O, площадь м2, жирный зачёркнутый, ~~code~~ ^x^ ~y~."
    )

    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "content": [{"type": "paragraph", "markup": "markdown", "text": text}],
                }
            ],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    para = doc.paragraphs[0]
    assert any(r.text == "значение" and r.font.strike is True for r in para.runs)
    assert any(r.text == "2" and r.font.subscript is True for r in para.runs)
    assert any(r.text == "2" and r.font.superscript is True for r in para.runs)
    assert any(r.text == "зачёркнутый" and r.bold is True and r.font.strike is True for r in para.runs)

    html = render_html(loaded, lambda _: "")
    assert "<s>значение</s>" in html
    assert "H<sub>2</sub>O" in html
    assert "м<sup>2</sup>" in html
    assert "<strong><s>зачёркнутый</s></strong>" in html
    assert "<code>~~code~~ ^x^ ~y~</code>" in html


def test_inline_markdown_edge_cases_do_not_mangle_ordinary_prose():
    # Single tilde or spaced tildes/carets remain literal plain text.
    for literal in ("~50% рост", "a ~ b ~ c", "x^2 + y^2", r"\~no\~ \^no\^"):
        spans = inline_spans(literal, "markdown")
        assert all(not s.strike and not s.subscript and not s.superscript for s in spans)

    # Escaped space inside sub/sup works cleanly.
    spans = inline_spans(r"a~i\ j~ and 10^-3^", "markdown")
    assert any(s.text == "i j" and s.subscript for s in spans)
    assert any(s.text == "-3" and s.superscript for s in spans)


def test_typography_fix_preserves_strike_sup_sub():
    src = 'Формула H~2~O и ~~"старый"~~ вариант - 10^3^  .'
    out = normalize(src, typography=True)
    assert "H~2~O" in out
    assert "~~«старый»~~" in out
    assert "—" in out
    assert "10^3^." in out

    md = 'Текст H~2~O и x^2^ - "тест"  .\n'
    out_md = normalize_markdown(md, typography=True)
    assert "H~2~O" in out_md and "x^2^" in out_md and "«тест»." in out_md


def test_markdown_block_directives_with_optional_captions(tmp_path):
    Image.new("RGB", (30, 30), color=(40, 90, 140)).save(tmp_path / "chart.png")
    (tmp_path / "chapter.md").write_text(
        """Введение.

{{figure:fig1|Динамика показателей за {{var:year}} г.}}

{{table:tab1|Сводная таблица результатов}}

{{figure:fig1}}
""",
        encoding="utf-8",
    )
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "variables": {"year": "2026"},
            "numbering": {"figures": "global", "tables": "global"},
            "resources": {
                "figures": [{"id": "fig1", "type": "image", "path": "chart.png", "caption": "Default fig"}],
                "tables": [{"id": "tab1", "headers": ["K"], "rows": [["1"]], "caption": "Default tab"}],
            },
            "sections": [{"type": "content", "content_file": "chapter.md"}],
        },
    )
    loaded = load_project(source)
    blocks = loaded.config.sections[0].content
    assert blocks[1].type == "figure" and blocks[1].caption == "Динамика показателей за 2026 г."
    assert blocks[2].type == "table" and blocks[2].caption == "Сводная таблица результатов"
    assert blocks[3].type == "figure" and blocks[3].caption is None

    doc = Document(DocumentGenerator(loaded).generate())
    texts = [p.text for p in doc.paragraphs]
    assert "Рисунок 1 – Динамика показателей за 2026 г." in texts
    assert "Таблица 1 – Сводная таблица результатов" in texts
    assert "Рисунок 2 – Default fig" in texts


def test_markdown_directive_empty_caption_rejected():
    with pytest.raises(ValueError, match="caption"):
        markdown_blocks("{{figure:fig1|}}")
    with pytest.raises(ValueError, match="caption"):
        markdown_blocks("{{table:tab1|   }}")
