import json

from docx import Document

from docgen.checks import check
from docgen.checks.layout import layout_issues
from docgen.cli import main
from docgen.config.loader import load_project


def test_pdf_reports_omitted_regions_and_preserves_template_slide_offset(tmp_path):
    path = tmp_path / "presentation.json"
    path.write_text(
        json.dumps(
            {
                "kind": "presentation",
                "title": "Test",
                "slides": [
                    {"type": "text", "title": "Introduction", "text": "Main idea on two lines."},
                    {"type": "bullets", "title": "Findings", "items": ["First result", "Second result"]},
                ],
            }
        )
    )
    project = load_project(path)
    issues = list(
        layout_issues(
            project, ["Template", "Introduction\nMain idea on\ntwo lines.", "Findings\n• First result"]
        )
    )
    assert [(i.code, i.path) for i in issues] == [("missing_text", "slides.1.items")]


def test_font_checks_include_form_overrides_and_abstract_text_uses_visible_markup(tmp_path):
    path = tmp_path / "document.json"
    path.write_text(
        json.dumps(
            {
                "kind": "document",
                "rules": [{"minimum_font_pt": 10, "limits": [{"measure": "characters", "maximum": 5}]}],
                "sections": [
                    {
                        "type": "content",
                        "content": [
                            {"type": "form", "rows": [[{"text": "signature", "font_size_pt": 8}]]},
                            {
                                "type": "paragraph",
                                "text": "[Hello](https://example.test/)",
                                "markup": "markdown",
                            },
                        ],
                    }
                ],
            }
        )
    )
    errors = [i for i in check(load_project(path)) if i.severity == "error"]
    assert [(i.code, i.path) for i in errors] == [
        ("minimum_font", "sections.0.content.0.rows.0.0.font_size_pt")
    ]


def test_compatible_language_groups_and_repository_urls(tmp_path):
    path = tmp_path / "document.json"
    data = {
        "kind": "document",
        "bibliography_style": {"language_groups": [["be", "ru"], ["en"]]},
        "references": [
            {"id": "a", "text": "Alpha", "language": "en"},
            {
                "id": "r",
                "text": "Россия",
                "language": "ru",
                "repository_url": "https://example.test/record/1",
            },
            {"id": "b", "text": "Беларусь", "language": "be"},
        ],
        "sections": [
            {"type": "content", "content": [{"type": "paragraph", "text": "{{cite:a;r;b}}"}]},
            {"type": "bibliography"},
        ],
    }
    path.write_text(json.dumps(data))
    assert main(["build", str(path), "--html"]) == 0
    paragraphs = [p.text for p in Document(tmp_path / "document.docx").paragraphs]
    assert paragraphs[0] == "[3; 1; 2]"
    assert "https://example.test/record/1" in paragraphs[-3]
    assert "https://example.test/record/1" in (tmp_path / "document.html").read_text()
    data["bibliography_style"]["language_groups"] = [["be", "ru"], ["ru"]]
    path.write_text(json.dumps(data))
    assert main(["validate", str(path)]) == 1


def test_block_and_section_heading_breaks_and_missing_table_continuation(tmp_path):
    path = tmp_path / "document.json"
    data = {
        "kind": "document",
        "numbering": {"tables": "global"},
        "resources": {
            "tables": [{"id": "data", "headers": ["Value"], "rows": [["one"], ["two"]], "caption": "Testing"}]
        },
        "sections": [
            {"type": "content", "title": "A", "content": [{"type": "table", "ref": "data"}]},
            {"type": "content", "level": 2, "title": "Methods", "content": []},
        ],
    }
    path.write_text(json.dumps(data))
    project = load_project(path)
    pages = ["A\nТаблица 1 – Testing\nValue\none", "Value\ntwo\nMethods\nShort"]
    codes = {i.code for i in layout_issues(project, pages)}
    assert codes == {"table_continuation", "short_after_heading"}


def test_safe_russian_typography_preserves_dates_links_and_identifiers(tmp_path):
    from docgen.checks.spacing import normalize

    value = "Масса 12500 кг и 3.14 м. ID A123456, 01.02.2024, 192.168.0.1, {{var:count}}, `12345`, https://example.com/12345"
    expected = "Масса 12 500 кг и 3,14 м. ID A123456, 01.02.2024, 192.168.0.1, {{var:count}}, `12345`, https://example.com/12345"
    assert normalize(value, True) == expected
    assert normalize(expected, True) == expected


def test_typography_in_academic_starter_is_consistent_after_metric_expansion(tmp_path):
    from docgen.project.starters import init_project

    init_project(tmp_path, template="vsu/diploma-work@1")
    project = load_project(tmp_path / "document.json")
    assert not [item.path for item in check(project, typography=True) if item.code == "spacing"]
