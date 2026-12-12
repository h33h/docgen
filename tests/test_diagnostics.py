import json

import pytest

from docgen.cli import main


def run(root, *opts):
    return main(["check", str(root / "document.json"), "--json", *opts])


def test_rule_pack_reports_severity_paths_and_keeps_source(tmp_path, capsys):
    rule = {
        "required_sections": ["intro", "chapter", "ending"],
        "order": ["intro", "chapter", "ending"],
        "required_variables": ["author.name"],
        "require_mentions": True,
        "limits": [
            {"measure": "characters", "role": "intro", "minimum": 50},
            {"measure": "sections", "role": "chapter", "minimum": 2, "severity": "warning"},
        ],
    }
    (tmp_path / "rules.json").write_text(json.dumps(rule))
    source = tmp_path / "document.json"
    original = json.dumps(
        {
            "kind": "document",
            "rules": ["rules.json"],
            "resources": {"tables": [{"id": "a", "rows": [["1"]]}]},
            "sections": [
                {"type": "content", "role": "chapter", "content": [{"type": "table", "ref": "a"}]},
                {"type": "content", "role": "intro", "content": [{"type": "paragraph", "text": "Short."}]},
            ],
        }
    )
    source.write_text(original)
    assert run(tmp_path) == 1
    data = json.loads(capsys.readouterr().out)
    assert {e["code"] for e in data["errors"]} == {
        "required_section",
        "section_order",
        "required_variable",
        "limit.characters",
        "missing_mention",
    }
    assert all(e["path"] and e["source"] for e in data["errors"])
    assert "limit.sections" in {e["code"] for e in data["warnings"]}
    assert source.read_text() == original
    assert not list(tmp_path.glob("*.docx"))


def test_limits_count_used_sources_and_absolute_style(tmp_path, capsys):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [
                    {
                        "style": {"styles": {"body": {"font_size_pt": 11}}},
                        "minimum_font_pt": 12,
                        "limits": [{"measure": "citations", "minimum": 2, "severity": "warning"}],
                    }
                ],
                "references": [{"id": "a", "text": "First"}, {"id": "b", "text": "Second"}],
                "sections": [
                    {"type": "content", "content": [{"type": "paragraph", "text": "{{cite:a}} {{cite:a}}"}]}
                ],
            }
        )
    )
    assert run(tmp_path) == 1
    data = json.loads(capsys.readouterr().out)
    assert "minimum_font" in {e["code"] for e in data["errors"]}
    assert any(e["code"] == "limit.citations" and "1" in e["message"] for e in data["warnings"])


def test_fix_is_explicit_and_never_touches_citation_or_files_outside_project(tmp_path, capsys):
    body = tmp_path / "body.json"
    body.write_text(json.dumps([{"type": "paragraph", "text": "A   word , and  {{cite:abc}}."}]))
    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "references": [{"id": "abc", "text": "Exact  source"}],
                "sections": [{"type": "content", "content_file": "body.json"}],
            }
        )
    )
    assert run(tmp_path) == 0
    assert "A   word" in body.read_text()
    assert "spacing" in capsys.readouterr().out
    assert run(tmp_path, "--fix") == 0
    assert json.loads(body.read_text())[0]["text"] == "A word, and {{cite:abc}}."
    assert "Exact  source" in (tmp_path / "document.json").read_text()


@pytest.mark.parametrize(
    "rules",
    [
        [{"unknown": True}],
        [{"limits": [{"measure": "sections", "minimum": 4, "maximum": 2}]}],
        ["../missing"],
    ],
)
def test_bad_rule_blocks_build(tmp_path, rules):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps({"kind": "document", "rules": rules, "sections": [{"type": "content", "content": []}]})
    )
    assert main(["build", str(source)]) == 1
    assert not (tmp_path / "document.docx").exists()


