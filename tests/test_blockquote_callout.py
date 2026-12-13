"""TDD tests for blockquote and callout blocks (v1.4.0 Feature 3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from pydantic import ValidationError

from docgen.checks import check
from docgen.checks.spacing import fix_spacing, normalize_markdown
from docgen.cli import main
from docgen.config.document import DocumentConfig
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import describe
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_doc(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_blockquote_and_callout_render_docx_html_and_traverse_tokens(tmp_path):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "variables": {"author_name": "А. Эйнштейн", "limit": "100"},
            "numbering": {"headings": True, "tables": "global"},
            "footnotes": {"fn_q": "Примечание к цитате", "fn_c": "Примечание ко врезке"},
            "references": [
                {"id": "src1", "text": "Источник цитаты."},
                {"id": "src2", "text": "Источник врезки."},
            ],
            "resources": {
                "tables": [{"id": "t1", "headers": ["K"], "rows": [["1"]], "caption": "Данные"}]
            },
            "style_profile": {
                "kind": "document_style",
                "blockquote": {
                    "indent_cm": 1.2,
                    "border_color": "#336699",
                    "border_width_pt": 2.5,
                    "background_color": "#F0F4F8",
                },
                "callout": {
                    "warning": {"border_color": "#D97706", "background_color": "#FFFBEB"},
                },
            },
            "sections": [
                {
                    "type": "content",
                    "role": "chapter",
                    "title": "Раздел",
                    "content": [
                        {
                            "type": "blockquote",
                            "text": "Всё должно быть **максимально** просто {{cite:src1}} (табл. {{ref:t1}}){{footnote:fn_q}}.",
                            "attribution": "{{var:author_name}}",
                            "markup": "markdown",
                        },
                        {
                            "type": "callout",
                            "variant": "warning",
                            "title": "Важное ограничение",
                            "text": "Значение не превышает {{var:limit}} {{cite:src2}}{{footnote:fn_c}}.",
                            "markup": "markdown",
                        },
                        {
                            "type": "callout",
                            "variant": "tip",
                            "content": [
                                {"type": "paragraph", "text": "Первый совет с формулой \\(x^2\\).", "math": "unicode"},
                                {"type": "bullet_list", "items": ["пункт 1", "пункт 2"]},
                            ],
                        },
                        {"type": "table", "ref": "t1"},
                    ],
                },
                {"type": "bibliography", "title": None},
            ],
        },
    )

    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())

    # Blockquote paragraph styling, left border, shading, and attribution.
    bq_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Blockquote"]
    assert len(bq_paras) == 1
    assert "Всё должно быть максимально просто [1] (табл. 1)." in bq_paras[0].text
    assert bq_paras[0]._p.xpath("./w:pPr/w:pBdr/w:left/@w:color") == ["336699"]
    assert bq_paras[0]._p.xpath("./w:pPr/w:shd/@w:fill") == ["F0F4F8"]
    assert round(bq_paras[0].paragraph_format.left_indent.cm, 1) == 1.2

    attr_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Blockquote Attribution"]
    assert len(attr_paras) == 1 and attr_paras[0].text == "А. Эйнштейн"

    # Callout title and body styling + OOXML left accent border & background fill.
    callout_titles = [p for p in doc.paragraphs if p.style.name == "Docgen Callout Title"]
    assert [p.text for p in callout_titles] == ["Важное ограничение", "Tip"]
    assert callout_titles[0]._p.xpath("./w:pPr/w:pBdr/w:left/@w:color") == ["D97706"]
    assert callout_titles[0]._p.xpath("./w:pPr/w:shd/@w:fill") == ["FFFBEB"]

    callout_bodies = [p for p in doc.paragraphs if p.style.name == "Docgen Callout"]
    assert len(callout_bodies) == 1
    assert "Значение не превышает 100 [2]." in callout_bodies[0].text

    # Bibliography contains BOTH cited sources (from blockquote and callout).
    bib_texts = [p.text for p in doc.paragraphs if p.style.name == "Docgen Bibliography"]
    assert len(bib_texts) == 2

    # Footnotes part contains both footnotes.
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    footnotes_xml = doc.part.part_related_by(RT.FOOTNOTES).blob.decode("utf-8")
    assert "Примечание к цитате" in footnotes_xml
    assert "Примечание ко врезке" in footnotes_xml

    # HTML preview renders blockquote and callouts.
    html = render_html(loaded, lambda _: "")
    assert '<blockquote class="doc-blockquote">' in html
    assert "А. Эйнштейн" in html
    assert 'class="callout callout-warning"' in html
    assert 'class="callout callout-tip"' in html
    assert "Важное ограничение" in html


def test_markdown_parses_blockquotes_and_all_github_alerts(tmp_path):
    md = tmp_path / "chapter.md"
    md.write_text(
        """Обычный абзац.

> Простая цитата с **жирным** текстом.

> [!NOTE]
> Текст заметки.

> [!TIP] Полезный совет
> Используйте строгие схемы.

> [!IMPORTANT]
> Важный абзац.
>
> - первый пункт
> - второй пункт

> [!WARNING]
> Предупреждение!

