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
    help_result = subprocess.run([sys.executable, "-m", "docgen", "--help"], capture_output=True, text=True)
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
        body = next(
            shape
            for shape in output.slides[1].shapes
            if hasattr(shape, "text") and shape.text == "Start writing here."
        )
        assert body.text_frame.paragraphs[0].font.size == PptxPt(17)


def test_paired_starter_has_same_editable_profiles_as_individual_targets(tmp_path):
    paired = tmp_path / "pair"
    assert main(["init", str(paired), "--template", "research"]) == 0
    for kind in ("document", "presentation"):
        single = tmp_path / kind
        assert main(["init", str(single), "--kind", kind]) == 0
        filename = f"styles/{kind}.json"
        assert json.loads((paired / filename).read_text()) == json.loads((single / filename).read_text())


def test_edited_profiles_control_both_outputs_and_previews(tmp_path):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    styles = tmp_path / "styles"
    (styles / "document.json").write_text(
        json.dumps(
            {
                "kind": "document_style",
                "styles": {
                    "body": {"font_name": "Verdana", "font_size_pt": 13},
                    "heading_1": {"color": "#803456", "alignment": "right"},
                },
                "tables": {"header_fill_color": "#DEEEFF"},
            }
        )
    )
    (styles / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation_style",
                "accent_color": "#873612",
                "styles": {
                    "cover_title": {"color_role": "accent"},
                    "title": {"color_role": "accent", "color": "#123456"},
                },
                "layout": {"cover_title": {"x": 0.1}},
            }
        )
    )
    assert main(["build", str(tmp_path), "--html"]) == 0
    output = tmp_path / "output"
    doc = Document(output / "report.docx")
    assert doc.styles["Normal"].font.name == "Verdana"
    assert str(doc.styles["Heading 1"].font.color.rgb) == "803456"
    doc_html = (output / "report.html").read_text()
    assert "font-family:'Verdana'" in doc_html and "font-size:13pt" in doc_html
    assert "color:#803456" in doc_html and "text-align:right" in doc_html
    assert "background:#DEEEFF" in doc_html
    deck = Presentation(output / "slides.pptx")
    for index, color in enumerate(("873612", "123456")):
        title = deck.slides[index].shapes[0]
        assert str(title.text_frame.paragraphs[0].font.color.rgb) == color
    assert deck.slides[0].shapes[0].left == round(0.1 * deck.slide_width)
    html = (output / "slides.html").read_text()
    assert "color:#873612" in html and "color:#123456" in html


def test_paired_starter_chart_palette_controls_export_and_native_slide(tmp_path):
    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    profile = tmp_path / "styles/charts.json"
    values = json.loads(profile.read_text())
    values["palette"] = ["#6A3891", "#CB7023"]
    profile.write_text(json.dumps(values))
    assert main(["build", str(tmp_path), "--only", "presentation"]) == 0
    slide = Presentation(tmp_path / "output/slides.pptx").slides[3]
    chart = next(shape.chart for shape in slide.shapes if shape.has_chart)
    assert [str(series.format.fill.fore_color.rgb) for series in chart.series] == ["6A3891", "CB7023"]
    assert main(["charts", "export", str(tmp_path), "--format", "svg"]) == 0
    svg = (tmp_path / "output/charts/chart-001.svg").read_text().lower()
    assert "#6a3891" in svg and "#cb7023" in svg
