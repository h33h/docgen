"""Regression tests for release-readiness audit fixes."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml.ns import qn
from pptx import Presentation

from docgen.checks import check
from docgen.checks.layout import layout_issues
from docgen.checks.spacing import normalize
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import describe, schema
from docgen.document import DocumentGenerator
from docgen.io import staged_outputs
from docgen.presentation import PresentationGenerator


def _write(path: Path, payload) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_docgen_charts_cli_version_and_help():
    for args, expected in (
        (["--version"], "docgen-charts"),
        (["--help"], "usage: docgen-charts"),
    ):
        result = subprocess.run(
            [sys.executable, "-c", "from docgen.cli import chart_entrypoint; chart_entrypoint()", *args],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert expected in result.stdout


def test_validate_charts_directory_and_export_format_checks(tmp_path):
    _write(
        tmp_path / "charts.json",
        {
            "kind": "charts",
            "resources": {"figures": [{"type": "bar", "id": "a", "labels": ["X"], "values": [3]}]},
        },
    )
    assert main(["validate", str(tmp_path)]) == 0
    assert main(["charts", "export", str(tmp_path), "--format", "svg", "-o", str(tmp_path / "out.png")]) == 1
    assert main(["charts", "export", str(tmp_path), "-o", str(tmp_path / "out.jpg")]) == 1
    assert not (tmp_path / "out.jpg").exists()


def test_inspect_handles_symlinked_paths_and_dotdot_without_duplicates(tmp_path, capsys):
    project = tmp_path / "real_proj"
    (project / "styles").mkdir(parents=True)
    alias = tmp_path / "alias_proj"
    alias.symlink_to(project, target_is_directory=True)
    _write(project / "styles/document.json", {"kind": "document_style"})
    _write(
        project / "document.json",
        {
            "kind": "document",
            "style_profile": "styles/../styles/document.json",
            "sections": [{"type": "content", "content": []}],
        },
    )
    assert main(["inspect", str(alias / "document.json"), "--json"]) == 0
    info = json.loads(capsys.readouterr().out)["document"]
    assert info["inputs"] == ["document.json", "styles/document.json"]


def test_describe_and_schema_include_mermaid_and_auto():
    chart_schema = schema("chart")
    assert {"bar", "mermaid", "auto"} <= chart_schema["discriminator"]["mapping"].keys()
    assert "source" in describe("chart", "mermaid")["properties"]
    assert "purpose" in describe("chart", "auto")["properties"]
    with pytest.raises(ValueError, match="unknown category"):
        describe("invalid", "bar")


def test_build_extras_does_not_create_output_dir_before_validation(tmp_path, monkeypatch):
    _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "output": "out/report.docx",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Hi"}]}],
        },
    )
    monkeypatch.setattr("docgen.pdf.resolve", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("no pdf")))
    assert main(["build", str(tmp_path / "document.json"), "--pdf"]) == 1
    assert not (tmp_path / "out").exists()


def test_preview_rejects_colliding_html_outputs(tmp_path, capsys):
    _write(
        tmp_path / "document.json",
        {"kind": "document", "output": "output/shared.docx", "sections": [{"type": "content", "content": []}]},
    )
    _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "output": "output/shared.pptx",
            "title": "T",
            "slides": [{"type": "title"}],
        },
    )
    _write(
        tmp_path / "project.json",
        {"kind": "project", "document": "document.json", "presentation": "presentation.json"},
    )
    assert main(["preview", str(tmp_path)]) == 1
    assert "same path" in capsys.readouterr().err


def test_staged_outputs_detects_resolved_duplicates_and_rolls_back_on_interrupt(tmp_path, monkeypatch):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("orig-a")
    b.write_text("orig-b")
    with pytest.raises(ValueError, match="same path"):
        with staged_outputs([a, tmp_path / "sub/../a.txt"]):
            pass

    real_replace = __import__("os").replace
    calls = 0

    def interrupt_second(src, dst):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise KeyboardInterrupt
        return real_replace(src, dst)

    monkeypatch.setattr("docgen.io.os.replace", interrupt_second)
    with pytest.raises(KeyboardInterrupt):
        with staged_outputs([a, b]) as paths:
            paths[0].write_text("new-a")
            paths[1].write_text("new-b")
    assert a.read_text() == "orig-a"
    assert b.read_text() == "orig-b"


def test_watcher_does_not_spin_on_persistent_error(tmp_path, monkeypatch):
    from docgen.watch import Watcher

    source = _write(tmp_path / "document.json", {"kind": "document", "sections": [{"type": "content", "content": []}]})
    calls = 0

    def fail_build(*_a, **_k):
        nonlocal calls
        calls += 1
        raise RuntimeError("boom")

    monkeypatch.setattr("docgen.watch.build_loaded", fail_build)
    watcher = Watcher(source)
    with pytest.raises(RuntimeError, match="boom"):
        watcher.update()
    assert calls == 1
    assert watcher.update() == []
    assert calls == 1


def test_prerender_validation_catches_spacing_metadata_nan_and_chart_limits(tmp_path):
    for payload in (
        {"kind": "document", "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "x", "space_before_pt": -1}]}]},
        {"kind": "document", "metadata": {"title": "A" * 256}, "sections": [{"type": "content", "content": []}]},
        {
            "kind": "document",
            "resources": {"figures": [{"type": "histogram", "id": "h", "values": [1e15, 1e15], "bins": 10}]},
            "sections": [{"type": "content", "content": []}],
        },
        {
            "kind": "document",
            "resources": {
                "figures": [
                    {
                        "type": "stacked_bar",
                        "id": "s",
                        "labels": ["A"],
                        "series": {"x": [1e308], "y": [1e308]},
                    }
                ]
            },
            "sections": [{"type": "content", "content": []}],
        },
        {
            "kind": "document",
            "chart_style": {"figsize": [200, 200]},
            "sections": [{"type": "content", "content": []}],
        },
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "form",
                            "width_cm": 10,
                            "padding_cm": 3.0,
                            "rows": [[{"text": "A"}, {"text": "B"}]],
                        }
                    ],
                }
            ],
        },
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "form",
                            "height_rule": "exact",
                            "row_heights_cm": [None],
                            "rows": [[{"text": "A"}]],
                        }
                    ],
                }
            ],
        },
    ):
        src = _write(tmp_path / "document.json", payload)
        with pytest.raises(ConfigLoadError):
            load_project(src)

    nan_file = tmp_path / "nan.json"
    nan_file.write_text('{"kind": "document", "variables": {"x": NaN}, "sections": [{"type": "content", "content": []}]}')
    with pytest.raises(ConfigLoadError):
        load_project(nan_file)


def test_linked_presentation_avoids_double_interpolation_and_resolves_captions(tmp_path):
    (tmp_path / "rows.csv").write_text("col\nliteral {{not_a_var}}\n", encoding="utf-8")
    _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "datasets": {"d": {"path": "rows.csv"}},
            "references": [{"id": "smith", "text": "Smith 2026"}],
            "resources": {
                "tables": [{"id": "t1", "dataset": "d", "caption": "Results {{cite:smith}}"}],
                "figures": [
                    {"id": "f1", "type": "bar", "labels": ["A"], "values": [1], "caption": "Plot {{cite:smith}}"}
                ],
            },
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "table", "id": "tbl", "ref": "t1"},
                        {"type": "figure", "id": "fig", "ref": "f1"},
                    ],
                }
            ],
        },
    )
    pres = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "source_document": "document.json",
            "title": "Deck",
            "slides": [
                {"type": "linked", "source": "tbl"},
                {"type": "table", "ref": "t1"},
                {"type": "figure", "ref": "f1"},
            ],
        },
    )
    loaded = load_project(pres)
    out = PresentationGenerator(loaded).generate()
    deck = Presentation(out)
    texts = [shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame]
    assert "Results [1]" in texts
    assert "Plot [1]" in texts
    assert not any("{{cite:" in text for text in texts)
    cell_texts = [
        cell.text
        for slide in deck.slides
        for shape in slide.shapes
        if shape.has_table
        for row in shape.table.rows
        for cell in row.cells
    ]
    assert "literal {{not_a_var}}" in cell_texts


def test_markdown_security_underscored_tokens_and_inline_math_spans(tmp_path):
    from docgen.project.markdown import _safe_link, inline_spans

    with pytest.raises(ValueError, match="credentials"):
        inline_spans("[click](https://:secret@example.com/path)", "markdown")
    with pytest.raises(ValueError, match="credentials"):
        _safe_link("https://@example.com/path")

    src = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "footnotes": {"_n_": "Underscore note"},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {
                            "type": "paragraph",
                            "markup": "markdown",
                            "math": "unicode",
                            "text": r"See **bold \(x^2\) end** and {{footnote:_n_}}.",
                        }
                    ],
                }
            ],
        },
    )
    loaded = load_project(src)
    docx_path = DocumentGenerator(loaded).generate()
    doc = Document(docx_path)
    bold_runs = [run.text for run in doc.paragraphs[0].runs if run.bold]
    assert "bold " in bold_runs and " end" in bold_runs
    assert not any("**" in run.text for run in doc.paragraphs[0].runs)


def test_spacing_normalize_preserves_quotes_across_tokens_markdown_and_multiline_math():
    assert (
        normalize('Модель "{{var:a}}" превосходит "{{var:b}}"', typography=True)
        == "Модель «{{var:a}}» превосходит «{{var:b}}»"
    )
    assert normalize('Понятие "`foo`" и "`bar`"', typography=True) == "Понятие «`foo`» и «`bar`»"
    assert (
        normalize('[Example](https://example.com "Hover title")', typography=True)
        == '[Example](https://example.com "Hover title")'
    )
    assert normalize("line1  \nline2", typography=False) == "line1  \nline2"
    assert normalize("``a  b``", typography=False) == "``a  b``"
    assert normalize(r"\(a - b" + "\n" + r"+ c\)", typography=True) == r"\(a - b" + "\n" + r"+ c\)"


def test_checks_required_variables_structure_and_layout_edge_cases(tmp_path):
    src = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"figures": "global"},
            "footnotes": {"fn1": "See {{ref:f1}}."},
            "resources": {"figures": [{"type": "bar", "id": "f1", "labels": ["A"], "values": [1], "caption": "C"}]},
            "rules": [
                {
                    "required_variables": ["", "bad name"],
                    "headings": {"initial_capital": True, "no_final_period": True, "hierarchy": True},
                    "mentions_before": True,
                    "limits": [{"measure": "pages", "role": "chapter", "maximum": 0}],
                }
            ],
            "sections": [
                {
                    "type": "content",
                    "role": "chapter",
                    "title": "Chapter",
                    "content": [
                        {"type": "paragraph", "text": "Intro{{footnote:fn1}}"},
                        {"type": "figure", "ref": "f1"},
                    ],
                },
                {
                    "type": "content",
                    "content": [{"type": "heading", "level": 2, "text": "**Sub.**", "markup": "markdown"}],
                },
            ],
        },
    )
    loaded = load_project(src)
    issues = check(loaded)
    codes = [i.code for i in issues]
    assert codes.count("required_variable") == 2
    assert "late_mention" not in codes
    assert "heading_level" not in codes
    assert "heading_period" in codes
    layout = list(layout_issues(loaded, ["Chapter\nBody"]))
    assert any(i.code == "limit.pages" and "0–0" in i.message for i in layout)


def test_docx_base_template_missing_table_styles_and_exclude_roles_orientation(tmp_path):
    tpl = Document()
    tpl.add_paragraph("{{content:body}}")
    sec2 = tpl.add_section()
    sec2.page_width, sec2.page_height = sec2.page_height, sec2.page_width
    tpl.add_paragraph("{{content:appendix}}")
    # Remove Table Grid and Normal Table styles to mimic LibreOffice/minimal templates.
    styles_el = tpl.styles.element
    for style_el in list(styles_el):
        if style_el.get(qn("w:styleId")) in {"TableGrid", "TableNormal"}:
            styles_el.remove(style_el)
    tpl_path = tmp_path / "tpl.docx"
    tpl.save(tpl_path)

    src = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "base_template": "tpl.docx",
            "resources": {"tables": [{"id": "t", "headers": ["H"], "rows": [["V"]]}]},
            "style_profile": {"kind": "document_style", "tables": {"header_fill_color": "#E5E7EB"}},
            "sections": [
                {
                    "type": "content",
                    "role": "body",
                    "content": [
                        {"type": "table", "ref": "t"},
                        {"type": "form", "borders": "grid", "rows": [[{"text": "X"}]]},
                    ],
                },
                {"type": "content", "role": "appendix", "content": [{"type": "paragraph", "text": "App"}]},
            ],
        },
    )
    loaded = load_project(src)
    full = DocumentGenerator(loaded).generate()
    doc = Document(full)
    shd = doc.tables[0].rows[0].cells[0]._tc.find(f".//{qn('w:shd')}")
    assert shd is not None and shd.get(qn("w:val")) == "clear"

    # Without explicit style_profile, base_template's per-section orientation is preserved.
    preserved_src = _write(
        tmp_path / "preserved.json",
        {
            "kind": "document",
            "base_template": "tpl.docx",
            "sections": [
                {"type": "content", "role": "body", "content": [{"type": "paragraph", "text": "Body"}]},
                {"type": "content", "role": "appendix", "content": [{"type": "paragraph", "text": "App"}]},
            ],
        },
    )
    text_only_out = tmp_path / "text_only.docx"
    DocumentGenerator(
        load_project(preserved_src), text_only=True, exclude_roles=frozenset({"body"})
    ).generate(text_only_out)
    proof = Document(text_only_out)
    assert proof.sections[0].page_width > proof.sections[0].page_height


def test_docx_formatter_show_on_first_page_and_native_chart_options(tmp_path):
    src = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": {
                "kind": "document_style",
                "page_number": {"position": "footer", "show_on_first_page": False},
            },
            "resources": {
                "figures": [
                    {
                        "type": "bar",
                        "id": "b",
                        "labels": ["A"],
                        "values": [42],
                        "options": {"ylim": [0, 100], "value_suffix": "%"},
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "page": {"vertical_alignment": "center"},
                    "content": [{"type": "figure", "ref": "b", "native": True}],
                }
            ],
        },
    )
    out = DocumentGenerator(load_project(src)).generate()
    doc = Document(out)
    assert doc.sections[0].different_first_page_header_footer is True
    with ZipFile(out) as archive:
        chart = ElementTree.fromstring(archive.read("word/charts/chart1.xml"))
        max_el = chart.find(".//{*}valAx//{*}max")
        assert max_el is not None and float(max_el.get("val")) == 100.0
        assert chart.find(".//{*}dLbls/{*}numFmt[@formatCode='General\"%\"']") is not None


def test_pptx_template_rejects_directory_scatter_no_line_and_table_gridcol_positive(tmp_path):
    unpacked = tmp_path / "fake.pptx"
    unpacked.mkdir()
    _write(
        tmp_path / "bad.json",
        {"kind": "presentation", "base_template": "fake.pptx", "title": "T", "slides": [{"type": "title"}]},
    )
    with pytest.raises(ConfigLoadError, match="file"):
        load_project(tmp_path / "bad.json")

    src = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "chart_style": {"palette": ["#28566A"]},
            "resources": {
                "figures": [
                    {"type": "scatter", "id": "sc", "x": [1, 2], "y": [3, 4]},
                    {"type": "bar", "id": "b", "labels": ["A"], "values": [42], "options": {"value_suffix": "%"}},
                ],
                "tables": [
                    {
                        "id": "t",
                        "rows": [["a"] * 7],
                        "column_widths_cm": [1, 1, 1, 1, 1, 1, 1e-12],
                    }
                ],
            },
            "slides": [
                {"type": "chart", "ref": "sc"},
                {"type": "chart", "ref": "b"},
                {"type": "table", "ref": "t"},
                {"type": "text", "title": "CRLF", "text": "Line1\r\nLine2"},
            ],
        },
    )
    out = PresentationGenerator(load_project(src)).generate()
    prs = Presentation(out)
    # Scatter must not draw a connecting line
    scatter_chart = next(s.chart for s in prs.slides[0].shapes if s.has_chart)
    ln = scatter_chart.series[0]._element.find(".//{*}spPr/{*}ln")
    assert ln is not None and ln.find("{*}noFill") is not None
    # Bar suffix without decimals uses General"%"
    bar_chart = next(s.chart for s in prs.slides[1].shapes if s.has_chart)
    assert bar_chart.plots[0].data_labels.number_format == 'General"%"'
    # Table gridCol widths all positive and first_row False when headerless
    table = next(s.table for s in prs.slides[2].shapes if s.has_table)
    assert table.first_row is False
    assert all(col.width > 0 for col in table.columns)
    # No _x000D_ from CRLF
    assert "_x000D_" not in prs.slides[3].shapes[1].text


def test_mcp_check_document_hides_host_paths_and_validate_rejects_escape(tmp_path):
    mcp = pytest.importorskip("mcp")
    pytest.importorskip("mcp.server.mcpserver")
    from docgen.interfaces.automation import create_server

    _write(
        tmp_path / "document.json",
        {"kind": "document", "sections": [{"type": "content", "content": []}]},
    )

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            assert (await client.call_tool("validate_project", {"path": "../outside"})).is_error
            resp = await client.call_tool("check_document", {"path": "."})
            assert not resp.is_error
            issues = resp.structured_content["issues"]
            assert issues and issues[0]["source"] == "document.json"

    asyncio.run(exercise())


def test_misc_starters_citations_variables_mermaid_and_counts(tmp_path):
    from docgen.config.citations import citation_items
    from docgen.config.data import DataConfig
    from docgen.data import resolve_data
    from docgen.project.starters import init_project
    from docgen.project.variables import expand_text

    marker = tmp_path / "existing.txt"
    marker.write_text("x")
    with pytest.raises(ValueError, match="not empty"):
        init_project(marker)

    with pytest.raises(ValueError, match="page range"):
        list(citation_items("ref@20-10"))

    with pytest.raises(ValueError, match="scalar"):
        expand_text("{{flag}}", {"flag": True}, {})

    resolved, _ = resolve_data(
        DataConfig(),
        {
            "figures": [
                {
                    "id": "m",
                    "type": "mermaid",
                    "source": 'flowchart LR\n%% comment; with semicolon\nA["Step 1; init"] --> B[Done]\n',
                }
            ]
        },
        tmp_path,
    )
    assert resolved["figures"][0]["nodes"][0]["label"] == "Step 1; init"

    # Literal {{count:foo}} in a table cell must not crash when prose uses {{count:tables}}
    src = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "resources": {"tables": [{"id": "t", "rows": [["{{count:foo}}"]]}]},
            "sections": [
                {
                    "type": "content",
                    "content": [
                        {"type": "paragraph", "text": "Total {{count:tables}}"},
                        {"type": "table", "ref": "t"},
                    ],
                }
            ],
        },
    )
    loaded = load_project(src)
    assert loaded.config.resources.tables[0].rows == [["{{count:foo}}"]]
    assert loaded.config.sections[0].content[0].text == "Total 1"
