from pathlib import Path


def test_source_archive_contains_component_builder_and_templates(tmp_path):
    import shutil
    import subprocess
    import sys
    import tarfile

    for name in ("pyproject.toml", "README.md", "README.ru.md", "MANIFEST.in", "CHANGELOG.md", "AGENTS.md", "LICENSE"):
        shutil.copyfile(name, tmp_path / name)
    for name in ("assets", "docgen", "tools", "tests"):
        shutil.copytree(name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(
        [sys.executable, "-c", "from setuptools.build_meta import build_sdist; build_sdist('dist')"],
        cwd=tmp_path,
        check=True,
    )
    with tarfile.open(next((tmp_path / "dist").glob("*.tar.gz"))) as archive:
        files = {item.name.partition("/")[2] for item in archive if item.isfile()}
    assert "tools/build_packages.py" in files
    assert {"LICENSE", "AGENTS.md", "README.md", "README.ru.md", "CHANGELOG.md"} <= files
    assert {str(path) for path in Path("assets").glob("*.png")} <= files
    assert {str(path) for path in Path("docgen").glob("*/*.md")} <= files
    assert {"tests/test_package.py", "tests/conftest.py"} <= files
    assert "docgen/pdf/microsoft.py" in files
    assert "docgen/project/templates/research/content/slides.json" in files
    assert "docgen/project/templates/research/resources/results.csv" in files
    assert "docgen/project/templates/research/styles/charts.json" in files
    assert "docgen/config/defaults/document.json" in files
    assert "docgen/config/defaults/presentation.json" in files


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
    assert (tmp_path / "report/output/slides.pptx").is_file()


def test_runtime_sources_belong_to_one_distribution():
    from tools.build_packages import partition

    groups = partition(Path("docgen"))
    assert set(groups) == {"docgen-core", "docgen-doc", "docgen-slides", "docgen-charts"}
    assert "docgen/document/generator.py" in groups["docgen-doc"]
    assert "docgen/presentation/generator.py" in groups["docgen-slides"]
    assert "docgen/diagrams/registry.py" in groups["docgen-charts"]
    assert "docgen/project/starters.py" in groups["docgen-core"]
    assert "docgen/highlight.py" in groups["docgen-core"]
    assert "docgen/config/svg.py" in groups["docgen-core"]
    assert "docgen/document/sections/lists.py" in groups["docgen-doc"]
    assert "docgen/document/blocks/callout.py" in groups["docgen-doc"]
    assert "docgen/document/style_extract.py" in groups["docgen-doc"]
    assert "docgen/document/docx_import.py" in groups["docgen-doc"]
    assert "docgen/presentation/style_extract.py" in groups["docgen-slides"]
    assert "docgen/diagrams/cache.py" in groups["docgen-charts"]
    assert "docgen/project/markdown_import.py" in groups["docgen-core"]
    assert "docgen/serve.py" in groups["docgen-core"]
    assert "docgen/bundle.py" in groups["docgen-core"]
    joined = [file for files in groups.values() for file in files]
    assert len(joined) == len(set(joined))
    assert {str(p) for p in Path("docgen").rglob("*.py")} <= set(joined)


def test_document_builds_without_pptx_or_pygments(tmp_path):
    import json
    import shutil
    import subprocess
    import sys

    from docx import Document

    project = tmp_path / "paper"
    project.mkdir()
    (project / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "style_profile": {
                    "kind": "document_style",
                    "code": {"syntax_highlight": True, "background_color": "#F5F7FA"},
                },
                "sections": [
                    {
                        "type": "content",
                        "title": "Code",
                        "content": [
                            {"type": "code", "language": "python", "code": "def add(a, b):\n    return a + b\n"},
                            {"type": "callout", "variant": "tip", "text": "Fallback works cleanly."},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    shutil.copytree("docgen", tmp_path / "docgen", ignore=shutil.ignore_patterns("presentation", "__pycache__"))
    script = """
import sys
for mod in ("pptx", "docgen.presentation", "pygments", "pygments.lexers", "pygments.token"):
    sys.modules[mod] = None
from docgen.cli import document_entrypoint
document_entrypoint()
"""
    result = subprocess.run(
        [sys.executable, "-c", script, "build", str(project / "document.json"), "--html"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    docx_path = project / "document.docx"
    html_path = project / "document.html"
    assert docx_path.is_file()
    assert html_path.is_file()
    doc = Document(docx_path)
    joined = "\n".join(p.text for p in doc.paragraphs)
    assert "def add(a, b):" in joined
    assert "Fallback works cleanly." in joined
    assert "def add(a, b):" in html_path.read_text(encoding="utf-8")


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
