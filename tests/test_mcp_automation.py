"""Round-trip tool tests use the MCP protocol over an in-memory connection."""

import asyncio
import json

import pytest
from docx import Document
from pptx import Presentation

pytest.importorskip("mcp.server.mcpserver")
import mcp


def test_mcp_create_inspect_check_and_build(tmp_path):
    from docgen.interfaces.automation import create_server

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert {
                "build_project",
                "create_project",
                "get_schema",
                "build_document",
                "build_presentation",
                "validate_project",
                "check_document",
            } <= tools

            async def tool(name, **kwargs):
                response = await client.call_tool(name, kwargs)
                assert not response.is_error, response.content
                return response.structured_content

            assert "document" in (await tool("list_templates"))["templates"]
            assert "sections" in (await tool("get_schema", kind="document"))["properties"]
            assert "resources" in (await tool("get_schema", kind="charts"))["properties"]
            for folder, kind in (("paper", "document"), ("talk", "presentation")):
                args = {"path": folder}
                created = await tool("create_project", kind=kind, **args)
                assert created["source"] == f"{folder}/{kind}.json"
                view = await tool("read_project", **args)
                assert view["projects"][0]["kind"] == kind
                assert (await tool("validate_project", **args))["valid"]
                assert isinstance((await tool("check_document", **args))["issues"], list)
                assert not list((tmp_path / folder).glob("*.???x"))
                built = await tool(f"build_{kind}", **args)
                assert built["outputs"][0].startswith(f"{folder}/")
            assert Document(tmp_path / "paper/document.docx").paragraphs
            assert len(Presentation(tmp_path / "talk/presentation.pptx").slides) > 0
            (tmp_path / "project.json").write_text(
                json.dumps(
                    {
                        "kind": "project",
                        "document": "paper/document.json",
                        "presentation": "talk/presentation.json",
                    }
                )
            )
            assert (await tool("build_project"))["outputs"] == [
                "paper/document.docx",
                "talk/presentation.pptx",
            ]

    asyncio.run(exercise())


def test_mcp_rejects_escape_and_preserves_existing_outputs(tmp_path):
    from docgen.interfaces.automation import create_server

    root = tmp_path / "safe"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    (root / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [{"type": "content", "content": []}],
                "output": "link/file.docx",
            }
        )
    )
    original = outside / "file.docx"
    original.write_bytes(b"keep")

    async def exercise():
        async with mcp.Client(create_server(root)) as client:
            for path in ("../outside/dir", "link/new", str(outside / "new"), "."):
                assert (await client.call_tool("create_project", {"path": path})).is_error
            assert (await client.call_tool("read_project", {"path": "../outside"})).is_error
            failed = await client.call_tool("build_project", {"path": "document.json"})
            assert failed.is_error and "outside project root" in failed.content[0].text
            result = (await client.call_tool("validate_project", {"path": "."})).structured_content
            assert not result["valid"]
            assert "outside project root" in result["error"]
            assert (
                await client.call_tool("create_project", {"path": "test", "template": "../other"})
            ).is_error
        assert original.read_bytes() == b"keep"
        assert sorted(outside.iterdir()) == [original]
        assert not (root / "test").exists()

    asyncio.run(exercise())
