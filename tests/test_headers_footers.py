"""TDD tests for declarative DOCX headers & footers (v1.4.0 Feature 1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from docx.shared import Pt
from PIL import Image
from pydantic import ValidationError

from docgen.config.document import DocumentConfig
from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_project(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_header_footer_zones_variables_fields_logo_and_styles(tmp_path):
    logo_path = tmp_path / "assets" / "logo.png"
    logo_path.parent.mkdir()
    Image.new("RGB", (120, 40), color=(30, 80, 140)).save(logo_path)

    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "variables": {"title": "Annual Report", "year": "2026"},
            "style_profile": {
                "kind": "document_style",
                "header": {
                    "left": "{{var:title}}",
                    "center": "Confidential",
                    "right": "{{var:year}}",
                    "logo": {"path": "assets/logo.png", "position": "left", "height_cm": 0.7},
                    "show_on_first_page": False,
                    "border_color": "#CCCCCC",
                    "border_width_pt": 0.5,
                },
                "footer": {
                    "left": "Docgen",
                    "right": "Page {{field:page}} of {{field:page_count}}",
                    "show_on_first_page": True,
                    "border_color": "#CCCCCC",
                },
                "styles": {
                    "header": {"font_size_pt": 9, "italic": True, "color": "#444444"},
                    "footer": {"font_size_pt": 8, "color": "#666666"},
                },
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Introduction",
                    "content": [{"type": "paragraph", "text": "Hello world."}],
                }
            ],
        },
    )

    loaded = load_project(source)
    assert logo_path.resolve() in loaded.dependencies

    out = DocumentGenerator(loaded).generate()
    doc = Document(out)
    section = doc.sections[0]

    # Asymmetric show_on_first_page: header hidden on first page, footer shown on first page.
    assert section.different_first_page_header_footer is True
    assert "Annual Report" not in section.first_page_header._element.xml
    assert "Annual Report" in section.header._element.xml
    assert "Confidential" in section.header._element.xml
    assert "2026" in section.header._element.xml
    assert section.header._element.xpath(".//w:drawing")
    assert section.header.paragraphs[0].style.name == "Docgen Header"
    assert doc.styles["Docgen Header"].font.size == Pt(9)
    assert doc.styles["Docgen Header"].font.italic is True

    # Footer appears on both first page and regular pages with PAGE and NUMPAGES fields.
    assert "Docgen" in section.first_page_footer._element.xml
    assert "PAGE" in section.first_page_footer._element.xml
    assert "NUMPAGES" in section.first_page_footer._element.xml
    assert "Docgen" in section.footer._element.xml
    assert "PAGE" in section.footer._element.xml
    assert "NUMPAGES" in section.footer._element.xml
    assert section.footer.paragraphs[0].style.name == "Docgen Footer"
    assert doc.styles["Docgen Footer"].font.size == Pt(8)

    # Border lines present on header bottom and footer top.
    assert section.header.paragraphs[0]._p.xpath("./w:pPr/w:pBdr/w:bottom/@w:color") == ["CCCCCC"]
    assert section.footer.paragraphs[0]._p.xpath("./w:pPr/w:pBdr/w:top/@w:color") == ["CCCCCC"]

    # updateFields enabled so Word updates page_count.
    assert doc.settings._element.xpath('./w:updateFields[@w:val="true"]')

    # HTML preview renders header, footer, logo data URI, and styles.
    html = render_html(loaded, lambda _: "")
    assert 'class="doc-header"' in html
    assert 'class="doc-footer"' in html
    assert "Annual Report" in html and "Confidential" in html and "2026" in html
    assert "data:image/png;base64," in html
    assert "Page 1 of …" in html or "Page" in html


def test_different_odd_even_headers_and_footers(tmp_path):
    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "header": {
                    "left": "Book Title",
                    "right": "Odd Page {{field:page}}",
                    "different_odd_even": True,
                    "even": {
                        "left": "Even Page {{field:page}}",
                        "right": "Author Name",
                    },
                },
                "footer": {
                    "center": "Mirrored Footer",
                    "right": "{{field:page}}",
                    "different_odd_even": True,
                },
            },
            "sections": [
                {"type": "content", "content": [{"type": "paragraph", "text": "Body."}]}
            ],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())

    assert doc.settings.odd_and_even_pages_header_footer is True
    assert doc.settings._element.xpath("./w:evenAndOddHeaders")
    sec = doc.sections[0]
    assert "Book Title" in sec.header._element.xml
    assert "Odd Page" in sec.header._element.xml
    assert "Even Page" in sec.even_page_header._element.xml
    assert "Author Name" in sec.even_page_header._element.xml
    # Footer without explicit `even` mirrors left <-> right on even pages.
    assert "Mirrored Footer" in sec.footer._element.xml
    assert "Mirrored Footer" in sec.even_page_footer._element.xml
    assert "PAGE" in sec.even_page_footer._element.xml


def test_section_page_header_footer_overrides_and_disable(tmp_path):
    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "variables": {"doc": "Spec"},
            "style_profile": {
                "kind": "document_style",
                "header": {"left": "{{var:doc}}", "right": "Default"},
                "footer": {"center": "{{field:page}}"},
            },
            "sections": [
                {
                    "type": "content",
                    "page": {"header": {"enabled": False}, "footer": {"enabled": False}},
                    "content": [{"type": "paragraph", "text": "Cover page"}],
                },
                {
                    "type": "content",
                    "page": {"start": 1, "header": {"right": "Chapter 1"}},
                    "content": [{"type": "paragraph", "text": "Main text"}],
                },
                {
                    "type": "content",
                    "page": {"header": {"right": "Appendix A"}, "footer": {"left": "End", "center": ""}},
                    "content": [{"type": "paragraph", "text": "Appendix"}],
                },
            ],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())

    assert len(doc.sections) == 3
    # Section 0 has header & footer disabled.
    assert "Spec" not in doc.sections[0].header._element.xml
    assert "PAGE" not in doc.sections[0].footer._element.xml

    # Section 1 overrides header right, inherits left, keeps footer, starts at page 1.
    assert doc.sections[1].header.is_linked_to_previous is False
    assert "Spec" in doc.sections[1].header._element.xml
    assert "Chapter 1" in doc.sections[1].header._element.xml
    assert "Default" not in doc.sections[1].header._element.xml
    assert "PAGE" in doc.sections[1].footer._element.xml
    assert doc.sections[1]._sectPr.xpath("./w:pgNumType/@w:start") == ["1"]

    # Section 2 overrides both header and footer.
    assert "Appendix A" in doc.sections[2].header._element.xml
    assert "End" in doc.sections[2].footer._element.xml
    assert "PAGE" not in doc.sections[2].footer._element.xml


def test_external_style_profile_expands_variables_in_header_footer(tmp_path):
    styles_dir = tmp_path / "styles"
    styles_dir.mkdir()
    (styles_dir / "doc.json").write_text(
        json.dumps(
            {
                "kind": "document_style",
                "header": {"left": "{{var:org}}", "right": "{{metric:total}}"},
            }
        ),
        encoding="utf-8",
    )
    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "variables": {"org": "Acme Labs"},
            "datasets": {"d": {"columns": ["v"], "rows": [[10], [20]]}},
            "metrics": {"total": {"operation": "sum", "source": "d.v"}},
            "style_profile": "styles/doc.json",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Body"}]}],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    xml = doc.sections[0].header._element.xml
    assert "Acme Labs" in xml and "30" in xml


@pytest.mark.parametrize(
    "profile,match",
    [
        (
            {
                "kind": "document_style",
                "page_number": {"position": "header"},
                "header": {"left": "Title"},
            },
            "page_number",
        ),
        (
            {
                "kind": "document_style",
                "page_number": {"position": "footer"},
                "footer": {"right": "Page {{field:page}}"},
            },
            "page_number",
        ),
        (
            {
                "kind": "document_style",
                "header": {"left": "Odd", "even": {"left": "Even"}},
            },
            "different_odd_even",
        ),
        (
            {
                "kind": "document_style",
                "header": {"left": "Bad {{field:unknown}}"},
            },
            "field",
        ),
        (
            {
                "kind": "document_style",
                "header": {"left": "Ok", "extra_field": 1},
            },
            "extra_forbidden",
        ),
        (
            {
                "kind": "document_style",
                "header": {"logo": {"path": "logo.png", "bad_key": 1}},
            },
            "extra_forbidden",
        ),
    ],
)
def test_header_footer_validation_and_conflicts(profile, match):
    with pytest.raises(ValidationError, match=match):
        DocumentStyleProfile.model_validate(profile)


def test_section_level_conflict_with_page_number_rejected(tmp_path):
    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {"kind": "document_style", "page_number": {"position": "footer"}},
            "sections": [
                {
                    "type": "content",
                    "page": {"footer": {"left": "Conflict"}},
                    "content": [{"type": "paragraph", "text": "Hello"}],
                }
            ],
        },
    )
    with pytest.raises(ConfigLoadError, match="page_number"):
        load_project(source)


def test_section_disabled_header_rejects_content():
    with pytest.raises(ValidationError, match="disabled"):
        DocumentConfig.model_validate(
            {
                "kind": "document",
                "sections": [
                    {
                        "type": "content",
                        "page": {"header": {"enabled": False, "left": "Nope"}},
                        "content": [],
                    }
                ],
            }
        )


def test_header_logo_path_safety_and_preflight(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    outside = tmp_path / "outside.png"
    Image.new("RGB", (20, 20)).save(outside)
    (project_dir / "link.png").symlink_to(outside)
    (project_dir / "corrupt.png").write_bytes(b"not an image")

    for bad_path in ("../outside.png", "link.png", "missing.png", "corrupt.png"):
        source = _write_project(
            project_dir,
            {
                "kind": "document",
                "style_profile": {
                    "kind": "document_style",
                    "header": {"logo": {"path": bad_path}},
                },
                "sections": [{"type": "content", "content": []}],
            },
        )
        with pytest.raises(ConfigLoadError):
            load_project(source)


def test_header_footer_in_tk_preview(tmp_path):
    tkinter = pytest.importorskip("tkinter")
    source = _write_project(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "header": {"left": "Hdr Left", "right": "Hdr Right"},
                "footer": {"center": "Ftr {{field:page}}"},
            },
            "sections": [{"type": "content", "title": "Intro", "content": [{"type": "paragraph", "text": "Body"}]}],
        },
    )
    loaded = load_project(source)
    from docgen.interfaces.desktop_preview import Preview
    from docgen.interfaces.workspace import Workspace

    try:
        root = tkinter.Tk()
        root.withdraw()
    except tkinter.TclError:
        pytest.skip("no display available for Tk")
    try:
        canvas = Preview(root)
        ws = Workspace()
        ws.open(source)
        canvas.show(ws.collection("sections", loaded.target_name), loaded, 0)
        texts = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
        assert any("Hdr Left" in t for t in texts)
        assert any("Ftr" in t for t in texts)
    finally:
        root.destroy()
