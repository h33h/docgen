"""Engine selection, including independent desktop applications and proof renders."""

import json
import os
import sys
from pathlib import Path
from subprocess import CompletedProcess
from zipfile import ZipFile

import pytest
from pypdf import PdfReader, PdfWriter

from docgen.cli import main


@pytest.fixture(autouse=True)
def clean_selection(monkeypatch):
    from docgen.pdf import microsoft

    monkeypatch.setattr(microsoft, "automation_status", lambda ext: "allowed")
    for key in ("DOCGEN_PDF_ENGINE", "DOCGEN_SOFFICE"):
        monkeypatch.delenv(key, raising=False)


def test_doctor_selects_per_format_and_does_not_require_a_project(monkeypatch, capsys):
    from docgen.pdf import libreoffice, microsoft

    monkeypatch.setattr(
        microsoft, "find", lambda ext: "/Applications/Microsoft Word.app" if ext == ".docx" else None
    )
    monkeypatch.setattr(libreoffice, "find", lambda ext: "/apps/soffice")
    assert main(["doctor", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["docx"]["selected"] == "microsoft"
    assert data["pptx"]["selected"] == "libreoffice"
    assert data["pptx"]["microsoft"] is None
    assert main(["doctor"]) == 0
    details = capsys.readouterr().out
    assert "/Applications/Microsoft Word.app" in details and "/apps/soffice" in details
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "libreoffice")
    assert main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["docx"]["selected"] == "libreoffice"


def test_unavailable_office_fails_only_on_pdf_and_preserves_existing_outputs(tmp_path, monkeypatch, capsys):
    from docgen.pdf import libreoffice, microsoft

    monkeypatch.setattr(microsoft, "find", lambda ext: None)
    monkeypatch.setattr(libreoffice, "find", lambda ext: None)
    assert main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["docx"]["selected"] is None
    assert main(["init", str(tmp_path)]) == 0
    assert main(["build", str(tmp_path)]) == 0
    before = (tmp_path / "document.docx").read_bytes()
    (tmp_path / "document.pdf").write_bytes(b"old")
    capsys.readouterr()
    assert main(["build", str(tmp_path), "--pdf", "--engine", "microsoft", "--json"]) == 1
    assert "Microsoft Word" in json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert (tmp_path / "document.docx").read_bytes() == before
    assert (tmp_path / "document.pdf").read_bytes() == b"old"
    assert main(["check", str(tmp_path), "--layout"]) == 1
    assert "LibreOffice" in capsys.readouterr().err


def test_engine_selection_honors_existing_soffice_config_and_cli_override(tmp_path, monkeypatch, capsys):
    from docgen.pdf import microsoft

    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Word.app")
    monkeypatch.setenv("DOCGEN_SOFFICE", sys.executable)
    assert main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["docx"]["selected"] == "libreoffice"
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "microsoft")
    monkeypatch.setenv("DOCGEN_SOFFICE", str(tmp_path / "not-installed"))
    assert main(["init", str(tmp_path)]) == 0
    assert main(["build", str(tmp_path), "--engine", "libreoffice", "--pdf"]) == 1
    assert "LibreOffice" in capsys.readouterr().err


def test_pinned_engine_only_probes_the_selected_application(monkeypatch):
    from docgen.pdf import libreoffice, microsoft, resolve

    def unexpected(suffix):
        pytest.fail(f"Unexpected Microsoft Office probe for {suffix}")

    monkeypatch.setattr(microsoft, "find", unexpected)
    monkeypatch.setattr(libreoffice, "find", lambda ext: "/apps/soffice")
    assert resolve(".docx", "libreoffice").application == "/apps/soffice"


@pytest.fixture
def office_cache(tmp_path, monkeypatch):
    from docgen.pdf import microsoft

    cache = tmp_path / "Caches" / "docgen"
    monkeypatch.setattr(microsoft, "_cache_root", lambda: cache)
    return cache


