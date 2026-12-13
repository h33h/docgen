"""Code / listing blocks: inline and file sources, numbering, pagination, styles, HTML, and Markdown."""

from __future__ import annotations

import json

import pytest
from docx import Document
from docx.shared import Pt

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import describe
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def _load(tmp_path, payload):
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return load_project(path)


def test_code_block_renders_numbering_line_numbers_breaks_and_styles(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {
                "headings": True,
                "listings": "chapter",
                "listing_label": "Листинг",
                "listing_continuation_label": "Продолжение листинга",
            },
            "style_profile": {
                "kind": "document_style",
                "styles": {
                    "code": {"font_name": "Courier New", "font_size_pt": 10},
                    "listing_caption": {"alignment": "left", "bold": True},
                },
            },
            "references": [{"id": "pep8", "text": "PEP 8"}],
            "sections": [
                {
                    "type": "content",
                    "role": "chapter",
                    "title": "Реализация",
                    "content": [
                        {
                            "type": "paragraph",
                            "text": "См. листинг {{ref:algo}} (всего листингов: {{count:listings}}).",
                        },
                        {
                            "type": "code",
                            "id": "algo",
                            "language": "python",
                            "caption": "Функция расчёта {{cite:pep8}}",
                            "code": "def add(a, b):\n    # sum\n    total = a + b\n    return total\n",
                            "line_numbers": True,
                            "lines_per_page": 2,
                        },
                    ],
                },
                {"type": "bibliography", "title": None},
            ],
        },
    )

    doc = Document(DocumentGenerator(project).generate())
    assert doc.styles["Docgen Code Block"].font.name == "Courier New"
    assert doc.styles["Docgen Code Block"].font.size == Pt(10)
    assert doc.styles["Docgen Listing Caption"].font.bold is True

    captions = [p for p in doc.paragraphs if p.style.name == "Docgen Listing Caption"]
    assert [p.text for p in captions] == [
        "Листинг 1.1 – Функция расчёта [1]",
        "Продолжение листинга 1.1",
    ]
    assert captions[0].paragraph_format.page_break_before is None
    assert captions[1].paragraph_format.page_break_before is True

    code_paragraphs = [p for p in doc.paragraphs if p.style.name == "Docgen Code Block"]
    assert len(code_paragraphs) == 2
    assert code_paragraphs[0].text == "1  def add(a, b):\n2      # sum"
    assert code_paragraphs[1].text == "3      total = a + b\n4      return total"

    assert any(p.text == "См. листинг 1.1 (всего листингов: 1)." for p in doc.paragraphs)
    assert doc.paragraphs[-1].text == "1 PEP 8"

    html = render(project, lambda _: "")
    assert "Листинг 1.1 – Функция расчёта [1]" in html
    assert "Продолжение листинга 1.1" in html
    assert 'class="code-block"' in html
    assert 'class="listing-caption"' in html
    assert "1  def add(a, b):" in html and "4      return total" in html
    assert "Courier New" in html


def test_code_block_loads_local_content_file_without_interpolating_braces(tmp_path):
    (tmp_path / "src").mkdir()
    source_file = tmp_path / "src" / "sample.py"
    source_file.write_text('MSG = "{{not_a_var}} {{count:nope}} <tag>"\nprint(MSG)\n', encoding="utf-8")

    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"listings": "global"},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Listings: {{count:listings}}, see {{ref:file_code}}."},
                        {
                            "type": "code",
                            "id": "file_code",
                            "content_file": "src/sample.py",
                            "language": "python",
                            "caption": "External source",
                            "break_before_lines": [1],
                        },
                    ],
                }
            ],
        },
    )
    assert source_file.resolve() in project.dependencies
    doc = Document(DocumentGenerator(project).generate())
    code_paragraphs = [p for p in doc.paragraphs if p.style.name == "Docgen Code Block"]
    assert [p.text for p in code_paragraphs] == [
        'MSG = "{{not_a_var}} {{count:nope}} <tag>"',
        "print(MSG)",
    ]
    assert any(p.text == "Listings: 1, see 1." for p in doc.paragraphs)
    html = render(project, lambda _: "")
    assert "&lt;tag&gt;" in html and "<tag>" not in html


