"""Multi-target workspace manifest (thesis + slides + handout + abstract)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pydantic import ValidationError

from docgen.cli import main
from docgen.config.project import Workspace


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _make_kit(root: Path, *, independent_abstract: bool = False) -> Path:
    _write(root / "variables.json", {"title": "Adaptive Pipeline", "author": "A. Author"})
    _write(
        root / "thesis.json",
        {
            "kind": "document",
            "output": "output/thesis.docx",
            "variables": "variables.json",
            "datasets": {
                "bench": {"columns": ["method", "latency"], "rows": [["base", 100], ["new", 40]]},
            },
            "units": {"bench.latency": "мс"},
            "metrics": {
                "best_latency": {"operation": "min", "source": "bench.latency"},
                "worst_latency": {"operation": "max", "source": "bench.latency"},
            },
            "resources": {
                "tables": [
                    {
                        "id": "results",
                        "headers": ["Method", "Latency"],
                        "rows": [["base", "100"], ["new", "40"]],
                        "caption": "Benchmark",
                    }
                ],
                "figures": [
                    {
                        "id": "latency_chart",
                        "type": "bar",
                        "labels": ["base", "new"],
                        "values": [100, 40],
                        "caption": "Latency comparison",
                    }
                ],
            },
            "references": [{"id": "smith", "text": "Smith J. Pipelines. 2025."}],
            "sections": [
                {
                    "type": "content",
                    "id": "intro",
                    "title": "Introduction",
                    "content": [
                        {
                            "type": "paragraph",
                            "id": "summary",
                            "text": "{{title}} achieved {{metric:best_latency}} ms {{cite:smith}}.",
                        },
                        {"type": "table", "ref": "results"},
                        {"type": "figure", "ref": "latency_chart"},
                    ],
                },
                {"type": "bibliography", "title": "References"},
            ],
        },
    )
    _write(
        root / "slides.json",
        {
            "kind": "presentation",
            "output": "output/slides.pptx",
            "source_document": "thesis.json",
            "title": "{{title}}",
            "author": "{{author}}",
            "slides": [
                {"type": "title"},
                {"type": "linked", "source": "summary"},
                {"type": "figure", "ref": "latency_chart", "title": "Results"},
            ],
        },
    )
    _write(
        root / "handout.json",
        {
            "kind": "document",
            "output": "output/handout.docx",
            "source_document": "thesis.json",
            "metrics": {
                "saved_ms": {
                    "operation": "subtract",
                    "source": "worst_latency",
                    "other": "best_latency",
                }
            },
            "resources": {
                "tables": [
                    {
                        "id": "handout_extra",
                        "headers": ["Item", "Value"],
                        "rows": [["Saved", "{{metric:saved_ms}}"]],
                    }
                ]
            },
            "sections": [
                {
                    "type": "content",
                    "title": "Handout",
                    "content": [
                        {
                            "type": "paragraph",
                            "text": "Handout for {{title}} by {{author}}: saved {{metric:saved_ms}} ms {{cite:smith}}.",
                        },
                        {"type": "figure", "ref": "latency_chart"},
                        {"type": "table", "ref": "handout_extra"},
                    ],
                }
            ],
        },
    )
    if independent_abstract:
        _write(
            root / "abstract.json",
            {
                "kind": "document",
                "output": "output/abstract.docx",
                "variables": "variables.json",
                "sections": [
                    {
                        "type": "content",
                        "title": "Abstract",
                        "content": [{"type": "paragraph", "text": "Standalone abstract for {{title}}."}],
                    }
                ],
            },
        )
    else:
        _write(
            root / "abstract.json",
            {
                "kind": "document",
                "output": "output/abstract.docx",
                "source_document": "thesis.json",
                "sections": [
                    {
                        "type": "content",
                        "title": "Abstract",
                        "content": [
                            {"type": "paragraph", "text": "Abstract: {{metric:best_latency}} ms for {{title}}."}
                        ],
                    }
                ],
            },
        )
    return _write(
        root / "project.json",
        {
            "kind": "project",
            "targets": {
                "thesis": "thesis.json",
                "slides": "slides.json",
                "handout": "handout.json",
                "abstract": "abstract.json",
            },
        },
    )


def test_workspace_model_targets_validation():
    ws = Workspace.model_validate(
        {
            "kind": "project",
            "targets": {"thesis": "thesis.json", "slides": "slides.json", "handout": "handout.json"},
        }
    )
    assert list(ws.target_entries()) == ["thesis", "slides", "handout"]

    with pytest.raises(ValidationError, match="empty"):
        Workspace.model_validate({"kind": "project", "targets": {}})

    with pytest.raises(ValidationError, match="reserved"):
        Workspace.model_validate({"kind": "project", "targets": {"all": "a.json"}})

    with pytest.raises(ValidationError, match="not both"):
        Workspace.model_validate({"kind": "project", "document": "a.json", "targets": {"thesis": "a.json"}})

    with pytest.raises(ValidationError):
        Workspace.model_validate({"kind": "project", "targets": {"bad/name": "a.json"}})


def test_multi_target_build_only_and_inspect(tmp_path, capsys):
    manifest = _make_kit(tmp_path)

    assert main(["validate", str(manifest)]) == 0
    capsys.readouterr()

    assert main(["build", str(manifest), "--only", "handout"]) == 0
    assert (tmp_path / "output/handout.docx").is_file()
    assert not (tmp_path / "output/thesis.docx").exists()
    assert not (tmp_path / "output/slides.pptx").exists()
    handout_text = "\n".join(p.text for p in Document(tmp_path / "output/handout.docx").paragraphs)
    assert "Adaptive Pipeline" in handout_text and "saved 60 ms [1]" in handout_text

    assert main(["build", str(manifest), "--only", "presentation"]) == 0
    assert (tmp_path / "output/slides.pptx").is_file()
    assert len(Presentation(tmp_path / "output/slides.pptx").slides) == 3

    assert main(["build", str(manifest), "--only", "document"]) == 0
    assert (tmp_path / "output/thesis.docx").is_file()
    assert (tmp_path / "output/abstract.docx").is_file()
    abstract_text = "\n".join(p.text for p in Document(tmp_path / "output/abstract.docx").paragraphs)
    assert "40 ms" in abstract_text

    capsys.readouterr()
    assert main(["inspect", str(manifest), "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert set(inspected) == {"thesis", "slides", "handout", "abstract"}
    assert inspected["handout"]["metric_units"]["saved_ms"] == "мс"

    assert main(["build", str(manifest), "--only", "missing"]) == 1


def test_multi_target_tool_restriction_and_extras(tmp_path):
    manifest = _make_kit(tmp_path)

    assert main(["build", str(manifest)], tool="document") == 0
    assert (tmp_path / "output/thesis.docx").is_file()
    assert (tmp_path / "output/handout.docx").is_file()
    assert (tmp_path / "output/abstract.docx").is_file()
    assert not (tmp_path / "output/slides.pptx").exists()

    assert main(["build", str(manifest), "--only", "slides"], tool="document") == 1
    assert main(["build", str(manifest), "--only", "handout"], tool="document") == 0
    assert main(["build", str(manifest)], tool="presentation") == 0
    assert (tmp_path / "output/slides.pptx").is_file()

    assert main(["build", str(manifest), "--html", "--report", "--charts"]) == 0
    for name in (
        "output/thesis.html",
        "output/slides.html",
        "output/handout.html",
        "output/abstract.html",
        "output/validation-report.html",
    ):
        assert (tmp_path / name).is_file()


def test_multi_target_cross_validation_errors(tmp_path, capsys):
    _write(
        tmp_path / "a.json",
        {"kind": "document", "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "A"}]}]},
    )
    _write(
        tmp_path / "b.json",
        {"kind": "document", "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "B"}]}]},
    )
    manifest = _write(
        tmp_path / "project.json",
        {"kind": "project", "targets": {"first": "a.json", "second": "b.json"}},
    )
    assert main(["validate", str(manifest)]) == 1
    assert "duplicate output" in capsys.readouterr().err.lower()

    # Duplicate config path
    _write(manifest, {"kind": "project", "targets": {"first": "a.json", "second": "a.json"}})
    assert main(["validate", str(manifest)]) == 1

    # Cycle in source_document
    _write(
        tmp_path / "a.json",
        {
            "kind": "document",
            "output": "a.docx",
            "source_document": "b.json",
            "sections": [{"type": "content", "content": []}],
        },
    )
    _write(
        tmp_path / "b.json",
        {
            "kind": "document",
            "output": "b.docx",
            "source_document": "a.json",
            "sections": [{"type": "content", "content": []}],
        },
    )
    _write(manifest, {"kind": "project", "targets": {"first": "a.json", "second": "b.json"}})
    assert main(["validate", str(manifest)]) == 1
    assert "cycle" in capsys.readouterr().err.lower()

    # Incompatible derived metric units across source_document
    _write(
        tmp_path / "a.json",
        {
            "kind": "document",
            "output": "a.docx",
            "datasets": {"d": {"columns": ["x", "y"], "rows": [[1, 2]]}},
            "units": {"d.x": "мс", "d.y": "МБ"},
            "metrics": {
                "mx": {"operation": "max", "source": "d.x"},
                "my": {"operation": "max", "source": "d.y"},
            },
            "sections": [{"type": "content", "content": []}],
        },
    )
    _write(
        tmp_path / "b.json",
        {
            "kind": "document",
            "output": "b.docx",
            "source_document": "a.json",
            "metrics": {"bad": {"operation": "add", "source": "mx", "other": "my"}},
            "sections": [{"type": "content", "content": []}],
        },
    )
    assert main(["validate", str(manifest)]) == 1
    assert "incompatible units" in capsys.readouterr().err.lower()


def test_watch_rebuilds_only_affected_targets_in_multi_target_kit(tmp_path):
    from docgen.watch import Watcher

    _make_kit(tmp_path, independent_abstract=True)
    watcher = Watcher(tmp_path)
    built = watcher.update()
    assert len(built) == 4
    assert watcher.update() == []

    # Edit handout only -> only handout rebuilds
    handout_path = tmp_path / "handout.json"
    handout_path.write_text(handout_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert [p.name for p in watcher.update()] == ["handout.docx"]

    # Edit thesis -> thesis + slides + handout rebuild, independent abstract does NOT
    thesis_path = tmp_path / "thesis.json"
    thesis_path.write_text(thesis_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    rebuilt = {p.name for p in watcher.update()}
    assert rebuilt == {"thesis.docx", "slides.pptx", "handout.docx"}

    # Edit shared variables.json -> all 4 rebuild
    vars_path = tmp_path / "variables.json"
    data = json.loads(vars_path.read_text(encoding="utf-8"))
    data["title"] = "Updated Pipeline"
    _write(vars_path, data)
    assert len(watcher.update()) == 4


def test_interfaces_workspace_and_structure_support_named_targets(tmp_path):
    from docgen.interfaces.structure import Structure
    from docgen.interfaces.workspace import Workspace as UiWorkspace

    manifest = _make_kit(tmp_path)
    ui = UiWorkspace()
    ui.open(manifest)
    assert list(ui.targets) == ["all", "thesis", "slides", "handout", "abstract"]

    structure = Structure(ui, "handout")
    assert structure.target == "handout"
    assert structure.primary == "sections"
    structure.open("blocks.0")
    structure.create()
    structure.write(json.dumps({"type": "paragraph", "text": "Extra handout line"}))

    assert "Extra handout line" in (tmp_path / "handout.json").read_text(encoding="utf-8")
    assert "Extra handout line" not in (tmp_path / "thesis.json").read_text(encoding="utf-8")

    # Breaking shared variables used by handout/slides fails save_candidate before touching disk
    edit = ui.edit("variables", "thesis")
    with pytest.raises(ValueError):
        edit.save(json.dumps({"author": "Only Author"}))
    assert "Adaptive Pipeline" in (tmp_path / "variables.json").read_text(encoding="utf-8")
