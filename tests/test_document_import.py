"""Tests for docgen import docx and docgen import markdown."""

from __future__ import annotations

import json
import subprocess
import sys

from docx import Document
from docx.shared import Inches
from PIL import Image

from docgen.application import load_targets
from docgen.cli import main


def test_import_docx_extracts_headings_inline_lists_merged_tables_images_and_builds(tmp_path):
    img_path = tmp_path / "pic.png"
    Image.new("RGB", (80, 60), color=(30, 120, 180)).save(img_path)

    src = tmp_path / "draft.docx"
    doc = Document()
    doc.core_properties.title = "Imported Draft"
    doc.core_properties.author = "Jane Doe"

    doc.add_heading("Introduction", level=1)
    p = doc.add_paragraph()
    p.add_run("Normal text with ")
    r_bold = p.add_run("bold")
    r_bold.bold = True
    p.add_run(" and ")
    r_ital = p.add_run("italic")
    r_ital.italic = True
    p.add_run(".")

    doc.add_heading("Details", level=2)
    doc.add_paragraph("First bullet", style="List Bullet")
    doc.add_paragraph("Second bullet", style="List Bullet")
    doc.add_paragraph("Step one", style="List Number")
    doc.add_paragraph("Step two", style="List Number")

    # Table with horizontal and vertical merges
    tbl = doc.add_table(rows=3, cols=3)
    tbl.cell(0, 0).text = "Metric"
    tbl.cell(0, 1).text = "Period"
    tbl.cell(0, 2).text = "Period"
    tbl.cell(0, 1).merge(tbl.cell(0, 2))
    tbl.cell(1, 0).text = "Group A"
    tbl.cell(1, 1).text = "10"
    tbl.cell(1, 2).text = "20"
    tbl.cell(2, 1).text = "15"
    tbl.cell(2, 2).text = "25"
    tbl.cell(1, 0).merge(tbl.cell(2, 0))

    doc.add_heading("Results", level=1)
    doc.add_picture(str(img_path), width=Inches(2))
    doc.save(src)

    out_dir = tmp_path / "imported_proj"
    assert main(["import", "docx", str(src), "-o", str(out_dir)]) == 0
    assert (out_dir / "document.json").is_file()
    assert (out_dir / "styles" / "document.json").is_file()
    assert (out_dir / "resources" / "objects.json").is_file()
    assets = list((out_dir / "assets").iterdir())
    assert len(assets) == 1

    loaded = load_targets(out_dir)[0]
    cfg = loaded.config
    assert cfg.metadata.title == "Imported Draft"
    assert len(cfg.sections) == 2
    assert cfg.sections[0].title == "Introduction"
    assert cfg.sections[1].title == "Results"

    blocks0 = cfg.sections[0].content
    assert any(b.type == "paragraph" and "**bold**" in b.text and "*italic*" in b.text for b in blocks0)
    assert any(b.type == "heading" and b.level == 2 and b.text == "Details" for b in blocks0)
    assert any(b.type == "bullet_list" and b.items == ["First bullet", "Second bullet"] for b in blocks0)
    assert any(b.type == "numbered_list" and b.items == ["Step one", "Step two"] for b in blocks0)
    assert any(b.type == "table" for b in blocks0)

    table_res = cfg.resources.tables[0]
    merges = {(m.row, m.column, m.row_span, m.column_span) for m in table_res.merges}
    assert (0, 1, 1, 2) in merges
    assert (1, 0, 2, 1) in merges

    assert len(cfg.resources.figures) == 1
    assert any(b.type == "figure" for b in cfg.sections[1].content)

    # Round-trip build succeeds
    assert main(["build", str(out_dir)]) == 0
    assert (out_dir / "document.docx").is_file()

    # Non-empty target directory is rejected
    assert main(["import", "docx", str(src), "-o", str(out_dir)]) == 1