> [!CAUTION]
> Опасное действие.
""",
        encoding="utf-8",
    )
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "sections": [{"type": "content", "content_file": "chapter.md"}],
        },
    )
    loaded = load_project(source)
    blocks = loaded.config.sections[0].content
    assert [b.type for b in blocks] == [
        "paragraph",
        "blockquote",
        "callout",
        "callout",
        "callout",
        "callout",
        "callout",
    ]
    assert blocks[1].text == "Простая цитата с **жирным** текстом."
    assert blocks[2].variant == "note" and blocks[2].title is None and blocks[2].text == "Текст заметки."
    assert blocks[3].variant == "tip" and blocks[3].title == "Полезный совет"
    assert blocks[4].variant == "important" and blocks[4].content is not None
    assert [c.type for c in blocks[4].content] == ["paragraph", "bullet_list"]
    assert blocks[5].variant == "warning"
    assert blocks[6].variant == "caution"

    doc = Document(DocumentGenerator(loaded).generate())
    assert any("Простая цитата с жирным текстом." in p.text for p in doc.paragraphs)
    assert any("Полезный совет" in p.text for p in doc.paragraphs)


def test_blockquote_callout_checks_and_typography_fix(tmp_path):
    md = tmp_path / "notes.md"
    md.write_text(
        '> [!NOTE]\n> См. рис. 1 и "цитату"  .\n\n> Текст - с тире  .\n',
        encoding="utf-8",
    )
    fixed_md = normalize_markdown(md.read_text(encoding="utf-8"), typography=True)
    assert "> [!NOTE]\n" in fixed_md
    assert "рис.\u00a01" in fixed_md
    assert "«цитату»." in fixed_md
    assert "> Текст — с тире." in fixed_md

    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "rules": [
                {
                    "check_abbreviations": True,
                    "forbid_unused": ["references", "footnotes"],
                    "limits": [{"measure": "words", "minimum": 5}],
                }
            ],
            "footnotes": {"f1": "Note"},
            "references": [{"id": "r1", "text": "Ref 1"}],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "blockquote",
                            "text": 'Цитата - "тест"  {{cite:r1}} и ABCD.',
                        },
                        {
                            "type": "callout",
                            "variant": "note",
                            "text": 'Врезка - "текст"  {{footnote:f1}}.',
                        },
                    ],
                }
            ],
        },
    )
    loaded = load_project(source)
    issues = check(loaded, typography=True)
    codes = {i.code for i in issues}
    assert "undefined_abbreviation" in codes  # ABCD caught inside blockquote
    assert "unused_reference" not in codes     # r1 used in blockquote
    assert "unused_footnote" not in codes      # f1 used in callout
    assert "limit.words" not in codes          # words counted from blockquote/callout
    assert "spacing" in codes

    # Fix typography in JSON source file.
    changed = fix_spacing([loaded], typography=True)
    assert source in changed
    updated = json.loads(source.read_text(encoding="utf-8"))
    blocks = updated["sections"][0]["content"]
    assert "«тест»" in blocks[0]["text"] and "—" in blocks[0]["text"]
    assert "«текст»" in blocks[1]["text"] and "—" in blocks[1]["text"]


def test_blockquote_and_callout_validation_and_schema():
    # Callout requires exactly one of text or content.
    with pytest.raises(ValidationError, match="text or content"):
        DocumentConfig.model_validate(
            {"kind": "document", "sections": [{"type": "content", "content": [{"type": "callout", "variant": "note"}]}]}
        )
    with pytest.raises(ValidationError, match="text or content"):
        DocumentConfig.model_validate(
            {
                "kind": "document",
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {
                                "type": "callout",
                                "variant": "note",
                                "text": "a",
                                "content": [{"type": "paragraph", "text": "b"}],
                            }
                        ],
                    }
                ],
            }
        )
    # Invalid variant rejected.
    with pytest.raises(ValidationError):
        DocumentConfig.model_validate(
            {
                "kind": "document",
                "sections": [{"type": "content", "content": [{"type": "callout", "variant": "danger", "text": "x"}]}],
            }
        )
    # Extra fields forbidden.
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DocumentConfig.model_validate(
            {
                "kind": "document",
                "sections": [{"type": "content", "content": [{"type": "blockquote", "text": "x", "bogus": 1}]}],
            }
        )
    assert describe("block", "blockquote")["properties"]["type"]["const"] == "blockquote"
    assert describe("block", "callout")["properties"]["type"]["const"] == "callout"


def test_blockquote_and_callout_in_tk_preview(tmp_path):
    tkinter = pytest.importorskip("tkinter")
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "blockquote", "text": "Quoted wisdom", "attribution": "Author"},
                        {"type": "callout", "variant": "caution", "title": "Be careful", "text": "Check bounds"},
                    ],
                }
            ],
        },
    )
    loaded = load_project(source)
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
        canvas.show(ws.collection("sections", loaded.target_name), loaded, 0)
        texts = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
        assert any("Quoted wisdom" in t for t in texts)
        assert any("Be careful" in t for t in texts)
        assert any("Check bounds" in t for t in texts)
    finally:
        root.destroy()
