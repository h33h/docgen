"""Tests for v1.3.0 PPTX features: markdown runs, slide chrome, section_divider, from_document, formula, inspect-template."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.util import Pt
from pydantic import ValidationError

from docgen.checks import check
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.presentation import PresentationConfig
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.export import render_html
from docgen.presentation import PresentationGenerator


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_pptx_markdown_runs_overflow_and_preview(tmp_path):
    source = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "title": "Markdown Deck",
            "slides": [
                {
                    "type": "text",
                    "title": "Summary",
                    "markup": "markdown",
                    "text": "See **bold**, *italic*, `code` and [docs](https://example.com/guide).",
                },
                {
                    "type": "bullets",
                    "title": "Highlights",
                    "markup": "markdown",
                    "items": [
                        "**Fast** pipeline\nwith *soft* break",
                        "Link to [site](https://example.org/a/very/long/url/that/must/not/trigger/overflow/warning/in/layout/checks/at/all)",
                    ],
                },
                {
                    "type": "two_column",
                    "title": "Compare",
                    "markup": "markdown",
                    "left_title": "Before",
                    "right_title": "After",
                    "left": ["*Old* way"],
                    "right": ["**New** way"],
                },
                {
                    "type": "quote",
                    "title": "Key Quote",
                    "markup": "markdown",
                    "text": "Keep it **simple** and *verifiable*.",
                    "attribution": "Author",
                },
                {
                    "type": "composition",
                    "title": "Mixed",
                    "layout": "two-columns",
                    "components": [
                        {"type": "text", "slot": "left", "markup": "markdown", "text": "**Left** note"},
                        {"type": "bullets", "slot": "right", "markup": "markdown", "items": ["*Right* item"]},
                    ],
                },
            ],
        },
    )
    loaded = load_project(source)
    # Long URL in markdown link should NOT cause false overflow warning
    assert not any(issue.code == "slide_layout" for issue in check(loaded))

    out = PresentationGenerator(loaded).generate()
    prs = Presentation(out)

    # Slide 0: TextSlide runs
    body_shape = next(s for s in prs.slides[0].shapes if s.has_text_frame and "bold" in s.text)
    runs = body_shape.text_frame.paragraphs[0].runs
    assert any(r.text == "bold" and r.font.bold for r in runs)
    assert any(r.text == "italic" and r.font.italic for r in runs)
    assert any(r.text == "code" and r.font.name == "Courier New" for r in runs)
    assert any(r.text == "docs" and r.hyperlink.address == "https://example.com/guide" for r in runs)

    # Slide 1: BulletsSlide keeps 1 paragraph per bullet even with soft break
    bullets_shape = next(s for s in prs.slides[1].shapes if s.has_text_frame and "Fast" in s.text)
    assert len(bullets_shape.text_frame.paragraphs) == 2
    first_runs = bullets_shape.text_frame.paragraphs[0].runs
    assert any(r.text == "Fast" and r.font.bold for r in first_runs)
    assert any(r.text == "soft" and r.font.italic for r in first_runs)

    # Slide 2: TwoColumnSlide
    right_shape = next(s for s in prs.slides[2].shapes if s.has_text_frame and "New" in s.text)
    assert any(r.text == "New" and r.font.bold for r in right_shape.text_frame.paragraphs[0].runs)

    # Slide 3: QuoteSlide
    quote_shape = next(s for s in prs.slides[3].shapes if s.has_text_frame and "simple" in s.text)
    assert any(r.text == "simple" and r.font.bold for r in quote_shape.text_frame.paragraphs[0].runs)

    # Slide 4: CompositionSlide components
    comp_left = next(s for s in prs.slides[4].shapes if s.has_text_frame and "Left" in s.text)
    assert any(r.text == "Left" and r.font.bold for r in comp_left.text_frame.paragraphs[0].runs)

    # HTML preview renders semantic markup cleanly
    html = render_html(loaded)
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html
    assert "<code>code</code>" in html
    assert 'href="https://example.com/guide"' in html

    # Unsafe markdown link / inline image fails validation before rendering
    for bad_text in ("[x](ftp://example.org/path)", "![img](x.png)"):
        with pytest.raises(ValidationError):
            PresentationConfig.model_validate(
                {
                    "kind": "presentation",
                    "title": "Bad",
                    "slides": [{"type": "text", "title": "X", "markup": "markdown", "text": bad_text}],
                }
            )

    # Genuinely long markdown text still triggers overflow warning
    overflow_src = _write(
        tmp_path / "overflow.json",
        {
            "kind": "presentation",
            "title": "Overflow",
            "slides": [
                {
                    "type": "text",
                    "title": "Dense",
                    "markup": "markdown",
                    "text": "\n".join(["**Repeated bold paragraph** " * 12] * 12),
                }
            ],
        },
    )
    assert any(issue.code == "slide_layout" for issue in check(load_project(overflow_src)))


def test_pptx_slide_number_footer_and_logo_chrome(tmp_path):
    Image.new("RGB", (64, 32), color=(10, 90, 120)).save(tmp_path / "logo.png")
    source = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "title": "Chrome Deck",
            "style_profile": {
                "kind": "presentation_style",
                "slide_number": {
                    "enabled": True,
                    "format": "{number} / {total}",
                    "show_on_first": False,
                    "show_on_last": True,
                },
                "footer": {
                    "text": "Diploma Defense 2026",
                    "show_on_first": False,
                    "show_on_last": False,
                },
                "logo": {
                    "path": "logo.png",
                    "show_on_first": True,
                    "show_on_last": False,
                },
                "styles": {
                    "slide_number": {"font_size_pt": 11},
                    "footer": {"font_size_pt": 11},
                },
            },
            "slides": [
                {"type": "title"},
                {"type": "text", "title": "Middle", "text": "Content"},
                {"type": "thanks"},
            ],
        },
    )
    loaded = load_project(source)
    out = PresentationGenerator(loaded).generate()
    prs = Presentation(out)

    def texts(slide):
        return [s.text for s in slide.shapes if s.has_text_frame]

    def pictures(slide):
        return [s for s in slide.shapes if s.shape_type == 13]

    # Slide 1 (first): logo YES, footer NO, slide_number NO
    assert len(pictures(prs.slides[0])) == 1
    assert "Diploma Defense 2026" not in texts(prs.slides[0])
    assert "1 / 3" not in texts(prs.slides[0])

    # Slide 2 (middle): logo YES, footer YES, slide_number YES
    assert len(pictures(prs.slides[1])) == 1
    assert "Diploma Defense 2026" in texts(prs.slides[1])
    assert "2 / 3" in texts(prs.slides[1])
    num_shape = next(s for s in prs.slides[1].shapes if s.has_text_frame and s.text == "2 / 3")
    assert num_shape.text_frame.paragraphs[0].font.size == Pt(11)

    # Slide 3 (last): logo NO, footer NO, slide_number YES
    assert len(pictures(prs.slides[2])) == 0
    assert "Diploma Defense 2026" not in texts(prs.slides[2])
    assert "3 / 3" in texts(prs.slides[2])

    # HTML preview includes footer, slide_number, and logo data URI
    html = render_html(loaded)
    assert "Diploma Defense 2026" in html
    assert "2 / 3" in html
    assert "data:image/png;base64," in html

    # Invalid slide_number format rejected
    with pytest.raises(ValidationError):
        PresentationStyleProfile.model_validate(
            {"kind": "presentation_style", "slide_number": {"enabled": True, "format": "{bad}"}}
        )

    # Logo outside project root rejected
    outside = tmp_path.parent / "outside-logo.png"
    Image.new("RGB", (10, 10)).save(outside)
    bad_path = _write(
        tmp_path / "bad_logo.json",
        {
            "kind": "presentation",
            "title": "Bad",
            "style_profile": {"kind": "presentation_style", "logo": {"path": "../outside-logo.png"}},
            "slides": [{"type": "title"}],
        },
    )
    with pytest.raises(ConfigLoadError):
        load_project(bad_path)

    # Corrupt logo fails preflight
    (tmp_path / "corrupt.png").write_bytes(b"not an image")
    bad_img = _write(
        tmp_path / "corrupt_logo.json",
        {
            "kind": "presentation",
            "title": "Bad",
            "style_profile": {"kind": "presentation_style", "logo": {"path": "corrupt.png"}},
            "slides": [{"type": "title"}],
        },
    )
    with pytest.raises(ConfigLoadError):
        load_project(bad_img)


def test_section_divider_from_document_and_formula_slides(tmp_path):
    _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"headings": True},
            "references": [
                {"id": "ref1", "text": "Knuth D. Art of Computer Programming. 1997."},
                {"id": "ref2", "text": "Unused reference. 2000."},
                {"id": "ref3", "text": "Cormen T. Introduction to Algorithms. 2022."},
            ],
            "sections": [
                {"type": "toc", "title": "Contents"},
                {
                    "type": "content",
                    "title": "Introduction",
                    "content": [{"type": "paragraph", "text": "See {{cite:ref1}}."}],
                },
                {
                    "type": "content",
                    "title": "Architecture",
                    "content": [
                        {"type": "heading", "level": 2, "text": "Subtopic ignored in L1 contents"},
                        {"type": "paragraph", "text": "Algorithms from {{cite:ref3}}."},
                    ],
                },
                {"type": "bibliography", "title": "References"},
            ],
        },
    )
    source = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "source_document": "document.json",
            "title": "Defense",
            "slides": [
                {"type": "contents", "title": "Agenda", "from_document": True},
                {
                    "type": "section_divider",
                    "number": "01",
                    "title": "Architecture",
                    "subtitle": "Core design decisions",
                },
                {
                    "type": "formula",
                    "title": "Speedup",
                    "format": "latex",
                    "expression": r"S = \frac{T_1}{T_p}",
                    "caption": "Amdahl ratio",
                    "explanations": ["T_1 — serial time", "T_p — parallel time"],
                },
                {
                    "type": "composition",
                    "title": "Model",
                    "layout": "two-columns",
                    "components": [
                        {"type": "formula", "slot": "left", "format": "unicode", "expression": "E = mc²"},
                        {"type": "text", "slot": "right", "text": "Energy-mass equivalence"},
                    ],
                },
                {"type": "sources", "title": "Bibliography", "from_document": True},
            ],
        },
    )
    loaded = load_project(source)

    # Contents from_document: level-1 headings (no TOC itself, no level-2 heading)
    contents_slide = loaded.config.slides[0]
    assert contents_slide.type == "contents"
    assert any("Introduction" in item for item in contents_slide.items)
    assert any("Architecture" in item for item in contents_slide.items)
    assert not any("Subtopic" in item for item in contents_slide.items)

    # Sources from_document: ONLY cited sources (ref1 and ref3, NOT ref2)
    sources_slide = loaded.config.slides[4]
    assert sources_slide.type == "sources"
    assert len(sources_slide.items) == 2
    assert any("Knuth" in item for item in sources_slide.items)
    assert any("Cormen" in item for item in sources_slide.items)
    assert not any("Unused" in item for item in sources_slide.items)

    # Build PPTX and check section_divider + OMML formulas
    out = PresentationGenerator(loaded).generate()
    prs = Presentation(out)
    assert len(prs.slides) == 5

    divider_texts = [s.text for s in prs.slides[1].shapes if s.has_text_frame]
    assert "01" in divider_texts
    assert "Architecture" in divider_texts
    assert "Core design decisions" in divider_texts

    formula_xml = etree.tostring(prs.slides[2]._element, encoding="unicode")
    assert "oMathPara" in formula_xml and "oMath" in formula_xml
    assert any(s.has_text_frame and "Amdahl ratio" in s.text for s in prs.slides[2].shapes)

    comp_xml = etree.tostring(prs.slides[3]._element, encoding="unicode")
    assert "oMathPara" in comp_xml and "E = mc²" in comp_xml

    # HTML preview works for all of them
    html = render_html(loaded)
    assert "Core design decisions" in html
    assert "Amdahl ratio" in html
    assert "E = mc²" in html

    # Validation: from_document without source_document fails
    no_src = _write(
        tmp_path / "no_src.json",
        {
            "kind": "presentation",
            "title": "Standalone",
            "slides": [{"type": "contents", "from_document": True}],
        },
    )
    with pytest.raises(ConfigLoadError):
        load_project(no_src)

    # Validation: invalid LaTeX in FormulaSlide fails before rendering
    with pytest.raises(ValidationError):
        PresentationConfig.model_validate(
            {
                "kind": "presentation",
                "title": "Bad math",
                "slides": [{"type": "formula", "format": "latex", "expression": r"\newcommand{\x}{1}"}],
            }
        )


def test_inspect_template_cli_for_pptx_and_docx(tmp_path, capsys):
    # Create PPTX template
    pptx_path = tmp_path / "deck-template.pptx"
    Presentation().save(pptx_path)

    assert main(["inspect-template", str(pptx_path), "--json"]) == 0
    pptx_info = json.loads(capsys.readouterr().out)
    assert pptx_info["kind"] == "pptx"
    assert pptx_info["layouts"]
    first_layout = pptx_info["layouts"][0]
    assert first_layout["index"] == 0
    assert first_layout["name"]
    assert first_layout["placeholders"]
    ph = first_layout["placeholders"][0]
    assert {"idx", "name", "type", "box"} <= set(ph)
    assert {"x", "y", "width", "height"} == set(ph["box"])

    assert main(["inspect-template", str(pptx_path)]) == 0
    text_out = capsys.readouterr().out
    assert first_layout["name"] in text_out and "idx=" in text_out

    # Create DOCX template with content markers
    docx_path = tmp_path / "doc-template.docx"
    doc = Document()
    doc.add_paragraph("Title Page")
    doc.add_paragraph("{{content:intro}}")
    doc.add_paragraph("Static divider")
    doc.add_paragraph("{{content:body}}")
    doc.save(docx_path)

    assert main(["inspect-template", str(docx_path), "--json"]) == 0
    docx_info = json.loads(capsys.readouterr().out)
    assert docx_info["kind"] == "docx"
    assert "Normal" in docx_info["paragraph_styles"]
    assert "Table Grid" in docx_info["table_styles"]
    assert [m["slot"] for m in docx_info["content_markers"]] == ["intro", "body"]
    assert [m["marker"] for m in docx_info["content_markers"]] == ["{{content:intro}}", "{{content:body}}"]

    assert main(["inspect-template", str(docx_path)]) == 0
    docx_text = capsys.readouterr().out
    assert "{{content:intro}}" in docx_text and "Normal" in docx_text

    # Rejects unsupported extension
    bad = tmp_path / "notes.txt"
    bad.write_text("hi", encoding="utf-8")
    assert main(["inspect-template", str(bad)]) == 1
