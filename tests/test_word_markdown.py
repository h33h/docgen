"""Markdown chapters project onto the same Word blocks and editable data as JSON."""

import json

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def project(root, markdown, **options):
    source = root / "document.json"
    (root / "chapter.md").write_text(markdown)
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": {"who": "Ada"},
                "references": [{"id": "sample", "text": "Book"}],
                "footnotes": {"detail": "Details."},
                "sections": [{"type": "content", "content_file": "chapter.md"}],
                **options,
            }
        )
    )
    return load_project(source)


def test_native_inline_runs_keep_citations_footnotes_and_safe_hyperlinks(tmp_path):
    p = project(
        tmp_path,
        """# *Heading* A

**{{who}}** met *Bob* in `code` and [link](https://example.org/a?x=1&y=2) {{cite:sample}}.{{footnote:detail}}

<script>hidden</script>""",
        style_profile={
            "kind": "document_style",
            "inline": {"code_font_name": "Courier New", "link_color": "#15519B", "link_underline": False},
        },
    )
    doc = Document(DocumentGenerator(p).generate())
    heading, line, unsafe = doc.paragraphs
    assert heading.text == "Heading A" and heading.runs[0].italic
    assert line.text == "Ada met Bob in code and link [1]."
    assert line.runs[0].text == "Ada" and line.runs[0].bold
    assert next(run for run in line.runs if run.text == "Bob").italic
    assert next(run for run in line.runs if run.text == "code").style.font.name == "Courier New"
    assert [rel.target_ref for rel in doc.part.rels.values() if rel.reltype == RT.HYPERLINK] == [
        "https://example.org/a?x=1&y=2"
    ]
    linked = line.hyperlinks[0].runs[0]
    assert str(linked.style.font.color.rgb) == "15519B" and linked.style.font.underline is False
    assert line._p.xpath("./w:r/w:footnoteReference")
    assert unsafe.text == "<script>hidden</script>"
    html = render(p, lambda _: "")
    assert "<strong>Ada</strong>" in html and "<em>Bob</em>" in html and "<code>code</code>" in html
    assert 'href="https://example.org/a?x=1&amp;y=2"' in html
    assert "&lt;script&gt;" in html and "<script>" not in html


def test_nested_lists_resume_parent_sequence_and_keep_markup(tmp_path):
    p = project(
        tmp_path,
        """3. First
   - **Nested**
   - *Second*
     1. Deepest
4. Last""",
    )
    blocks = p.config.sections[0].content
    assert [(block.type, block.level) for block in blocks] == [
        ("numbered_list", 0),
        ("bullet_list", 1),
        ("numbered_list", 2),
        ("numbered_list", 0),
    ]
    assert blocks[-1].start == 4
    doc = Document(DocumentGenerator(p).generate())
    assert [line.text for line in doc.paragraphs] == ["First", "Nested", "Second", "Deepest", "Last"]
    assert doc.paragraphs[1].runs[0].bold and doc.paragraphs[2].runs[0].italic
    assert doc._element.xpath("//w:numPr/w:ilvl/@w:val") == ["0", "1", "1", "2", "0"]
    assert '<ol start="4">' in render(p, lambda _: "")


def test_tables_become_shared_resources_and_keep_column_alignment(tmp_path):
    p = project(
        tmp_path,
        """| Author | Days |
|:-------|-----:|
| **{{who}}** | 7 |
| Grace | 9 |

The table has {{count:tables}} placement.""",
    )
    table = p.config.resources.tables[0]
    assert table.id == "md-1-1" and table.markup == "markdown"
    assert table.rows == [["**Ada**", "7"], ["Grace", "9"]]
    assert p.config.sections[0].content[0].ref == table.id
    doc = Document(DocumentGenerator(p).generate())
    assert doc.tables[0].cell(0, 1).text == "Days"
    assert doc.tables[0].cell(1, 0).text == "Ada" and doc.tables[0].cell(1, 0).paragraphs[0].runs[0].bold
    assert doc.tables[0].cell(1, 1).paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert doc.paragraphs[0].text == "The table has 1 placement."
    source = tmp_path / "presentation.json"
    source.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Notes",
                "source_document": "document.json",
                "slides": [{"type": "table", "ref": "md-1-1"}],
            }
        )
    )
    slides = load_project(source).config
    assert len(slides.resources.tables) == 1
    assert slides.resources.tables[0].rows == table.rows


def test_md_table_ids_do_not_replace_explicit_resources(tmp_path):
    with pytest.raises(ConfigLoadError, match="duplicate|already exists"):
        project(
            tmp_path,
            "| Name |\n| --- |\n| Ada |",
            resources={"tables": [{"id": "md-1-1", "rows": [["Keep"]]}]},
        )


def test_math_fence_uses_office_math_not_a_picture(tmp_path):
    p = project(
        tmp_path,
        r"""```math
\frac{x}{y}
```""",
    )
    doc = Document(DocumentGenerator(p).generate())
    assert doc._element.xpath("//m:oMath//m:f/m:num//m:t/text()") == ["x"]
    assert doc._element.xpath("//m:oMath//m:f/m:den//m:t/text()") == ["y"]
    assert not doc.inline_shapes


def test_json_only_renders_markdown_for_an_explicit_opt_in(tmp_path):
    p = project(
        tmp_path,
        "",
        sections=[
            {
                "type": "content",
                "content": [
                    {"type": "paragraph", "text": "**Literal**"},
                    {"type": "paragraph", "text": "**Emphasis**", "markup": "markdown"},
                ],
            }
        ],
    )
    plain, marked = Document(DocumentGenerator(p).generate()).paragraphs
    assert plain.text == "**Literal**"
    assert marked.text == "Emphasis" and marked.runs[0].bold


@pytest.mark.parametrize(
    "source,match",
    [
        ("[outside](../../document.md)", "link"),
        ("[ftp](ftp://example.org/path)", "link"),
        ("![external](https://example.org/file.png)", "image"),
        ("> quoted", "blockquote"),
        ("| Name |\n| --- |", "row"),
    ],
)
def test_unsupported_markdown_never_fetches_resources_or_executes_code(tmp_path, source, match):
    with pytest.raises(ConfigLoadError, match=match):
        project(tmp_path, source)


def test_raw_html_and_javascript_never_form_active_links(tmp_path):
    p = project(tmp_path, '[go](javascript:alert(1)) <a href="javascript:alert(2)">go</a>')
    html = render(p, lambda _: "")
    doc = Document(DocumentGenerator(p).generate())
    assert "<a href=" not in html
    assert not [r for r in doc.part.rels.values() if r.reltype == RT.HYPERLINK]


def test_markdown_references_have_to_fit_a_single_inline_run(tmp_path):
    with pytest.raises(ConfigLoadError, match="invalid citation"):
        project(tmp_path, "Broken {{cite:**sample**}}.")


def test_list_items_without_a_blank_line_do_not_eat_user_text(tmp_path):
    p = project(tmp_path, "1. A\n   continuation\n   - B\n2. C")
    doc = Document(DocumentGenerator(p).generate())
    assert [line.text for line in doc.paragraphs] == ["A continuation", "B", "C"]


def test_imported_md_figures_do_not_allow_implicit_relative_urls(tmp_path):
    with pytest.raises(ConfigLoadError, match="link"):
        project(tmp_path, "[*relative*](//evil.example)")