@pytest.fixture
def office(monkeypatch, office_cache):
    from docgen.pdf import microsoft

    calls = []

    def export(command, **_kwargs):
        src, dest = map(Path, command[-2:])
        assert dest.parent == office_cache / ("word-pdf" if src.suffix == ".docx" else "powerpoint-pdf")
        assert src.stem == dest.stem
        assert src.is_file() and not dest.exists()
        if src.suffix == ".docx":
            with ZipFile(src) as z:
                assert b"TOC " in z.read("word/document.xml")
        calls.append(src)
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=600)
        writer.write(dest)
        return CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Office.app")
    monkeypatch.setattr(microsoft, "run", export)
    return calls


def test_paired_build_and_layout_reuse_selected_engine_for_text_only_proof(
    report_with_toc, monkeypatch, office, capsys, office_cache
):
    tmp_path = report_with_toc
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "libreoffice")
    assert main(["build", str(tmp_path), "--pdf", "--report", "--engine", "microsoft"]) == 0
    assert [path.suffix for path in office] == [".docx", ".docx", ".pptx"]
    assert all(not file.exists() for file in office)
    assert len(PdfReader(tmp_path / "output/slides.pdf").pages) == 1
    assert "Microsoft" in (tmp_path / "output/validation-report.html").read_text()
    capsys.readouterr()
    assert (
        main(["check", str(tmp_path), "--only", "document", "--layout", "--engine", "microsoft", "--json"])
        == 0
    )
    assert any(e["code"] == "limit.text_pages" for e in json.loads(capsys.readouterr().out)["warnings"])
    assert len(office) == 5
    assert not list(office_cache.rglob("*.pdf"))


def test_watch_uses_selected_engine_on_manifest_pdf_and_changed_inputs(tmp_path, office, monkeypatch):
    from docgen.watch import Watcher

    assert main(["init", str(tmp_path), "--template", "research"]) == 0
    path = tmp_path / "project.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "exports": ["pdf"]}))
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "libreoffice")
    watch = Watcher(tmp_path, "presentation", engine="microsoft")
    assert len(watch.update()) == 2
    assert watch.update() == []
    slides = tmp_path / "content/slides.json"
    slides.write_text(slides.read_text() + " ")
    assert len(watch.update()) == 2
    assert [path.suffix for path in office] == [".pptx", ".pptx"]


def test_terminal_pdf_selection_overrides_environment_for_one_build(tmp_path, office, monkeypatch):
    import asyncio

    from textual.widgets import Checkbox, Select

    from docgen.interfaces.interactive import DocgenApp

    assert main(["init", str(tmp_path), "--kind", "presentation"]) == 0
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "typo")

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            await pilot.press("f8")
            app.screen.query_one("#pdf", Checkbox).value = True
            app.screen.query_one("#pdf-engine", Select).value = "microsoft"
            await pilot.click("#export-files")
            await app.workers.wait_for_complete()
            assert [path.suffix for path in office] == [".pptx"]
            await pilot.press("f8")
            assert app.screen.query_one("#pdf-engine", Select).value == "default"

    asyncio.run(journey())