def test_code_block_mentions_before_require_mentions_and_limits(tmp_path):
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "numbering": {"listings": "global"},
            "rules": [
                {
                    "mentions_before": True,
                    "require_mentions": True,
                    "limits": [{"measure": "listings", "minimum": 3}],
                }
            ],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "code", "id": "late", "code": "x = 1"},
                        {"type": "paragraph", "text": "See {{ref:late}}."},
                        {"type": "code", "id": "unmentioned", "code": "y = 2"},
                    ],
                }
            ],
        },
    )
    errors = {(i.code, i.path) for i in check(project) if i.severity == "error"}
    assert ("late_mention", "sections.0.content.0") in errors
    assert ("missing_mention", "sections.0.content.2") in errors
    assert ("limit.listings", "listings") in errors

    # Anonymous unnumbered code snippets without caption do not trigger missing_mention when listings='off'
    snippet = _load(
        tmp_path,
        {
            "kind": "document",
            "rules": [{"require_mentions": True}],
            "sections": [{"type": "content", "content": [{"type": "code", "code": "x = 1"}]}],
        },
    )
    assert [i for i in check(snippet) if i.code == "missing_mention"] == []


def test_markdown_fenced_code_blocks_parse_to_code_blocks(tmp_path):
    (tmp_path / "chapter.md").write_text(
        """Intro.

```python
def greet(name):
    return f"hi {name}"
```

```
plain block
```
""",
        encoding="utf-8",
    )
    project = _load(
        tmp_path,
        {
            "kind": "document",
            "sections": [{"type": "content", "content_file": "chapter.md"}],
        },
    )
    blocks = project.config.sections[0].content
    assert [b.type for b in blocks] == ["paragraph", "code", "code"]
    assert blocks[1].language == "python"
    assert blocks[1].code == 'def greet(name):\n    return f"hi {name}"'
    assert blocks[2].language is None
    assert blocks[2].code == "plain block"

    doc = Document(DocumentGenerator(project).generate())
    code_paragraphs = [p for p in doc.paragraphs if p.style.name == "Docgen Code Block"]
    assert [p.text for p in code_paragraphs] == [
        'def greet(name):\n    return f"hi {name}"',
        "plain block",
    ]


@pytest.mark.parametrize(
    "block,match",
    [
        ({"type": "code"}, "code or content_file"),
        ({"type": "code", "code": "a", "content_file": "a.py"}, "code or content_file"),
        ({"type": "code", "code": "a\nb", "lines_per_page": 1, "break_before_lines": [1]}, "cannot combine"),
        ({"type": "code", "code": "a\nb\nc", "break_before_lines": [2, 1]}, "increasing"),
        ({"type": "code", "code": "a\nb", "break_before_lines": [2]}, "outside"),
        ({"type": "code", "content_file": "missing.py"}, "not found"),
        ({"type": "code", "content_file": "../outside.py"}, "outside|escape|project"),
        ({"type": "code", "code": "x", "extra_key": 1}, "Extra inputs"),
    ],
)
def test_bad_code_block_rejected_before_render(tmp_path, block, match):
    with pytest.raises(ConfigLoadError, match=match):
        _load(tmp_path, {"kind": "document", "sections": [{"type": "content", "content": [block]}]})


def test_code_block_rejects_symlink_outside_project_root(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    outside = tmp_path / "secret.py"
    outside.write_text("SECRET = 1\n", encoding="utf-8")
    (project_dir / "link.py").symlink_to(outside)
    with pytest.raises(ConfigLoadError):
        _load(
            project_dir,
            {"kind": "document", "sections": [{"type": "content", "content": [{"type": "code", "content_file": "link.py"}]}]},
        )


def test_describe_block_code_schema():
    info = describe("block", "code")
    assert {"code", "content_file", "language", "caption", "line_numbers", "lines_per_page", "break_before_lines"} <= set(
        info["properties"]
    )
