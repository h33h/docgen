from pathlib import Path


def test_linked_deck_can_build_without_docx_package_files(tmp_path):
    import shutil
    import subprocess
    import sys

    from docgen.project.starters import init_project

    init_project(tmp_path / "report", template="research")
    shutil.copytree("docgen", tmp_path / "docgen", ignore=shutil.ignore_patterns("document", "__pycache__"))
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['docgen.document'] = None; from docgen.cli import entrypoint; entrypoint()",
            "build",
            "report",
            "--only",
            "presentation",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "report/output/defense.pptx").is_file()


def test_runtime_sources_belong_to_one_distribution():
    from tools.build_packages import partition

    groups = partition(Path("docgen"))
    assert set(groups) == {"docgen-core", "docgen-doc", "docgen-slides", "docgen-charts"}
    assert "docgen/document/generator.py" in groups["docgen-doc"]
    assert "docgen/presentation/generator.py" in groups["docgen-slides"]
    assert "docgen/diagrams/registry.py" in groups["docgen-charts"]
    assert "docgen/project/starters.py" in groups["docgen-core"]
    joined = [file for files in groups.values() for file in files]
    assert len(joined) == len(set(joined))
    assert {str(p) for p in Path("docgen").rglob("*.py")} <= set(joined)


def test_chart_extraction_does_not_require_office_even_with_images_and_templates(tmp_path):
    import json
    import subprocess
    import sys

    from docx import Document
    from PIL import Image
    from pptx import Presentation

    Image.new("RGB", (2, 2)).save(tmp_path / "logo.png")
    doc = Document()
    doc.add_paragraph("{{content}}")
    doc.save(tmp_path / "blank.docx")
    Presentation().save(tmp_path / "blank.pptx")
    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "base_template": "blank.docx",
                "resources": {
                    "figures": [
                        {"type": "image", "path": "logo.png", "id": "logo"},
                        {"id": "a", "type": "bar", "labels": ["X"], "values": [1]},
                    ]
                },
                "sections": [{"type": "content", "content": [{"type": "figure", "ref": "a"}]}],
            }
        )
    )
    (tmp_path / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "source_document": "document.json",
                "base_template": "blank.pptx",
                "title": "Test",
                "slides": [{"type": "figure", "ref": "logo"}],
            }
        )
    )
    (tmp_path / "project.json").write_text(
        json.dumps({"kind": "project", "document": "document.json", "presentation": "presentation.json"})
    )
    script = """
import sys
sys.modules.update({key: None for key in ('docx', 'pptx', 'docgen.document', 'docgen.presentation')})
from docgen.cli import main
sys.exit(main(['charts','export',sys.argv[1]]))
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "output/charts/chart-001.png").is_file()
    (tmp_path / "logo.png").write_bytes(b"invalid")
    failed = subprocess.run([sys.executable, "-c", script, str(tmp_path)], text=True, capture_output=True)
    assert failed.returncode == 1 and "logo" in failed.stderr