def test_media_checks_include_width_and_resolution(tmp_path, capsys):
    from PIL import Image

    Image.new("RGB", (20, 20)).save(tmp_path / "icon.png")
    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"minimum_image_dpi": 150}],
                "resources": {
                    "figures": [{"type": "image", "path": "icon.png", "id": "tiny"}],
                    "tables": [{"id": "wide", "rows": [["1", "2"]], "column_widths_cm": [12, 12]}],
                },
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "figure", "ref": "tiny", "width_inches": 8},
                            {"type": "table", "ref": "wide"},
                        ],
                    }
                ],
            }
        )
    )
    assert run(tmp_path) == 0
    data = json.loads(capsys.readouterr().out)
    assert {e["code"] for e in data["warnings"]} == {"figure_width", "image_resolution", "table_width"}


def test_project_page_limits_only_after_layout(tmp_path):
    from docgen.checks.layout import layout_issues
    from docgen.config.loader import load_project

    path = tmp_path / "document.json"
    path.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"limits": [{"measure": "pages", "role": "conclusion", "minimum": 2}]}],
                "sections": [
                    {"type": "content", "role": "conclusion", "title": "Заключение", "content": []},
                    {"type": "bibliography", "title": "Источники", "page_break_before": True},
                ],
            }
        )
    )
    project = load_project(path)
    issues = list(layout_issues(project, ["Введение", "Заключение\nКонец", "Источники"]))
    assert [i.code for i in issues] == ["limit.pages"] and issues[0].severity == "error"
    assert not list(layout_issues(project, ["Заключение\nКонец", "Ещё текст", "Источники"]))


def test_unresolved_tokens_and_reported_external_location(tmp_path, capsys):
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps({"kind": "document", "sections": [{"type": "content", "content_file": "body.json"}]})
    )
    (tmp_path / "body.json").write_text(json.dumps([{"type": "paragraph", "text": "Forgot {{typo:abc}}."}]))
    assert run(tmp_path) == 1
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert errors[0]["code"] == "placeholder"
    assert errors[0]["source"].endswith("body.json")


def test_optional_typography_preserves_tokens_and_math(tmp_path, capsys):
    original = '"Тест" - 100 кг {{cite:abc}}. ' + r"\(a  -  b\)"
    path = tmp_path / "document.json"
    path.write_text(
        json.dumps(
            {
                "kind": "document",
                "references": [{"id": "abc", "text": "Exact source"}],
                "sections": [
                    {
                        "type": "content",
                        "content": [{"type": "paragraph", "text": original, "math": "unicode"}],
                    }
                ],
            }
        )
    )
    assert run(tmp_path, "--typography") == 0
    assert "«Тест»" in capsys.readouterr().out
    assert json.loads(path.read_text())["sections"][0]["content"][0]["text"] == original
    assert run(tmp_path, "--typography", "--fix") == 0
    value = json.loads(path.read_text())["sections"][0]["content"][0]["text"]
    assert value == "«Тест» — 100\u00a0кг {{cite:abc}}. " + r"\(a  -  b\)"


def test_fix_follows_external_content_from_template_and_preserves_template(tmp_path):
    structure = tmp_path / "structure.json"
    initial = json.dumps(
        {
            "kind": "document",
            "sections": [
                {"type": "content", "content_file": "chapter.json"},
                {"type": "content", "content": [{"type": "paragraph", "text": "Template  text"}]},
            ],
        }
    )
    structure.write_text(initial)
    (tmp_path / "document.json").write_text(json.dumps({"kind": "document", "template": structure.name}))
    body = tmp_path / "chapter.json"
    body.write_text(json.dumps([{"type": "paragraph", "text": "Chapter  text"}]))
    assert run(tmp_path, "--fix") == 0
    assert json.loads(body.read_text())[0]["text"] == "Chapter text"
    assert structure.read_text() == initial


def test_missing_custom_slide_layout_is_a_rule_violation(tmp_path, capsys):
    source = tmp_path / "presentation.json"
    style = {
        "layout": {"compositions": {"demo": {"left": {"x": 0.1, "y": 0.3, "width": 0.3, "height": 0.5}}}}
    }
    source.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Title",
                "slides": [{"type": "title"}],
                "rules": [{"style": style}],
            }
        )
    )
    assert main(["check", str(source), "--json"]) == 1
    errors = json.loads(capsys.readouterr().out)["errors"]
    assert [(issue["code"], issue["path"]) for issue in errors] == [
        ("style", "style_profile.layout.compositions.demo")
    ]