def test_import_docx_works_with_docgen_doc_and_lazy_imports(tmp_path):
    src = tmp_path / "simple.docx"
    doc = Document()
    doc.add_heading("Only", level=1)
    doc.add_paragraph("Body")
    doc.save(src)

    out_dir = tmp_path / "via_doc_tool"
    assert main(["import", "docx", str(src), "-o", str(out_dir)], tool="document") == 0
    assert (out_dir / "document.json").is_file()

    script = """
import sys
sys.modules['docx'] = None
from docgen.cli import main
raise SystemExit(main(['import', 'docx', sys.argv[1], '-o', sys.argv[2]]))
"""
    res = subprocess.run(
        [sys.executable, "-c", script, str(src), str(tmp_path / "missing_docx")],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 1
    assert "python-docx" in res.stderr


def test_import_markdown_splits_by_h1_handles_images_and_rejects_traversal(tmp_path):
    src_dir = tmp_path / "md_src"
    (src_dir / "images").mkdir(parents=True)
    Image.new("RGB", (64, 48), color=(10, 160, 80)).save(src_dir / "images" / "chart.png")

    md_file = src_dir / "book.md"
    md_file.write_text(
        "# Chapter One\n\n"
        "Intro paragraph with **bold**.\n\n"
        "```python\n# Not a heading\nx = 1\n```\n\n"
        "![Architecture diagram](images/chart.png)\n\n"
        "# Chapter Two\n\n"
        "## Subsection\n\n"
        "- Item A\n- Item B\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "md_proj"
    assert main(["import", "markdown", str(md_file), "-o", str(out_dir)]) == 0
    assert (out_dir / "document.json").is_file()
    assert (out_dir / "styles" / "document.json").is_file()
    md_chapters = sorted((out_dir / "content").glob("*.md"))
    assert len(md_chapters) == 2
    assert list((out_dir / "assets").iterdir())

    loaded = load_targets(out_dir)[0]
    assert [s.title for s in loaded.config.sections] == ["Chapter One", "Chapter Two"]
    assert any(b.type == "code" and "# Not a heading" in b.code for b in loaded.config.sections[0].content)
    assert any(b.type == "figure" for b in loaded.config.sections[0].content)
    assert any(b.type == "heading" and b.level == 2 for b in loaded.config.sections[1].content)

    # Round-trip build succeeds
    assert main(["build", str(out_dir)]) == 0
    assert (out_dir / "document.docx").is_file()

    # Path traversal in image link is rejected!
    secret = tmp_path / "outside.png"
    Image.new("RGB", (10, 10)).save(secret)
    bad_md = src_dir / "bad.md"
    bad_md.write_text("# Bad\n\n![Leak](../outside.png)\n", encoding="utf-8")
    assert main(["import", "markdown", str(bad_md), "-o", str(tmp_path / "bad_out")]) == 1
    assert not (tmp_path / "bad_out" / "document.json").exists()

    # Symlink escaping source directory is rejected!
    sym_img = src_dir / "images" / "sym.png"
    sym_img.symlink_to(secret)
    sym_md = src_dir / "sym.md"
    sym_md.write_text("# Sym\n\n![Sym](images/sym.png)\n", encoding="utf-8")
    assert main(["import", "markdown", str(sym_md), "-o", str(tmp_path / "sym_out")]) == 1
    assert not (tmp_path / "sym_out" / "document.json").exists()

    # Markdown import works without python-docx or python-pptx
    plain_md = src_dir / "plain.md"
    plain_md.write_text("Preamble text.\n\n# Section A\n\nBody A.\n", encoding="utf-8")
    script = """
import sys
sys.modules['docx'] = None
sys.modules['pptx'] = None
from docgen.cli import main
raise SystemExit(main(['import', 'markdown', sys.argv[1], '-o', sys.argv[2]]))
"""
    res = subprocess.run(
        [sys.executable, "-c", script, str(plain_md), str(tmp_path / "no_office_md")],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stderr
    assert len(load_targets(tmp_path / "no_office_md")[0].config.sections) == 2

