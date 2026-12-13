"""TDD tests for PPTX 2.0: CodeSlide/CodeComponent, variants & cards, nested/numbered lists, tables 2.0, slide citations, and navigation chrome."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pydantic import ValidationError

from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.presentation import (
    BulletsComponent,
    BulletsSlide,
    CodeComponent,
    CodeSlide,
    PresentationConfig,
    TableSlide,
    TwoColumnSlide,
    presentation_warnings,
)
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.config.schema import describe
from docgen.export import render_html
from docgen.presentation import PresentationGenerator


def _build_deck(tmp_path, config: dict, name: str = "deck.json"):
    path = tmp_path / name
    path.write_text(json.dumps(config), encoding="utf-8")
    loaded = load_project(path)
    out = PresentationGenerator(loaded).generate()
    return loaded, out, Presentation(out), render_html(loaded)


def test_code_slide_and_code_component_with_file_and_highlight_and_overflow(tmp_path):
    (tmp_path / "snippet.py").write_text("def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n", encoding="utf-8")
    config = {
        "kind": "presentation",
        "title": "Code Deck",
        "style_profile": {
            "kind": "presentation_style",
            "code": {
                "background_color": "#F6F8FA",
                "border_color": "#D0D7DE",
                "border_width_pt": 1.0,
                "syntax_highlight": True,
                "syntax_theme": "light",
            },
        },
        "slides": [
            {
                "type": "code",
                "title": "Fibonacci",
                "content_file": "snippet.py",
                "language": "python",
                "caption": "Recursive implementation",
                "line_numbers": True,
            },
            {
                "type": "composition",
                "title": "Side by side",
                "layout": "two-columns",
                "components": [
                    {"type": "text", "slot": "left", "text": "Explanation"},
                    {
                        "type": "code",
                        "slot": "right",
                        "code": "x = {{not_a_var}}\nprint(x)",
                        "language": "python",
                        "line_numbers": True,
                        "caption": "Inline snippet",
                    },
                ],
            },
        ],
    }
    loaded, _, prs, html = _build_deck(tmp_path, config)
    assert (tmp_path / "snippet.py").resolve() in loaded.dependencies
    assert len(prs.slides) == 2
    slide1_text = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "Fibonacci" in slide1_text
    assert "def fib(n):" in slide1_text
    assert "1  " in slide1_text
    assert "Recursive implementation" in slide1_text

    slide2_text = "\n".join(s.text for s in prs.slides[1].shapes if s.has_text_frame)
    assert "x = {{not_a_var}}" in slide2_text
    assert "Inline snippet" in slide2_text

    # HTML preview includes code block & syntax highlighting spans
    assert "def" in html and "fib" in html
    assert "dg-code" in html or "<pre" in html
    assert "code" in describe("slide", "code")["properties"]
    assert "code" in describe("component", "code")["properties"]

    # Overflow check catches huge code blocks
    long_code = "\n".join(f"line_{i} = {i}" for i in range(60))
    big = PresentationConfig.model_validate(
        {"kind": "presentation", "title": "Big", "slides": [{"type": "code", "code": long_code}]}
    )
    warns = presentation_warnings(big)
    assert any("overflow" in msg and "code" in path for path, msg in warns)

    # Path escape rejected
    root = tmp_path / "confined"
    root.mkdir()
    (root / "deck.json").write_text(
        json.dumps({"kind": "presentation", "title": "Bad", "slides": [{"type": "code", "content_file": "../snippet.py"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="outside project root"):
        load_project(root / "deck.json")

    # Must provide exactly one of code or content_file
    with pytest.raises(ValidationError):
        CodeSlide.model_validate({"type": "code"})
    with pytest.raises(ValidationError):
        CodeComponent.model_validate({"type": "code", "slot": "left", "code": "x=1", "content_file": "a.py"})


def test_code_slide_linked_from_source_document(tmp_path):
    (tmp_path / "doc.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [
                    {
                        "type": "content",
                        "title": "Impl",
                        "content": [
                            {
                                "type": "code",
                                "id": "listing-algo",
                                "language": "python",
                                "caption": "Core algorithm",
                                "line_numbers": True,
                                "code": "def solve():\n    return 42\n",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    _, _, prs, _ = _build_deck(
        tmp_path,
        {
            "kind": "presentation",
            "title": "Linked Code",
            "source_document": "doc.json",
            "slides": [{"type": "linked", "source": "listing-algo"}],
        },
    )
    text = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    assert "Core algorithm" in text
    assert "return 42" in text


def test_variants_and_cards_rendering_and_validation(tmp_path):
    config = {
        "kind": "presentation",
        "title": "Variants & Cards",
        "style_profile": {
            "kind": "presentation_style",
            "card_fill_color": "#F8FAFC",
            "card_border_color": "#CBD5E1",
            "card_border_width_pt": 1.2,
            "card_accent_bar": True,
            "variants": {
                "dark": {
                    "background_color": "#0F172A",
                    "text_color": "#E2E8F0",
                    "title_color": "#FFFFFF",
                    "accent_color": "#38BDF8",
                    "card_fill_color": "#1E293B",
                    "card_border_color": "#334155",
                }
            },
        },
        "slides": [
            {"type": "title", "title": "Dark Cover", "variant": "dark"},
            {"type": "section_divider", "number": "01", "title": "Results", "variant": "dark"},
            {
                "type": "metrics",
                "title": "KPIs",
                "items": [{"value": "99.9%", "label": "Uptime"}, {"value": "12 ms", "label": "P95"}],
            },
            {
                "type": "steps",
                "title": "Process",
                "items": [{"title": "Collect"}, {"title": "Train"}],
            },
            {
                "type": "timeline",
                "title": "Roadmap",
                "items": [{"label": "Q1", "title": "Alpha"}, {"label": "Q2", "title": "Beta"}],
            },
            {"type": "quote", "text": "Simplicity is prerequisite for reliability.", "attribution": "Dijkstra"},
            {
                "type": "composition",
                "title": "Slots",
                "layout": "two-columns",
                "components": [
                    {"type": "text", "slot": "left", "text": "Left card"},
                    {"type": "text", "slot": "right", "text": "Right card"},
                ],
            },
        ],
    }
    loaded, _, prs, html = _build_deck(tmp_path, config)
    # Dark cover slide background is #0F172A
    assert str(prs.slides[0].background.fill.fore_color.rgb) == "0F172A"
    assert str(prs.slides[1].background.fill.fore_color.rgb) == "0F172A"
    # Normal metrics slide has white background and card shapes (#F8FAFC)
    assert str(prs.slides[2].background.fill.fore_color.rgb) == "FFFFFF"
    card_fills = [
        str(s.fill.fore_color.rgb)
        for s in prs.slides[2].shapes
        if hasattr(s, "fill") and s.fill.type is not None and not s.text
    ]
    assert "F8FAFC" in card_fills
    # Cards should NOT trigger false overlap warnings
    assert not any("card" in msg or "card" in path for path, msg in presentation_warnings(loaded.config))
    # HTML includes variant background and card classes/styles
    assert "#0F172A" in html
    assert "#F8FAFC" in html

    # Unknown variant rejected pre-render
    with pytest.raises(ValidationError, match="variant"):
        PresentationConfig.model_validate(
            {"kind": "presentation", "title": "Bad", "slides": [{"type": "title", "variant": "missing"}]}
        )

    # Neutral default has no cards
    default_profile = PresentationStyleProfile(kind="presentation_style")
    assert default_profile.card_fill_color is None
    assert default_profile.card_border_color is None
    assert default_profile.card_accent_bar is False


def test_nested_and_numbered_lists_in_bullets_component_and_two_column(tmp_path):
    config = {
        "kind": "presentation",
        "title": "Lists 2.0",
        "slides": [
            {
                "type": "bullets",
                "title": "Nested Numbered",
                "list_style": "numbered",
                "markup": "markdown",
                "items": [
                    {
                        "text": "**First** item\nsecond line",
                        "children": [
                            "Child A",
                            {"text": "Child B", "children": ["Grandchild"]},
                        ],
                    },
                    {"text": "Second top item", "level": 0},
                    {"text": "Manual subitem", "level": 1},
                ],
            },
            {
                "type": "two_column",
                "title": "Compare",
                "list_style": "numbered",
                "left": ["Alpha", {"text": "Alpha detail", "level": 1}],
                "right": [{"text": "Beta", "children": ["Beta detail"]}],
            },
            {
                "type": "composition",
                "title": "Comp",
                "layout": "single",
                "components": [
                    {
                        "type": "bullets",
                        "slot": "content",
                        "list_style": "numbered",
                        "items": ["Step one", {"text": "Substep", "level": 1}],
                    }
                ],
            },
        ],
    }
    loaded, _, prs, html = _build_deck(tmp_path, config)
    # Slide 1: 5 list paragraphs (1 top + 2 children + 1 grandchild? Wait: First, Child A, Child B, Grandchild, Second, Manual = 6 paragraphs)
    body_shape = prs.slides[0].shapes[1]
    paras = body_shape.text_frame.paragraphs
    assert len(paras) == 6
    assert paras[0].level == 0 and paras[0].text.startswith("1. ")
    assert paras[1].level == 1 and paras[1].text.startswith("1. ")
    assert paras[2].level == 1 and paras[2].text.startswith("2. ")
    assert paras[3].level == 2 and paras[3].text.startswith("1. ")
    assert paras[4].level == 0 and paras[4].text.startswith("2. ")
    assert paras[5].level == 1 and paras[5].text.startswith("1. ")
    # Indented paragraph has explicit OOXML marL
    assert int(paras[1]._p.pPr.get("marL")) > 0
    assert int(paras[3]._p.pPr.get("marL")) > int(paras[1]._p.pPr.get("marL"))
    # Soft line break stays inside paragraph 0 (<a:br/>)
    assert paras[0]._p.xpath("./a:br")
    # HTML renders indentation and numbering
    assert "1. " in html and "Grandchild" in html

    # Level > 3 rejected
    with pytest.raises(ValidationError):
        BulletsSlide.model_validate({"type": "bullets", "title": "Bad", "items": [{"text": "Deep", "level": 4}]})
    with pytest.raises(ValidationError):
        BulletsComponent.model_validate(
            {
                "type": "bullets",
                "slot": "left",
                "items": [{"text": "L0", "children": [{"text": "L1", "children": [{"text": "L2", "children": [{"text": "L3", "children": ["L4"]}]}]}]}],
            }
        )
    with pytest.raises(ValidationError):
        TwoColumnSlide.model_validate({"type": "two_column", "title": "T", "left": ["A"], "right": ["B"], "list_style": "roman"})


def test_tables_v2_in_pptx_and_html_and_index_validation(tmp_path):
    config = {
        "kind": "presentation",
        "title": "Tables 2.0",
        "resources": {
            "tables": [
                {
                    "id": "perf",
                    "headers": ["Model", "Formula", "Score"],
                    "rows": [
                        ["**Baseline**", r"\(x^2\)", "0.80"],
                        ["Proposed", r"\(E = mc^2\)", "0.95"],
                        ["Ablation", r"\(y_1\)", "0.88"],
                        ["Extra", r"\(z_2\)", "0.91"],
                    ],
                }
            ]
        },
        "slides": [
            {
                "type": "table",
                "title": "Benchmark",
                "ref": "perf",
                "markup": "markdown",
                "math": "latex",
                "column_alignments": ["left", "center", "right"],
                "zebra_fill_color": "#F3F4F6",
                "highlight_rows": [1],
                "highlight_columns": [2],
            },
            {
                "type": "composition",
                "title": "Comp Table",
                "layout": "single",
                "components": [
                    {
                        "type": "table",
                        "slot": "content",
                        "ref": "perf",
                        "markup": "markdown",
                        "column_alignments": ["left", "center", "right"],
                        "zebra_fill_color": "#EEF2F6",
                        "highlight_rows": [1],
                    }
                ],
            },
        ],
    }
    _, _, prs, html = _build_deck(tmp_path, config)
    table = next(s.table for s in prs.slides[0].shapes if s.has_table)
    # Markdown bold in cell (body row 0, col 0 -> table row 1, col 0)
    cell_b = table.cell(1, 0)
    assert any(r.font.bold for r in cell_b.text_frame.paragraphs[0].runs)
    # Alignment on columns
    assert table.cell(1, 0).text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT
    assert table.cell(1, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.CENTER
    assert table.cell(1, 2).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT
    # Native OMML math inside table cell (row 2, col 1)
    assert "oMath" in table.cell(2, 1)._tc.xml
    # Highlighted row (body row 1 -> table row 2) vs normal row (body row 0 -> table row 1) vs zebra row (body row 3 -> table row 4)
    normal_fill = str(table.cell(1, 0).fill.fore_color.rgb)
    highlight_row_fill = str(table.cell(2, 0).fill.fore_color.rgb)
    highlight_col_fill = str(table.cell(1, 2).fill.fore_color.rgb)
    zebra_fill = str(table.cell(4, 0).fill.fore_color.rgb)
    assert highlight_row_fill != normal_fill
    assert highlight_col_fill != normal_fill
    assert zebra_fill == "F3F4F6"
    # Composition table also applies highlight & zebra
    table2 = next(s.table for s in prs.slides[1].shapes if s.has_table)
    assert str(table2.cell(2, 0).fill.fore_color.rgb) != str(table2.cell(1, 0).fill.fore_color.rgb)
    assert str(table2.cell(4, 0).fill.fore_color.rgb) == "EEF2F6"

    # HTML renders bold, mathml, alignment, zebra & highlight
    assert "<strong>Baseline</strong>" in html
    assert "text-align:right" in html
    assert "#F3F4F6" in html

    # Index validation errors before render
    for bad_slide in (
        {"type": "table", "ref": "perf", "highlight_rows": [5]},
        {"type": "table", "ref": "perf", "highlight_columns": [3]},
        {"type": "table", "ref": "perf", "column_alignments": ["left", "right"]},
    ):
        with pytest.raises(ValidationError):
            PresentationConfig.model_validate(
                {
                    "kind": "presentation",
                    "title": "Bad",
                    "resources": config["resources"],
                    "slides": [bad_slide],
                }
            )


def test_citations_on_slides_sync_with_source_document_and_sources_slide(tmp_path):
    (tmp_path / "doc.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "references": [
                    {"id": "ref1", "text": "Alpha Paper, 2024."},
                    {"id": "ref2", "text": "Beta Book, 2025."},
                    {"id": "ref3", "text": "Gamma Slide-Only Source, 2026."},
                ],
                "sections": [
                    {
                        "type": "content",
                        "title": "Intro",
                        "content": [{"type": "paragraph", "text": "Document cites {{cite:ref1}} and {{cite:ref2}}."}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    _, _, prs, html = _build_deck(
        tmp_path,
        {
            "kind": "presentation",
            "title": "Cited Deck",
            "source_document": "doc.json",
            "slides": [
                {"type": "text", "title": "Overview", "text": "As shown in {{cite:ref2}} and {{cite:ref1}}."},
                {"type": "bullets", "title": "Details", "items": ["Extra point {{cite:ref3}}"]},
                {"type": "sources", "title": "References", "from_document": True},
            ],
        },
    )
    s0 = "\n".join(s.text for s in prs.slides[0].shapes if s.has_text_frame)
    s1 = "\n".join(s.text for s in prs.slides[1].shapes if s.has_text_frame)
    s2 = "\n".join(s.text for s in prs.slides[2].shapes if s.has_text_frame)
    # ref1 stays [1], ref2 stays [2] (synced with doc!), ref3 gets [3]
    assert "As shown in [2] and [1]." in s0
    assert "Extra point [3]" in s1
    assert "Alpha Paper, 2024." in s2
    assert "Beta Book, 2025." in s2
    assert "Gamma Slide-Only Source, 2026." in s2
    assert "As shown in [2] and [1]." in html

    # Standalone deck without source_document preserves literal citation syntax
    standalone = tmp_path / "standalone_literal.json"
    standalone.write_text(
        json.dumps({"kind": "presentation", "title": "NoDoc", "slides": [{"type": "text", "title": "T", "text": "{{cite:ref1}}"}]}),
        encoding="utf-8",
    )
    assert load_project(standalone).config.slides[0].text == "{{cite:ref1}}"

    # Unknown citation when source_document is connected is rejected pre-render
    bad2 = tmp_path / "bad_unknown_ref.json"
    bad2.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "BadRef",
                "source_document": "doc.json",
                "slides": [{"type": "text", "title": "T", "text": "{{cite:missing}}"}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigLoadError, match="unknown citation"):
        load_project(bad2)


def test_navigation_chrome_progress_bar_and_section_header(tmp_path):
    config = {
        "kind": "presentation",
        "title": "Chrome Deck",
        "style_profile": {
            "kind": "presentation_style",
            "progress_bar": {
                "enabled": True,
                "position": "bottom",
                "height": 0.01,
                "color": "#096E70",
                "track_color": "#E5E7EB",
                "show_on_first": False,
                "show_on_last": True,
            },
            "section_header": {
                "enabled": True,
                "show_on_first": False,
                "show_on_last": True,
            },
        },
        "slides": [
            {"type": "title", "title": "Cover"},
            {"type": "section_divider", "number": "01", "title": "Methodology"},
            {"type": "text", "title": "Approach", "text": "Body text"},
            {"type": "section_divider", "number": "02", "title": "Evaluation"},
            {"type": "text", "title": "Benchmarks", "text": "More text"},
        ],
    }
    loaded, _, prs, html = _build_deck(tmp_path, config)
    assert len(prs.slides) == 5
    # Slide 1 (cover): show_on_first=False -> no progress bar, no section header
    s0_texts = [s.text for s in prs.slides[0].shapes if s.has_text_frame]
    assert "Methodology" not in s0_texts
    # Slide 3 (after Methodology divider): has section header "Methodology" + progress bar (width ~ 3/5 of slide)
    s2_texts = [s.text for s in prs.slides[2].shapes if s.has_text_frame]
    assert "Methodology" in s2_texts
    bar_widths_s2 = sorted(
        s.width for s in prs.slides[2].shapes if not s.text and s.height <= round(0.015 * prs.slide_height)
    )
    assert len(bar_widths_s2) == 2  # track + fill
    assert abs(bar_widths_s2[0] / prs.slide_width - 3 / 5) < 0.02
    assert abs(bar_widths_s2[1] / prs.slide_width - 1.0) < 0.02

    # Slide 5 (after Evaluation divider): section header updated to "Evaluation"
    s4_texts = [s.text for s in prs.slides[4].shapes if s.has_text_frame]
    assert "Evaluation" in s4_texts

    # No overlap warnings with clean defaults
    assert not presentation_warnings(loaded.config)

    # HTML includes progress bar & section headers
    assert "Methodology" in html and "Evaluation" in html
    assert "#E5E7EB" in html

    # Overlapping section_header box triggers layout warning!
    overlap_cfg = PresentationConfig.model_validate(
        {
            "kind": "presentation",
            "title": "Overlap",
            "style_profile": {
                "kind": "presentation_style",
                "section_header": {
                    "enabled": True,
                    "box": {"x": 0.06, "y": 0.05, "width": 0.80, "height": 0.08},
                },
            },
            "slides": [
                {"type": "section_divider", "title": "Sec 1"},
                {"type": "text", "title": "Colliding Title", "text": "Hello"},
            ],
        }
    )
    warns = presentation_warnings(overlap_cfg)
    assert any("overlaps" in msg and ("section_header" in path or "section_header" in msg) for path, msg in warns)


def test_code_slide_builds_without_docx_or_pygments(tmp_path):
    import shutil

    proj = tmp_path / "slides"
    proj.mkdir()
    (proj / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Isolated Slides",
                "slides": [
                    {"type": "code", "title": "Fallback", "language": "python", "code": "print('ok')", "line_numbers": True}
                ],
            }
        ),
        encoding="utf-8",
    )
    shutil.copytree("docgen", tmp_path / "docgen", ignore=shutil.ignore_patterns("document", "__pycache__"))
    script = """
