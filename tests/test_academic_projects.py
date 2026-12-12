import json

import pytest
from docx import Document
from pptx import Presentation

from docgen.application import load_targets
from docgen.cli import main


@pytest.mark.parametrize(
    ("key", "title", "extra", "absent"),
    [
        ("essay", "РЕФЕРАТ", ["intro", "chapter", "conclusion"], ["assignment", "abstract"]),
        ("coursework", "КУРСОВАЯ РАБОТА", ["abstract"], ["assignment"]),
        ("master-thesis", "МАГИСТЕРСКАЯ ДИССЕРТАЦИЯ", ["abstract"], ["assignment"]),
        ("diploma-project", "ДИПЛОМНЫЙ ПРОЕКТ", ["assignment", "economics", "safety", "graphics"], []),
        ("diploma-work", "ДИПЛОМНАЯ РАБОТА", ["assignment", "abstract", "appendix"], ["economics"]),
    ],
)
def test_each_university_starter_is_a_complete_linked_project(tmp_path, key, title, extra, absent):
    assert main(["init", str(tmp_path), "--template", f"vsu/{key}@1"]) == 0
    document, slides = load_targets(tmp_path)
    roles = [s.role or s.type for s in document.config.sections]
    assert set(extra) <= set(roles) and not set(absent).intersection(roles)
    assert main(["check", str(tmp_path)]) == 0
    assert main(["build", str(tmp_path), "--report"]) == 0
    actual = Document(tmp_path / document.config.output)
    assert title in "\n".join(cell.text for t in actual.tables for row in t.rows for cell in row.cells)
    assert (tmp_path / "styles/bibliography.json").is_file()
    assert len(Presentation(tmp_path / slides.config.output).slides) >= 4
    assert document.metric_units["before"] == "мс"
    assert (tmp_path / "output/validation-report.html").exists()


def test_directory_as_reusable_template_without_python(tmp_path):
    base = tmp_path / "department"
    assert main(["init", str(base)]) == 0
    expected = json.loads((base / "document.json").read_text())
    target = tmp_path / "new"
    assert main(["init", str(target), "--from", str(base)]) == 0
    assert json.loads((target / "document.json").read_text()) == expected
    assert main(["build", str(target)]) == 0
    assert not list(base.glob("*.docx"))
    (base / "escape").symlink_to(tmp_path, target_is_directory=True)
    assert main(["init", str(tmp_path / "bad"), "--from", str(base)]) == 1
    assert not (tmp_path / "bad").exists()
