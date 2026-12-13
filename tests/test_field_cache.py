"""Tests for caching calculated page numbers into DOCX TOC, object lists, pageref, and NUMPAGES fields."""

from __future__ import annotations

import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from docx import Document
from pypdf import PdfWriter

from docgen.cli import main
from docgen.config.loader import load_project
from docgen.document import DocumentGenerator
from docgen.document.field_cache import (
    apply_cached_fields,
    build_probe_docx,
    parse_field_markers,
    referenced_fields,
)


def _sample_project(tmp_path: Path) -> Path:
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "numbering": {"headings": True, "tables": "global"},
                "style_profile": {
                    "kind": "document_style",
                    "footer": {"right": "Page {{field:page}} of {{field:page_count}}"},
                },
                "resources": {
                    "tables": [
                        {"id": "t1", "headers": ["A"], "rows": [["1"]], "caption": "Summary table"}
                    ]
                },
                "sections": [
                    {"type": "toc", "title": "Contents", "max_level": 2},
                    {"type": "list_of_tables", "title": "List of Tables", "page_break_before": True},
                    {
                        "type": "content",
                        "id": "intro",
                        "title": "Introduction",
                        "page_break_before": True,
                        "content": [
                            {
                                "type": "paragraph",
                                "text": "See table {{ref:tbl}} on p. {{pageref:tbl}} (total {{field:page_count}} / {{field:pages}}).",
                            }
                        ],
                    },
                    {
                        "type": "content",
                        "id": "results",
                        "title": "Results",
                        "page_break_before": True,
                        "content": [
                            {"type": "heading", "level": 2, "text": "Details"},
                            {"type": "table", "id": "tbl", "ref": "t1"},
                        ],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return source


def test_referenced_fields_and_apply_cached_fields_is_idempotent(tmp_path):
    source = _sample_project(tmp_path)
    out = DocumentGenerator(load_project(source)).generate()

    bookmarks, has_numpages = referenced_fields(out)
    assert has_numpages is True
    # Must discover bookmarks for TOC headings, object list table caption, inline pageref, and page_count.
    assert len(bookmarks) >= 5

    mapping = {bm: str(i + 2) for i, bm in enumerate(bookmarks)}
    updated = apply_cached_fields(out, mapping, numpages="9")
    assert updated >= 6

    doc = Document(out)
    # TOC paragraphs now display their cached page numbers right after the tab.
    toc_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert len(toc_paras) == 4  # 3 TOC headings + 1 list_of_tables entry
    for para in toc_paras:
        parts = para.text.split("\t")
        assert len(parts) == 2 and parts[1].isdigit()

    # Inline pageref, page_count, and pages fields now display cached numbers.
    intro_para = next(p for p in doc.paragraphs if "See table" in p.text)
    assert "9" in intro_para.text
    assert any(f"on p. {val}" in intro_para.text for val in mapping.values())

    # Footer NUMPAGES field also cached.
    footer_text = doc.sections[0].footer.paragraphs[0].text
    assert "of 9" in footer_text

    # All fields populated -> w:updateFields cleared so Word does not prompt on open.
    assert not doc.settings._element.xpath("./w:updateFields")

    # Re-applying with updated numbers replaces cached values instead of duplicating them.
    mapping2 = {bm: str(i + 10) for i, bm in enumerate(bookmarks)}
    apply_cached_fields(out, mapping2, numpages="25")
    doc2 = Document(out)
    toc_paras2 = [p for p in doc2.paragraphs if p.style.name == "Docgen Contents"]
    for para in toc_paras2:
        parts = para.text.split("\t")
        assert len(parts) == 2 and int(parts[1]) >= 10
    assert "of 25" in doc2.sections[0].footer.paragraphs[0].text


def test_parse_field_markers_handles_word_stdout_and_libreoffice_probe():
    word_stdout = "\n".join(
        [
            "DOCGEN_BM|_Toc12345|3",
            "DOCGEN_BM|DG_DocgenHeading1|3",
            "DOCGEN_BM|_DocgenObj2|5",
            "DOCGEN_BM|_Broken|Error! Bookmark not defined.",
            "DOCGEN_NP|12",
        ]
    )
    bm_map, np = parse_field_markers(word_stdout)
    assert bm_map["_DocgenHeading1"] == "3"
    assert bm_map["_DocgenObj2"] == "5"
    assert "_Broken" not in bm_map
    assert np == "12"

    lo_probe_text = (
        "DOCGEN_BM|_DocgenHeading1|3|END\n"
        "DOCGEN_BM|_DocgenObj2|5|END\n"
        "DOCGEN_NP|13|END\n"
    )
    bm_map2, np2 = parse_field_markers(lo_probe_text, probe_pages=1)
    assert bm_map2 == {"_DocgenHeading1": "3", "_DocgenObj2": "5"}
    assert np2 == "12"


def test_build_probe_docx_appends_pageref_and_numpages_sentinels(tmp_path):
    source = _sample_project(tmp_path)
    out = DocumentGenerator(load_project(source)).generate()
    bookmarks, has_numpages = referenced_fields(out)
    probe = tmp_path / "probe.docx"
    build_probe_docx(out, probe, bookmarks, include_numpages=has_numpages)

    probe_doc = Document(probe)
    probe_text = "\n".join(p.text for p in probe_doc.paragraphs)
    for bm in bookmarks:
        assert f"DOCGEN_BM|{bm}|" in probe_text
    assert "DOCGEN_NP|" in probe_text
    # Outer TOC field wrapper stripped for LibreOffice, PAGEREF instructions intact.
    instrs = " ".join(probe_doc._element.xpath(".//w:instrText/text()"))
    for bm in bookmarks:
        assert f"PAGEREF {bm}" in instrs
    assert "NUMPAGES" in instrs


def test_cli_build_pdf_with_microsoft_caches_fields_in_single_pass(tmp_path, monkeypatch):
    from docgen.pdf import microsoft

    source = _sample_project(tmp_path)
    cache = tmp_path / "Caches" / "docgen"
    monkeypatch.setattr(microsoft, "_cache_root", lambda: cache)
    monkeypatch.setattr(microsoft, "automation_status", lambda ext: "allowed")
    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Word.app")

    calls = []

    def fake_run(command, **kwargs):
        src, dest = map(Path, command[-2:])
        calls.append(src)
        bookmarks, _ = referenced_fields(src)
        stdout_lines = [f"DOCGEN_BM|{bm}|{i + 2}" for i, bm in enumerate(bookmarks)]
        stdout_lines.append("DOCGEN_NP|8")
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=600)
        writer.write(dest)
        return CompletedProcess(command, 0, "\n".join(stdout_lines) + "\n", "")

    monkeypatch.setattr(microsoft, "run", fake_run)

    assert main(["build", str(source), "--pdf", "--engine", "microsoft"]) == 0
    # Exactly ONE Word invocation for both PDF and cached DOCX fields!
    assert len(calls) == 1
    doc = Document(tmp_path / "document.docx")
    toc_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert all(p.text.split("\t")[1].isdigit() for p in toc_paras)
    assert "of 8" in doc.sections[0].footer.paragraphs[0].text
    assert (tmp_path / "document.pdf").is_file()


def test_cli_build_update_fields_without_pdf_works_with_libreoffice_probe(tmp_path, monkeypatch):
    from docgen.pdf import libreoffice, microsoft

    source = _sample_project(tmp_path)
    monkeypatch.setattr(microsoft, "find", lambda ext: None)
    monkeypatch.setattr(libreoffice, "find", lambda ext: "/usr/bin/soffice")

    def _pdf_with_text(path: Path, pages_lines: list[list[str]]) -> None:
        # Minimal valid PDF 1.4 with Helvetica font and literal ASCII Tj text streams.
        objects: list[bytes] = []
        objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
        kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(pages_lines)))
        objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(pages_lines)} >>\nendobj\n".encode())
        objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
        for i, lines in enumerate(pages_lines):
            page_id = 4 + i * 2
            stream_id = 5 + i * 2
            ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
            for line in lines:
                esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"({esc}) Tj T*")
            ops.append("ET")
            content = "\n".join(ops).encode("ascii")
            objects.append(
                f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R >> >> /Contents {stream_id} 0 R >>\nendobj\n".encode()
            )
            objects.append(
                f"{stream_id} 0 obj\n<< /Length {len(content)} >>\nstream\n".encode()
                + content
                + b"\nendstream\nendobj\n"
            )
        out = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objects:
            offsets.append(len(out))
            out.extend(obj)
        xref_pos = len(out)
        out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode())
        out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
        path.write_bytes(bytes(out))

    lo_calls = []

    def fake_render(application, work, pdf):
        lo_calls.append(work)
        probe_doc = Document(work)
        probe_lines = []
        idx = 2
        for p in probe_doc.paragraphs:
            if p.text.startswith("DOCGEN_BM|"):
                bm = p.text.split("|")[1]
                probe_lines.append(f"DOCGEN_BM|{bm}|{idx}|END")
                idx += 1
            elif p.text.startswith("DOCGEN_NP|"):
                probe_lines.append("DOCGEN_NP|7|END")
        _pdf_with_text(pdf, [["Document content"], probe_lines])

    monkeypatch.setattr(libreoffice, "render", fake_render)

    assert main(["build", str(source), "--update-fields", "--engine", "libreoffice"]) == 0
    assert len(lo_calls) == 1
    assert not (tmp_path / "document.pdf").exists()
    doc = Document(tmp_path / "document.docx")
    toc_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert all(p.text.split("\t")[1].isdigit() for p in toc_paras)
    # 7 total probe pages minus 1 probe page = 6 real pages.
    assert "of 6" in doc.sections[0].footer.paragraphs[0].text
    assert not doc.settings._element.xpath("./w:updateFields")


