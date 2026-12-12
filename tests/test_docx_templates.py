"""Populate a Word base file without flattening its surrounding styles."""

import json

import pytest
from docx import Document
from docx.shared import Cm, Pt

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def load(tmp_path, **extra):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "kind": "document", "base_template": "base.docx",
        "variables": {"person": {"name": "Alex"}, "team": "Design"},
        "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Generated"}]}],
        **extra,
    }), encoding="utf-8")
    return load_project(source)


def test_combines_template_and_project_preserving_styles_runs_and_footer(tmp_path):
    base = Document()
    base.styles["Normal"].font.size = Pt(17)
    base.sections[0].left_margin = Cm(4)
    base.sections[0].footer.paragraphs[0].text = "By {{person.name}}"
    line = base.add_paragraph()
    line.add_run("Name ").bold = True
    line.add_run("{{var:per").italic = True
    line.add_run("son.name}} and {{team}}")
    base.add_table(rows=1, cols=1).cell(0, 0).text = "{{person.name}}"
    base.add_paragraph("{{content}}")
    base.add_paragraph("After")
    base.save(tmp_path / "base.docx")
    generated = Document(DocumentGenerator(load(tmp_path)).generate())
    assert [p.text for p in generated.paragraphs] == ["Name Alex and Design", "Generated", "After"]
    first = generated.paragraphs[0]
    assert first.runs[0].bold is True
    assert first.runs[1].italic is True and first.runs[1].text == "Alex"
    assert generated.tables[0].cell(0, 0).text == "Alex"
    assert generated.sections[0].footer.paragraphs[0].text == "By Alex"
    assert generated.sections[0].left_margin.cm == pytest.approx(4, abs=0.01)
    assert generated.paragraphs[1].style.font.size == Pt(17)
    assert Document(tmp_path / "base.docx").paragraphs[1].text == "{{content}}"


@pytest.mark.parametrize("paragraphs,match", [
    (["unused"], "content"),
    (["{{content}}", "{{content}}"], "content"),
    (["Inline {{content}}"], "content"),
    (["{{content}}", "{{not.found}}"], "not.found"),
])
def test_bad_marker_or_placeholder_fails_during_loading(tmp_path, paragraphs, match):
    template = Document()
    for text in paragraphs:
        template.add_paragraph(text)
    template.save(tmp_path / "base.docx")
    with pytest.raises(ConfigLoadError, match=match):
        load(tmp_path)


def test_corrupt_template_fails_before_rendering(tmp_path):
    (tmp_path / "base.docx").write_bytes(b"not a zip")
    with pytest.raises(ConfigLoadError, match="base.docx"):
        load(tmp_path)
