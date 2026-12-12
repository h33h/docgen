"""Word note parts, citations, markers, and editable style inheritance."""

import json
from zipfile import ZipFile

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.oxml.ns import nsmap, qn
from docx.shared import Pt

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def project(root, text, **options):
    source = root / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "footnotes": {"detail": "More details."},
                "sections": [{"type": "content", "content": [{"type": "paragraph", "text": text}]}],
                **options,
            }
        )
    )
    return load_project(source)


def test_native_footnotes_use_ids_cite_in_reading_order_and_preserve_style(tmp_path):
    p = project(
        tmp_path,
        "",
        footnotes={"n": "See <a> {{cite:a@9}} and Table {{ref:t}}."},
        references=[{"id": "a", "text": "First"}, {"id": "b", "text": "Second"}],
        resources={"tables": [{"id": "t", "rows": [["x"]]}]},
        style_profile={"kind": "document_style", "styles": {"footnote": {"font_size_pt": 9}}},
        numbering={"tables": "global"},
        sections=[
            {
                "type": "content",
                "content": [
                    {
                        "type": "paragraph",
                        "text": r"Observation{{footnote:n}}. \(x\) {{cite:b}}",
                        "math": "unicode",
                    },
                    {"type": "bullet_list", "items": ["Another{{footnote:n}}"]},
                    {"type": "table", "ref": "t"},
                ],
            },
            {"type": "bibliography", "title": None},
        ],
    )
    target = DocumentGenerator(p).generate()
    doc = Document(target)
    assert doc.paragraphs[0].text == "Observation.  [2]"
    assert [s.text for s in doc.paragraphs[-2:]] == ["1 First", "2 Second"]
    assert doc._element.xpath("//w:footnoteReference/@w:id") == ["1", "2"]
    assert doc.styles["Docgen Footnote"].font.size == Pt(9)
    assert doc.part.part_related_by(RT.FOOTNOTES).partname == "/word/footnotes.xml"
    with ZipFile(target) as package:
        root = parse_xml(package.read("word/footnotes.xml"))
        assert b"wordprocessingml.footnotes+xml" in package.read("[Content_Types].xml")
    assert [x.get(qn("w:type")) for x in root[:2]] == ["separator", "continuationSeparator"]
    assert [x.get(qn("w:id")) for x in root[2:]] == ["1", "2"]
    assert len(root.findall(".//w:footnoteRef", nsmap)) == 2
    assert [x.text.strip() for x in root.findall(".//w:t", nsmap)] == ["See <a> [1, с. 9] and Table 1."] * 2
    html = render(p, lambda _: "")
    assert html.count("See &lt;a&gt; [1, с. 9] and Table 1.") == 2
    assert 'href="#footnote-2"' in html
    assert "{{footnote" not in html


def test_generated_notes_do_not_overwrite_existing_template_notes(tmp_path):
    p = project(tmp_path, "Base{{footnote:detail}}")
    doc = Document(DocumentGenerator(p).generate())
    doc.add_paragraph("{{content}}")
    doc.save(tmp_path / "base.docx")
    added = project(
        tmp_path, "Extra{{footnote:second}}", base_template="base.docx", footnotes={"second": "Added note."}
    )
    regenerated = Document(DocumentGenerator(added).generate())
    assert regenerated._element.xpath("//w:footnoteReference/@w:id") == ["1", "2"]
    notes = regenerated.part.part_related_by(RT.FOOTNOTES).blob
    assert b"More details." in notes and b"Added note." in notes


@pytest.mark.parametrize(
    "text,notes,match",
    [
        ("Unknown{{footnote:no}}", {}, "unknown footnote"),
        ("Broken{{footnote:x", {"x": "Details."}, "invalid footnote"),
        ("Nested{{footnote:x}}", {"x": "{{footnote:x}}"}, "nested footnote"),
        ("Citation{{footnote:x}}", {"x": "{{cite:no}}"}, "unknown citation"),
        ("Bad reference{{footnote:x}}", {"x": "{{ref:no}}"}, "unnumbered reference"),
        ("Unused", {"bad key": "Note"}, "footnotes"),
        ("Unused", {"n": "   "}, "footnotes"),
    ],
)
def test_bad_notes_are_rejected_before_render(tmp_path, text, notes, match):
    with pytest.raises(ConfigLoadError, match=match):
        project(tmp_path, text, footnotes=notes)


def test_unsupported_footnote_locations_report_error(tmp_path):
    with pytest.raises(ConfigLoadError, match="footnote.*paragraph"):
        project(tmp_path, "", sections=[{"type": "content", "title": "{{footnote:detail}}", "content": []}])
