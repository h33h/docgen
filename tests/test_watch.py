import json

import pytest
from docx import Document

from docgen.cli import main


def test_watch_tracks_inputs_once_and_recovers_on_a_bad_edit(tmp_path):
    assert main(["init", str(tmp_path), "--kind", "project"]) == 0
    from docgen.watch import Watcher

    watcher = Watcher(tmp_path)
    assert len(watcher.update()) == 2
    assert watcher.update() == []
    irrelevant = tmp_path / "noise.json"
    irrelevant.write_text("{}")
    assert watcher.update() == []
    deck = tmp_path / "content/slides.json"
    contents = deck.read_text()
    deck.write_text("invalid")
    with pytest.raises(ValueError):
        watcher.update()
    deck.write_text(contents + " ")
    assert [p.suffix for p in watcher.update()] == [".pptx"]
    assert watcher.update() == []
    (tmp_path / "variables.json").write_text(
        json.dumps({**json.loads((tmp_path / "variables.json").read_text()), "title": "Updated title"})
    )
    assert len(watcher.update()) == 2
    assert Document(tmp_path / "output/report.docx").core_properties.title == "Updated title"


def test_watch_recovers_from_a_missing_dependency(tmp_path):
    from docgen.watch import Watcher

    (tmp_path / "document.json").write_text(
        json.dumps({"kind": "document", "sections": [{"type": "content", "content_file": "new.json"}]})
    )
    watcher = Watcher(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        watcher.update()
    (tmp_path / "new.json").write_text("[]")
    assert watcher.update() == [tmp_path.resolve() / "document.docx"]


def test_no_interactive_prompts_when_piped_and_interactive_commands_in_help(capsys):
    assert main([]) == 0
    usage = capsys.readouterr().out
    assert "ui" in usage and "gui" in usage and "watch" in usage
