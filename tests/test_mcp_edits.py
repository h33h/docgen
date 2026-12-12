"""MCP writes are scoped to validated, source-level collections."""

import asyncio
import json

import pytest

from docgen.interfaces.automation import create_server
from docgen.project.starters import init_project

pytest.importorskip("mcp.server.mcpserver")
import mcp


def test_mcp_edit_graph_and_reject_stale_indexes(tmp_path):
    init_project(tmp_path / "paper")
    init_project(tmp_path / "deck", kind="presentation")

    async def exercise():
        async with mcp.Client(create_server(tmp_path)) as client:

            async def tool(name, path="paper", **options):
                result = await client.call_tool(name, {"path": path, **options})
                assert not result.is_error, result.content
                return result.structured_content

            sections = await tool("read_collection", collection="sections")
            section = {"type": "content", "title": "Notes", "content": []}
            await tool("add_section", section=section, revision=sections["revision"])
            chart = {"type": "bar", "id": "test", "labels": ["A"], "values": [2]}
            await tool("add_chart", chart=chart)
            await tool("add_block", section=1, block={"type": "figure", "ref": "test"})
            await tool("add_block", section=1, block={"type": "paragraph", "text": "Draft"})
            await tool("update_block", section=1, index=1, changes={"text": "Final"})
            await tool(
                "edit_collection", collection="blocks", parent=1, operation="move", index=1, destination=0
            )
            blocks = await tool("read_collection", collection="blocks", parent=1)
            assert blocks["items"] == [
                {"type": "paragraph", "text": "Final"},
                {"type": "figure", "ref": "test"},
            ]
            stale = await client.call_tool(
                "edit_collection",
                {
                    "path": "paper",
                    "collection": "sections",
                    "operation": "remove",
                    "index": 1,
                    "revision": sections["revision"],
                },
            )
            assert stale.is_error
            assert len((await tool("read_collection", collection="sections"))["items"]) == 2
            await tool("add_slide", path="deck", slide={"type": "thanks", "title": "Thanks"})
            assert (
                json.loads((tmp_path / "deck/presentation.json").read_text())["slides"][-1]["title"]
                == "Thanks"
            )

    asyncio.run(exercise())


def test_mcp_refuses_write_to_escape_or_invalid_collection(tmp_path):
    root = tmp_path / "root"
    source = init_project(root)
    outside = init_project(tmp_path / "outside")
    original, external = source.read_bytes(), outside.read_bytes()
    (root / "link").symlink_to(outside)

    async def exercise():
        async with mcp.Client(create_server(root)) as client:
            for name in ("../outside", str(outside), "link", "."):
                result = await client.call_tool(
                    "add_section",
                    {
                        "path": name,
                        "section": {"type": "content", "content_file": "../outside/document.json"},
                    },
                )
                assert result.is_error
            result = await client.call_tool(
                "add_block",
                {
                    "path": ".",
                    "section": 0,
                    "block": {"type": "figure", "ref": "unknown"},
                },
            )
            assert result.is_error and "unknown" in result.content[0].text
            assert source.read_bytes() == original and outside.read_bytes() == external

    asyncio.run(exercise())
