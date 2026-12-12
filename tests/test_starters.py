import json

from docx import Document
from pptx import Presentation

from docgen.application import load_targets
from docgen.cli import main


def test_edit_dataset_and_rebuild_both_outputs(tmp_path):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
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
    assert doc.metric_units["before"] == "мс"


def test_template_catalog_and_unknown_template(tmp_path, capsys):
    assert main(["templates", "list"]) == 0
    names = [line.split()[0] for line in capsys.readouterr().out.splitlines()]
    assert names == ["document", "presentation", "research"]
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


def test_custom_rules_check_text_in_a_specific_block_role(tmp_path, capsys):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    source = tmp_path / "document.json"
    config = json.loads(source.read_text())
    config["rules"] = [
        {
            "limits": [
                {"measure": "characters", "role": "chapter", "block_role": "finding", "minimum": 20},
                {"measure": "citations", "minimum": 1, "severity": "warning"},
            ]
        }
    ]
    source.write_text(json.dumps(config))
    capsys.readouterr()
    assert main(["check", str(tmp_path), "--json"]) == 0
    assert "limit.citations" in capsys.readouterr().out
    path = tmp_path / "content/results.json"
    data = json.loads(path.read_text())
    next(item for item in data if item.get("role") == "finding")["text"] = "Short"
    path.write_text(json.dumps(data))
    assert main(["check", str(tmp_path), "--json"]) == 1
    assert "limit.characters" in {i["code"] for i in json.loads(capsys.readouterr().out)["errors"]}


def test_directory_as_reusable_template_without_python(tmp_path):
    base = tmp_path / "starter"
    assert main(["init", str(base)]) == 0
    expected = json.loads((base / "document.json").read_text())
    target = tmp_path / "new"
    assert main(["init", str(target), "--from", str(base)]) == 0
    assert json.loads((target / "document.json").read_text()) == expected
    assert main(["build", str(target)]) == 0
    assert not list(base.glob("*.docx"))
    (base / "escape").symlink_to(tmp_path, target_is_directory=True)
    assert main(["init", str(tmp_path / "bad"), "--from", str(base)]) == 1
    assert not (tmp_path / "bad").exists()
