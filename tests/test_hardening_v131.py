"""Regression tests for v1.3.1 hardening fixes across v1.1, v1.2, and v1.3."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document
from lxml import etree
from PIL import Image
from pptx import Presentation
from pydantic import ValidationError

from docgen.application import build, load_targets
from docgen.checks import check
from docgen.checks.layout import _compact, _slide_issues, _table_issues, layout_issues
from docgen.checks.spacing import normalize
from docgen.checks.tables import _first_overflow, _solve_table
from docgen.config.loader import load_project
from docgen.config.paths import ConfigLoadError
from docgen.config.presentation_style import SlideBox
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_doc_html
from docgen.export import preview_targets, render_html
from docgen.presentation import PresentationGenerator
from docgen.project.bibliography_import import parse_bibtex, parse_csl_json, parse_ris
from docgen.speech import speech_document_project
from docgen.watch import Watcher


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_sources_slide_from_document_includes_table_only_citations(tmp_path):
    _write(
        tmp_path / "thesis.json",
        {
            "kind": "document",
            "references": [
                {"id": "t1", "text": "Table Reference One."},
                {"id": "t2", "text": "Table Reference Two."},
            ],
            "resources": {
                "tables": [
                    {
                        "id": "cmp",
                        "headers": ["Метод", "Источник"],
                        "rows": [["A", "{{cite:t1;t2}}"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Обзор",
                    "content": [{"type": "table", "ref": "cmp"}],
                },
                {"type": "bibliography", "title": "Источники"},
            ],
        },
    )
    slides_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Защита",
            "source_document": "thesis.json",
            "slides": [{"type": "sources", "title": "Источники", "from_document": True}],
        },
    )
    loaded = load_project(slides_path)
    items = loaded.config.slides[0].items
    assert items == ["Table Reference One.", "Table Reference Two."]


def test_code_block_inline_and_json_file_preserve_mustache_syntax(tmp_path):
    _write(tmp_path / "ext_blocks.json", [{"type": "code", "code": "tpl = '{{user.name}} {{author}}'"}])
    _write(tmp_path / "src.py", "tpl = '{{user.name}} {{author}}'\n")
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "variables": {"author": "Иванов"},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "code", "code": "const s = '{{unknown.key}} {{author}}';", "caption": "Код {{author}}"},
                        {"type": "code", "content_file": "src.py"},
                    ],
                },
                {"type": "content", "content_file": "ext_blocks.json"},
            ],
        },
    )
    loaded = load_project(doc_path)
    inline_code = loaded.config.sections[0].content[0]
    file_code = loaded.config.sections[0].content[1]
    ext_code = loaded.config.sections[1].content[0]
    assert inline_code.code == "const s = '{{unknown.key}} {{author}}';"
    assert inline_code.caption == "Код Иванов"
    assert file_code.code == "tpl = '{{user.name}} {{author}}'\n"
    assert ext_code.code == "tpl = '{{user.name}} {{author}}'"


def test_expand_counts_inside_table_headers_and_rows(tmp_path):
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "resources": {
                "tables": [
                    {
                        "id": "summary",
                        "headers": ["Показатель ({{count:listings}})", "Значение"],
                        "rows": [["Листинги", "{{count:listings|plural:листинг,листинга,листингов}}"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "table", "ref": "summary"},
                        {"type": "code", "code": "print(1)"},
                        {"type": "code", "code": "print(2)"},
                    ],
                }
            ],
        },
    )
    loaded = load_project(doc_path)
    tbl = loaded.config.resources.tables[0]
    assert tbl.headers == ["Показатель (2)", "Значение"]
    assert tbl.rows == [["Листинги", "2 листинга"]]


def test_overridden_dimensionless_count_metric_drops_parent_unit(tmp_path):
    _write(
        tmp_path / "parent.json",
        {
            "kind": "document",
            "datasets": {"d": {"columns": ["x"], "rows": [[10], [20]]}},
            "units": {"d.x": "ms"},
            "metrics": {"a": {"operation": "mean", "source": "d.x"}},
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{metric:a}}"}]}],
        },
    )
    child = _write(
        tmp_path / "child.json",
        {
            "kind": "document",
            "source_document": "parent.json",
            "metrics": {
                "a": {"operation": "count", "source": "d.x"},
                "b": {"operation": "add", "source": "a", "other": 5},
            },
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{metric:b}}"}]}],
        },
    )
    loaded = load_project(child)
    assert "a" not in loaded.metric_units
    assert "b" not in loaded.metric_units


def test_watch_speech_on_doc_edit_and_speech_handles_tokens_and_long_metadata(tmp_path):
    _write(
        tmp_path / "project.json",
        {"kind": "project", "targets": {"doc": "doc.json", "slides": "slides.json"}},
    )
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "output": "out/doc.docx",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "v1"}]}],
        },
    )
    long_title = "Длинный заголовок " * 20
    _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": long_title,
            "author": "Автор " * 60,
            "output": "out/slides.pptx",
            "slides": [
                {
                    "type": "text",
                    "title": "Синтаксис {{cite:x}} {{ref:y}}",
                    "text": "Пример",
                    "notes": "Упомяните {{cite:smith}}, {{ref:fig1}}, {{footnote:n1}} и {{field:bad}}.",
                    "duration_seconds": 30,
                }
            ],
        },
    )
    watcher = Watcher(tmp_path, speech=True)
    first = watcher.update()
    assert any(p.name == "slides-speech.docx" for p in first)

    # Editing only doc.json should rebuild doc.docx without failing on speech=True.
    _write(
        doc_path,
        {
            "kind": "document",
            "output": "out/doc.docx",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "v2"}]}],
        },
    )
    second = watcher.update()
    assert [p.name for p in second] == ["doc.docx"]

    # Preview with --speech on doc-only raises consistent error.
    with pytest.raises(ValueError, match="speech export requires a presentation target"):
        preview_targets(load_targets(doc_path), speech=True)

    # Speech DOCX & HTML build cleanly with long metadata and literal doc tokens.
    pres_loaded = load_project(tmp_path / "slides.json")
    speech_proj = speech_document_project(pres_loaded, tmp_path / "out/slides-speech.docx")
    assert len(speech_proj.config.metadata.title) <= 255
    assert len(speech_proj.config.metadata.author) <= 255
    speech_out = DocumentGenerator(speech_proj).generate(tmp_path / "out/check-speech.docx")
    assert speech_out.is_file()
    assert "Упомяните" in render_html(speech_proj)


def test_find_source_named_target_without_project_json_and_derived_collisions(tmp_path):
    _write(
        tmp_path / "thesis.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Hi"}]}],
        },
    )
    loaded = load_targets(tmp_path, only="thesis")
    assert len(loaded) == 1 and loaded[0].target_name == "thesis"

    # Derived .html collision between report.docx and report.pptx caught at load_targets.
    proj_dir = tmp_path / "collide"
    _write(
        proj_dir / "project.json",
        {
            "kind": "project",
            "targets": {"doc": "doc.json", "slides": "slides.json"},
            "exports": ["html"],
        },
    )
    _write(
        proj_dir / "doc.json",
        {
            "kind": "document",
            "output": "out/report.docx",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Hi"}]}],
        },
    )
    _write(
        proj_dir / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "output": "out/report.pptx",
            "slides": [{"type": "title"}],
        },
    )
    with pytest.raises(ConfigLoadError, match="duplicate html output path"):
        load_targets(proj_dir)


def test_split_table_header_footnote_not_duplicated_and_uncaptioned_code_split(tmp_path):
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "footnotes": {"h": "Header footnote."},
            "resources": {
                "tables": [
                    {
                        "id": "t",
                        "caption": "Big table",
                        "headers": ["Metric{{footnote:h}}", "Val"],
                        "rows": [["r1", "1"], ["r2", "2"], ["r3", "3"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "table", "ref": "t", "rows_per_page": 1},
                        {"type": "code", "code": "a\nb\nc\nd", "lines_per_page": 2},
                    ],
                }
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate(tmp_path / "out.docx")
    docx_obj = Document(out)
    # Footnote part should contain only one user footnote (id="1").
    fn_part = next(
        rel.target_part for rel in docx_obj.part.rels.values() if rel.reltype.endswith("/footnotes")
    )
    fn_xml = etree.fromstring(fn_part.blob)
    user_ids = [
        el.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id")
        for el in fn_xml
        if int(el.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}id", "0")) > 0
    ]
    assert user_ids == ["1"]
    assert not any("Продолжение листинга" in p.text for p in docx_obj.paragraphs)

    html = render_doc_html(loaded, lambda _: "")
    assert html.count('id="footnote-') == 1
    assert "Продолжение листинга" not in html


def test_formula_null_body_font_appendix_page_break_preview_order_and_figure_group_link(tmp_path):
    img = tmp_path / "a.png"
    Image.new("RGB", (120, 80), color=(30, 80, 120)).save(img, dpi=(150, 150))
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "styles": {
                    "body": {"font_size_pt": None},
                    "heading_1": {"page_break_before": True},
                },
            },
            "numbering": {"headings": True, "figures": "global", "appendix_in_toc": True},
            "resources": {"figures": [{"id": "f1", "type": "image", "path": "a.png", "caption": "Img"}]},
            "sections": [
                {
                    "type": "content",
                    "title": "Основная часть",
                    "content": [
                        {
                            "type": "formula",
                            "expression": "E = mc²",
                            "explanations_prefix": "где ",
                            "explanations": ["m — масса"],
                        },
                        {
                            "type": "figure_group",
                            "id": "grp",
                            "columns": 2,
                            "caption": "Группа",
                            "subfigures": [
                                {"id": "s1", "ref": "f1", "caption": "а"},
                                {"id": "s2", "ref": "f1", "caption": "б"},
                            ],
                        },
                    ],
                },
                {
                    "type": "content",
                    "role": "appendix",
                    "title": "Схема",
                    "appendix_status": "(обязательное)",
                    "content": [{"type": "paragraph", "text": "Детали."}],
                },
                {
                    "type": "content",
                    "role": "appendix",
                    "numbered": False,
                    "appendix_status": "(справочное)",
                    "content": [{"type": "paragraph", "text": "Без заголовка."}],
                },
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate(tmp_path / "doc.docx")
    docx_obj = Document(out)
    # Appendix label takes the page_break_before; following appendix title does NOT break again.
    idx = next(i for i, p in enumerate(docx_obj.paragraphs) if p.text == "Приложение А")
    assert docx_obj.paragraphs[idx].paragraph_format.page_break_before is True
    assert docx_obj.paragraphs[idx + 1].text == "(обязательное)"
    assert docx_obj.paragraphs[idx + 2].text == "Схема"
    assert docx_obj.paragraphs[idx + 2].paragraph_format.page_break_before is False

    # HTML preview matches DOCX order and includes status-only appendix + scoped .formula-prefix.
    html = render_doc_html(loaded, lambda _: "data:image/png;base64,")
    assert html.index("Приложение А") < html.index("(обязательное)") < html.index(">Схема</h1>")
    assert "(справочное)" in html
    assert ".docgen-doc .formula-explanation, .docgen-doc .formula-prefix" in html

    # FigureGroupBlock projects cleanly into a GallerySlide via source_document.
    slides_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "source_document": "doc.json",
            "slides": [{"type": "linked", "source": "grp"}],
        },
    )
    pres = load_project(slides_path)
    assert pres.config.slides[0].type == "gallery"
    assert len(pres.config.slides[0].items) == 2


def test_malformed_field_in_plain_table_and_list_fails_at_load(tmp_path):
    bad_table = _write(
        tmp_path / "bad_table.json",
        {
            "kind": "document",
            "resources": {"tables": [{"id": "t", "rows": [["{{field:bogus}}"]]}]},
            "sections": [{"type": "content", "content": [{"type": "table", "ref": "t"}]}],
        },
    )
    with pytest.raises(ConfigLoadError, match="field"):
        load_project(bad_table)

    bad_list = _write(
        tmp_path / "bad_list.json",
        {
            "kind": "document",
            "sections": [
                {"type": "content", "content": [{"type": "bullet_list", "items": ["{{field:bogus}}"]}]}
            ],
        },
    )
    with pytest.raises(ConfigLoadError, match="field"):
        load_project(bad_list)


def test_markdown_plus_inline_math_does_not_crash_pptx_checks_or_md_table_links(tmp_path):
    _write(tmp_path / "chapter.md", "| Col | Link |\n|---|---|\n| A | [site]({{url}}) |\n")
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "variables": {"url": "https://example.org/docs"},
            "rules": [{"limits": [{"measure": "words", "minimum": 1}]}],
            "resources": {
                "tables": [
                    {
                        "id": "t",
                        "markup": "markdown",
                        "math": "latex",
                        "headers": ["Expr"],
                        "rows": [[r"Value \(f[x](y)\) and **bold**"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "paragraph",
                            "id": "p1",
                            "markup": "markdown",
                            "math": "latex",
                            "text": r"See \(f[x](y)\) and **bold**.",
                        },
                        {"type": "table", "ref": "t"},
                    ],
                },
                {"type": "content", "content_file": "chapter.md"},
            ],
        },
    )
    slides_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "source_document": "doc.json",
            "slides": [
                {"type": "linked", "source": "p1"},
                {"type": "table", "title": "Math table", "ref": "t"},
            ],
        },
    )
    doc_loaded = load_project(doc_path)
    assert check(doc_loaded) == []
    pres_loaded = load_project(slides_path)
    assert check(pres_loaded) == []
    pptx_out = PresentationGenerator(pres_loaded).generate(tmp_path / "slides.pptx")
    prs = Presentation(pptx_out)
    table_shape = next(s for s in prs.slides[1].shapes if s.has_table)
    cell_xml = table_shape.table.cell(1, 0)._tc.xml
    assert "f[x](y)" in cell_xml
    assert "oMath" in cell_xml
    assert r"\(" not in cell_xml
    assert "hlinkClick" not in cell_xml
    assert "f[x](y)" in render_html(pres_loaded)


def test_pptx_omml_and_markdown_br_ooxml_validity_and_mathml_xss_sanitization(tmp_path):
    # Create a base template whose Title & Content layout has placeholders with a:endParaRPr.
    tpl = Presentation()
    tpl.save(tmp_path / "base.pptx")

    pres_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "OOXML",
            "base_template": "base.pptx",
            "slides": [
                {
                    "type": "bullets",
                    "title": "Bullets",
                    "template_layout": "Title and Content",
                    "markup": "markdown",
                    "items": ["**First** line\n*Second* line"],
                },
                {
                    "type": "formula",
                    "title": "Latex",
                    "template_layout": "Title and Content",
                    "format": "latex",
                    "expression": r"\sin(x) + \frac{a}{b}",
                },
                {
                    "type": "formula",
                    "title": "XSS probe",
                    "format": "latex",
                    "expression": '\\text{</mtext><mi\thref="javascript:alert(1)">click</mi><mtext>}',
                },
            ],
        },
    )
    loaded = load_project(pres_path)
    out = PresentationGenerator(loaded).generate(tmp_path / "out.pptx")
    prs = Presentation(out)
    a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    m_ns = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    mc_ns = "http://schemas.openxmlformats.org/markup-compatibility/2006"

    # Slide 0: <a:br> must come before <a:endParaRPr>
    s0_xml = prs.slides[0]._element
    br_parents = [br.getparent() for br in s0_xml.iter(f"{{{a_ns}}}br")]
    assert br_parents
    for p_el in br_parents:
        tags = [etree.QName(child).localname for child in p_el]
        if "endParaRPr" in tags:
            assert tags.index("br") < tags.index("endParaRPr")

    # Slide 1: <mc:AlternateContent> before <a:endParaRPr>, and <m:rPr> before <a:rPr>
    s1_xml = prs.slides[1]._element
    alts = list(s1_xml.iter(f"{{{mc_ns}}}AlternateContent"))
    assert alts
    for alt in alts:
        p_el = alt.getparent()
        tags = [etree.QName(child).localname for child in p_el]
        if "endParaRPr" in tags:
            assert tags.index("AlternateContent") < tags.index("endParaRPr")
    for m_run in s1_xml.iter(f"{{{m_ns}}}r"):
        names = [etree.QName(child).localname for child in m_run]
        if "rPr" in names and len([n for n in names if n == "rPr"]) == 2:
            # First rPr must be m:rPr, second must be a:rPr
            rpr_tags = [child.tag for child in m_run if etree.QName(child).localname == "rPr"]
            assert rpr_tags == [f"{{{m_ns}}}rPr", f"{{{a_ns}}}rPr"]

    # HTML preview strips javascript: / href injection from MathML
    html = render_html(loaded)
    math_fragment = html.rsplit("<math", 1)[1]
    assert "<mi>click</mi>" in math_fragment
    assert "href=" not in math_fragment
    assert "javascript:" not in math_fragment


def test_inspect_template_clamps_rounded_boxes_and_handles_corrupt_files(tmp_path):
    from docgen.presentation.template import inspect_template as inspect_pptx

    prs = Presentation()
    prs.save(tmp_path / "t.pptx")
    info = inspect_pptx(tmp_path / "t.pptx")
    for layout in info["layouts"]:
        for ph in layout["placeholders"]:
            if ph["box"] is not None:
                SlideBox.model_validate(ph["box"])

    bad = tmp_path / "bad.pptx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="invalid PPTX template"):
        inspect_pptx(bad)


def test_author_year_surnames_collapse_dedup_and_bibliography_suffixes(tmp_path):
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "bibliography_style": {"citation_style": "author_year", "citation_open": "(", "citation_close": ")"},
            "references": [
                {
                    "id": "s1",
                    "type": "book",
                    "authors": ["John Smith"],
                    "title": "First",
                    "city": "NY",
                    "publisher": "Pub",
                    "year": 2024,
                    "pages": 100,
                },
                {
                    "id": "s2",
                    "type": "book",
                    "authors": ["John Smith"],
                    "title": "Second",
                    "city": "NY",
                    "publisher": "Pub",
                    "year": 2024,
                    "pages": 120,
                },
                {
                    "id": "ru",
                    "type": "book",
                    "authors": ["И. И. Иванов"],
                    "title": "Книга",
                    "city": "Минск",
                    "publisher": "Наука",
                    "year": 2023,
                    "pages": 200,
                },
                {
                    "id": "knuth",
                    "type": "book",
                    "authors": ["Donald E. Knuth"],
                    "title": "TAOCP",
                    "city": "Boston",
                    "publisher": "AW",
                    "year": 1998,
                    "pages": 700,
                },
            ],
            "sections": [
                {
                    "type": "content",
                    "content": [{"type": "paragraph", "text": "{{cite:s1;s2;ru;knuth}}"}],
                },
                {"type": "bibliography", "title": "Источники"},
            ],
        },
    )
    loaded = load_project(doc_path)
    out = DocumentGenerator(loaded).generate(tmp_path / "doc.docx")
    docx_obj = Document(out)
    assert docx_obj.paragraphs[0].text == "(Smith, 2024a; Smith, 2024b; Иванов, 2023; Knuth, 1998)"
    bib_texts = [p.text for p in docx_obj.paragraphs[2:]]
    assert any("2024a" in t for t in bib_texts) and any("2024b" in t for t in bib_texts)
    html = render_doc_html(loaded, lambda _: "")
    assert "2024a" in html and "2024b" in html

    # Duplicate citations collapse cleanly with collapse_ranges=True.
    num_path = _write(
        tmp_path / "num.json",
        {
            "kind": "document",
            "bibliography_style": {"sort_citations": True, "collapse_ranges": True},
            "references": [
                {"id": "a", "text": "A."},
                {"id": "b", "text": "B."},
                {"id": "c", "text": "C."},
            ],
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{cite:a;b;b;c}}"}]}],
        },
    )
    num_out = DocumentGenerator(load_project(num_path)).generate(tmp_path / "num.docx")
    assert Document(num_out).paragraphs[0].text == "[1–3]"


def test_bibliography_importers_edge_cases():
    bib_text = (
        "% contact: user@example.com\n"
        "% @book{commented, author = {Ghost}, title = {No}, year = {2020}}\n"
        "@article{a1,\n"
        '  author = {M{\\"u}ller, A.~B. and\n  Petrov, P. P.},\n'
        '  title = "Path \\\\",\n'
        "  journal = {Science},\n"
        "  volume = {7},\n"
        "  number = {   },\n"
        "  year = {2024},\n"
        "  pages = {10---20}\n"
        "}\n"
    )
    bib = parse_bibtex(bib_text)
    assert len(bib) == 1
    assert bib[0]["id"] == "a1"
    assert bib[0]["type"] == "article"
    assert bib[0]["authors"] == ["Müller, A.\u00a0B.", "Petrov, P. P."]
    assert bib[0]["volume"] == "7"
    assert "issue" not in bib[0]
    assert bib[0]["pages"] == "10–20"

    ris_text = (
        "TY  - BOOK\nAU  - , John\nTI  - \nT1  - First Book\nPY  - 2024\nPB  - Pub\nCY  - Minsk\nSP  - 100\nER  - \n"
        "TY  - BOOK\nAU  - , John\nT1  - Second Book\nPY  - 2024\nPB  - Pub\nCY  - Minsk\nSP  - 120\nER  - \n"
    )
    ris = parse_ris(ris_text)
    assert len(ris) == 2
    assert ris[0]["id"] != ris[1]["id"]
    assert ris[0]["title"] == "First Book"

    csl = parse_csl_json(
        json.dumps(
            [
                {
                    "id": "bk",
                    "type": "book",
                    "author": [{"family": "Doe", "given": "Jane"}],
                    "title": "Handbook",
                    "publisher": "Press",
                    "publisher-place": "London",
                    "issued": {"date-parts": [[2024]]},
                    "page": "10-20",
                    "number-of-pages": 320,
                }
            ]
        )
    )
    assert csl[0]["type"] == "book" and csl[0]["pages"] == 320


def test_mermaid_er_sql_types_layout_contrast_and_combo_preview(tmp_path):
    from docgen.chart_preview import chart_details
    from docgen.data.mermaid import structure as resolve_mermaid
    from docgen.diagrams import DiagramRegistry
    from docgen.config.resources import ComboFigure, ErFigure, MermaidFigure

    raw_er = resolve_mermaid(
        MermaidFigure(
            id="er1",
            type="mermaid",
            source=(
                "erDiagram\n"
                "USERS ||--o{ ORDERS : places\n"
                "USERS {\n"
                "  int id PK\n"
                "  varchar(255) email\n"
                "  decimal(10,2) balance\n"
                "  string f4\n"
                "  string f5\n"
                "  string f6\n"
                "  string f7\n"
                "  string f8\n"
                "  string f9\n"
                "}\n"
                "ORDERS {\n  int id PK\n}\n"
            ),
            options={"palette": ["#28566A"], "foreground_color": "#222222"},
        ),
        tmp_path,
    )
    fig = ErFigure.model_validate(raw_er)
    png = DiagramRegistry.render(fig, tmp_path)
    assert png.is_file() and png.stat().st_size > 0

    combo = ComboFigure(
        id="c1",
        type="combo",
        labels=["Q1", "Q2"],
        bars={"Metric": [10, 20]},
        line={"Metric": [1, 2]},
        options={"monochrome": True, "secondary_ylabel": "Rate"},
    )
    combo_png = DiagramRegistry.render(combo, tmp_path)
    assert combo_png.is_file() and combo_png.stat().st_size > 0
    drawer = chart_details(combo)
    assert "Metric (линия)" in drawer


def test_layout_all_caps_repeat_col_numbers_digit_headers_footnotes_and_pptx_checks(tmp_path):
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "styles": {"heading_1": {"all_caps": True}, "heading_2": {"all_caps": True}},
            },
            "numbering": {"headings": True, "tables": "global"},
            "footnotes": {"fn": "Note."},
            "rules": [
                {
                    "headings": {"min_lines_after": 3},
                    "limits": [{"measure": "pages", "role": "chapter", "minimum": 1, "maximum": 2}],
                }
            ],
            "resources": {
                "tables": [
                    {
                        "id": "t1",
                        "caption": "ГОСТ таблица",
                        "headers": ["2024{{footnote:fn}}", "Значение"],
                        "rows": [["r1", "1"], ["r2", "2"], ["r3", "3"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "role": "chapter",
                    "title": "Анализ",
                    "content": [
                        {"type": "heading", "level": 2, "text": "Подраздел"},
                        {
                            "type": "table",
                            "ref": "t1",
                            "number_columns": True,
                            "repeat_column_numbers": True,
                            "break_before_rows": [1],
                        },
                    ],
                }
            ],
        },
    )
    project = load_project(doc_path)
    # Page 1: uppercase heading + part 0; Page 2: continuation with col numbers 1 2; Page 3: overflow repeating 1 2;
    # Page 4: orphan uppercase subheading at bottom.
    pages = [
        "1 АНАЛИЗ\nТаблица 1 – ГОСТ таблица\n2024 Значение\n1 2\nr1 1",
        "Продолжение таблицы 1\n1 2\nr2 2",
        "3\n1 2\nr3 3",
        "текст\n1.1 ПОДРАЗДЕЛ\nодна строка",
    ]
    issues = list(layout_issues(project, pages))
    codes = {i.code for i in issues}
    assert "page_boundary" not in codes
    assert "table_continuation" in codes
    assert "short_after_heading" in codes

    # PPTX _slide_issues: no false missing_text for Markdown links or LaTeX formulas.
    pres_path = _write(
        tmp_path / "slides.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "slides": [
                {
                    "type": "text",
                    "title": "Links",
                    "markup": "markdown",
                    "text": "Read [the guide](https://example.org/guide) today.",
                },
                {"type": "formula", "title": "Eq", "format": "latex", "expression": r"\frac{a}{b}"},
            ],
        },
    )
    pres = load_project(pres_path)
    slide_issues = list(
        _slide_issues(
            pres.config,
            ["Links\nRead the guide today.", "Eq\na b"],
            lambda c, p, m: (c, p, m),
        )
    )
    assert slide_issues == []


def test_typography_abbreviations_listings_mentions_lists_and_inherited_unused(tmp_path):
    # Typography regexes
    assert normalize("Метод предложил Иванов И. И. Полученные результаты.", typography=True) == (
        "Метод предложил Иванов\u00a0И.\u00a0И. Полученные результаты."
    )
    assert normalize("Иванов И.И. Полученные данные.", typography=True) == (
        "Иванов\u00a0И.И. Полученные данные."
    )
    assert normalize("Пушкин А. С. 15 мая.", typography=True) == "Пушкин\u00a0А.\u00a0С. 15 мая."
    assert normalize("Текст{{footnote:a}} г. Минска.", typography=True) == (
        "Текст{{footnote:a}} г.\u00a0Минска."
    )

    # Abbreviations, CodeBlock require_mentions when listings="off", adjacent independent level-0 lists
    doc_path = _write(
        tmp_path / "doc.json",
        {
            "kind": "document",
            "numbering": {"tables": "global"},
            "rules": [
                {
                    "require_mentions": True,
                    "list_punctuation": True,
                    "check_abbreviations": True,
                }
            ],
            "resources": {"tables": [{"id": "t", "rows": [["SQL"]]}]},
            "sections": [
                {"type": "glossary", "entries": [{"term": "UTF-8", "definition": "кодировка"}]},
                {
                    "type": "content",
                    "title": "ГЛАВА 1. Обзор решений",
                    "content": [
                        {
                            "type": "paragraph",
                            "text": "Кодировка UTF-8 и Система «Умный дом» (СУД) используют CI и ML. См. табл. {{ref:t}}.",
                        },
                        {"type": "table", "id": "t", "ref": "t"},
                        {"type": "code", "code": "x = 1", "caption": "Непронумерованный код"},
                        {"type": "bullet_list", "items": ["пункт раз;", "пункт два."]},
                        {"type": "numbered_list", "items": ["другой список."]},
                    ],
                },
            ],
        },
    )
    issues = check(load_project(doc_path))
    by_code = [(i.code, i.message) for i in issues]
    assert not any(c == "missing_mention" for c, _ in by_code)
    assert not any(c == "list_punctuation" for c, _ in by_code)
    abbr_msgs = [m for c, m in by_code if c == "undefined_abbreviation"]
    assert any("'CI'" in m for m in abbr_msgs)
    assert any("'ML'" in m for m in abbr_msgs)
    assert any("'SQL'" in m for m in abbr_msgs)
    assert not any("'UTF'" in m or "'ГЛАВА'" in m or "'СУД'" in m for m in abbr_msgs)

    # Inherited parent resources/references do not trigger unused noise on secondary handout / slides.
    _write(
        tmp_path / "parent.json",
        {
            "kind": "document",
            "references": [{"id": "r1", "text": "Ref 1."}],
            "resources": {
                "tables": [{"id": "t1", "rows": [["1"]]}, {"id": "t2", "rows": [["2"]]}],
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "{{cite:r1}}"},
                        {"type": "table", "ref": "t1"},
                        {"type": "table", "ref": "t2"},
                    ],
                }
            ],
        },
    )
    handout = _write(
        tmp_path / "handout.json",
        {
            "kind": "document",
            "source_document": "parent.json",
            "rules": [{"forbid_unused": ["references", "tables"]}],
            "sections": [{"type": "content", "content": [{"type": "table", "ref": "t1"}]}],
        },
    )
    assert [i for i in check(load_project(handout)) if i.code in {"unused_resource", "unused_reference"}] == []


def test_windows_powerpoint_com_script_and_rasterize_gs_percent_and_timeout(tmp_path, monkeypatch):
    from docgen.pdf import microsoft
    from docgen.pdf.rasterize import _rasterize_gs, rasterize_pdf

    assert "$ppt.DisplayAlerts = 1" in microsoft._POWERPOINT_WIN
    assert "$hadOpen" in microsoft._POWERPOINT_WIN
    assert "-not $hadOpen -and $ppt.Presentations.Count -eq 0" in microsoft._POWERPOINT_WIN

    # Ghostscript target path containing '%' writes via temp file without passing '%' to -sOutputFile.
    seen_cmd = {}

    def fake_run(cmd, **kwargs):
        seen_cmd["cmd"] = cmd
        out_arg = next(arg for arg in cmd if arg.startswith("-sOutputFile="))
        out_path = Path(out_arg.removeprefix("-sOutputFile="))
        assert "%" not in str(out_path)
        Image.new("RGB", (10, 10)).save(out_path)
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("docgen.pdf.rasterize.shutil.which", lambda name: "/usr/bin/gs" if name == "gs" else None)
    monkeypatch.setattr("docgen.pdf.rasterize.subprocess.run", fake_run)
    dest = tmp_path / "100%dir" / "out.png"
    dest.parent.mkdir()
    assert _rasterize_gs(tmp_path / "in.pdf", [1], [dest], 150) is True
    assert dest.is_file()

    # TimeoutExpired in backend becomes RuntimeError.
    monkeypatch.setattr(
        "docgen.pdf.rasterize._rasterize_pypdfium2",
        lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(["tool"], 60)),
    )
    with pytest.raises(RuntimeError, match="timed out"):
        rasterize_pdf(tmp_path / "in.pdf", [1], tmp_path / "out_dir")


def test_mcp_v2_hardening_sanitization_dotted_keys_external_rules_and_batch_revisions(tmp_path):
    mcp = pytest.importorskip("mcp")
    from docgen.interfaces.automation import create_server

    _write(tmp_path / "secret.env", "SECRET=1\n")
    _write(tmp_path / "proj/rule0.json", {"required_variables": ["a.b"]})
    _write(
        tmp_path / "proj/document.json",
        {
            "kind": "document",
            "variables": {"a.b": "old"},
            "rules": ["rule0.json"],
            "sections": [
                {"type": "content", "title": "S1", "content": [{"type": "paragraph", "text": "Hello"}]}
            ],
        },
    )

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            tools = await client.list_tools()
            preview_tool = next(t for t in tools.tools if t.name == "render_preview_pages")
            assert preview_tool.annotations.read_only_hint is False

            # Error sanitization: no host root path leaked in ToolError or validate_project.
            bad_doc = _write(tmp_path / "proj/bad.json", {"kind": "document", "unknown_field": 1})
            res = await client.call_tool("validate_project", {"path": "proj/bad.json"})
            assert res.structured_content["valid"] is False
            assert str(tmp_path) not in res.structured_content["error"]

            # Dotted key set/delete works on flat "a.b" key.
            var_view = await client.call_tool(
                "read_config_field", {"path": "proj", "field": "variables", "key_path": "a.b"}
            )
            assert var_view.structured_content["value"] == "old"
            upd = await client.call_tool(
                "edit_config_field",
                {
                    "path": "proj",
                    "field": "variables",
                    "operation": "set",
                    "key_path": "a.b",
                    "value": "new",
                    "revision": var_view.structured_content["revision"],
                },
            )
            assert not upd.is_error, upd.content
            raw_doc = json.loads((tmp_path / "proj/document.json").read_text(encoding="utf-8"))
            assert raw_doc["variables"] == {"a.b": "new"}

            # Deleting external rules[0] removes entry from document.json and preserves rule0.json.
            r_view = await client.call_tool(
                "read_config_field", {"path": "proj", "field": "rules", "key_path": "0"}
            )
            r_del = await client.call_tool(
                "edit_config_field",
                {
                    "path": "proj",
                    "field": "rules",
                    "operation": "delete",
                    "key_path": "0",
                    "revision": r_view.structured_content["revision"],
                },
            )
            assert not r_del.is_error, r_del.content
            assert json.loads((tmp_path / "proj/document.json").read_text(encoding="utf-8"))["rules"] == []
            assert json.loads((tmp_path / "proj/rule0.json").read_text(encoding="utf-8")) == {
                "required_variables": ["a.b"]
            }

            # batch_edit accepts inline blocks revision AND rejects non-project file-hash oracle.
            blk_view = await client.call_tool(
                "read_collection", {"path": "proj", "collection": "blocks", "parent": 0}
            )
            oracle = await client.call_tool(
                "batch_edit",
                {
                    "path": "proj",
                    "operations": [
                        {
                            "collection": "blocks",
                            "parent": 0,
                            "operation": "add",
                            "item": {"type": "paragraph", "text": "Second"},
                        }
                    ],
                    "revisions": {"secret.env": "deadbeef"},
                },
            )
            assert oracle.is_error

            ok_batch = await client.call_tool(
                "batch_edit",
                {
                    "path": "proj",
                    "operations": [
                        {
                            "collection": "blocks",
                            "parent": 0,
                            "operation": "add",
                            "item": {"type": "paragraph", "text": "Second"},
                        }
                    ],
                    "revisions": {"proj/document.json": blk_view.structured_content["revision"]},
                },
            )
            assert not ok_batch.is_error, ok_batch.content

    asyncio.run(exercise())