def test_cli_update_fields_unavailable_engine_preserves_existing_docx(tmp_path, monkeypatch, capsys):
    from docgen.pdf import libreoffice, microsoft

    source = _sample_project(tmp_path)
    assert main(["build", str(source)]) == 0
    before = (tmp_path / "document.docx").read_bytes()

    monkeypatch.setattr(microsoft, "find", lambda ext: None)
    monkeypatch.setattr(libreoffice, "find", lambda ext: None)
    capsys.readouterr()

    assert main(["build", str(source), "--update-fields"]) == 1
    assert (tmp_path / "document.docx").read_bytes() == before
    assert "No PDF engine" in capsys.readouterr().err


def test_workspace_update_fields_export_skips_powerpoint_and_updates_docx_on_windows_com(tmp_path, monkeypatch):
    from docgen.pdf import libreoffice, microsoft

    assert main(["init", str(tmp_path), "--kind", "project"]) == 0
    # Add a TOC to the starter document so update_fields has PAGEREF bookmarks to populate.
    doc_path = tmp_path / "structure.json"
    doc_data = json.loads(doc_path.read_text(encoding="utf-8"))
    doc_data["sections"].insert(0, {"type": "toc", "title": "Содержание"})
    doc_path.write_text(json.dumps(doc_data, ensure_ascii=False), encoding="utf-8")

    proj_path = tmp_path / "project.json"
    proj_data = json.loads(proj_path.read_text(encoding="utf-8"))
    proj_data["exports"] = ["update_fields"]
    proj_path.write_text(json.dumps(proj_data, ensure_ascii=False), encoding="utf-8")

    monkeypatch.setattr(microsoft, "_platform", lambda: "win32")
    monkeypatch.setattr(microsoft, "_find_powershell", lambda: "powershell.exe")
    monkeypatch.setattr(libreoffice, "find", lambda ext: None)

    def find_word_only(ext):
        if ext == ".pptx":
            pytest.fail("update_fields must not require PowerPoint for presentations")
        return r"C:\Office\WINWORD.EXE"

    monkeypatch.setattr(microsoft, "find", find_word_only)

    def fake_win_run(command, **kwargs):
        work = Path(kwargs["env"]["DOCGEN_WORK_PATH"])
        pdf = Path(kwargs["env"]["DOCGEN_PDF_PATH"])
        assert "Bookmarks.ShowHidden" in kwargs["input"]
        bookmarks, _ = referenced_fields(work)
        lines = [f"DOCGEN_BM|{bm}|{idx + 2}" for idx, bm in enumerate(bookmarks)]
        lines.append("DOCGEN_NP|5")
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=600)
        writer.write(pdf)
        return CompletedProcess(command, 0, "\n".join(lines) + "\n", "")

    monkeypatch.setattr(microsoft, "run", fake_win_run)

    assert main(["build", str(tmp_path)]) == 0
    assert not (tmp_path / "output/report.pdf").exists()
    doc = Document(tmp_path / "output/report.docx")
    toc_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert toc_paras and all(p.text.split("\t")[1].isdigit() for p in toc_paras)
    assert (tmp_path / "output/slides.pptx").is_file()


