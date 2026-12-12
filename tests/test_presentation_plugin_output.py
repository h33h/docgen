"""One plugin slide maps to one editable PowerPoint slide and its own notes."""

import json
import os
import subprocess
import sys
from pathlib import Path

from pptx import Presentation


def _build(tmp_path, count):
    package = tmp_path / "deck_tools-1.dist-info"
    package.mkdir()
    (package / "METADATA").write_text("Metadata-Version: 2.1\nName: deck-tools\nVersion: 1\n")
    (package / "entry_points.txt").write_text("[docgen.slides]\nstatus = deck_tools:status\n")
    (tmp_path / "deck_tools.py").write_text("""
from typing import Literal
from docgen.sdk import Component

def status(base):
    class Status(base):
        type: Literal["status"]
        count: int

    def render(model, ctx):
        for i in range(model.count):
            ctx.factory.add_text_slide("Status", str(i))

    return Component(Status, render)
""")
    (tmp_path / "presentation.json").write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Plugin deck",
                "slides": [
                    {"type": "title"},
                    {"type": "status", "count": count, "notes": "Read notes", "duration_seconds": 5},
                ],
            }
        )
    )
    return subprocess.run(
        [sys.executable, "-m", "docgen", "build", "--json"],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        env={
            **os.environ,
            "DOCGEN_PLUGINS": "deck-tools",
            "PYTHONPATH": os.pathsep.join((str(tmp_path), str(Path.cwd()))),
        },
    )


def test_plugin_returning_none_still_gets_notes_and_timing(tmp_path):
    result = _build(tmp_path, 1)
    assert result.returncode == 0, result.stderr
    cover, status = Presentation(tmp_path / "presentation.pptx").slides
    assert not cover.has_notes_slide
    assert status.notes_slide.notes_text_frame.text == "Read notes"
    assert status.element.xpath("p:transition")[0].get("advTm") == "5000"


def test_invalid_plugin_output_fails_cleanly_and_preserves_existing_deck(tmp_path):
    for count in (0, 2):
        root = tmp_path / str(count)
        root.mkdir()
        target = root / "presentation.pptx"
        target.write_bytes(b"old")
        result = _build(root, count)
        assert result.returncode == 1 and not result.stderr
        assert "status" in json.loads(result.stdout)["errors"][0]["message"]
        assert target.read_bytes() == b"old"
