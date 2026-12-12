"""Named body slots keep native paragraphs, tables and Word sections around generated content."""

import json

import pytest
from docx import Document
from docx.shared import Cm

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def project(root, **extra):
    source = root / "document.json"
    properties = {
        "kind": "document",
        "base_template": "base.docx",
        "numbering": {"headings": True},
        "variables": {"title": "Project"},
        "references": [{"id": "a", "text": "Book"}],
        "sections": [
            {"type": "content", "id": "intro", "content": [{"type": "paragraph", "text": "Introduction"}]},
            {
                "type": "content",
                "role": "chapter",
                "id": "c1",
                "title": "One",
                "content": [{"type": "paragraph", "text": "See {{cite:a}}."}],
            },
            {"type": "content", "role": "chapter", "id": "c2", "title": "Two", "content": []},
            {"type": "bibliography", "title": None},
        ],
        **extra,
    }
    source.write_text(json.dumps(properties))
    return load_project(source)


def test_roles_and_ids_keep_static_elements_and_native_sections(tmp_path):
    base = Document()
    base.sections[0].left_margin = Cm(4)
    base.add_paragraph("Before {{upper:title}}")
    intro = base.add_paragraph()
    intro.add_run("{{con")
    intro.add_run("tent:intro}}")
    base.add_paragraph("Bridge").runs[0].bold = True
    second = base.add_section()
    second.left_margin = Cm(2)
    base.add_paragraph("{{content:chapter}}")
    base.add_table(rows=1, cols=1).cell(0, 0).text = "{{title}}"
    base.add_paragraph("{{content:bibliography}}")
    base.add_paragraph("After")
    base.save(tmp_path / "base.docx")
    doc = Document(DocumentGenerator(project(tmp_path)).generate())
    assert [p.text for p in doc.paragraphs if p.text] == [
        "Before PROJECT",
        "Introduction",
        "Bridge",
        "1 One",
        "See [1].",
        "2 Two",
        "1 Book",
        "After",
    ]
    assert doc.paragraphs[2].runs[0].bold is True
    assert doc.tables[0].cell(0, 0).text == "Project"
    assert [s.left_margin.cm for s in doc.sections] == pytest.approx([4, 2], abs=0.01)
    assert doc.tables[0]._tbl.getnext() is doc.paragraphs[-2]._p
    assert "{{content" not in doc._element.xml
    assert Document(tmp_path / "base.docx").paragraphs[1].text == "{{content:intro}}"


def test_named_slots_support_individual_chapters_and_generated_page_changes(tmp_path):
    base = Document()
    for name in ("intro", "c1", "c2", "bibliography"):
        base.add_paragraph("{{content:" + name + "}}")
        if name == "c1":
            base.add_paragraph("Gap")
    base.save(tmp_path / "base.docx")
    p = project(tmp_path)
    raw = json.loads(p.source.read_text())
    raw["sections"][2]["page"] = {"orientation": "landscape"}
    doc = Document(DocumentGenerator(project(tmp_path, **raw)).generate())
    assert len(doc.sections) == 2
    assert doc.sections[-1].page_width > doc.sections[-1].page_height
    text = [p.text for p in doc.paragraphs if p.text]
    assert text.index("1 One") < text.index("Gap") < text.index("2 Two")


@pytest.mark.parametrize(
    "markers,match",
    [
        (["{{content}}", "{{content:intro}}"], "mix"),
        (["{{content:intro}}", "{{content:intro}}"], "duplicate"),
        (["{{content:intro}}", "{{content:chapter}}"], "bibliography"),
        (["{{content:chapter}}", "{{content:intro}}", "{{content:bibliography}}"], "order"),
        (
            ["{{content:intro}}", "{{content:chapter}}", "{{content:bibliography}}", "{{content:other}}"],
            "other",
        ),
        (["{{content}}", "Bad {{content:oops}}"], "paragraph"),
    ],
)
def test_bad_slots_rejected_before_render(tmp_path, markers, match):
    base = Document()
    for marker in markers:
        base.add_paragraph(marker)
    base.save(tmp_path / "base.docx")
    with pytest.raises(ConfigLoadError, match=match):
        project(tmp_path)


def test_explicit_slot_groups_different_roles(tmp_path):
    base = Document()
    base.add_paragraph("{{content:main}}")
    base.add_paragraph("Appendix")
    base.add_paragraph("{{content:additional}}")
    base.save(tmp_path / "base.docx")
    sections = [
        {"type": "content", "role": "chapter", "title": "First", "template_slot": "main", "content": []},
        {"type": "content", "role": "notes", "title": "Notes", "template_slot": "main", "content": []},
        {"type": "content", "id": "extra", "title": "More", "template_slot": "additional", "content": []},
    ]
    doc = Document(DocumentGenerator(project(tmp_path, sections=sections)).generate())
    assert [p.text for p in doc.paragraphs] == ["1 First", "Notes", "Appendix", "2 More"]


def test_python_api_does_not_replace_its_own_template(tmp_path):
    base = Document()
    base.add_paragraph("{{content}}")
    path = tmp_path / "base.docx"
    base.save(path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="base_template"):
        DocumentGenerator(project(tmp_path)).generate(path)
    assert path.read_bytes() == original
