"""Integration tests for the document numbering pass."""

import json

import pytest
from docx import Document
from PIL import Image

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator


def write_project(tmp_path, sections, **extra):
    path = tmp_path / "document.json"
    path.write_text(json.dumps({"kind": "document", "sections": sections, **extra}), encoding="utf-8")
    return path


def test_numbered_objects_are_resolved_by_occurrence_including_forward_refs(tmp_path):
    Image.new("RGB", (10, 5)).save(tmp_path / "pic.png")
    path = write_project(tmp_path, [
        {"type": "content", "role": "intro", "title": "Introduction", "content": [
            {"type": "paragraph", "text": "See {{ref:ch}}, {{ref:sub}}, {{ref:second}}, {{ref:extra}}."}
        ]},
        {"type": "content", "role": "chapter", "id": "ch", "title": "Results", "content": [
            {"type": "heading", "level": 2, "text": "One", "id": "sub"},
            {"type": "figure", "ref": "plot", "id": "first"},
            {"type": "figure", "ref": "plot", "caption": "Override", "id": "second"},
            {"type": "table", "ref": "data"},
        ]},
        {"type": "content", "role": "chapter", "title": "Second", "content": [
            {"type": "numbered_list", "id": "goals", "items": ["Compare {{ref:second}} to {{ref:third}}."]},
            {"type": "heading", "level": 2, "text": "Two"},
            {"type": "figure", "ref": "plot", "id": "third"},
            {"type": "table", "ref": "data"},
        ]},
        {"type": "content", "role": "appendix", "title": "Details", "id": "extra", "content": [
            {"type": "heading", "level": 2, "text": "Sample"},
            {"type": "table", "ref": "data", "caption": "Records"},
        ]},
    ], numbering={"headings": True, "figures": "chapter", "tables": "global",
                  "figure_label": "Figure", "table_label": "Table", "alphabet": "ABC",
                  "appendix_label": "Appendix"},
        resources={"figures": [{"type": "image", "id": "plot", "path": "pic.png", "caption": "Chart"}],
                   "tables": [{"id": "data", "rows": [["x"]], "caption": "Data"}]})
    loaded = load_project(path)
    output = DocumentGenerator(loaded).generate()
    assert [p.text for p in Document(output).paragraphs if p.text] == [
        "Introduction", "See 1, 1.1, 1.2, A.", "1 Results", "1.1 One", "Figure 1.1 – Chart",
        "Figure 1.2 – Override", "Table 1 – Data", "2 Second", "Compare 1.2 to 2.1.",
        "2.1 Two", "Figure 2.1 – Chart", "Table 2 – Data", "Appendix A", "Details",
        "A.1 Sample", "Table A.1 – Records",
    ]
    assert loaded.config.sections[1].title == "Results"


def test_single_table_gets_global_number_and_resource_id_fallback(tmp_path):
    path = write_project(tmp_path, [
        {"type": "content", "title": "A", "content": [
            {"type": "bullet_list", "items": ["Table {{ref:abc}}."]},
            {"type": "table", "ref": "abc"}
        ]},
    ], numbering={"headings": True, "tables": "chapter", "single_global": True},
        resources={"tables": [{"id": "abc", "rows": [["v"]]}]})
    doc = Document(DocumentGenerator(load_project(path)).generate())
    assert [p.text for p in doc.paragraphs] == ["1 A", "Table 1.", "Таблица 1"]


@pytest.mark.parametrize("block,numbering,match", [
    ({"type": "paragraph", "text": "{{ref:never}}"}, {}, "unknown.*never"),
    ({"type": "paragraph", "text": "{{ref:}}"}, {}, "invalid.*ref"),
    ({"type": "paragraph", "text": "x", "id": "intro"}, {}, "duplicate.*intro"),
    ({"type": "heading", "level": 3, "text": "No parent"}, {"headings": True}, "level 3"),
    ({"type": "heading", "level": 1, "text": "H"}, {"alphabet": "AA"}, "alphabet"),
    ({"type": "paragraph", "text": "a"}, {"figures": "invalid"}, "figures"),
])
def test_preflight_rejects_bad_numbering_and_references(tmp_path, block, numbering, match):
    path = write_project(tmp_path, [
        {"type": "content", "id": "intro", "title": "Intro", "content": [block]},
    ], numbering=numbering)
    with pytest.raises(ConfigLoadError, match=match):
        load_project(path)


def test_presentation_can_resolve_document_references_without_word_dependencies():
    import subprocess
    import sys

    code = (
        "import sys; from docgen.document.citations import CitationRegistry; "
        "from docgen.config.numbering import plan_document; assert 'docx' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
