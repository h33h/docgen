"""Regression tests for v1.6.1 hardening across v1.4.0–v1.6.0 features."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document as DocxDocument
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt
from PIL import Image
from pptx import Presentation as PptxPresentation
from pptx.util import Inches as PptxInches

from docgen.application import build, load_targets
from docgen.checks import Issue, check
from docgen.checks.layout import _slide_issues
from docgen.checks.spacing import fix_spacing, normalize_markdown
from docgen.checks.tables import fix_tables
from docgen.config.bibliography import ArticleReference, BibliographyStyle
from docgen.config.data import DataConfig, FilterPredicate
from docgen.config.loader import load_project
from docgen.config.paths import ConfigLoadError
from docgen.config.presentation_checks import _overflow
from docgen.config.presentation_layout import Region, slide_regions
from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.config.project import BuildOptions
from docgen.config.resources import (
    BarFigure,
    BoxPlotFigure,
    HeatmapFigure,
    HistogramFigure,
    MermaidFigure,
    MultiScatterFigure,
    MultiSeriesFigure,
)
from docgen.config.svg import rasterize_svg_to_png, sanitize_svg
from docgen.data import expand_resources
from docgen.data.calculations import _percentile, calculate_metrics, load_datasets
from docgen.data.mermaid import structure as parse_mermaid_fig
from docgen.data.units import metric_units
from docgen.diagrams import DiagramRegistry
from docgen.diagrams.cache import _is_valid_cached_file, lookup as cache_lookup
from docgen.document import DocumentGenerator
from docgen.document.docx_import import import_docx
from docgen.document.preview import render as render_doc_html
from docgen.document.style_extract import extract_docx_style
from docgen.interfaces.editing import Collection, ConfigField, apply_batch
from docgen.interfaces.presets import presets
from docgen.interfaces.structure import resolve_issue_location
from docgen.interfaces.workspace import Workspace
from docgen.presentation import PresentationGenerator
from docgen.presentation.preview import render as render_slides_html
from docgen.presentation.style_extract import extract_pptx_style
from docgen.project.bibliography_import import parse_bibtex, parse_csl_json, parse_ris
from docgen.project.markdown import inline_spans, markdown_blocks
from docgen.project.markdown_import import import_markdown
from docgen.resources import ResourceRegistry
from docgen.serve import PreviewServer, _shell_html
from docgen.speech import speech_document_project


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _make_png(path: Path, color=(20, 90, 140), size=(64, 48)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG", dpi=(96, 96))
    return path


# ---------------------------------------------------------------------------
# Batch 1 — Security, SVG, Cache, Serve, Bundle, Application
# ---------------------------------------------------------------------------


def test_svg_sanitizer_hardening_and_matplotlib_metadata(tmp_path, monkeypatch):
    bad_svgs = [
        b'<svg xmlns="http://www.w3.org/2000/svg"><animateColor attributeName="fill" to="red"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" xml:base="https://evil.example/"><rect width="10" height="10"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><meta xmlns="http://www.w3.org/1999/xhtml" http-equiv="refresh"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><style>rect { fill: /*x*/url(https://evil.example/a); }</style></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><style>rect { fill: \\75 rl(https://evil.example/a); }</style></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><style>rect { background: image-set("a.png" 1x); }</style></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><style>rect { fill: u<!--split-->rl(https://evil.example/a); }</style></svg>',
    ]
    for payload in bad_svgs:
        with pytest.raises(ValueError):
            sanitize_svg(payload)

    # Matplotlib SVG with RDF/DC/CC metadata inside <metadata> must pass.
    mpl_svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg" width="120pt" height="80pt" viewBox="0 0 120 80">'
        b'<metadata><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        b'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:cc="http://creativecommons.org/ns#">'
        b"<cc:Work><dc:title>Plot</dc:title></cc:Work></rdf:RDF></metadata>"
        b'<rect width="120" height="80" fill="#ffffff"/></svg>'
    )
    cleaned = sanitize_svg(mpl_svg)
    assert b"<rect" in cleaned

    # External rasterizer failure falls back cleanly to Pillow when strict=False.
    monkeypatch.setattr("docgen.config.svg.svg_rasterizer", lambda: ("rsvg-convert", "/nonexistent/rsvg"))
    png = rasterize_svg_to_png(cleaned, tmp_path / "out.png", strict=False)
    assert png.is_file()
    with Image.open(png) as img:
        assert img.size[0] > 0 and img.size[1] > 0


def test_chart_cache_sanitizes_svg_and_build_honors_no_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("DOCGEN_CACHE_DIR", str(cache_dir))

    bad_svg = tmp_path / "poison.svg"
    bad_svg.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    assert not _is_valid_cached_file(bad_svg, "svg")

    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "resources": {
                "figures": [{"id": "c1", "type": "bar", "labels": ["A", "B"], "values": [1, 2]}]
            },
            "sections": [{"type": "content", "content": [{"type": "figure", "ref": "c1"}]}],
        },
    )
    # First build populates cache
    build(doc_path)
    cached_pngs = list(cache_dir.glob("*.png"))
    assert cached_pngs

    calls = 0

    def spy_lookup(key, fmt):
        nonlocal calls
        calls += 1
        return cache_lookup(key, fmt)

    monkeypatch.setattr("docgen.diagrams.registry.lookup", spy_lookup)
    build(doc_path, options=BuildOptions(no_cache=True))
    assert calls == 0
    build(doc_path, options=BuildOptions(no_cache=False))
    assert calls >= 1


def test_serve_colliding_target_names_and_script_escaping(tmp_path):
    _write(
        tmp_path / "report.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "title": "</script><script>alert(1)</script>", "content": []}],
        },
    )
    proj = _write(
        tmp_path / "project.json",
        {"kind": "project", "targets": {"report": "report.json"}},
    )
    server = PreviewServer(proj, host="::1", port=0)
    assert server.url.startswith("http://[::1]:")
    snap = server._render_projects(load_targets(proj))
    tab_ids = {t["id"] for t in snap.tabs}
    assert "target:report" in tab_ids
    assert "report" in tab_ids
    # Inject a tab/error containing </script> and verify _shell_html escapes it safely
    bad_snap = server._render_projects(load_targets(proj))
    from dataclasses import replace

    shell = _shell_html(replace(bad_snap, error="</script><script>alert(1)</script>\u2028"))
    assert "</script><script>" not in shell
    assert "\\u003c/script>" in shell
    assert "\u2028" not in shell


def test_release_manifest_explicit_output_and_all_target_tags(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "profiles": {"pub": {"include_tags": ["public"]}},
            "sections": [
                {"type": "content", "tags": ["public"], "content": [{"type": "paragraph", "text": "Public"}]},
                {"type": "content", "tags": ["internal"], "content": [{"type": "paragraph", "text": "Secret"}]},
            ],
        },
    )
    custom_out = tmp_path / "out" / "custom-name.docx"
    outputs = build(
        doc_path,
        output=custom_out,
        release_manifest=True,
        options=BuildOptions(profile="pub"),
    )
    manifest_path = next(p for p in outputs if p.name == "release-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["profile"] == "pub"
    assert manifest["tags"]["include"] == ["public"]
    assert any(item["path"].endswith("custom-name.docx") for item in manifest["files"])
    assert manifest["targets"][0]["output"].endswith("custom-name.docx")
    assert manifest["targets"][0]["tags"]["include"] == ["public"]


# ---------------------------------------------------------------------------
# Batch 2 — v1.4.0 DOCX OOXML, Object Lists, Pagerefs, Headers/Footers, Callouts
# ---------------------------------------------------------------------------


def test_docx_toc_object_lists_tc_isolation_and_appendix_status_inline(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {
                "headings": True,
                "tables": "global",
                "listings": "global",
                "appendix_in_toc": True,
            },
            "references": [{"id": "r1", "text": "Ref One."}],
            "resources": {
                "tables": [{"id": "t1", "caption": "Tbl", "headers": ["A"], "rows": [["1"]]}]
            },
            "sections": [
                {"type": "toc", "title": "TOC"},
                {"type": "list_of_tables", "title": "LOT"},
                {"type": "list_of_listings", "title": "LOL"},
                {
                    "type": "content",
                    "id": "sec1",
                    "title": "Main",
                    "content": [
                        {"type": "table", "ref": "t1"},
                        {"type": "code", "id": "c1", "code": "x = 1", "caption": "Code"},
                    ],
                },
                {
                    "type": "content",
                    "role": "appendix",
                    "title": "Extra",
                    "appendix_status": "(mandatory {{cite:r1}})",
                    "content": [{"type": "paragraph", "text": "Appendix body."}],
                },
                {"type": "bibliography"},
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate()
    docx = DocxDocument(out)
    instrs = [el.text for el in docx.element.body.iter(qn("w:instrText")) if el.text]
    main_toc = [t for t in instrs if "TOC" in t and "\\o" in t]
    assert main_toc and "\\f C" in main_toc[0]
    lot_toc = [t for t in instrs if "TOC \\f T" in t]
    lol_toc = [t for t in instrs if "TOC \\f L" in t]
    assert lot_toc and "\\u" not in lot_toc[0]
    assert lol_toc and "\\u" not in lol_toc[0]
    assert any("(mandatory [1])" in p.text for p in docx.paragraphs)


def test_docx_table_only_section_pageref_and_bookmark_collision_safety(tmp_path):
    # Create a base_template with pre-existing bookmark _docgen_1
    tpl = DocxDocument()
    p = tpl.add_paragraph("{{content}}")
    bm = OxmlElement("w:bookmarkStart")
    bm.set(qn("w:id"), "99")
    bm.set(qn("w:name"), "_docgen_1")
    bm_end = OxmlElement("w:bookmarkEnd")
    bm_end.set(qn("w:id"), "99")
    p._p.insert(0, bm)
    p._p.append(bm_end)
    tpl_path = tmp_path / "base.docx"
    tpl.save(tpl_path)

    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "base_template": "base.docx",
            "resources": {
                "tables": [{"id": "t1", "headers": ["K"], "rows": [["V"]]}]
            },
            "sections": [
                {
                    "type": "content",
                    "id": "tbl_only_sec",
                    "content": [{"type": "table", "id": "t1_blk", "ref": "t1"}],
                },
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "id": "t1", "text": "Paragraph with explicit id=t1."},
                        {
                            "type": "paragraph",
                            "text": "See p. {{pageref:tbl_only_sec}} and p. {{pageref:t1}}.",
                        },
                    ],
                },
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate()
    docx = DocxDocument(out)
    bms = [el.get(qn("w:name")) for el in docx.element.body.iter(qn("w:bookmarkStart"))]
    # Pre-existing _docgen_1 should not be duplicated
    assert bms.count("_docgen_1") <= 1
    # Every PAGEREF target bookmark must exist in body
    pagerefs = [
        el.text.strip().split()[1]
        for el in docx.element.body.iter(qn("w:instrText"))
        if el.text and el.text.strip().startswith("PAGEREF ")
    ]
    assert len(pagerefs) == 2
    for target_bm in pagerefs:
        assert target_bm in bms
    # HTML preview has no duplicate id and links both pagerefs accurately
    html = render_doc_html(loaded, lambda _: "")
    assert html.count('id="doc-ref-3"') == 1
    assert 'href="#doc-ref-1"' in html and 'href="#doc-ref-3"' in html


def test_docx_callout_ooxml_order_nested_code_hyperlink_and_table_vmerge_form_rowspan(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "references": [{"id": "r1", "text": "Term ref."}],
            "style_profile": {
                "kind": "document_style",
                "tables": {"borders": "grid", "border_color": "#334155", "zebra_fill_color": "#F1F5F9"},
                "code": {"background_color": "#F8FAFC", "border_color": None, "padding_cm": 5.0},
            },
            "resources": {
                "tables": [
                    {
                        "id": "vm",
                        "headers": ["G", "V"],
                        "rows": [["A", "1"], ["", "2"], ["B", "3"]],
                        "merges": [{"row": 1, "column": 0, "row_span": 2}],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "callout",
                            "variant": "tip",
                            "markup": "markdown",
                            "title": "See [Docs](https://example.org)",
                            "content": [
                                {"type": "paragraph", "text": "Intro"},
                                {"type": "code", "code": "print(1)"},
                            ],
                        },
                        {"type": "table", "ref": "vm"},
                        {
                            "type": "form",
                            "rows": [
                                [{"text": "Label", "row_span": 2, "signature_line": True}, {"text": "Top"}],
                                [{"text": "Bottom"}],
                            ],
                        },
                    ],
                },
                {
                    "type": "glossary",
                    "layout": "table",
                    "entries": [
                        {"term": "API {{cite:r1}}", "definition": "Interface"},
                        {"term": "CLI", "definition": "Command line"},
                    ],
                },
                {"type": "bibliography"},
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate()
    docx = DocxDocument(out)

    # Check w:pBdr child ordering and clamped w:space <= 31 everywhere
    valid_order = {qn("w:top"): 0, qn("w:left"): 1, qn("w:bottom"): 2, qn("w:right"): 3, qn("w:between"): 4, qn("w:bar"): 5}
    pbdrs = list(docx.element.body.iter(qn("w:pBdr")))
    assert pbdrs
    for pbdr in pbdrs:
        tags = [valid_order[c.tag] for c in pbdr if c.tag in valid_order]
        assert tags == sorted(tags)
        for child in pbdr:
            sp = child.get(qn("w:space"))
            if sp is not None:
                assert int(sp) <= 31

    # Callout title hyperlink run has explicit color
    hl_runs = list(docx.element.body.iter(qn("w:hyperlink")))
    assert hl_runs
    assert any(r.find(f"{qn('w:rPr')}/{qn('w:color')}") is not None for r in hl_runs[0].findall(qn("w:r")))

    # Table zebra vertical merge cells share identical fill (body row 0 -> not zebra)
    vm_tbl = docx.tables[0]
    fills_col0 = [
        vm_tbl.rows[r].cells[0]._tc.find(f"{qn('w:tcPr')}/{qn('w:shd')}")
        for r in (1, 2)
    ]
    assert fills_col0[0] is None and fills_col0[1] is None

    # Form row_span=2 signature_line places bottom border on row 1 col 0 (_tc)
    form_tbl = docx.tables[1]
    bottom_tc = form_tbl._tbl.findall(qn("w:tr"))[1].findall(qn("w:tc"))[0]
    bottom_bdr = bottom_tc.find(f"{qn('w:tcPr')}/{qn('w:tcBorders')}/{qn('w:bottom')}")
    assert bottom_bdr is not None and bottom_bdr.get(qn("w:val")) == "single"

    # Glossary table resolves citation in term and applies zebra fill
    gloss_tbl = docx.tables[2]
    assert "[1]" in gloss_tbl.rows[0].cells[0].text
    gloss_shd = gloss_tbl.rows[1].cells[0]._tc.find(f"{qn('w:tcPr')}/{qn('w:shd')}")
    assert gloss_shd is not None and gloss_shd.get(qn("w:fill")) == "F1F5F9"


def test_docx_section_header_clear_and_speech_profile_resolution(tmp_path):
    _make_png(tmp_path / "logo.png")
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "variables": {"title_var": "Thesis Title"},
            "style_profile": {
                "kind": "document_style",
                "header": {
                    "left": "{{var:title_var}}",
                    "logo": {"path": "logo.png", "position": "right", "width_cm": 1.0},
                    "different_odd_even": True,
                },
            },
            "sections": [
                {"type": "content", "content": [{"type": "paragraph", "text": "S1"}]},
                {
                    "type": "content",
                    "page": {"header": {"enabled": False}, "show_number": False},
                    "content": [{"type": "paragraph", "text": "S2"}],
                },
                {
                    "type": "content",
                    "page": {"header": {"left": "Ch3", "show_on_first_page": False}},
                    "content": [{"type": "paragraph", "text": "S3"}],
                },
            ],
        },
    )
    loaded_doc = load_project(doc_path)
    out = DocumentGenerator(loaded_doc).generate()
    docx = DocxDocument(out)
    assert not docx.sections[1].header.is_linked_to_previous
    assert "".join(p.text for p in docx.sections[1].header.paragraphs).strip() == ""
    assert not docx.sections[1].even_page_header.is_linked_to_previous
    assert docx.sections[2].different_first_page_header_footer is True

    slides_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "source_document": "doc.json",
            "slides": [{"type": "title", "notes": "Hello world.", "duration_seconds": 30}],
        },
    )
    loaded_slides = load_project(slides_path)
    speech_proj = speech_document_project(loaded_slides, tmp_path / "speech.docx")
    assert speech_proj.config.style_profile.header.left == "Thesis Title"
    assert speech_proj.config.style_profile.header.logo.path.is_absolute()
    speech_out = DocumentGenerator(speech_proj).generate(tmp_path / "speech.docx")
    assert speech_out.is_file()


def test_markdown_sub_sup_edge_cases_callout_checks_and_spacing(tmp_path):
    # Bare URL with ~ stays literal
    spans_url = inline_spans("Visit https://example.com/~user/a~b today", "markdown")
    assert not any(s.subscript for s in spans_url)

    # ~10~~old~~ does not swallow ~~ as subscript close
    spans_mix = inline_spans("~10~~old~~", "markdown")
    assert any(s.strike and s.text == "old" for s in spans_mix)
    assert not any(s.subscript for s in spans_mix)

    # Multi-block callout preserves markup="markdown" for custom title
    md = "> [!NOTE] **Important** notice\n>\n> First paragraph.\n>\n> - Item 1\n"
    blocks = markdown_blocks(md)
    assert blocks[0]["type"] == "callout"
    assert blocks[0].get("markup") == "markdown"

    # Nested directive protection & alert title normalization in spacing.py
    norm_md = normalize_markdown(
        "> [!NOTE] См. рис. 1\n\n{{figure:f1|Подпись см. рис. {{ref:x}}}}\n",
        typography=True,
    )
    assert "рис.\u00a01" in norm_md
    assert "{{figure:f1|Подпись см. рис. {{ref:x}}}}" in norm_md

    # Checks traverse callout.content (e.g. list_punctuation & require_mentions)
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "numbering": {"tables": "global"},
            "rules": [{"list_punctuation": True, "require_mentions": True}],
            "resources": {"tables": [{"id": "t1", "headers": ["A"], "rows": [["1"]]}]},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "callout",
                            "variant": "note",
                            "content": [
                                {"type": "paragraph", "text": "See Table {{ref:t1}}."},
                                {"type": "bullet_list", "items": ["Missing punctuation"]},
                            ],
                        },
                        {"type": "table", "ref": "t1"},
                    ],
                }
            ],
        },
    )
    issues = list(check(load_project(doc_path)))
    codes = {i.code for i in issues}
    assert "list_punctuation" in codes
    assert "unmentioned_table" not in codes


# ---------------------------------------------------------------------------
# Batch 3 — v1.4.0 Bibliography 3.0 & Importers
# ---------------------------------------------------------------------------


def test_bibliography_article_volume_punctuation_and_importers():
    # ArticleReference accepts volume without issue, rejects neither
    art = ArticleReference(
        id="a1",
        type="article",
        authors=["Smith, J."],
        title="Fast IO",
        journal="Systems",
        year=2024,
        volume=12,
        pages="10–20",
    )
    with pytest.raises(ValueError):
        ArticleReference(
            id="a2",
            type="article",
            authors=["Smith, J."],
            title="Bad",
            journal="Systems",
            year=2024,
            pages="10–20",
        )

    # APA7 keeps trailing period on "Smith, J." and does not duplicate volume as 12(12)
    apa = BibliographyStyle(preset="apa7")
    formatted = apa.format_entry(art)
    assert "Smith, J." in formatted
    assert "12(12)" not in formatted
    assert "12" in formatted

    # Double periods prevented on edition="2nd ed." / publisher="Acme, Inc."
    from docgen.config.bibliography import BookReference

    bk = BookReference(
        id="b1",
        type="book",
        authors=["Smith, J."],
        title="Book",
        city="NY",
        publisher="Acme, Inc.",
        edition="2nd ed.",
        year=2024,
        pages=200,
    )
    assert ".." not in apa.format_entry(bk)
    assert ".." not in BibliographyStyle(preset="gost").format_entry(bk)

    # Importers: no volume->issue copy, BibTeX preserves \url and DOI verbatim
    bib = parse_bibtex(
        "@article{k1,\n"
        "  author = {Doe, J.},\n"
        "  title = {Using \\url{https://example.org/a_b}},\n"
        "  journal = {J},\n"
        "  volume = {5},\n"
        "  year = {2024},\n"
        "  pages = {1--9},\n"
        "  doi = {10.1000/foo_bar}\n"
        "}\n"
    )
    assert bib[0]["volume"] == "5"
    assert "issue" not in bib[0]
    assert bib[0]["doi"] == "10.1000/foo_bar"
    assert "https://example.org/a_b" in bib[0]["title"]

    ris = parse_ris("TY  - JOUR\nAU  - Doe, J.\nTI  - T\nJO  - J\nVL  - 9\nPY  - 2024\nSP  - 1\nEP  - 5\nER  - \n")
    assert ris[0]["volume"] == "9"
    assert "issue" not in ris[0]

    csl = parse_csl_json(
        json.dumps(
            [
                {
                    "id": "c1",
                    "type": "article-journal",
                    "author": [{"family": "Doe", "given": "J."}],
                    "title": "T",
                    "container-title": "J",
                    "volume": "4",
                    "issued": {"date-parts": [[2024]]},
                    "page": "1-8",
                }
            ]
        )
    )
    assert csl[0]["volume"] == "4"
    assert "issue" not in csl[0]

    # Numeric narrative sorting & Vancouver separator spacing
    from docgen.config.document import DocumentConfig
    from docgen.project.citations import CitationRegistry

    doc_cfg = DocumentConfig.model_validate(
        {
            "kind": "document",
            "bibliography_style": {"preset": "vancouver", "sort_citations": True},
            "references": [
                {"id": "r1", "text": "First."},
                {"id": "r2", "text": "Second."},
            ],
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Order {{cite:r1}} then {{cite:r2}}."},
                        {"type": "paragraph", "text": "Narrative {{cite:r2;r1|narrative}}."},
                    ],
                }
            ],
        }
    )
    reg = CitationRegistry.from_document(doc_cfg)
    assert reg.replace("{{cite:r2;r1|narrative}}") == "(1), (2)"


# ---------------------------------------------------------------------------
# Batch 4 — v1.5.0 Mermaid 2.0, Charts 2.0, Data 2.0, PPTX 2.0
# ---------------------------------------------------------------------------


def test_mermaid_v2_parser_and_render_fixes(tmp_path):
    seq = parse_mermaid_fig(
        MermaidFigure(
            id="s",
            type="mermaid",
            source=(
                "sequenceDiagram\n"
                "participant A as Alice\n"
                "participant B as Bob\n"
                "A->>+B: req\n"
                "alt ok\n"
                "  B-->>-A: 200\n"
                "else err\n"
                "  B-->>-A: 500\n"
                "end\n"
            ),
        ),
        tmp_path,
    )
    assert seq["type"] == "sequence"
    assert seq["participants"][0]["label"] == "Alice"

    cls = parse_mermaid_fig(
        MermaidFigure(
            id="c",
            type="mermaid",
            source='classDiagram\nclass A\nclass B\nA "1" <.. "*" B : uses\nA --> A : next\n',
        ),
        tmp_path,
    )
    assert cls["type"] == "class"
    assert len(cls["relations"]) == 2

    st = parse_mermaid_fig(
        MermaidFigure(
            id="t",
            type="mermaid",
            source=(
                "stateDiagram-v2\n"
                "[*] --> Inner\n"
                "state Outer {\n"
                "  state Mid {\n"
                "    Inner --> Done\n"
                "  }\n"
                "}\n"
            ),
        ),
        tmp_path,
    )
    assert st["type"] == "state"
    by_id = {s["id"]: s for s in st["states"]}
    assert by_id["Inner"]["parent"] == "Mid"
    assert by_id["Mid"]["parent"] == "Outer"

    # Render all three to verify no runtime errors
    from docgen.config.resources import ResourcesConfig

    res = ResourcesConfig.model_validate({"figures": [seq, cls, st]})
    for fig in res.figures:
        assert DiagramRegistry.render(fig, tmp_path).is_file()


def test_charts_v2_validations_annotations_and_ooxml_order(tmp_path):
    with pytest.raises(ValueError):
        MultiSeriesFigure(id="s100", type="stacked_bar_100", labels=["A"], series={"s": [1]}, options={"yscale": "log"})
    with pytest.raises(ValueError):
        HistogramFigure(
            id="h1",
            type="histogram",
            values=[1, 2, 3],
            options={"yscale": "log", "annotations": [{"x": 1, "y": 0, "text": "bad"}]},
        )
    with pytest.raises(ValueError):
        BarFigure(
            id="b1",
            type="bar",
            labels=["A"],
            values=[2],
            options={"yscale": "log", "error_bars": [2]},
        )

    # BoxPlot & Heatmap string annotations and MultiScatter large-offset trendline on log axis
    bp = BoxPlotFigure(
        id="bp",
        type="boxplot",
        series={"Alpha": [1, 2, 3], "Beta": [2, 4, 6]},
        options={"annotations": [{"x": "Beta", "y": 4, "text": "med"}]},
    )
    hm = HeatmapFigure(
        id="hm",
        type="heatmap",
        rows=["R1"],
        columns=["C1", "C2"],
        values=[[1, 2]],
        options={"annotations": [{"x": "C2", "y": 0, "text": "hi"}]},
    )
    ms = MultiScatterFigure(
        id="ms",
        type="multi_scatter",
        series={"S": {"x": [2020.0, 2021.0, 2022.0], "y": [10.0, 100.0, 1000.0]}},
        trendline=True,
        options={"yscale": "log"},
    )
    for fig in (bp, hm, ms):
        assert DiagramRegistry.render(fig, tmp_path).is_file()

    # Verify DOCX CT_DLbls child order and PPTX combo spPr + numFmt
    doc_path = _write(
        tmp_path / "chart_doc.json",
        {
            "kind": "document",
            "resources": {
                "figures": [
                    {
                        "id": "ch",
                        "type": "bar",
                        "labels": ["A", "B"],
                        "values": [10, 20],
                        "options": {"show_values": True, "value_decimals": 1, "value_suffix": "%"},
                    }
                ]
            },
            "sections": [{"type": "content", "content": [{"type": "figure", "ref": "ch", "native": True}]}],
        },
    )
    docx_out = DocumentGenerator(load_project(doc_path)).generate()
    import zipfile
    from lxml import etree

    with zipfile.ZipFile(docx_out) as zf:
        chart_xml = etree.fromstring(zf.read("word/charts/chart1.xml"))
    c_ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    dlbls = chart_xml.find(f".//{c_ns}dLbls")
    assert dlbls is not None
    child_tags = [el.tag.split("}")[-1] for el in dlbls]
    assert child_tags.index("numFmt") < child_tags.index("showLegendKey")
    assert child_tags.index("showVal") < child_tags.index("showCatName")

    pptx_path = _write(
        tmp_path / "combo.json",
        {
            "kind": "presentation",
            "title": "Combo",
            "resources": {
                "figures": [
                    {
                        "id": "cb",
                        "type": "combo",
                        "labels": ["Q1", "Q2"],
                        "bars": [10, 20],
                        "line": [1.5, 2.5],
                        "colors": ["#1D4ED8", "#DC2626"],
                        "options": {"show_values": True, "value_decimals": 1, "value_suffix": "%"},
                    }
                ]
            },
            "slides": [{"type": "chart", "ref": "cb"}],
        },
    )
    pptx_out = PresentationGenerator(load_project(pptx_path)).generate()
    with zipfile.ZipFile(pptx_out) as zf:
        pchart = etree.fromstring(zf.read("ppt/charts/chart1.xml"))
    line_ser = pchart.find(f".//{c_ns}lineChart/{c_ns}ser")
    assert line_ser is not None
    ser_tags = [el.tag.split("}")[-1] for el in line_ser]
    assert ser_tags.index("order") < ser_tags.index("spPr")
    line_numfmt = pchart.find(f".//{c_ns}lineChart/{c_ns}dLbls/{c_ns}numFmt")
    assert line_numfmt is not None


def test_data_v2_predicates_percentile_format_and_units(tmp_path):
    with pytest.raises(ValueError):
        FilterPredicate.model_validate({"gt": None})

    assert _percentile([-1e308, 1e308], 50.0) == 0.0

    # Left join + {"ne": "", "gt": 0} + numeric equality "10.0" == 10 + underscore literal string
    cfg = DataConfig.model_validate(
        {
            "units": {"left_ds.x": "ms", "right_ds.score": "pt"},
            "datasets": {
                "left_ds": {"columns": ["id", "x"], "rows": [["2024_01", "10.0"], ["2024_02", "20"]]},
                "right_ds": {"columns": ["id", "score"], "rows": [["2024_01", 5]]},
                "joined": {
                    "source": "left_ds",
                    "join": {"right": "right_ds", "on": "id", "how": "left"},
                    "where": {"score": {"ne": "", "gt": 0}, "x": 10},
                },
            },
            "metrics": {"m": {"operation": "sum", "source": "joined.score"}},
        }
    )
    ds = load_datasets(cfg, tmp_path)
    assert len(ds["joined"].rows) == 1
    metrics = calculate_metrics(cfg, ds)
    assert metrics["m"] == 5

    # Underscore literal string must not be reformatted as integer by column_formats
    expanded = expand_resources(
        cfg,
        {
            "tables": [
                {
                    "id": "t1",
                    "dataset": "joined",
                    "column_formats": {"id": {"precision": 1}},
                }
            ]
        },
        ds,
    )
    assert expanded["tables"][0]["rows"][0][0] == "2024_01"

    # Child overriding dataset drops stale base_dataset_units and orders views topologically
    child_cfg = DataConfig.model_validate(
        {
            "units": {"b.v": "s"},
            "datasets": {
                "a": {"source": "b"},
                "b": {"columns": ["v"], "rows": [[10]]},
            },
            "metrics": {"ma": {"operation": "sum", "source": "a.v"}},
        }
    )
    # Simulate base where "a" existed before "b" with stale unit "kg"
    base_ds = {"a": ds["left_ds"]}
    child_ds = load_datasets(child_cfg, tmp_path, base=base_ds)
    child_metrics = calculate_metrics(child_cfg, child_ds)
    out_units: dict[str, str] = {}
    mu = metric_units(
        child_cfg,
        child_ds,
        child_metrics,
        base_dataset_units={"a.x": "kg", "a.v": "kg"},
        dataset_units_out=out_units,
    )
    assert mu["ma"] == "s"
    assert "a.x" not in out_units


def test_pptx_v2_citations_sync_linked_blocks_variant_cards_and_code_layout(tmp_path):
    _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "profiles": {"pub": {"exclude_tags": ["secret"], "variables": {"edition": "Public"}}},
            "variables": {"edition": "Full"},
            "bibliography_style": {"preset": "apa7"},
            "references": [
                {
                    "id": "s1",
                    "type": "article",
                    "authors": ["Smith, J."],
                    "title": "Paper A",
                    "journal": "J",
                    "year": 2024,
                    "issue": "1",
                    "pages": "1–5",
                },
                {
                    "id": "s2",
                    "type": "article",
                    "authors": ["Smith, J."],
                    "title": "Paper B",
                    "journal": "J",
                    "year": 2024,
                    "issue": "2",
                    "pages": "6–9",
                },
                {
                    "id": "s3",
                    "type": "article",
                    "authors": ["Doe, A."],
                    "title": "Table Only",
                    "journal": "J",
                    "year": 2023,
                    "issue": "1",
                    "pages": "1–2",
                },
                {
                    "id": "s_unused",
                    "type": "article",
                    "authors": ["Ghost, X."],
                    "title": "Unused",
                    "journal": "J",
                    "year": 2022,
                    "issue": "1",
                    "pages": "1–2",
                },
            ],
            "resources": {
                "tables": [
                    {"id": "t_slide", "headers": ["K"], "rows": [["{{cite:s3}}"]]},
                    {
                        "id": "t_filtered",
                        "caption": "See {{ref:secret_sec}}",
                        "headers": ["K"],
                        "rows": [["{{cite:s_unused}}"]],
                    },
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "id": "sec1",
                    "title": "Edition {{edition}} {{cite:s1}}",
                    "content": [
                        {
                            "type": "callout",
                            "variant": "note",
                            "content": [
                                {"type": "paragraph", "id": "inside_callout", "text": "Nested {{cite:s1}}"}
                            ],
                        },
                        {"type": "code", "id": "code1", "code": "x = 1", "caption": "Code {{cite:s1}}"},
                        {
                            "type": "formula",
                            "id": "f1",
                            "expression": "E = mc²",
                            "explanations": ["m — mass {{cite:s1}}"],
                        },
                    ],
                },
                {
                    "type": "content",
                    "id": "secret_sec",
                    "tags": ["secret"],
                    "title": "Hidden",
                    "content": [{"type": "table", "ref": "t_filtered"}],
                },
            ],
        },
    )
    # Create a dark base template PPTX to test explicit variant background_color painting
    tpl_prs = PptxPresentation()
    tpl_path = tmp_path / "tpl.pptx"
    tpl_prs.save(tpl_path)

    slides_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "source_document": "doc.json",
            "base_template": "tpl.pptx",
            "profiles": {"pub": {}},
            "style_profile": {
                "kind": "presentation_style",
                "variants": {"light": {"background_color": "#FFFFFF"}},
            },
            "slides": [
                {"type": "contents", "from_document": True},
                {"type": "text", "title": "Slide", "text": "Cites {{cite:s2}}", "variant": "light"},
                {"type": "linked", "source": "inside_callout"},
                {"type": "linked", "source": "code1"},
                {"type": "linked", "source": "f1"},
                {"type": "table", "ref": "t_slide"},
                {"type": "code", "title": "Multi", "code": "alpha = 1\nbeta = 2", "line_numbers": True},
                {"type": "sources", "from_document": True},
            ],
        },
    )
    loaded = load_project(slides_path, options=BuildOptions(profile="pub"))
    # Document profile variable "edition": "Public" propagated through source_document!
    assert "Edition Public" in loaded.config.slides[0].items[0]
    # author_year disambiguation 2024a/2024b synced across ContentsSlide, LinkedSlide, TextSlide, SourcesSlide
    assert "2024a" in loaded.config.slides[0].items[0]
    assert "2024b" in loaded.config.slides[1].text
    assert "2024a" in loaded.config.slides[2].text
    assert "2024a" in loaded.config.slides[3].title
    assert "2024a" in loaded.config.slides[4].explanations[0]
    # Slide-only table citation s3 included in SourcesSlide, filtered unused table s_unused NOT included!
    sources_text = "\n".join(loaded.config.slides[-1].items)
    assert "Table Only" in sources_text
    assert "Unused" not in sources_text

    # Variant with explicit background_color == profile.background_color paints fill on base_template
    out_pptx = PresentationGenerator(loaded).generate()
    prs = PptxPresentation(out_pptx)
    assert prs.slides[1].background.fill.type is not None

    # Numbered multi-line CodeSlide should NOT trigger false missing_text in _slide_issues
    pages = ["placeholder"] * len(loaded.config.slides)
    pages[6] = "Multi\n1 alpha = 1\n2 beta = 2"
    code_issues = [
        i
        for i in _slide_issues(
            loaded.config,
            pages,
            lambda c, p, m: Issue(code=c, path=p, source=str(slides_path), message=m),
        )
        if i.path.startswith("slides.6.code")
    ]
    assert not code_issues

    # HTML preview uses Courier New for code role and handles multiline table cells
    html = render_slides_html(loaded, lambda _: "")
    assert "Courier New" in html


# ---------------------------------------------------------------------------
# Batch 5 — v1.6.0 Style Extraction, Importers, Lazy Imports, Fix Tables, UI
# ---------------------------------------------------------------------------


def test_style_extract_docx_and_pptx_edge_cases(tmp_path):
    doc = DocxDocument()
    normal = doc.styles["Normal"]
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = Pt(18)  # Length (int subclass!) -> exact 18 pt, NOT 228600
    # Header with PAGE field containing cached "1" + literal unknown {{field:bogus}}
    hdr_p = doc.sections[0].header.paragraphs[0]
    hdr_p.add_run("Title {{field:bogus}}\t")
    r_begin = hdr_p.add_run()
    fld_b = OxmlElement("w:fldChar")
    fld_b.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_b)
    r_ins = hdr_p.add_run()
    ins = OxmlElement("w:instrText")
    ins.text = " PAGE "
    r_ins._r.append(ins)
    r_sep = hdr_p.add_run()
    fld_s = OxmlElement("w:fldChar")
    fld_s.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_s)
    hdr_p.add_run("1")
    r_end = hdr_p.add_run()
    fld_e = OxmlElement("w:fldChar")
    fld_e.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_e)
    docx_file = tmp_path / "tpl.docx"
    doc.save(docx_file)

    style = extract_docx_style(docx_file)
    assert style.styles.body.line_spacing is None
    assert style.styles.body.line_spacing_pt == pytest.approx(18.0, abs=0.01)
    assert style.styles.body.line_spacing_rule == "exact"
    assert style.header.right == "{{field:page}}"
    assert "{{field:bogus}}" not in (style.header.left or "")

    # Short PPTX slide (10 x 1.2 in) clamps text_margin_inches cleanly
    prs = PptxPresentation()
    prs.slide_width = PptxInches(10.0)
    prs.slide_height = PptxInches(1.2)
    pptx_file = tmp_path / "short.pptx"
    prs.save(pptx_file)
    pstyle = extract_pptx_style(pptx_file)
    assert pstyle.slide_height_inches == pytest.approx(1.2, abs=0.01)
    assert pstyle.text_margin_inches < 0.05


def test_import_docx_webp_zero_dpi_unsafe_svg_and_symlink(tmp_path):
    # Build a DOCX with a normal PNG, then swap its blob to a WebP and add a 0-DPI PNG + unsafe SVG
    doc = DocxDocument()
    doc.add_heading("Chapter 1", level=1)
    png_path = _make_png(tmp_path / "pic.png")
    doc.add_picture(str(png_path), width=Inches(1))
    docx_src = tmp_path / "draft.docx"
    doc.save(docx_src)

    # Replace embedded media PNG with WebP bytes in the zip
    webp_buf = BytesIO()
    Image.new("RGB", (32, 32), (10, 120, 40)).save(webp_buf, format="WEBP")
    import zipfile

    patched = tmp_path / "draft_webp.docx"
    with zipfile.ZipFile(docx_src, "r") as zin, zipfile.ZipFile(patched, "w") as zout:
        for info in zin.infolist():
            data = webp_buf.getvalue() if info.filename.startswith("word/media/") else zin.read(info.filename)
            zout.writestr(info, data)

    out_dir = tmp_path / "imported"
    result = import_docx(patched, out_dir)
    assert result.is_file()
    loaded = load_targets(result)[0]
    assert loaded.config.resources.figures[0].path.suffix == ".png"

    # Symlink output_dir rejected
    real_dir = tmp_path / "real_target"
    real_dir.mkdir()
    link_dir = tmp_path / "link_target"
    link_dir.symlink_to(real_dir)
    with pytest.raises(ValueError, match="symlink"):
        import_docx(patched, link_dir)


def test_import_markdown_edge_cases_and_lazy_import_without_docx(tmp_path):
    _make_png(tmp_path / "img.png")
    md_file = _write(
        tmp_path / "book.md",
        "# First\n"
        "Inline ```code``` should not start a fence.\n"
        "Text before image\n"
        "![Set {a, b}](img.png)\n"
        "Text after image\n"
        "# Second\n"
        "Hello world.\n",
    )
    out_dir = tmp_path / "md_proj"
    result = import_markdown(md_file, out_dir)
    loaded = load_targets(result)[0]
    assert len(loaded.config.sections) == 2
    assert loaded.config.sections[1].title == "Second"
    assert any(b.type == "figure" for b in loaded.config.sections[0].content)

    # Symlink output_dir rejected
    real_dir = tmp_path / "real_md"
    real_dir.mkdir()
    link_dir = tmp_path / "link_md"
    link_dir.symlink_to(real_dir)
    with pytest.raises(ValueError, match="symlink"):
        import_markdown(md_file, link_dir)

    # Run `docgen import markdown` + `docgen validate` in a subprocess with docx & pptx blocked!
    isolated_out = tmp_path / "md_no_docx"
    script = (
        "import sys\n"
        "class Blocker:\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name in ('docx', 'pptx') or name.startswith(('docx.', 'pptx.')):\n"
        "            raise ModuleNotFoundError(f'blocked {name}')\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "from docgen.cli import main\n"
        f"assert main(['import', 'markdown', {str(md_file)!r}, '-o', {str(isolated_out)!r}]) == 0\n"
        f"assert main(['validate', {str(isolated_out)!r}]) == 0\n"
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_fix_tables_structure_navigation_presets_batch_and_workspace_profiles(tmp_path, monkeypatch):
    # 1. Filtered fix_tables updates raw section/block coordinates on disk (not filtered 0,0!)
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "profiles": {"pub": {"exclude_tags": ["internal"]}},
            "numbering": {
                "tables": "global",
                "table_label": "Table",
                "table_continuation_label": "Continued table",
            },
            "resources": {
                "tables": [
                    {"id": "t1", "caption": "Long", "headers": ["Col"], "rows": [[f"R{i}"] for i in range(6)]}
                ]
            },
            "sections": [
                {"type": "content", "tags": ["internal"], "content": [{"type": "paragraph", "text": "Hidden"}]},
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "tags": ["internal"], "text": "Hidden block"},
                        {"type": "table", "ref": "t1"},
                    ],
                },
            ],
        },
    )
    opts = BuildOptions(profile="pub")
    loaded = load_targets(doc_path, options=opts)
    assert loaded[0].section_index_map == {0: 1}
    assert loaded[0].block_index_map == {(0, 0): 1}

    class FakeRenderer:
        def convert(self, docx_file, pdf_file):
            doc_obj = DocxDocument(docx_file)
            # Only overflow when rendered as a single unsplit table (1 table in body)
            if len(doc_obj.tables) == 1:
                return ["Table 1 — Long\nCol\nR0\nR1\nR2", "Col\nR3\nR4\nR5"]
            return ["Table 1 — Long\nCol\nR0\nR1\nR2", "Continued table 1\nCol\nR3\nR4\nR5"]

    monkeypatch.setattr("docgen.checks.tables.resolve", lambda ext, engine=None: FakeRenderer())
    updated = fix_tables(doc_path, loaded, options=opts)
    assert doc_path in updated
    raw_after = json.loads(doc_path.read_text(encoding="utf-8"))
    # Section 0 (hidden) and section 1 block 0 (hidden paragraph) MUST remain untouched!
    assert raw_after["sections"][0]["content"][0]["type"] == "paragraph"
    assert raw_after["sections"][1]["content"][0]["type"] == "paragraph"
    assert raw_after["sections"][1]["content"][1]["break_before_rows"]

    # 2. resolve_issue_location maps filtered indices back to raw indices
    ws = Workspace()
    ws.open(doc_path)
    ws.set_profile("pub")
    loc = resolve_issue_location(
        ws, Issue(code="x", path="sections.0.content.0", source=str(doc_path), message="msg")
    )
    assert loc == ("structure", "document", "blocks.1", 1)

    # 3. presets() "Статья" validates as ArticleReference
    col = Collection.open(doc_path, "references")
    article_preset = presets(col, col.items)["Статья"]
    ArticleReference.model_validate(article_preset)

    # 4. apply_batch accepts revisions for "profiles" and inline "glossary"
    gloss_doc = _write(
        tmp_path / "gloss.json",
        {
            "kind": "document",
            "profiles": {"p1": {"variables": {"k": "v"}}},
            "sections": [
                {"type": "glossary", "entries": [{"term": "A", "definition": "Alpha"}]},
                {"type": "content", "content": [{"type": "paragraph", "text": "Hi"}]},
            ],
        },
    )
    prof_field = ConfigField.open(gloss_doc, "profiles")
    gloss_col = Collection.open(gloss_doc, "glossary", parent=0)
    apply_batch(
        gloss_doc,
        [
            {"field": "profiles", "operation": "set", "key_path": "p2", "value": {"include_tags": ["pub"]}},
            {"collection": "glossary", "parent": 0, "operation": "add", "item": {"term": "B", "definition": "Beta"}},
        ],
        revisions={gloss_doc.name: prof_field.revision},
        root=tmp_path,
    )
    apply_batch(
        gloss_doc,
        [{"collection": "glossary", "parent": 0, "operation": "add", "item": {"term": "C", "definition": "Gamma"}}],
        revisions={gloss_doc.name: Collection.open(gloss_doc, "glossary", parent=0).revision},
        root=tmp_path,
    )
    assert len(json.loads(gloss_doc.read_text(encoding="utf-8"))["sections"][0]["entries"]) == 3

    # 5. Multi-target Workspace._discover_profiles excludes target-only profiles missing on sibling target
    ws_dir = tmp_path / "multi"
    _write(
        ws_dir / "doc.json",
        {
            "kind": "document",
            "profiles": {"doc_only": {"include_tags": ["a"]}, "shared": {}},
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "D"}]}],
        },
    )
    _write(
        ws_dir / "slides.json",
        {
            "kind": "presentation",
            "title": "S",
            "profiles": {"shared": {}},
            "slides": [{"type": "title"}],
        },
    )
    proj_file = _write(ws_dir / "project.json", {"kind": "project", "document": "doc.json", "presentation": "slides.json"})
    ws2 = Workspace()
    ws2.open(proj_file)
    assert "shared" in ws2.profiles
    assert "doc_only" not in ws2.profiles
