import json

import pytest
from docx import Document
from pptx import Presentation

from docgen.application import load_targets
from docgen.cli import main


@pytest.mark.parametrize("name", ["research", "vsu/diploma-work@1"])
def test_edit_dataset_and_rebuild_both_outputs(tmp_path, name, capsys):
    assert main(["init", str(tmp_path), "--template", name]) == 0
    source = tmp_path / "project.json"
    assert source.is_file()
    assert main(["build", str(source)]) == 0
    doc, deck = load_targets(source)
    old = doc.metrics["change"]
    data = tmp_path / "resources/results.csv"
    data.write_text("method,before,after\nA,10,20\nB,20,40\n")
    assert main(["build", str(tmp_path)]) == 0
    updated = load_targets(source)[0]
    assert updated.metrics["change"] == 100 and old != 100
    word = Document(tmp_path / doc.config.output)
    slides = Presentation(tmp_path / deck.config.output)
    assert any("100%" in p.text for p in word.paragraphs)
    assert any(
        "100%" in shape.text for slide in slides.slides for shape in slide.shapes if shape.has_text_frame
    )
    assert any(shape.has_chart for slide in slides.slides for shape in slide.shapes)
    if name.startswith("vsu"):
        assert [s._sectPr.xpath("./w:pgNumType/@w:start") for s in word.sections[:3]] == [["1"], [], ["2"]]
        assert "1 рис." in word._element.xml
        capsys.readouterr()
        assert main(["check", str(source), "--json"]) == 0
        assert "limit.citations" in capsys.readouterr().out


def test_template_catalog_and_unknown_template(tmp_path, capsys):
    assert main(["templates", "list"]) == 0
    assert "vsu/diploma-work@1" in capsys.readouterr().out
    assert main(["init", str(tmp_path), "--template", "missing"]) == 1
    assert not list(tmp_path.iterdir())


def test_workspace_refuses_template_as_target(tmp_path):
    base = tmp_path / "template.docx"
    doc = Document()
    doc.add_paragraph("{{content}}")
    doc.save(base)
    original = base.read_bytes()
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "base_template": "template.docx",
                "output": "template.docx",
                "sections": [{"type": "content", "content": []}],
            }
        )
    )
    assert main(["build", str(source)]) == 1
    assert base.read_bytes() == original


def test_vsu_abstract_has_required_keywords_text_and_page_field(tmp_path, capsys):
    assert main(["init", str(tmp_path), "--template", "vsu/diploma-work@1"]) == 0
    doc = load_targets(tmp_path)[0].config
    blocks = doc.sections[2].content
    assert "{{field:page_count}}" in blocks[0].text
    assert 1600 <= len(" ".join(b.text for b in blocks if b.role == "abstract_text")) <= 2200
    path = tmp_path / "content/abstract.json"
    data = json.loads(path.read_text())
    for item in data:
        if item.get("role") == "abstract_text":
            item["text"] = "Short"
    path.write_text(json.dumps(data))
    capsys.readouterr()
    assert main(["check", str(tmp_path), "--json"]) == 1
    assert "limit.characters" in {i["code"] for i in json.loads(capsys.readouterr().out)["errors"]}
