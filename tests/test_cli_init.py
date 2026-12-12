import json
from pathlib import Path
import subprocess
import sys

from docgen import __version__
from docgen.cli import main
from docx import Document
from docx.shared import Pt as DocxPt
from pptx import Presentation
from pptx.util import Pt as PptxPt
import pytest


def test_init_document_creates_valid_config(tmp_path: Path):
    target = tmp_path / "project"
    assert main(["init", str(target)]) == 0
    data = json.loads((target / "document.json").read_text(encoding="utf-8"))
    assert data["kind"] == "document"
    assert data["sections"][0]["type"] == "content"
    assert (target / "content").is_dir()
    assert (target / "assets").is_dir()


def test_init_presentation_creates_valid_config(tmp_path: Path):
    target = tmp_path / "slides"
    assert main(["init", str(target), "--kind", "presentation"]) == 0
    data = json.loads((target / "presentation.json").read_text(encoding="utf-8"))
    assert data["kind"] == "presentation"
    assert [slide["type"] for slide in data["slides"]] == ["title", "text"]
    assert (target / "assets").is_dir()


def test_init_refuses_non_empty_directory(tmp_path: Path, capsys):
    target = tmp_path / "project"
    target.mkdir()
    marker = target / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    assert main(["init", str(target)]) == 1
    assert marker.read_text(encoding="utf-8") == "keep"
    assert "not empty" in capsys.readouterr().err


def test_module_help_and_version_are_available():
    help_result = subprocess.run(
        [sys.executable, "-m", "docgen", "--help"], capture_output=True, text=True
    )
    version_result = subprocess.run(
        [sys.executable, "-m", "docgen", "--version"], capture_output=True, text=True
    )
    assert help_result.returncode == 0
    assert "init" in help_result.stdout
    assert version_result.returncode == 0
    assert version_result.stdout.strip() == f"docgen {__version__}"


@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_init_creates_editable_external_profile_used_by_build(tmp_path: Path, kind):
    target = tmp_path / kind
    assert main(["init", str(target), "--kind", kind]) == 0
    source = target / f"{kind}.json"
    config = json.loads(source.read_text(encoding="utf-8"))
    profile_path = target / config["style_profile"]
    assert profile_path.parent.name == "styles"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert profile["kind"] == f"{kind}_style"
    profile["styles"]["body"]["font_size_pt"] = 17
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    assert main(["build", str(source)]) == 0
    if kind == "document":
        output = Document(target / "document.docx")
        assert output.styles["Normal"].font.size == DocxPt(17)
    else:
        output = Presentation(target / "presentation.pptx")
        body = next(shape for shape in output.slides[1].shapes if hasattr(shape, "text") and shape.text == "Start writing here.")
        assert body.text_frame.paragraphs[0].font.size == PptxPt(17)
