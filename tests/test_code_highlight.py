"""TDD tests for lazy syntax highlighting and CodeBlock appearance (v1.4.0 Feature 4)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from docx import Document
from pydantic import ValidationError

from docgen.config.document_style import DocumentStyleProfile
from docgen.config.loader import load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html


def _write_doc(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "document.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_highlight_module_lazy_and_themes():
    from docgen.highlight import highlight_lines, pygments_available

    assert pygments_available() is True
    lines = ['def add(a, b):', '    """Add two numbers."""', '    return a + b']
    light = highlight_lines(lines, "python", theme="light", enabled=True)
    dark = highlight_lines(lines, "python", theme="dark", enabled=True)
    mono = highlight_lines(lines, "python", theme="monochrome", enabled=True)
    plain = highlight_lines(lines, "python", theme="light", enabled=False)

    assert len(light) == len(dark) == len(mono) == len(plain) == 3
    # Text content is preserved verbatim across all modes.
    for variant in (light, dark, mono, plain):
        assert ["".join(tok.text for tok in row) for row in variant] == lines

    # Light and dark produce colored tokens with distinct palettes.
    light_colors = {tok.color for row in light for tok in row if tok.color}
    dark_colors = {tok.color for row in dark for tok in row if tok.color}
    assert light_colors and dark_colors and light_colors != dark_colors

    # Monochrome never emits RGB colors, only bold/italic emphasis.
    assert all(tok.color is None for row in mono for tok in row)
    assert any(tok.bold or tok.italic for row in mono for tok in row)

    # Unknown language falls back deterministically to plain text.
    unknown = highlight_lines(lines, "totally_unknown_lang_xyz", theme="light", enabled=True)
    assert ["".join(tok.text for tok in row) for row in unknown] == lines
    assert all(tok.color is None and not tok.bold and not tok.italic for row in unknown for tok in row)


def test_highlight_fallback_when_pygments_missing(monkeypatch):
    from docgen.highlight import highlight_lines, pygments_available

    monkeypatch.setitem(sys.modules, "pygments", None)
    monkeypatch.setitem(sys.modules, "pygments.lexers", None)
    monkeypatch.setitem(sys.modules, "pygments.token", None)
    monkeypatch.setitem(sys.modules, "pygments.util", None)

    assert pygments_available() is False
    lines = ["def f():", "    return 42"]
    fallback = highlight_lines(lines, "python", theme="light", enabled=True)
    assert ["".join(tok.text for tok in row) for row in fallback] == lines
    assert all(tok.color is None and not tok.bold and not tok.italic for row in fallback for tok in row)


def test_code_block_renders_colored_runs_ooxml_box_and_html_spans(tmp_path):
    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "code": {
                    "background_color": "#F6F8FA",
                    "border_color": "#D0D7DE",
                    "border_width_pt": 0.75,
                    "padding_cm": 0.2,
                    "syntax_highlight": True,
                    "syntax_theme": "light",
                },
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "code",
                            "language": "python",
                            "line_numbers": True,
                            "code": "def greet(name):\n    # comment\n    return 'hi ' + name\n",
                        }
                    ],
                }
            ],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    code_paras = [p for p in doc.paragraphs if p.style.name == "Docgen Code Block"]
    assert len(code_paras) == 1
    para = code_paras[0]
    assert para.text == "1  def greet(name):\n2      # comment\n3      return 'hi ' + name"

    # OOXML shading and borders applied to code paragraph.
    assert para._p.xpath("./w:pPr/w:shd/@w:fill") == ["F6F8FA"]
    for side in ("top", "left", "bottom", "right"):
        assert para._p.xpath(f"./w:pPr/w:pBdr/w:{side}/@w:color") == ["D0D7DE"]

    # Multiple colored runs from Pygments syntax highlighting.
    run_colors = {str(r.font.color.rgb) for r in para.runs if r.font.color and r.font.color.rgb}
    assert len(run_colors) >= 2

    # HTML contains background, border CSS, and highlighted spans.
    html = render_html(loaded, lambda _: "")
    assert "#F6F8FA" in html
    assert "#D0D7DE" in html
    assert '<span style="' in html and "def</span>" in html


def test_code_block_builds_without_pygments_gracefully(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "pygments", None)
    monkeypatch.setitem(sys.modules, "pygments.lexers", None)
    monkeypatch.setitem(sys.modules, "pygments.token", None)
    monkeypatch.setitem(sys.modules, "pygments.util", None)

    source = _write_doc(
        tmp_path,
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "code": {"syntax_highlight": True, "syntax_theme": "dark", "background_color": "#1E1E1E"},
            },
            "sections": [
                {
                    "type": "content",
                    "content": [{"type": "code", "language": "python", "code": "x = 1\ny = 2"}],
                }
            ],
        },
    )
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    code_para = next(p for p in doc.paragraphs if p.style.name == "Docgen Code Block")
    assert code_para.text == "x = 1\ny = 2"
    html = render_html(loaded, lambda _: "")
    assert "x = 1" in html and "y = 2" in html


def test_code_style_validation_and_packaging_metadata():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DocumentStyleProfile.model_validate({"kind": "document_style", "code": {"unknown": 1}})
    with pytest.raises(ValidationError):
        DocumentStyleProfile.model_validate({"kind": "document_style", "code": {"syntax_theme": "neon"}})

    from tools.build_packages import partition

    groups = partition(Path("docgen"))
    assert "docgen/highlight.py" in groups["docgen-core"]
