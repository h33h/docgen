import json

import pytest

from docgen.cli import main


@pytest.fixture
def report_with_toc(tmp_path):
    """Include a page break and a text-only proof in the PDF integration tests."""
    folder = tmp_path / "Отчёт '2026'"
    assert main(["init", str(folder), "--template", "research"]) == 0
    path = folder / "structure.json"
    config = json.loads(path.read_text())
    config["sections"][0].update(title="Введение", page_break_before=True)
    config["sections"].insert(0, {"type": "toc", "title": "Содержание"})
    config["rules"] = [{"limits": [{"measure": "text_pages", "minimum": 10, "severity": "warning"}]}]
    path.write_text(json.dumps(config))
    return folder
