"""IDE $schema support on root configs without weakening extra='forbid', plus atomic schema export."""

from __future__ import annotations

import json

import pytest

from docgen.application import load_targets
from docgen.charts import validate_charts
from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.schema import schema


def _write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_root_configs_accept_dollar_schema_end_to_end(tmp_path, capsys):
    _write(
        tmp_path / "doc-style.json",
        {
            "$schema": "./schemas/document_style.schema.json",
            "kind": "document_style",
            "styles": {"body": {"font_size_pt": 12}},
        },
    )
    _write(
        tmp_path / "slides-style.json",
        {
            "$schema": "./schemas/presentation_style.schema.json",
            "kind": "presentation_style",
            "font_name": "Arial",
        },
    )
    _write(
        tmp_path / "rules.json",
        {
            "$schema": "./schemas/rules.schema.json",
            "headings": {"no_final_period": True},
        },
    )
    _write(
        tmp_path / "document.json",
        {
            "$schema": "./schemas/document.schema.json",
            "kind": "document",
            "style_profile": "doc-style.json",
            "rules": ["rules.json"],
            "sections": [{"type": "content", "title": "Intro", "content": [{"type": "paragraph", "text": "Hi"}]}],
        },
    )
    _write(
        tmp_path / "presentation.json",
        {
            "$schema": "./schemas/presentation.schema.json",
            "kind": "presentation",
            "style_profile": "slides-style.json",
            "title": "Deck",
            "slides": [{"type": "title"}],
        },
    )
    _write(
        tmp_path / "project.json",
        {
            "$schema": "./schemas/project.schema.json",
            "kind": "project",
            "document": "document.json",
            "presentation": "presentation.json",
        },
    )
    _write(
        tmp_path / "charts.json",
        {
            "$schema": "./schemas/charts.schema.json",
            "kind": "charts",
            "resources": {"figures": [{"type": "bar", "id": "b", "labels": ["A"], "values": [1]}]},
        },
    )

    targets = load_targets(tmp_path / "project.json")
    assert [t.config.kind for t in targets] == ["document", "presentation"]
    assert targets[0].config.schema_uri == "./schemas/document.schema.json"
    assert targets[0].config.style_profile.schema_uri == "./schemas/document_style.schema.json"
    assert targets[0].config.rules[0].schema_uri == "./schemas/rules.schema.json"
    assert "$schema" not in targets[0].style_sources

    validate_charts(tmp_path / "charts.json")

    assert main(["validate", str(tmp_path / "project.json")]) == 0
    assert main(["validate", str(tmp_path / "charts.json")]) == 0
    capsys.readouterr()
    assert main(["inspect", str(tmp_path / "document.json"), "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)["document"]
    assert inspected["config"]["$schema"] == "./schemas/document.schema.json"


@pytest.mark.parametrize(
    "payload",
    [
        {"$other": "nope", "kind": "document", "sections": [{"type": "content", "content": []}]},
        {"$schema": 123, "kind": "document", "sections": [{"type": "content", "content": []}]},
        {
            "kind": "document",
            "sections": [{"$schema": "nested", "type": "content", "content": []}],
        },
        {
            "kind": "document",
            "sections": [{"type": "content", "content": [{"$schema": "nested", "type": "paragraph", "text": "x"}]}],
        },
        {
            "kind": "document",
            "style_profile": {"kind": "document_style", "$bogus": "x"},
            "sections": [{"type": "content", "content": []}],
        },
        {
            "kind": "document",
            "rules": [{"$bogus": "x"}],
            "sections": [{"type": "content", "content": []}],
        },
        {"$bogus": "x", "kind": "presentation", "title": "T", "slides": [{"type": "title"}]},
    ],
)
def test_dollar_schema_never_weakens_extra_forbid(tmp_path, payload):
    path = _write(tmp_path / "config.json", payload)
    with pytest.raises(ConfigLoadError):
        load_project(path)


def test_workspace_and_charts_still_forbid_unknown_keys(tmp_path):
    ws = _write(tmp_path / "project.json", {"$bogus": "x", "kind": "project", "document": "document.json"})
    with pytest.raises(ConfigLoadError):
        load_targets(ws)

    ch = _write(
        tmp_path / "charts.json",
        {"$bogus": "x", "kind": "charts", "resources": {"figures": [{"type": "bar", "id": "a", "labels": ["A"], "values": [1]}]}},
    )
    with pytest.raises(ValueError):
        validate_charts(ch)


@pytest.mark.parametrize(
    "kind",
    ["document", "presentation", "project", "charts", "document_style", "presentation_style", "rules"],
)
def test_schema_includes_dollar_schema_and_exports_atomically(tmp_path, capsys, kind):
    generated = schema(kind)
    assert "$schema" in generated["properties"]

    target = tmp_path / "schemas" / f"{kind}.schema.json"
    assert main(["schema", kind, "-o", str(target)]) == 0
    stdout = capsys.readouterr().out.strip()
    assert stdout == str(target.resolve())
    loaded = json.loads(target.read_text(encoding="utf-8"))
    assert loaded == generated


def test_schema_output_rejects_directory(tmp_path, capsys):
    assert main(["schema", "document", "--output", str(tmp_path)]) == 1
    assert "file" in capsys.readouterr().err
