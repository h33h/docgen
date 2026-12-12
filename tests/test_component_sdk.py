"""Install metadata fixtures in isolated processes, as in a fresh CLI invocation."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation

PLUGIN = """
from typing import Literal
from pydantic import Field, FiniteFloat
from docgen.sdk import Component

def alert(base):
    class Alert(base):
        type: Literal["alert"]
        text: str
        items: list[int] = [1,2]
    def validate(node, config):
        if not node.text.strip():
            raise ValueError("empty alert")
    def render(node, context):
        context.doc.add_paragraph("Alert " + node.text)
    return Component(Alert, render, preview=lambda node: node.text, validate=validate)

def notice(base):
    class Notice(base):
        type: Literal["notice"]
        message: str
        content: str = "sample"
    return Component(Notice, lambda node, ctx: ctx.doc.add_paragraph(node.message),
                     preview=lambda node: node.message)

def status(base):
    class Status(base):
        type: Literal["status"]
        value: str
    return Component(Status, lambda node, ctx: ctx.factory.add_text_slide("Status", node.value),
                     preview=lambda node: node.value)

def dots(base):
    class Dots(base):
        type: Literal["dots"]
        points: list[FiniteFloat] = Field(min_length=1)
    return Component(Dots, lambda node, axes: axes.plot(node.points, "o"))
"""


@pytest.fixture
def example(tmp_path):
    dist = tmp_path / "test_widgets-1.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: test-widgets\nVersion: 1\n")
    (dist / "entry_points.txt").write_text(
        "[docgen.blocks]\nalert = widgets:alert\n[docgen.sections]\nnotice = widgets:notice\n"
        "[docgen.slides]\nstatus = widgets:status\n[docgen.charts]\ndots = widgets:dots\n"
    )
    (tmp_path / "widgets.py").write_text(PLUGIN)

    def write(name, obj):
        (tmp_path / name).write_text(json.dumps(obj))

    write(
        "project.json", {"kind": "project", "document": "document.json", "presentation": "presentation.json"}
    )
    write(
        "document.json",
        {
            "kind": "document",
            "sections": [
                {"type": "notice", "message": "Hello"},
                {"type": "content", "content_file": "body.json"},
            ],
            "resources": {"figures": [{"type": "dots", "id": "data", "points": [3, 2, 1]}]},
        },
    )
    write("body.json", [{"type": "alert", "text": "<Test>"}, {"type": "figure", "ref": "data"}])
    write(
        "presentation.json",
        {
            "kind": "presentation",
            "title": "Test",
            "source_document": "document.json",
            "slides": [{"type": "status", "value": "<Value>"}, {"type": "figure", "ref": "data"}],
        },
    )

    def cli(*args, enabled=True):
        return subprocess.run(
            [sys.executable, "-m", "docgen", *args],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            check=False,
            env=dict(
                os.environ,
                PYTHONPATH=os.pathsep.join([str(tmp_path), str(Path.cwd())]),
                DOCGEN_PLUGINS="test-widgets" if enabled else "",
            ),
        )

    return cli


def test_installed_components_validate_render_preview_and_export(example, tmp_path):
    assert example("validate", enabled=False).returncode == 1
    result = example("build", "--html", "--report", "--charts")
    assert result.returncode == 0, result.stderr
    doc = Document(tmp_path / "document.docx")
    assert [p.text for p in doc.paragraphs][:2] == ["Hello", "Alert <Test>"]
    assert doc.inline_shapes and (tmp_path / "charts/chart-001.png").stat().st_size
    prs = Presentation(tmp_path / "presentation.pptx")
    assert len(prs.slides) == 2 and prs.slides[0].shapes[1].text == "<Value>"
    assert "&lt;Value&gt;" in (tmp_path / "presentation.html").read_text()
    assert "&lt;Test&gt;" in (tmp_path / "document.html").read_text()
    assert "Hello" in (tmp_path / "document.html").read_text()
    assert "dots" in example("charts", "list").stdout
    assert "Alert" in json.loads(example("schema", "document").stdout)["$defs"]
    assert "value" in json.loads(example("describe", "slide", "status").stdout)["required"]


def test_plugin_validator_and_unknown_properties_fail_before_writes(example, tmp_path):
    for obj, message in [({"text": ""}, "empty alert"), ({"text": "OK", "typo": 1}, "typo")]:
        (tmp_path / "body.json").write_text(json.dumps([{"type": "alert", **obj}]))
        result = example("build", "--json")
        assert result.returncode == 1 and message in json.loads(result.stdout)["errors"][0]["message"]
        assert not list(tmp_path.glob("*.docx"))


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("[docgen.blocks]\nparagraph = widgets:alert", "duplicate"),
        ("[docgen.blocks]\nother = widgets:alert", "Literal"),
        ("[docgen.blocks]\nalert = widgets:bad_version", "version"),
    ],
)
def test_bad_entrypoint_has_clean_diagnostic(example, tmp_path, payload, message):
    (tmp_path / "test_widgets-1.dist-info/entry_points.txt").write_text(payload)
    with (tmp_path / "widgets.py").open("a") as f:
        f.write("\ndef bad_version(base):\n    return Component(base, str, api_version=2)\n")
    result = example("validate", "--json")
    assert result.returncode == 1 and not result.stderr
    assert message in json.loads(result.stdout)["errors"][0]["message"]


def test_template_name_cannot_shadow_builtin(example, tmp_path):
    with (tmp_path / "test_widgets-1.dist-info/entry_points.txt").open("a") as f:
        f.write("[docgen.templates]\ndocument = widgets:starter\n")
    with (tmp_path / "widgets.py").open("a") as f:
        f.write("\ndef starter():\n    from pathlib import Path\n    return Path(__file__).parent\n")
    result = example("templates", "list")
    assert result.returncode == 1 and "duplicate" in result.stderr


def test_listing_only_reads_distribution_metadata(example, tmp_path):
    (tmp_path / "widgets.py").write_text("raise RuntimeError('plugin executed')")
    result = example("plugins", "list")
    assert result.returncode == 0, result.stderr
    assert {plugin["name"] for plugin in json.loads(result.stdout)} == {"notice", "status", "alert", "dots"}


def test_redirected_help_works_with_a_broken_plugin(example, tmp_path):
    (tmp_path / "widgets.py").write_text("raise RuntimeError('plugin executed')")
    result = example()
    assert result.returncode == 0, result.stderr
    assert result.stdout == example("--help").stdout
