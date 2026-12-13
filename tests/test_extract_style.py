"""Tests for docgen extract-style (DOCX and PPTX style profile extraction)."""

from __future__ import annotations

import json
import subprocess
import sys

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptxRGBColor
from pptx.util import Inches, Pt as PptxPt

from docgen.cli import main
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.document.fields import begin_field, field_mark


def _set_cell_shading(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _set_table_borders(table, color: str, sz: str = "8", booktabs: bool = False) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    sides = ("top", "bottom") if booktabs else ("top", "left", "bottom", "right", "insideH", "insideV")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        if side in sides:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), sz)
            el.set(qn("w:color"), color)
        else:
            el.set(qn("w:val"), "none")
        borders.append(el)
    tbl_pr.append(borders)


def test_extract_docx_style_profile_and_roundtrip_build(tmp_path, capsys):
    tpl = tmp_path / "template.docx"
    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width = Cm(27.94)
    sec.page_height = Cm(21.59)
    sec.left_margin = Cm(3.0)
    sec.right_margin = Cm(1.5)
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.0)
    sec.header_distance = Cm(1.0)
    sec.footer_distance = Cm(0.8)

    normal = doc.styles["Normal"]
    normal.font.name = "Georgia"
    normal.font.size = Pt(12)
    normal.font.color.rgb = RGBColor(0x1A, 0x2B, 0x3C)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_after = Pt(6)

    h1 = doc.styles["Heading 1"]
    h1.font.name = "Trebuchet MS"
    h1.font.size = Pt(18)
    h1.font.bold = True
    h1.font.all_caps = True
    h1.font.color.rgb = RGBColor(0x24, 0x5B, 0x85)
    h1.paragraph_format.space_before = Pt(14)
    h1.paragraph_format.space_after = Pt(8)

    h2 = doc.styles["Heading 2"]
    h2.font.size = Pt(14)
    h2.font.italic = True

    # Header with left title and right PAGE field
    hp = sec.header.paragraphs[0]
    hp.add_run("Annual Report\t\t")
    begin_field(hp.add_run(), " PAGE ")
    hp.add_run()._r.append(field_mark("end"))

    # Booktabs table with header + zebra shading
    tbl = doc.add_table(rows=3, cols=2)
    _set_table_borders(tbl, "334455", sz="8", booktabs=True)
    for c in tbl.rows[0].cells:
        _set_cell_shading(c, "E8EEF2")
    for c in tbl.rows[2].cells:
        _set_cell_shading(c, "F7F9FB")

    doc.save(tpl)

    out_style = tmp_path / "extracted-doc-style.json"
    assert main(["extract-style", str(tpl), "-o", str(out_style)]) == 0
    capsys.readouterr()

    raw = json.loads(out_style.read_text(encoding="utf-8"))
    profile = DocumentStyleProfile.model_validate(raw)
    assert profile.page.size == "LETTER"
    assert profile.page.orientation == "landscape"
    assert abs(profile.page.margins.left_cm - 3.0) < 0.05
    assert abs(profile.page.margins.right_cm - 1.5) < 0.05
    assert profile.styles.body.font_name == "Georgia"
    assert profile.styles.body.font_size_pt == 12
    assert profile.styles.body.color == "#1A2B3C"
    assert profile.styles.body.alignment.value == "justify"
    assert profile.styles.body.line_spacing == 1.5
    assert abs(profile.styles.body.first_line_indent_cm - 1.25) < 0.05
    assert profile.styles.heading_1.font_name == "Trebuchet MS"
    assert profile.styles.heading_1.font_size_pt == 18
    assert profile.styles.heading_1.bold is True
    assert profile.styles.heading_1.all_caps is True
    assert profile.styles.heading_1.color == "#245B85"
    assert profile.styles.heading_2.font_size_pt == 14
    assert profile.styles.heading_2.italic is True
    assert profile.tables.borders == "booktabs"
    assert profile.tables.border_color == "#334455"
    assert profile.tables.header_fill_color == "#E8EEF2"
    assert profile.tables.zebra_fill_color == "#F7F9FB"
    assert profile.header.left == "Annual Report"
    assert profile.header.right == "{{field:page}}"
    assert profile.page_number.position == "off"

    # Also check --json stdout mode
    assert main(["extract-style", str(tpl), "--json"]) == 0
    stdout_profile = DocumentStyleProfile.model_validate(json.loads(capsys.readouterr().out))
    assert stdout_profile.styles.body.font_name == "Georgia"

    # Round-trip build using extracted style profile
    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    (proj_dir / "style.json").write_text(out_style.read_text(encoding="utf-8"), encoding="utf-8")
    (proj_dir / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "style_profile": "style.json",
                "sections": [
                    {
                        "type": "content",
                        "title": "Chapter",
                        "content": [{"type": "paragraph", "text": "Body text"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert main(["build", str(proj_dir)]) == 0
    built = Document(proj_dir / "document.docx")
    assert built.styles["Normal"].font.name == "Georgia"


def test_extract_pptx_style_profile_clamps_placeholders_and_roundtrip_builds(tmp_path, capsys):
    tpl = tmp_path / "template.pptx"
    prs = Presentation()
    prs.slide_width = Inches(10.0)
    prs.slide_height = Inches(7.5)
    master = prs.slide_masters[0]
    fill = master.background.fill
    fill.solid()
    fill.fore_color.rgb = PptxRGBColor(0xF8, 0xFA, 0xFC)

    # Customize a layout placeholder slightly out of bounds to test safe SlideBox clamping
    layout = master.slide_layouts[1]
    ph = next(iter(layout.iter_cloneable_placeholders()))
    ph.left = Inches(-0.5)
    ph.top = Inches(0.2)
    ph.width = Inches(11.0)
    ph.height = Inches(1.2)
    if ph.has_text_frame:
        p = ph.text_frame.paragraphs[0]
        p.font.name = "Calibri"
        p.font.size = PptxPt(32)
        p.font.color.rgb = PptxRGBColor(0x11, 0x22, 0x33)

    prs.save(tpl)

    out_style = tmp_path / "extracted-pptx-style.json"
    assert main(["extract-style", str(tpl), "-o", str(out_style)]) == 0
    capsys.readouterr()

    raw = json.loads(out_style.read_text(encoding="utf-8"))
    profile = PresentationStyleProfile.model_validate(raw)
    assert abs(profile.slide_width_inches - 10.0) < 0.01
    assert abs(profile.slide_height_inches - 7.5) < 0.01
    assert profile.background_color == "#F8FAFC"
    assert profile.layout.compositions  # named compositions extracted from layouts
    for comp_name, slots in profile.layout.compositions.items():
        assert slots, comp_name
        for box in slots.values():
            assert 0 <= box.x <= 1 and 0 <= box.y <= 1
            assert box.x + box.width <= 1 + 1e-9
            assert box.y + box.height <= 1 + 1e-9

    # Round-trip build using an extracted composition layout
    comp_name, comp_slots = next(iter(profile.layout.compositions.items()))
    first_slot = next(iter(comp_slots))
    proj_dir = tmp_path / "deck"
    proj_dir.mkdir()
    (proj_dir / "style.json").write_text(out_style.read_text(encoding="utf-8"), encoding="utf-8")
    (proj_dir / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Demo",
                "style_profile": "style.json",
                "slides": [
                    {"type": "title"},
                    {
                        "type": "composition",
                        "layout": comp_name,
                        "components": [{"type": "text", "slot": first_slot, "text": "Hello"}],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    assert main(["build", str(proj_dir)]) == 0
    built = Presentation(proj_dir / "presentation.pptx")
    assert len(built.slides) == 2


def test_extract_style_errors_and_lazy_imports(tmp_path):
    assert main(["extract-style", str(tmp_path / "missing.docx")]) == 1
    bad = tmp_path / "notes.txt"
    bad.write_text("hi", encoding="utf-8")
    assert main(["extract-style", str(bad)]) == 1

    # Lazy import check: missing python-docx gives clean error without crashing at CLI import time
    tpl = tmp_path / "t.docx"
    Document().save(tpl)
    script = """
import sys
sys.modules['docx'] = None
from docgen.cli import main
raise SystemExit(main(['extract-style', sys.argv[1]]))
"""
    res = subprocess.run([sys.executable, "-c", script, str(tpl)], capture_output=True, text=True)
    assert res.returncode == 1
    assert "python-docx" in res.stderr

    # Standalone tool format restrictions & lazy pptx import
    prs_tpl = tmp_path / "t.pptx"
    Presentation().save(prs_tpl)
    assert main(["extract-style", str(prs_tpl)], tool="document") == 1
    assert main(["extract-style", str(tpl)], tool="presentation") == 1

    script_pptx = """
import sys
sys.modules['pptx'] = None
from docgen.cli import main
raise SystemExit(main(['extract-style', sys.argv[1]]))
"""
    res_pptx = subprocess.run([sys.executable, "-c", script_pptx, str(prs_tpl)], capture_output=True, text=True)
    assert res_pptx.returncode == 1
    assert "python-pptx" in res_pptx.stderr


def test_extract_docx_page_number_only_footer(tmp_path):
    tpl = tmp_path / "pn.docx"
    doc = Document()
    fp = doc.sections[0].footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    begin_field(fp.add_run(), " PAGE ")
    fp.add_run()._r.append(field_mark("end"))
    doc.sections[0].different_first_page_header_footer = True
    doc.save(tpl)

    out = tmp_path / "pn.json"
    assert main(["extract-style", str(tpl), "-o", str(out)]) == 0
    profile = DocumentStyleProfile.model_validate(json.loads(out.read_text(encoding="utf-8")))
    assert profile.page_number.position == "footer"
    assert profile.page_number.show_on_first_page is False
    assert not profile.footer.is_active

