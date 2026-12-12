import json

from docgen.cli import main
from docgen.config.loader import load_project


def test_external_bibliography_and_notes_are_inputs_with_counts(tmp_path):
    entry = tmp_path / "document.json"
    (tmp_path / "notes.json").write_text(json.dumps({"note": "Tables {{count:tables}}"}))
    (tmp_path / "citation-style.json").write_text(json.dumps({"order": "alphabetical"}))
    entry.write_text(
        json.dumps(
            {
                "kind": "document",
                "footnotes": "notes.json",
                "bibliography_style": "citation-style.json",
                "sections": [
                    {"type": "content", "content": [{"type": "paragraph", "text": "Read{{footnote:note}}"}]}
                ],
            }
        )
    )
    project = load_project(entry)
    assert project.config.footnotes == {"note": "Tables 0"}
    assert project.config.bibliography_style.order == "alphabetical"
    assert {f.name for f in project.dependencies} >= {"notes.json", "citation-style.json"}
    assert main(["check", str(entry)]) == 0


def test_presentation_sources_use_visible_markdown_without_footnotes(tmp_path):
    doc = {
        "kind": "document",
        "footnotes": {"first": "A note"},
        "sections": [
            {
                "type": "content",
                "content": [
                    {
                        "type": "paragraph",
                        "markup": "markdown",
                        "text": "**Word**{{footnote:first}}",
                        "id": "a",
                    },
                    {"type": "bullet_list", "markup": "markdown", "items": ["*Visible*"], "id": "b"},
                ],
            }
        ],
    }
    deck = {
        "kind": "presentation",
        "source_document": "document.json",
        "title": "Intro",
        "slides": [{"type": "linked", "source": "a"}, {"type": "linked", "source": "b"}],
    }
    (tmp_path / "document.json").write_text(json.dumps(doc))
    path = tmp_path / "presentation.json"
    path.write_text(json.dumps(deck))
    config = load_project(path).config
    assert config.slides[0].text == "Word"
    assert config.slides[1].items == ["Visible"]


def test_inline_style_from_project_template_tracks_only_local_overrides(tmp_path):
    (tmp_path / "default.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [{"type": "content", "content": []}],
                "style_profile": {
                    "kind": "document_style",
                    "styles": {"body": {"bold": True, "font_size_pt": 12}},
                },
            }
        )
    )
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "template": "default.json",
                "style_profile": {"styles": {"body": {"bold": False}}},
            }
        )
    )
    project = load_project(source)
    assert project.style_sources["styles.body.bold"] == "document.json"
    assert project.style_sources["styles.body.font_size_pt"] == "default.json"


def test_local_metric_format_in_json_template_and_linked_slides_keeps_values_numeric(tmp_path):
    from docx import Document
    from pptx import Presentation

    doc = Document()
    doc.add_paragraph("Header {{metric:duration|comma}}")
    doc.add_paragraph("{{content}}")
    doc.save(tmp_path / "layout.docx")
    doc_data = {
        "kind": "document",
        "base_template": "layout.docx",
        "datasets": {"test": {"columns": ["t"], "rows": [[1], [2]]}},
        "metrics": {"duration": {"operation": "mean", "source": "test.t"}},
        "sections": [
            {
                "type": "content",
                "content": [
                    {"type": "paragraph", "text": "{{metric:duration|comma}} мс / {{metric:duration}} ms"}
                ],
            }
        ],
    }
    source = tmp_path / "document.json"
    source.write_text(json.dumps(doc_data))
    deck = tmp_path / "presentation.json"
    deck.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Test",
                "source_document": "document.json",
                "slides": [{"type": "text", "title": "Time", "text": "{{metric:duration|comma}} мс"}],
            }
        )
    )
    assert main(["build", str(source)]) == 0
    assert [p.text for p in Document(tmp_path / "document.docx").paragraphs] == [
        "Header 1,5",
        "1,5 мс / 1.5 ms",
    ]
    assert main(["build", str(deck)]) == 0
    assert any(
        shape.has_text_frame and shape.text == "1,5 мс"
        for shape in Presentation(tmp_path / "presentation.pptx").slides[0].shapes
    )
    assert load_project(deck).metrics["duration"] == 1.5
    source.write_text(source.read_text().replace("|comma", "|typo"))
    assert main(["validate", str(source)]) == 1
