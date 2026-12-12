import json
from pathlib import Path

from docx import Document
import matplotlib.pyplot as plt
import pytest

from docgen.config.loader import load_project
from docgen.document.generator import DocumentGenerator
from docgen.document.sections import SectionRendererRegistry


def write_project(tmp_path: Path) -> Path:
    image = tmp_path / "image.png"
    figure, axes = plt.subplots(figsize=(1, 1))
    axes.plot([0, 1], [0, 1])
    figure.savefig(image)
    plt.close(figure)
    config = {
        "kind": "document",
        "output": "result.docx",
        "metadata": {"title": "Generated title", "author": "Author"},
        "resources": {
            "tables": [{"id": "table", "headers": ["A"], "rows": [["1"]]}],
            "figures": [{"id": "image", "type": "image", "path": "image.png"}],
        },
        "sections": [
            {
                "type": "content",
                "title": "Overview",
                "content": [
                    {"type": "paragraph", "text": "Body"},
                    {"type": "table", "ref": "table"},
                    {"type": "figure", "ref": "image"},
                ],
            }
        ],
    }
    source = tmp_path / "document.json"
    source.write_text(json.dumps(config), encoding="utf-8")
    return source


def test_document_generator_builds_readable_docx(tmp_path: Path):
    source = write_project(tmp_path)
    output = DocumentGenerator(load_project(source)).generate()
    generated = Document(output)
    assert output == tmp_path / "result.docx"
    assert generated.core_properties.title == "Generated title"
    assert generated.core_properties.author == "Author"
    assert "Overview" in [paragraph.text for paragraph in generated.paragraphs]
    assert len(generated.tables) == 1
    assert len(generated.inline_shapes) == 1


def test_generation_failure_preserves_existing_target(tmp_path: Path, monkeypatch):
    source = write_project(tmp_path)
    target = tmp_path / "result.docx"
    target.write_bytes(b"original")

    def fail(section, context):
        raise RuntimeError("render failed")

    monkeypatch.setattr(SectionRendererRegistry, "render", fail)
    with pytest.raises(RuntimeError, match="render failed"):
        DocumentGenerator(load_project(source)).generate()
    assert target.read_bytes() == b"original"
    assert list(tmp_path.glob(".docgen-*.tmp")) == []


def test_explicit_output_is_resolved_from_working_directory(tmp_path: Path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    source = write_project(project)
    monkeypatch.chdir(tmp_path)
    output = DocumentGenerator(load_project(source)).generate(Path("custom.docx"))
    assert output == tmp_path / "custom.docx"


@pytest.mark.parametrize("bibliography_position", [0, 1, 2])
def test_bibliography_uses_entire_document_in_first_citation_order(tmp_path: Path, bibliography_position):
    (tmp_path / "body.json").write_text(json.dumps([
        {"type": "bullet_list", "items": ["First {{cite:beta}}", "Again {{cite:beta}}"]}
    ]), encoding="utf-8")
    sections = [
        {"type": "content", "content_file": "body.json"},
        {"type": "content", "content": [{"type": "paragraph", "text": "Then {{cite:alpha}} and {{cite:beta}}"}]},
    ]
    sections.insert(bibliography_position, {"type": "bibliography"})
    source = tmp_path / "document.json"
    source.write_text(json.dumps({
        "kind": "document",
        "references": [
            {"id": "alpha", "text": "Alpha source"},
            {"id": "beta", "text": "Beta source"},
            {"id": "unused", "text": "Unused source"},
        ],
        "sections": sections,
    }), encoding="utf-8")
    generated = Document(DocumentGenerator(load_project(source)).generate())
    texts = [paragraph.text for paragraph in generated.paragraphs]
    assert "1 Beta source" in texts
    assert "2 Alpha source" in texts
    assert texts.index("1 Beta source") < texts.index("2 Alpha source")
    assert "First [1]" in texts
    assert "Again [1]" in texts
    assert "Then [2] and [1]" in texts
    assert not any("Unused source" in text for text in texts)