@pytest.mark.skipif(
    sys.platform != "darwin" or not os.getenv("DOCGEN_TEST_MICROSOFT"),
    reason="opens real Word and PowerPoint with macOS Automation permission",
)
def test_microsoft_exports_report_with_toc_and_deck(report_with_toc):
    from docx import Document

    folder = report_with_toc
    assert main(["build", str(folder), "--pdf", "--engine", "microsoft"]) == 0
    pages = PdfReader(folder / "output/report.pdf", strict=True).pages
    toc = pages[0].extract_text()
    assert "Введение" in toc and "2" in toc and "Error!" not in toc
    doc = Document(folder / "output/report.docx")
    toc_paras = [p.text for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert toc_paras and all("\t" in line and line.split("\t")[1].isdigit() for line in toc_paras)
    slides = PdfReader(folder / "output/slides.pdf", strict=True).pages
    assert len(slides) == 5 and "37,8%" in slides[3].extract_text().replace(" ", "")


def test_word_temporary_copy_does_not_request_updates_for_external_fields(tmp_path):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    from docgen.pdf import microsoft

    original = tmp_path / "input.docx"
    doc = Document()
    doc.add_paragraph("Keep me")
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    doc.settings.element.append(update)
    doc.save(original)
    before = original.read_bytes()
    copy = tmp_path / "copy.docx"
    microsoft.prepare(original, copy)
    assert Document(copy).paragraphs[0].text == "Keep me"
    assert not Document(copy).settings.element.xpath("./w:updateFields")
    assert original.read_bytes() == before


@pytest.mark.parametrize("reason", ["denied", "folder", "timeout", "missing", "corrupt"])
def test_failed_native_conversion_never_publishes_or_switches_engines(
    tmp_path, monkeypatch, capsys, reason, office_cache
):
    from subprocess import TimeoutExpired

    from docgen.pdf import microsoft

    def fail(command, **_kwargs):
        if reason == "denied":
            return CompletedProcess(command, 1, "", "Not authorized (-1743)")
        if reason == "folder":
            Path(command[-1]).write_bytes(b"partial")
            return CompletedProcess(command, 1, "", "save as failed (-1708)")
        if reason == "timeout":
            raise TimeoutExpired(command, 120)
        if reason == "corrupt":
            Path(command[-1]).write_bytes(b"not a PDF")
        return CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Word.app")
    monkeypatch.setattr(microsoft, "run", fail)
    assert main(["init", str(tmp_path)]) == 0
    before = [tmp_path / "document.pdf", tmp_path / "document.docx"]
    for path in before:
        path.write_bytes(b"previous")
    capsys.readouterr()
    assert main(["build", str(tmp_path), "--engine", "auto", "--pdf", "--json"]) == 1
    result = capsys.readouterr()
    message = json.loads(result.out)["errors"][0]["message"]
    assert "Microsoft Word" in message and "--engine libreoffice" in message
    if reason in {"denied", "timeout"}:
        assert "Automation" in message
    if reason == "folder":
        assert "word-pdf" in message
    assert not list(office_cache.rglob("*.pdf"))
    assert [path.read_bytes() for path in before] == [b"previous", b"previous"]
    assert not list(tmp_path.glob(".docgen-*"))


def test_office_cache_collision_keeps_existing_files_and_rejects_symlinks(tmp_path, office, office_cache):
    from docgen.pdf import microsoft

    cache = office_cache / "word-pdf"
    cache.mkdir(parents=True)
    work = tmp_path / "work.docx"
    target = tmp_path / "work.pdf"
    existing = cache / "work.pdf"
    existing.write_bytes(b"other export")
    with pytest.raises(RuntimeError, match="already exists"):
        microsoft.render("Microsoft Word", work, target)
    assert existing.read_bytes() == b"other export"
    (office_cache / "powerpoint-pdf").symlink_to(cache, target_is_directory=True)
    with pytest.raises(RuntimeError, match="symbolic link"):
        microsoft.render("Microsoft PowerPoint", tmp_path / "other.pptx", tmp_path / "other.pdf")
    assert not office and not target.exists()


@pytest.mark.parametrize("access", ["needs-consent", "pending", "denied"])
def test_auto_skips_microsoft_when_automation_needs_permission(monkeypatch, capsys, access):
    from docgen.pdf import libreoffice, microsoft

    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Word.app")
    monkeypatch.setattr(microsoft, "automation_status", lambda ext: access)
    monkeypatch.setattr(libreoffice, "find", lambda ext: "soffice")
    assert main(["engines", "list", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["docx"]["selected"] == "libreoffice"
    assert data["docx"]["automation"] == access
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "microsoft")
    assert main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["docx"]["selected"] == "microsoft"


def test_invalid_engine_environment_only_affects_pdf_operations(tmp_path, monkeypatch, capsys):
    assert main(["init", str(tmp_path)]) == 0
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "typo")
    assert main(["build", str(tmp_path), "--html"]) == 0
    capsys.readouterr()
    assert main(["doctor", "--json"]) == 1
    assert "typo" in json.loads(capsys.readouterr().out)["errors"][0]["message"]
    assert main(["build", str(tmp_path), "--pdf"]) == 1
    assert not (tmp_path / "document.pdf").exists()
