"""Tests for title-page footers, first-page bands, multi-line alignment, and section band overrides."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt
from PIL import Image
from pydantic import ValidationError

from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_json(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_title_section_with_show_number_false_allows_footer_when_page_number_is_footer(tmp_path):
    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "variables": {"city": "Минск", "year": "2026"},
            "style_profile": {
                "kind": "document_style",
                "page_number": {"position": "footer", "show_on_first_page": False, "start": 1},
                "styles": {
                    "body": {"font_name": "Times New Roman", "font_size_pt": 14},
                    "footer": {"font_size_pt": 10},
                },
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
                            "style": {"font_size_pt": 14, "bold": False},
                        },
                    },
                    "content": [{"type": "paragraph", "text": "Очень длинная тема дипломной работы"}],
                },
                {
                    "type": "content",
                    "title": "Введение",
                    "page": {"start": 2},
                    "content": [{"type": "paragraph", "text": "Основной текст."}],
                },
            ],
        },
    )

    loaded = load_project(source)
    out = DocumentGenerator(loaded).generate()
    doc = Document(out)

    assert len(doc.sections) == 2
    title_sec, body_sec = doc.sections

    # Section 0: custom footer distance, multi-line centered footer, 14 pt derived style, no PAGE field.
    assert round(title_sec.footer_distance.cm, 2) == 2.0
    assert "PAGE" not in title_sec.footer._element.xml
    footer_paras = [p for p in title_sec.footer.paragraphs if p.text.strip()]
    assert [p.text for p in footer_paras] == ["Минск", "2026"]
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in footer_paras)
    assert all(p.style.font.size == Pt(14) for p in footer_paras)

    # Section 1: inherits page_number in footer starting at 2, does NOT leak title-page footer text.
    assert body_sec.footer.is_linked_to_previous is False
    assert "PAGE" in body_sec.footer._element.xml
    assert "Минск" not in body_sec.footer._element.xml
    assert body_sec._sectPr.xpath("./w:pgNumType/@w:start") == ["2"]

    # HTML preview includes title-page footer with line break and style.
    html = render_html(loaded, lambda _: "")
    assert "Минск" in html and "2026" in html


def test_first_page_footer_works_alongside_page_number_when_hidden_on_first_page(tmp_path):
    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "variables": {"year": "2026"},
            "style_profile": {
                "kind": "document_style",
                "page_number": {"position": "footer", "show_on_first_page": False},
                "footer": {
                    "first": {
                        "center": "Минск {{var:year}}",
                        "style": {"font_size_pt": 14},
                    }
                },
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Титульный лист"},
                        {"type": "page_break"},
                        {"type": "paragraph", "text": "Вторая страница"},
                    ],
                }
            ],
        },
    )

    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    sec = doc.sections[0]

    assert sec.different_first_page_header_footer is True
    # First page has city + year (no PAGE field).
    assert "Минск 2026" in sec.first_page_footer._element.xml
    assert "PAGE" not in sec.first_page_footer._element.xml
    assert sec.first_page_footer.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert sec.first_page_footer.paragraphs[0].style.font.size == Pt(14)
    # Subsequent pages have PAGE number (no city + year).
    assert "PAGE" in sec.footer._element.xml
    assert "Минск 2026" not in sec.footer._element.xml


def test_first_page_band_with_regular_header_and_logo_path_safety(tmp_path):
    logo = tmp_path / "crest.png"
    Image.new("RGB", (60, 60), color=(20, 60, 120)).save(logo)
    outside = tmp_path.parent / "outside_first_logo.png"
    Image.new("RGB", (20, 20)).save(outside)

    good = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "header": {
                    "left": "Running Header",
                    "right": "{{field:page}}",
                    "border_color": "#CBD5E1",
                    "first": {
                        "center": "Ministry of Education\nUniversity Name",
                        "logo": {"path": "crest.png", "position": "center", "height_cm": 1.0},
                    },
                },
            },
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Cover"}]}],
        },
    )
    loaded = load_project(good)
    assert logo.resolve() in loaded.dependencies
    doc = Document(DocumentGenerator(loaded).generate())
    sec = doc.sections[0]
    assert sec.different_first_page_header_footer is True
    assert "Ministry of Education" in sec.first_page_header._element.xml
    assert "University Name" in sec.first_page_header._element.xml
    assert sec.first_page_header._element.xpath(".//w:drawing")
    assert "Running Header" not in sec.first_page_header._element.xml
    assert "Running Header" in sec.header._element.xml

    # Path traversal in first.logo must be rejected.
    bad = _write_json(
        tmp_path / "bad.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "header": {"first": {"logo": {"path": "../outside_first_logo.png"}}},
            },
            "sections": [{"type": "content", "content": []}],
        },
    )
    try:
        with pytest.raises(ConfigLoadError):
            load_project(bad)
    finally:
        outside.unlink(missing_ok=True)


def test_first_page_band_conflicts_rejected():
    # first + show_on_first_page=False is contradictory.
    with pytest.raises(ValidationError, match="show_on_first_page"):
        DocumentStyleProfile.model_validate(
            {
                "kind": "document_style",
                "footer": {"show_on_first_page": False, "first": {"center": "2026"}},
            }
        )

    # first footer + page_number on footer WITH show_on_first_page=True conflicts.
    with pytest.raises(ValidationError, match="page_number"):
        DocumentStyleProfile.model_validate(
            {
                "kind": "document_style",
                "page_number": {"position": "footer", "show_on_first_page": True},
                "footer": {"first": {"center": "2026"}},
            }
        )


def test_multiline_multi_zone_footer_aligns_each_line_and_places_border_on_top(tmp_path):
    source = _write_json(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "footer": {
                    "left": "Org Line 1\nOrg Line 2",
                    "right": "Page {{field:page}}",
                    "border_color": "#AAAAAA",
                },
            },
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Body"}]}],
        },
    )
    doc = Document(DocumentGenerator(load_project(source)).generate())
    paras = doc.sections[0].footer.paragraphs
    assert len(paras) == 2
    assert "Org Line 1" in paras[0].text and "\t" in paras[0].text
    assert paras[1].text == "Org Line 2"
    # Footer top border sits on the first paragraph, not duplicated on line 2.
    assert paras[0]._p.xpath("./w:pPr/w:pBdr/w:top/@w:color") == ["AAAAAA"]
    assert not paras[1]._p.xpath("./w:pPr/w:pBdr/w:top")
