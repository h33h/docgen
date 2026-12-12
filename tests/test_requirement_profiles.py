import json
import os
import shutil

import pytest

from docgen.checks import check
from docgen.checks.layout import layout_issues
from docgen.cli import main
from docgen.config.loader import load_project


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False))
    return path


def test_section_rules_heading_hierarchy_and_first_mentions(tmp_path):
    rule = {
        "headings": {"initial_capital": True, "no_final_period": True, "hierarchy": True},
        "section_rules": {
            "chapter": {"new_page": True, "required_blocks": ["summary"], "title": True},
            "intro": {"unique": True, "uppercase_blocks": ["keywords"]},
        },
        "mentions_before": True,
        "require_figure_captions": True,
    }
    source = write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "rules": [rule],
            "numbering": {"figures": "global"},
            "resources": {"figures": [{"type": "bar", "id": "a", "labels": ["X"], "values": [1]}]},
            "sections": [
                {
                    "type": "content",
                    "role": "intro",
                    "title": "Intro",
                    "content": [{"type": "paragraph", "role": "keywords", "text": "First, two"}],
                },
                {"type": "content", "role": "intro", "content": []},
                {
                    "type": "content",
                    "role": "chapter",
                    "title": "small.",
                    "content": [
                        {"type": "heading", "text": "Next", "level": 4},
                        {"type": "figure", "ref": "a"},
                        {"type": "paragraph", "text": "See {{ref:a}}."},
                    ],
                },
            ],
        },
    )
    problems = [i for i in check(load_project(source)) if i.severity == "error"]
    assert {i.code for i in problems} == {
        "duplicate_section",
        "required_block",
        "new_page",
        "heading_case",
        "heading_period",
        "heading_level",
        "late_mention",
        "figure_caption",
        "block_case",
    }
    data = json.loads(source.read_text())
    section = data["sections"].pop()
    section.update(title="Chapter", page_break_before=True)
    section["content"][0]["level"] = 2
    section["content"][1]["caption"] = "Results"
    section["content"][1:] = reversed(section["content"][1:])
    section["content"].append({"type": "paragraph", "text": "Done", "role": "summary"})
    data["sections"] = [section]
    assert check(load_project(write(source, data))) == []


def test_text_pages_exclude_visual_objects_and_roles_but_keep_final_file(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCGEN_PDF_ENGINE", "libreoffice")
    if not (os.environ.get("DOCGEN_SOFFICE") or shutil.which("soffice")):
        pytest.skip("needs LibreOffice")
    source = write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "rules": [{"limits": [{"measure": "text_pages", "minimum": 2, "exclude_roles": ["appendix"]}]}],
            "resources": {"tables": [{"id": "long", "rows": [["row"]] * 85}]},
            "sections": [
                {
                    "type": "content",
                    "title": "Chapter",
                    "content": [
                        {"type": "paragraph", "text": "Table {{ref:long}}"},
                        {"type": "table", "ref": "long"},
                    ],
                },
                {
                    "type": "content",
                    "role": "appendix",
                    "title": "Last",
                    "page_break_before": True,
                    "content": [],
                },
            ],
            "numbering": {"tables": "global"},
        },
    )
    target = tmp_path / "document.docx"
    target.write_bytes(b"untouched")
    project = load_project(source)
    assert not [issue for issue in check(project) if issue.code.startswith("limit.")]
    issues = list(layout_issues(project, ["Chapter", "Table", "Last"]))
    assert [(issue.code, issue.severity) for issue in issues] == [("limit.text_pages", "error")]
    assert "1" in issues[0].message and target.read_bytes() == b"untouched"


def test_invalid_rules_for_targets_are_rejected(tmp_path):
    for rule in [
        {"headings": {"bad": True}},
        {"section_rules": {"chapter": {"bogus": True}}},
        {"limits": [{"measure": "words", "exclude_roles": ["a"], "minimum": 1}]},
        {"limits": [{"measure": "text_pages", "role": "a", "exclude_roles": ["a"], "maximum": 2}]},
    ]:
        source = write(
            tmp_path / "document.json",
            {"kind": "document", "rules": [rule], "sections": [{"type": "content", "content": []}]},
        )
        assert main(["validate", str(source)]) == 1
    source = write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "title": "Title",
            "slides": [{"type": "title"}],
            "rules": [{"section_rules": {"chapter": {"unique": True}}}],
        },
    )
    assert main(["validate", str(source)]) == 1


def test_unit_consistency_and_metric_units_across_views(tmp_path, capsys):
    data = {
        "kind": "document",
        "datasets": {
            "raw": {"columns": ["a", "b"], "rows": [[5, 12]]},
            "view": {"source": "raw", "sort_by": "b"},
        },
        "units": {"raw.a": "ms", "raw.b": "s"},
        "metrics": {
            "one": {"operation": "sum", "source": "raw.a"},
            "two": {"operation": "mean", "source": "view.b"},
            "delta": {"operation": "subtract", "source": "two", "other": "one"},
        },
        "sections": [{"type": "content", "content": []}],
    }
    path = write(tmp_path / "document.json", data)
    assert main(["validate", str(path)]) == 1
    assert "unit" in capsys.readouterr().err
    data["units"]["raw.b"] = "ms"
    assert main(["inspect", str(write(path, data)), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["document"]["metric_units"]["delta"] == "ms"
    data["units"]["raw.missing"] = "kg"
    assert main(["validate", str(write(path, data))]) == 1


def test_inherit_rules_cycle_and_source_attribution(tmp_path, capsys):
    write(
        tmp_path / "base.json",
        {"kind": "document_style", "styles": {"body": {"font_size_pt": 12, "bold": True}}},
    )
    write(
        tmp_path / "print.json",
        {"kind": "document_style", "extends": "base.json", "styles": {"body": {"bold": False}}},
    )
    write(tmp_path / "minimum.json", {"minimum_font_pt": 14})
    more = write(tmp_path / "more.json", {"extends": "minimum.json", "order": ["intro"]})
    path = write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "style_profile": "print.json",
            "rules": ["more.json"],
            "sections": [{"type": "content", "content": []}],
        },
    )
    assert main(["check", str(path), "--json"]) == 1
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert errors[0]["code"] == "minimum_font"
    assert main(["inspect", str(path), "--json"]) == 0
    origins = json.loads(capsys.readouterr().out)["document"]["style_sources"]
    assert origins["styles.body.font_size_pt"] == "base.json"
    assert origins["styles.body.bold"] == "print.json"
    write(more, {"extends": "more.json"})
    assert main(["validate", str(path)]) == 1 and "cycle" in capsys.readouterr().err
