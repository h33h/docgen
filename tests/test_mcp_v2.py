"""Tests for MCP 2.0: describe_component, config field edits, batch_edit, check_document, render_preview_pages."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfWriter

from docgen.interfaces.automation import create_server
from docgen.pdf import PdfRenderer
from docgen.project.starters import init_project

pytest.importorskip("mcp.server.mcpserver")
import mcp


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_mcp_describe_component_is_compact_and_accurate(tmp_path):
    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            async def tool(_tool_name, **kwargs):
                res = await client.call_tool(_tool_name, kwargs)
                assert not res.is_error, res.content
                return res.structured_content

            full_doc = await tool("get_schema", kind="document")
            table_block = await tool("describe_component", category="block", name="table")
            assert "ref" in table_block["required"]
            assert len(json.dumps(table_block)) < len(json.dumps(full_doc)) // 3
            assert "FormulaBlock" not in table_block.get("$defs", {})

            divider = await tool("describe_component", category="slide", name="section_divider")
            assert "title" in divider["required"]

            formula_comp = await tool("describe_component", category="component", name="formula")
            assert "expression" in formula_comp["required"]

            bar = await tool("describe_component", category="chart", name="bar")
            assert "values" in bar["required"]

            bad = await client.call_tool("describe_component", {"category": "block", "name": "nonexistent"})
            assert bad.is_error

    asyncio.run(exercise())


def test_mcp_read_and_edit_config_fields_inline_nested_and_external(tmp_path):
    init_project(tmp_path / "proj", template="research")
    # Add an external rules file and external footnotes file to test all 7 fields
    _write(tmp_path / "proj/rules.json", {"minimum_font_pt": 10})
    _write(tmp_path / "proj/footnotes.json", {"n1": "Initial footnote"})
    doc_path = tmp_path / "proj/document.json"
    doc_raw = json.loads(doc_path.read_text(encoding="utf-8"))
    doc_raw["rules"] = ["rules.json"]
    doc_raw["footnotes"] = "footnotes.json"
    _write(doc_path, doc_raw)

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            async def tool(_tool_name, **kwargs):
                res = await client.call_tool(_tool_name, kwargs)
                assert not res.is_error, res.content
                return res.structured_content

            # 1. variables (external variables.json) + nested key_path
            var_read = await tool("read_config_field", path="proj", target="document", field="variables", key_path="author.name")
            assert var_read["source"] == "proj/variables.json"
            assert isinstance(var_read["value"], str)
            await tool(
                "edit_config_field",
                path="proj",
                target="document",
                field="variables",
                key_path="author.name",
                operation="set",
                value="Новое Имя",
                revision=var_read["revision"],
            )
            assert json.loads((tmp_path / "proj/variables.json").read_text(encoding="utf-8"))["author"]["name"] == "Новое Имя"

            # Stale revision must be rejected
            stale = await client.call_tool(
                "edit_config_field",
                {
                    "path": "proj",
                    "target": "document",
                    "field": "variables",
                    "key_path": "author.name",
                    "operation": "set",
                    "value": "Overwrite",
                    "revision": var_read["revision"],
                },
            )
            assert stale.is_error

            # 2. style_profile (external styles/document.json) nested path
            style_read = await tool(
                "read_config_field",
                path="proj",
                target="document",
                field="style_profile",
                key_path="styles.body.font_size_pt",
            )
            assert style_read["source"] == "proj/styles/document.json"
            await tool(
                "edit_config_field",
                path="proj",
                target="document",
                field="style_profile",
                key_path="styles.body.font_size_pt",
                operation="set",
                value=12,
                revision=style_read["revision"],
            )
            assert (
                json.loads((tmp_path / "proj/styles/document.json").read_text(encoding="utf-8"))["styles"]["body"][
                    "font_size_pt"
                ]
                == 12
            )

            # 3. rules (external rules.json addressed via index 0)
            rule_read = await tool(
                "read_config_field",
                path="proj",
                target="document",
                field="rules",
                key_path="0.minimum_font_pt",
            )
            assert rule_read["source"] == "proj/rules.json"
            assert rule_read["value"] == 10
            await tool(
                "edit_config_field",
                path="proj",
                target="document",
                field="rules",
                key_path="0.minimum_font_pt",
                operation="set",
                value=11,
                revision=rule_read["revision"],
            )
            assert json.loads((tmp_path / "proj/rules.json").read_text(encoding="utf-8"))["minimum_font_pt"] == 11

            # 4. footnotes (external footnotes.json) + merge & delete
            fn_read = await tool("read_config_field", path="proj", target="document", field="footnotes")
            assert fn_read["value"]["n1"] == "Initial footnote"
            await tool(
                "edit_config_field",
                path="proj",
                target="document",
                field="footnotes",
                operation="merge",
                value={"n2": "Second footnote"},
                revision=fn_read["revision"],
            )
            fn_after = await tool("read_config_field", path="proj", target="document", field="footnotes")
            assert set(fn_after["value"]) == {"n1", "n2"}
            await tool(
                "edit_config_field",
                path="proj",
                target="document",
                field="footnotes",
                key_path="n2",
                operation="delete",
                revision=fn_after["revision"],
            )
            assert set(json.loads((tmp_path / "proj/footnotes.json").read_text(encoding="utf-8"))) == {"n1"}

            # 5. datasets, metrics, units
            ds_read = await tool("read_config_field", path="proj", target="document", field="datasets")
            assert "times" in ds_read["value"]
            m_read = await tool("read_config_field", path="proj", target="document", field="metrics")
            assert m_read["source"] == "proj/resources/metrics.json"
            u_read = await tool("read_config_field", path="proj", target="document", field="units")
            assert "times.before" in u_read["value"]

    asyncio.run(exercise())


def test_mcp_batch_edit_is_transactional_across_multiple_files(tmp_path):
    init_project(tmp_path / "proj", template="research")
    objects_path = tmp_path / "proj/resources/objects.json"
    slides_path = tmp_path / "proj/content/slides.json"
    vars_path = tmp_path / "proj/variables.json"

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            async def tool(_tool_name, **kwargs):
                res = await client.call_tool(_tool_name, kwargs)
                assert not res.is_error, res.content
                return res.structured_content

            charts = await tool("read_collection", path="proj", collection="charts", target="document")
            slides = await tool("read_collection", path="proj", collection="slides", target="presentation")
            variables = await tool("read_config_field", path="proj", target="document", field="variables")

            # Transactional batch: slide references chart BEFORE chart op appears, plus variable update!
            res = await tool(
                "batch_edit",
                path="proj",
                revisions={
                    charts["source"]: charts["revision"],
                    slides["source"]: slides["revision"],
                    variables["source"]: variables["revision"],
                },
                operations=[
                    {
                        "collection": "slides",
                        "target": "presentation",
                        "operation": "add",
                        "item": {"type": "figure", "ref": "batch_chart", "title": "{{batch_title}}"},
                    },
                    {
                        "collection": "charts",
                        "target": "document",
                        "operation": "add",
                        "item": {
                            "id": "batch_chart",
                            "type": "bar",
                            "labels": ["X", "Y"],
                            "values": [10, 20],
                        },
                    },
                    {
                        "field": "variables",
                        "target": "document",
                        "operation": "merge",
                        "value": {"batch_title": "Batch Result"},
                    },
                ],
            )
            assert len(res["files"]) == 3
            assert any(f["id"] == "batch_chart" for f in json.loads(objects_path.read_text())["figures"])
            assert json.loads(slides_path.read_text())[-1]["ref"] == "batch_chart"
            assert json.loads(vars_path.read_text())["batch_title"] == "Batch Result"

            # Failing batch must roll back ALL files (nothing modified)
            before_objects = objects_path.read_bytes()
            before_slides = slides_path.read_bytes()
            failed = await client.call_tool(
                "batch_edit",
                {
                    "path": "proj",
                    "operations": [
                        {
                            "collection": "charts",
                            "target": "document",
                            "operation": "add",
                            "item": {"id": "orphan_chart", "type": "bar", "labels": ["A"], "values": [1]},
                        },
                        {
                            "collection": "slides",
                            "target": "presentation",
                            "operation": "add",
                            "item": {"type": "figure", "ref": "does_not_exist"},
                        },
                    ],
                },
            )
            assert failed.is_error
            assert objects_path.read_bytes() == before_objects
            assert slides_path.read_bytes() == before_slides

            # Stale revision in batch must fail without touching disk
            stale = await client.call_tool(
                "batch_edit",
                {
                    "path": "proj",
                    "revisions": {charts["source"]: charts["revision"]},
                    "operations": [
                        {
                            "field": "variables",
                            "target": "document",
                            "operation": "merge",
                            "value": {"batch_title": "Should not write"},
                        }
                    ],
                },
            )
            assert stale.is_error
            assert json.loads(vars_path.read_text())["batch_title"] == "Batch Result"

    asyncio.run(exercise())


class _FakePdfRenderer(PdfRenderer):
    label = "FakePDF"

    def __init__(self, page_count: int = 3, texts: list[str] | None = None):
        self.page_count = page_count
        self.texts = texts

    def convert(self, source: Path, target: Path) -> list[str]:
        writer = PdfWriter()
        for _ in range(self.page_count):
            writer.add_blank_page(width=300, height=400)
        writer.write(target)
        return self.texts or [f"Page {i}" for i in range(1, self.page_count + 1)]


def test_mcp_check_document_options_and_render_preview_pages(tmp_path, monkeypatch):
    _write(
        tmp_path / "proj/document.json",
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "title": "Введение",
                    "content": [{"type": "paragraph", "text": 'См. рис. 1 и "кавычки" — 10 м.'}],
                }
            ],
        },
    )
    fake_pdf = _FakePdfRenderer(page_count=3, texts=["Введение\nСм. рис. 1", "", "Page 3"])
    monkeypatch.setattr("docgen.checks.layout.resolve", lambda ext, engine=None: fake_pdf)
    monkeypatch.setattr("docgen.pdf.resolve", lambda ext, engine=None: fake_pdf)

    def fake_rasterize(pdf_path: Path, page_numbers: list[int], dest_dir: Path, dpi: int = 150) -> list[Path]:
        written = []
        for num in page_numbers:
            out = dest_dir / f"page-{num:03d}.png"
            Image.new("RGB", (300, 400), color=(255, 255, 255)).save(out)
            written.append(out)
        return written

    monkeypatch.setattr("docgen.interfaces.automation._rasterize_pdf", fake_rasterize)

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            async def tool(_tool_name, **kwargs):
                res = await client.call_tool(_tool_name, kwargs)
                assert not res.is_error, res.content
                return res.structured_content

            # check_document with typography=True and layout=True
            checked = await tool("check_document", path="proj", layout=True, typography=True)
            codes = {i["code"] for i in checked["issues"]}
            assert "spacing" in codes
            assert "empty_page" in codes

            # render_preview_pages into temp dir (default)
            rendered = await tool("render_preview_pages", path="proj", target="document", pages=[1, 3])
            assert rendered["total_pages"] == 3
            assert rendered["rendered_pages"] == [1, 3]
            assert rendered["truncated"] is False
            assert len(rendered["pages"]) == 2
            for entry in rendered["pages"]:
                png = Path(entry["path"])
                assert png.is_file() and png.read_bytes().startswith(b"\x89PNG")
                assert entry["width"] == 300 and entry["height"] == 400

            # render_preview_pages into workspace-relative output_dir inside --root
            in_root = await tool(
                "render_preview_pages",
                path="proj",
                target="document",
                pages=[2],
                output_dir="proj/previews",
            )
            assert in_root["pages"][0]["path"] == "proj/previews/page-002.png"
            assert (tmp_path / "proj/previews/page-002.png").is_file()

            # Does NOT touch configured output document.docx
            assert not (tmp_path / "proj/document.docx").exists()

            # Rejects escaping --root via output_dir or path
            for bad_dir in ("../outside", "/tmp/evil"):
                res = await client.call_tool(
                    "render_preview_pages",
                    {"path": "proj", "target": "document", "output_dir": bad_dir},
                )
                assert res.is_error

            # Enforces page limit (> 20 pages)
            too_many = await client.call_tool(
                "render_preview_pages",
                {"path": "proj", "target": "document", "pages": list(range(1, 25))},
            )
            assert too_many.is_error

            # Rejects out-of-range page
            oob = await client.call_tool(
                "render_preview_pages",
                {"path": "proj", "target": "document", "pages": [99]},
            )
            assert oob.is_error

    asyncio.run(exercise())


def test_mcp_render_preview_pages_truncates_large_pdf_and_real_rasterizer(tmp_path, monkeypatch):
    import sys

    _write(
        tmp_path / "proj/document.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "Long doc"}]}],
        },
    )
    large_pdf = _FakePdfRenderer(page_count=25)
    monkeypatch.setattr("docgen.pdf.resolve", lambda ext, engine=None: large_pdf)

    def fake_rasterize(pdf_path: Path, page_numbers: list[int], dest_dir: Path, dpi: int = 150) -> list[Path]:
        written = []
        for num in page_numbers:
            out = dest_dir / f"page-{num:03d}.png"
            Image.new("RGB", (100, 120), color=(255, 255, 255)).save(out)
            written.append(out)
        return written

    monkeypatch.setattr("docgen.interfaces.automation._rasterize_pdf", fake_rasterize)

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            res = await client.call_tool("render_preview_pages", {"path": "proj", "target": "document"})
            assert not res.is_error, res.content
            data = res.structured_content
            assert data["total_pages"] == 25
            assert len(data["rendered_pages"]) == 20
            assert data["truncated"] is True

    asyncio.run(exercise())

    if sys.platform == "darwin":
        from docgen.pdf.rasterize import rasterize_pdf

        pdf_file = tmp_path / "sample.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=300)
        writer.add_blank_page(width=200, height=300)
        writer.write(pdf_file)
        out_dir = tmp_path / "real_pngs"
        pngs = rasterize_pdf(pdf_file, [1, 2], out_dir)
        assert len(pngs) == 2
        for p in pngs:
            assert p.is_file() and p.read_bytes().startswith(b"\x89PNG")