def test_end_to_end_university_style_document_without_raw_ooxml(tmp_path, monkeypatch):
    """Combines all 5 fixes: exact 18pt spacing, figure style, Russian style names, title footer, cached TOC."""
    from PIL import Image
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from docgen.pdf import microsoft

    img = tmp_path / "diagram.png"
    Image.new("RGB", (200, 120), color=(30, 80, 140)).save(img)

    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "variables": {"city": "Минск", "year": "2026"},
                "numbering": {"headings": True, "figures": "chapter"},
                "style_profile": {
                    "kind": "document_style",
                    "style_locale": "ru",
                    "page_number": {"position": "footer", "show_on_first_page": False, "start": 1},
                    "styles": {
                        "body": {
                            "font_name": "Times New Roman",
                            "font_size_pt": 14,
                            "alignment": "justify",
                            "line_spacing_pt": 18,
                            "first_line_indent_cm": 1.25,
                        },
                        "footer": {"font_size_pt": 10},
                    },
                },
                "resources": {
                    "figures": [
                        {"id": "arch", "type": "image", "path": "diagram.png", "caption": "Архитектура системы"}
                    ]
                },
                "sections": [
                    {
                        "type": "content",
                        "role": "title_page",
                        "page": {
                            "show_number": False,
                            "footer_distance_cm": 2.0,
                            "footer": {
                                "center": "{{var:city}}\n{{var:year}}",
                                "style": {"font_size_pt": 14},
                            },
                        },
                        "content": [
                            {
                                "type": "paragraph",
                                "alignment": "center",
                                "bold": True,
                                "text": "ОЧЕНЬ ДЛИННАЯ ТЕМА ВЫПУСКНОЙ КВАЛИФИКАЦИОННОЙ РАБОТЫ НА НЕСКОЛЬКО СТРОК",
                            }
                        ],
                    },
                    {"type": "toc", "title": "Оглавление", "page": {"start": 2}},
                    {
                        "type": "content",
                        "title": "Основная часть",
                        "page_break_before": True,
                        "content": [
                            {"type": "paragraph", "text": "Архитектура показана на рисунке {{ref:arch}} (с. {{pageref:arch}})."},
                            {"type": "figure", "ref": "arch"},
                        ],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    cache = tmp_path / "Caches" / "docgen"
    monkeypatch.setattr(microsoft, "_cache_root", lambda: cache)
    monkeypatch.setattr(microsoft, "automation_status", lambda ext: "allowed")
    monkeypatch.setattr(microsoft, "find", lambda ext: "/Applications/Microsoft Word.app")

    def fake_word(command, **kwargs):
        src, dest = map(Path, command[-2:])
        bookmarks, _ = referenced_fields(src)
        lines = [f"DOCGEN_BM|{bm}|{idx + 3}" for idx, bm in enumerate(bookmarks)]
        lines.append("DOCGEN_NP|4")
        writer = PdfWriter()
        writer.add_blank_page(width=400, height=600)
        writer.write(dest)
        return CompletedProcess(command, 0, "\n".join(lines) + "\n", "")

    monkeypatch.setattr(microsoft, "run", fake_word)

    assert main(["build", str(source), "--update-fields", "--engine", "microsoft"]) == 0
    doc = Document(tmp_path / "document.docx")

    # 1. Exact 18pt body line spacing.
    assert doc.styles["Normal"].paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
    assert doc.styles["Normal"].paragraph_format.line_spacing == Pt(18)

    # 2. Dedicated Russian-named figure style prevents clipping.
    fig_para = next(p for p in doc.paragraphs if p._p.xpath(".//w:drawing"))
    assert fig_para.style.name == "Рисунок"
    assert fig_para.style.element.find(f"./{qn('w:pPr')}/{qn('w:spacing')}").get(qn("w:lineRule")) == "auto"

    # 3. Cached TOC & pageref numbers present without updating fields.
    toc_paras = [p for p in doc.paragraphs if p.style.name == "Строка оглавления"]
    assert len(toc_paras) == 1
    assert toc_paras[0].text.split("\t")[1].isdigit()
    body_para = next(p for p in doc.paragraphs if "Архитектура показана" in p.text)
    assert "(с. " in body_para.text and any(ch.isdigit() for ch in body_para.text.split("(с. ")[1])
    assert not doc.settings._element.xpath("./w:updateFields")

    # 4. Title-page footer holds city & year at 14pt centered without conflicting with page_number on section 2.
    assert [p.text for p in doc.sections[0].footer.paragraphs] == ["Минск", "2026"]
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in doc.sections[0].footer.paragraphs)
    assert all(p.style.font.size == Pt(14) for p in doc.sections[0].footer.paragraphs)
    assert "PAGE" in doc.sections[1].footer._element.xml
    assert "Минск" not in doc.sections[1].footer._element.xml

    # 5. No visible "Docgen ..." style names remain.
    visible = [s.name for s in doc.styles if not s.hidden]
    assert not any(name.startswith("Docgen") for name in visible)
