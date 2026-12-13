"""TDD tests for {{pageref:id}} and clickable {{ref:id}} links (v1.4.0 Feature 6)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from docgen.checks import check
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html
from docgen.document.sections.toc import prepare_for_pdf


def _write_doc(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _sample_payload(tmp_path: Path, *, link_references: bool = True) -> dict:
    Image.new("RGB", (40, 40), color=(30, 120, 90)).save(tmp_path / "pic.png")
    return {
        "kind": "document",
        "numbering": {
            "headings": True,
            "figures": "global",
            "tables": "global",
            "formulas": "global",
            "listings": "global",
            "link_references": link_references,
        },
        "resources": {
            "figures": [{"id": "fig1", "type": "image", "path": "pic.png", "caption": "Diagram"}],
            "tables": [{"id": "tab1", "headers": ["A"], "rows": [["1"]], "caption": "Summary"}],
        },
        "sections": [
            {
                "type": "content",
                "id": "intro",
                "title": "Introduction",
                "content": [
                    {
                        "type": "paragraph",
                        "markup": "markdown",
                        "text": (
                            "See section **{{ref:methods}}** (p. {{pageref:methods}}), "
                            "figure {{ref:fig1}} (p. {{pageref:fig1}}), "
                            "table {{ref:tab1}} (p. {{pageref:tab1}}), "
                            "formula {{ref:eq1}} (p. {{pageref:eq1}}), "
                            "listing {{ref:code1}} (p. {{pageref:code1}}), "
                            "and unnumbered note (p. {{pageref:unnumbered_sec}})."
                        ),
                    }
                ],
            },
            {
                "type": "content",
                "id": "methods",
                "title": "Methods",
                "content": [
                    {"type": "figure", "ref": "fig1"},
                    {"type": "table", "ref": "tab1"},
                    {"type": "formula", "id": "eq1", "expression": "E = mc^2"},
                    {"type": "code", "id": "code1", "caption": "Snippet", "code": "x = 1"},
                ],
            },
            {
                "type": "content",
                "id": "unnumbered_sec",
                "title": "Notes",
                "numbered": False,
                "content": [{"type": "paragraph", "text": "Plain notes."}],
            },
        ],
    }


def test_pageref_and_link_references_docx_prepare_for_pdf_and_html(tmp_path):
    source = _write_doc(tmp_path, _sample_payload(tmp_path, link_references=True))
    loaded = load_project(source)
    target = DocumentGenerator(loaded).generate()
    doc = Document(target)

    # All bookmarks exist with unique IDs and unique names.
    bm_ids = doc._element.xpath(".//w:bookmarkStart/@w:id")
    bm_names = doc._element.xpath(".//w:bookmarkStart/@w:name")
    assert len(bm_ids) == len(set(bm_ids))
    assert len(bm_names) == len(set(bm_names))

    # Intro paragraph has 5 internal hyperlinks (<w:hyperlink w:anchor="...">) for {{ref:...}}
    # and 6 PAGEREF fields for {{pageref:...}}.
    intro_p = next(p for p in doc.paragraphs if "See section" in p.text)
    anchors = intro_p._p.xpath("./w:hyperlink/@w:anchor")
    assert len(anchors) == 5
    assert all(anchor in bm_names for anchor in anchors)
    # Linked text preserves resolved numbers and bold formatting.
    link_texts = ["".join(el.xpath(".//w:t/text()")) for el in intro_p._p.xpath("./w:hyperlink")]
    assert link_texts == ["2", "1", "1", "1", "1"]
    assert intro_p._p.xpath("./w:hyperlink[1]/w:r/w:rPr/w:b")

    pagerefs = intro_p._p.xpath('.//w:instrText[contains(text(),"PAGEREF")]/text()')
    assert len(pagerefs) == 6
    for instr in pagerefs:
        bm = instr.strip().split()[1]
        assert bm in bm_names

    # updateFields enabled for Word.
    assert doc.settings._element.xpath('./w:updateFields[@w:val="true"]')

    # prepare_for_pdf keeps standalone PAGEREF fields intact.
    pdf_copy = tmp_path / "pdf.docx"
    prepare_for_pdf(target, pdf_copy)
    copy_doc = Document(pdf_copy)
    copy_pagerefs = [s for s in copy_doc._element.xpath(".//w:instrText/text()") if "PAGEREF " in s]
    assert len(copy_pagerefs) == 6

    # HTML preview renders <a class="doc-ref" href="#..."> and <a class="doc-pageref" href="#...">
    # all pointing to existing id="..." attributes in the HTML.
    html = render_html(loaded, lambda ref: f"data:image/png;base64,{ref}")
    ref_hrefs = re.findall(r'<a class="doc-ref" href="#([^"]+)">([^<]+)</a>', html)
    assert len(ref_hrefs) == 5
    assert [label for _, label in ref_hrefs] == ["2", "1", "1", "1", "1"]
    pageref_hrefs = re.findall(r'<a class="doc-pageref" href="#([^"]+)">', html)
    assert len(pageref_hrefs) == 6
    for anchor in {h for h, _ in ref_hrefs} | set(pageref_hrefs):
        assert f'id="{anchor}"' in html

    # No false placeholder errors from check().
    assert [i for i in check(loaded) if i.code == "placeholder"] == []


def test_link_references_false_renders_plain_refs_without_hyperlinks(tmp_path):
    source = _write_doc(tmp_path, _sample_payload(tmp_path, link_references=False))
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    intro_p = next(p for p in doc.paragraphs if "See section" in p.text)
    assert intro_p._p.xpath("./w:hyperlink/@w:anchor") == []
    # {{pageref:...}} still renders PAGEREF fields even when link_references=False.
    assert len(intro_p._p.xpath('.//w:instrText[contains(text(),"PAGEREF")]')) == 6

    html = render_html(loaded, lambda ref: f"data:image/png;base64,{ref}")
    assert 'class="doc-ref"' not in html
    assert 'class="doc-pageref"' in html


@pytest.mark.parametrize(
    "bad_text,match",
    [
        ("See page {{pageref:missing}}.", "unknown page reference"),
        ("Malformed {{pageref:bad id}}.", "invalid page reference"),
        ("Empty {{pageref:}}.", "invalid page reference"),
    ],
)
def test_invalid_pageref_rejected_before_rendering(tmp_path, bad_text, match):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": bad_text}]}],
        },
    )
    with pytest.raises(ConfigLoadError, match=match):
        load_project(source)


def test_pageref_in_inline_math_rejected(tmp_path):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "id": "s1",
                    "content": [{"type": "paragraph", "math": "unicode", "text": r"\(x + {{pageref:s1}}\)"}],
                }
            ],
        },
    )
    with pytest.raises(ConfigLoadError, match="inline math"):
        load_project(source)


def test_pageref_works_with_linked_presentation_and_text_only_mode(tmp_path):
    source = _write_doc(tmp_path, _sample_payload(tmp_path, link_references=True))
    loaded = load_project(source)
    # text_only skips figures/tables — must not crash when generating for text_pages!
    out = DocumentGenerator(loaded, text_only=True).generate(tmp_path / "text_only.docx")
    assert out.is_file()

    # Linked presentation resolves {{pageref:...}} cleanly without crashing.
    deck = tmp_path / "presentation.json"
    deck.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "source_document": "document.json",
                "title": "Deck",
                "slides": [{"type": "linked", "source": "intro"}],
            }
        ),
        encoding="utf-8",
    )
    loaded_deck = load_project(deck)
    assert loaded_deck.config.slides
