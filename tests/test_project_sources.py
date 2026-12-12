import json

import pytest
from docx import Document

from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project


def write(root, name, data):
    path = root / name
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_project_resolves_nested_variables_template_and_markdown(tmp_path):
    write(tmp_path, "vars.json", {"author": {"name": "Ada"}, "n": 2})
    write(tmp_path, "base.json", {"kind": "document_style", "styles": {"body": {"font_size_pt": 13}}})
    write(
        tmp_path,
        "style.json",
        {"kind": "document_style", "extends": "base.json", "styles": {"body": {"bold": True}}},
    )
    write(tmp_path, "resources.json", {"tables": [{"id": "tbl", "rows": [["{{var:author.name}}"]]}]})
    write(
        tmp_path,
        "template.json",
        {
            "kind": "document",
            "variables": "vars.json",
            "metadata": {"title": "{{author.name}}"},
            "style_profile": "style.json",
            "resources": "resources.json",
            "sections": [{"type": "content", "content_file": "notes.md"}],
        },
    )
    (tmp_path / "notes.md").write_text(
        "# {{author.name}}\n\nРаздел {{var:n}}\n\n- One\n- Two\n\n{{table:tbl}}"
    )
    source = write(
        tmp_path,
        "doc.json",
        {"kind": "document", "template": "template.json", "metadata": {"subject": "Overview"}},
    )
    assert main(["build", str(source)]) == 0
    doc = Document(tmp_path / "document.docx")
    assert doc.core_properties.title == "Ada" and doc.core_properties.subject == "Overview"
    assert doc.styles["Normal"].font.size.pt == 13 and doc.styles["Normal"].font.bold
    assert [p.text for p in doc.paragraphs] == ["Ada", "Раздел 2", "One", "Two"]
    assert doc.tables[0].cell(0, 0).text == "Ada"


def test_rejects_missing_variables_even_in_content_files(tmp_path):
    source = write(
        tmp_path,
        "doc.json",
        {"kind": "document", "sections": [{"type": "content", "content_file": "body.json"}]},
    )
    write(tmp_path, "body.json", [{"type": "paragraph", "text": "{{var:missing}}"}])
    with pytest.raises(ConfigLoadError, match="body.json.*missing"):
        load_project(source)


@pytest.mark.parametrize("filename", ["../outside.json", "escape.json", "missing.json", "cycle.json"])
def test_profile_or_template_cannot_escape_or_loop(tmp_path, filename):
    root = tmp_path / "root"
    root.mkdir()
    outside = write(tmp_path, "outside.json", {"kind": "document_style"})
    (root / "escape.json").symlink_to(outside)
    write(root, "cycle.json", {"kind": "document_style", "extends": "cycle.json"})
    source = write(
        root,
        "doc.json",
        {
            "kind": "document",
            "style_profile": {"kind": "document_style", "extends": filename},
            "sections": [{"type": "content", "content": []}],
        },
    )
    with pytest.raises(ConfigLoadError, match="outside project root|not found|cycl"):
        load_project(source)


def test_typed_data_can_feed_both_document_body_and_resource(tmp_path):
    source = write(
        tmp_path,
        "document.json",
        {
            "kind": "document",
            "datasets": {"points": {"columns": ["x", "y"], "rows": [["A", 10], ["B", 14]]}},
            "metrics": {"average": {"operation": "mean", "source": "points.y"}},
            "resources": {"tables": [{"id": "sample", "dataset": "points"}]},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Mean {{metric:average}}"},
                        {"type": "table", "ref": "sample"},
                    ],
                }
            ],
        },
    )
    assert main(["build", str(source)]) == 0
    result = Document(tmp_path / "document.docx")
    assert result.paragraphs[0].text == "Mean 12"
    assert result.tables[0].cell(2, 1).text == "14"


def test_count_substitution_keeps_existing_template_appearance(tmp_path):
    from docx.shared import Pt

    base = Document()
    base.styles["Normal"].font.size = Pt(19)
    base.add_paragraph("{{content}}")
    base.save(tmp_path / "base.docx")
    config = write(
        tmp_path,
        "document.json",
        {
            "kind": "document",
            "base_template": "base.docx",
            "sections": [
                {"type": "content", "content": [{"type": "paragraph", "text": "{{count:figures}} figures"}]}
            ],
        },
    )
    assert main(["build", str(config)]) == 0
    doc = Document(tmp_path / "document.docx")
    assert doc.paragraphs[0].text == "0 figures"
    assert doc.styles["Normal"].font.size == Pt(19)
