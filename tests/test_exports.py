import json
import os
import shutil

import pytest

from docgen.cli import main


def test_standalone_html_and_report_escape_markup(tmp_path):
    assert main(["init", str(tmp_path), "--kind", "project"]) == 0
    variables = tmp_path / "variables.json"
    values = json.loads(variables.read_text())
    values["title"] = "<script>alert(1)</script>"
    variables.write_text(json.dumps(values))
    assert main(["preview", str(tmp_path)]) == 0
    output = tmp_path / "output"
    assert not list(output.glob("*.docx"))
    for stem in ("report", "defense"):
        markup = (output / (stem + ".html")).read_text()
        assert "data:image/png;base64," in markup
        assert "&lt;script&gt;" in markup and "<script>" not in markup
    assert main(["build", str(tmp_path), "--report", "--charts"]) == 0
    assert (output / "validation-report.html").exists()
    assert (output / "charts/chart-001.png").read_bytes().startswith(b"\x89PNG")


def test_failed_pdf_build_keeps_previous_outputs(tmp_path, monkeypatch, capsys):
    assert main(["init", str(tmp_path)]) == 0
    monkeypatch.setenv("DOCGEN_SOFFICE", str(tmp_path / "missing-office"))
    outputs = [tmp_path / "document.docx", tmp_path / "document.pdf"]
    for path in outputs:
        path.write_bytes(b"old")
    assert main(["build", str(tmp_path), "--pdf"]) == 1
    assert "LibreOffice" in capsys.readouterr().err
    assert [p.read_bytes() for p in outputs] == [b"old", b"old"]


def test_charts_commands_and_derived_schema(tmp_path, capsys):
    assert main(["init", str(tmp_path), "--kind", "project"]) == 0
    assert main(["charts", "list"]) == 0
    assert "line" in capsys.readouterr().out
    assert main(["charts", "export", str(tmp_path), "--format", "svg"]) == 0
    assert "<svg" in (tmp_path / "output/charts/chart-001.svg").read_text()
    capsys.readouterr()
    assert main(["schema", "charts"]) == 0
    assert "resources" in json.loads(capsys.readouterr().out)["properties"]


@pytest.mark.skipif(not (os.getenv("DOCGEN_SOFFICE") or shutil.which("soffice")), reason="needs LibreOffice")
def test_pdf_build_has_both_formats_and_calculated_toc(tmp_path):
    from pypdf import PdfReader

    assert main(["init", str(tmp_path), "--template", "vsu/diploma-work@1"]) == 0
    assert main(["build", str(tmp_path), "--pdf", "--report", "--engine", "libreoffice"]) == 0
    pages = PdfReader(tmp_path / "output/diploma.pdf").pages
    assert "Реферат" in pages[2].extract_text()
    toc = pages[3].extract_text()
    assert "Введение" in toc and "Update this field" not in toc and "5" in toc
    assert len(PdfReader(tmp_path / "output/defense.pdf").pages) == 5


def test_layout_check_uses_real_office_without_touching_outputs(tmp_path, monkeypatch, capsys):
    assert main(["init", str(tmp_path)]) == 0
    monkeypatch.setenv("DOCGEN_SOFFICE", str(tmp_path / "missing-office"))
    assert main(["check", str(tmp_path), "--layout"]) == 1
    assert "LibreOffice" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.docx"))
