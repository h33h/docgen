"""Preview communicates structure, numbering and captions without loading a browser."""

import json

from docgen.config.loader import load_project


def test_preview_is_escaped_and_shows_semantic_content(tmp_path):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "kind": "document", "numbering": {"headings": True, "figures": "chapter", "tables": "global"},
        "references": [{"id": "source", "text": "Book & source."}],
        "resources": {
            "figures": [{"type": "bar", "id": "plot", "labels": ["A"], "values": [42]}],
            "tables": [{"id": "table", "headers": ["Header"], "rows": [["x < y"]]}],
        },
        "sections": [
            {"type": "toc", "title": "TOC"},
            {"type": "content", "title": "Findings", "content": [
                {"type": "paragraph", "text": "<script> {{ref:plot}} {{cite:source@5}}."},
                {"type": "figure", "ref": "plot", "caption": "A < B"},
                {"type": "table", "ref": "table"},
                {"type": "numbered_list", "start": 2, "items": ["One", "Two"]},
                {"type": "formula", "expression": "x < 2", "explanations": ["Two"]},
                {"type": "form", "rows": [[{"text": "Author & supervisor"}]]},
            ]},
            {"type": "bibliography", "title": "Sources"},
        ],
    }), encoding="utf-8")
    from docgen.document.preview import render
    output = render(load_project(source), lambda ref: {"plot": "data:image/png;base64,abc"}[ref])
    assert "<script>" not in output
    assert "&lt;script&gt; 1.1 [1, с. 5]." in output
    assert output.count("1 Findings") == 2  # Contents and section heading
    assert 'src="data:image/png;base64,abc"' in output
    assert "Рисунок 1.1 – A &lt; B" in output
    assert "<th>Header</th>" in output and "<td>x &lt; y</td>" in output
    assert '<ol start="2">' in output
    assert "x &lt; 2" in output and "Author &amp; supervisor" in output
    assert "1 Book &amp; source." in output


def test_html_preview_represents_dynamic_fields_math_and_form_geometry(tmp_path):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "kind": "document", "sections": [{"type": "content", "content": [
            {"type": "paragraph", "text": r"Total {{field:page_count}}. \(x < 7\)", "math": "unicode"},
            {"type": "form", "borders": "grid", "widths": [1, 3], "rows": [
                [{"text": "Date", "bold": True}, {"text": "Signature"}],
            ]},
        ]}],
    }), encoding="utf-8")
    from docgen.document.preview import render
    output = render(load_project(source), lambda ref: "")
    assert "{{field:" not in output
    assert "Total …." in output
    assert "<i>x &lt; 7</i>" in output
    assert '<table class="data">' in output
    assert "width:25%" in output and "width:75%" in output
    assert "<strong>Date</strong>" in output


def test_preview_does_not_inject_css_from_font_names(tmp_path):
    from docgen.document.preview import render

    source = tmp_path / "document.json"
    source.write_text(json.dumps({
        "kind": "document",
        "style_profile": {
            "kind": "document_style",
            "styles": {"body": {"font_name": "';</style><script>alert(1)</script>"}},
            "inline": {"code_font_name": "';background:url(https://example.com)"},
        },
        "sections": [{"type": "content", "content": []}],
    }))
    output = render(load_project(source), lambda ref: "")
    assert "<script>" not in output and "url(" not in output