import sys
for mod in ("docx", "docgen.document", "pygments", "pygments.lexers", "pygments.token"):
    sys.modules[mod] = None
from docgen.cli import presentation_entrypoint
presentation_entrypoint()
"""
    res = subprocess.run(
        [sys.executable, "-c", script, "build", str(proj / "presentation.json"), "--html"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
    )
    assert res.returncode == 0, res.stderr
    assert (proj / "presentation.pptx").is_file()
    assert (proj / "presentation.html").is_file()


def test_tk_preview_renders_pptx_v2_code_variants_cards_and_chrome(tmp_path):
    import tkinter

    from docgen.interfaces.desktop_preview import Preview
    from docgen.interfaces.workspace import Workspace

    source = tmp_path / "deck.json"
    source.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Tk PPTX 2.0",
                "style_profile": {
                    "kind": "presentation_style",
                    "card_fill_color": "#F8FAFC",
                    "card_border_color": "#CBD5E1",
                    "card_accent_bar": True,
                    "progress_bar": {"enabled": True, "track_color": "#E5E7EB", "show_on_first": True},
                    "section_header": {"enabled": True, "show_on_first": True},
                    "variants": {"dark": {"background_color": "#0F172A", "title_color": "#FFFFFF", "text_color": "#E2E8F0"}},
                },
                "slides": [
                    {"type": "section_divider", "title": "Intro", "variant": "dark"},
                    {"type": "code", "title": "Snippet", "language": "python", "code": "x = 42", "line_numbers": True},
                    {"type": "metrics", "title": "Stats", "items": [{"value": "99%", "label": "SLA"}]},
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_project(source)
    try:
        root = tkinter.Tk()
        root.withdraw()
    except tkinter.TclError:
        pytest.skip("no display available for Tk")
    try:
        canvas = Preview(root)
        ws = Workspace()
        ws.open(source)
        col = ws.collection("slides", loaded.target_name)
        # Slide 1: CodeSlide with Intro section header + progress bar
        canvas.show(col, loaded, 1)
        texts = [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]
        assert any("x = 42" in t for t in texts)
        assert any("Intro" in t for t in texts)
        # Slide 2: MetricsSlide with card rectangle
        canvas.show(col, loaded, 2)
        fills = [canvas.itemcget(i, "fill") for i in canvas.find_all() if canvas.type(i) == "rectangle"]
        assert "#F8FAFC" in fills
    finally:
        root.destroy()
