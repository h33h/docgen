import json
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation

from docgen.cli import main


def write(path: Path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def project(root):
    write(
        root / "document.json",
        {
            "kind": "document",
            "variables": {"name": "Jane"},
            "sections": [
                {
                    "type": "content",
                    "content": [{"type": "paragraph", "text": "Hello {{name}}", "id": "greeting"}],
                }
            ],
        },
    )
    write(
        root / "presentation.json",
        {
            "kind": "presentation",
            "source_document": "document.json",
            "title": "{{name}}",
            "slides": [{"type": "linked", "source": "greeting"}],
        },
    )
    return write(
        root / "project.json",
        {"kind": "project", "document": "document.json", "presentation": "presentation.json"},
    )


def test_build_linked_project_and_pick_target(tmp_path, monkeypatch):
    manifest = project(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert main(["build", "--only", "presentation"]) == 0
    assert not (tmp_path / "document.docx").exists()
    assert main(["build", manifest, "--all"]) == 0
    assert Document(tmp_path / "document.docx").paragraphs[0].text == "Hello Jane"
    slide = Presentation(tmp_path / "presentation.pptx").slides[0]
    assert "Hello Jane" in [s.text for s in slide.shapes]


def test_validate_finds_unknown_link_without_build(tmp_path, capsys):
    manifest = project(tmp_path)
    ppt = tmp_path / "presentation.json"
    ppt.write_text(ppt.read_text().replace("greeting", "absent"))
    assert main(["validate", manifest, "--json"]) == 1
    assert "absent" in json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert not (tmp_path / "document.docx").exists()


@pytest.mark.parametrize(("kind", "extension"), [("document", ".docx"), ("presentation", ".pptx")])
def test_wrong_output_extension_fails_before_creating_export_directory(tmp_path, capsys, kind, extension):
    manifest = project(tmp_path)
    output = tmp_path / "exports" / "result.txt"
    assert main(["build", manifest, "--only", kind, "-o", str(output), "--html"]) == 1
    assert extension in capsys.readouterr().err
    assert not output.parent.exists()


def test_failed_second_renderer_preserves_both_files(tmp_path, monkeypatch):
    manifest = project(tmp_path)
    outputs = [tmp_path / name for name in ("document.docx", "presentation.pptx")]
    for path in outputs:
        path.write_bytes(b"old")

    def fail(*_args):
        raise RuntimeError("chart error")

    monkeypatch.setattr("docgen.presentation.PresentationGenerator.generate", fail)
    assert main(["build", manifest]) == 1
    assert [p.read_bytes() for p in outputs] == [b"old", b"old"]
    assert not list(tmp_path.glob(".docgen-*"))


def test_source_document_does_not_require_docx_during_projection(tmp_path):
    import subprocess
    import sys

    project(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"""
import sys
sys.modules['docx'] = None
from docgen.cli import main
assert main(['build',{str(tmp_path / "presentation.json")!r}]) == 0
""",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("kind", ["document", "presentation", "project", "chart"])
def test_schema_describes_inputs(kind, capsys):
    assert main(["schema", kind]) == 0
    schema = json.loads(capsys.readouterr().out)
    if kind in ("document", "presentation"):
        assert {"variables", "datasets", "metrics", "resources", "template"} <= schema["properties"].keys()
    elif kind == "project":
        assert "document" in schema["properties"]
    else:
        assert "bar" in schema["discriminator"]["mapping"]


def test_tools_restrict_input_kind(tmp_path):
    from docgen.cli import main

    project(tmp_path)
    assert main(["build", str(tmp_path / "document.json")], tool="presentation") == 1
    assert not (tmp_path / "document.docx").exists()
    assert main(["build", str(tmp_path / "project.json")], tool="presentation") == 0
    assert (tmp_path / "presentation.pptx").exists()
    assert not (tmp_path / "document.docx").exists()


def test_projection_resolves_inline_links_before_pptx(tmp_path):
    write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"headings": True},
            "references": [{"id": "s", "text": "book"}],
            "sections": [
                {
                    "type": "content",
                    "title": "Start",
                    "id": "start",
                    "content": [
                        {
                            "type": "heading",
                            "id": "topic",
                            "level": 2,
                            "text": "First {{ref:start}} {{cite:s}}",
                        },
                        {"type": "paragraph", "text": "Last {{field:page_count}}", "id": "count"},
                    ],
                }
            ],
        },
    )
    source = write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "source_document": "document.json",
            "title": "Deck",
            "slides": [{"type": "linked", "source": "topic"}, {"type": "linked", "source": "count"}],
        },
    )
    assert main(["build", source]) == 0
    slides = Presentation(tmp_path / "presentation.pptx").slides
    labels = [shape.text for s in slides for shape in s.shapes if shape.has_text_frame]
    assert "First 1 [1]" in labels and "Last …" in labels


def test_describe_registered_type_and_explain_project(tmp_path, capsys):
    path = project(tmp_path)
    assert main(["describe", "block", "table"]) == 0
    assert "ref" in json.loads(capsys.readouterr().out)["required"]
    assert main(["inspect", path, "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert "document.json" in info["presentation"]["inputs"]
    assert info["presentation"]["config"]["slides"][0]["text"] == "Hello Jane"


def test_workspace_configures_publication_without_flags(tmp_path):
    manifest = Path(project(tmp_path))
    write(manifest, {**json.loads(manifest.read_text()), "exports": ["html", "report"]})
    assert main(["build", str(manifest)]) == 0
    assert all(
        (tmp_path / name).is_file()
        for name in ["validation-report.html", "document.html", "presentation.html"]
    )


def test_rules_type_mismatch_does_not_read_external_data(tmp_path):
    file = write(
        tmp_path / "source.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "content": []}],
            "rules": [{"limits": [{"measure": "seconds", "minimum": 1}]}],
        },
    )
    assert main(["build", file]) == 1
