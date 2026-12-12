"""Editing must preserve project sources and keep every linked target loadable."""

import json

import pytest
from docx import Document
from pptx import Presentation

from docgen.interfaces.workspace import Workspace


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_block_edit_inherited_structure_preserves_external_refs_and_unexpanded_variables(tmp_path):
    state = Workspace()
    state.create(tmp_path, "vsu/diploma-work@1")
    original = (tmp_path / "document.json").read_bytes()
    sections = state.collection("sections")
    intro = next(i for i, section in enumerate(sections.items) if section.get("role") == "intro")
    blocks = state.collection("blocks", parent=intro)
    aim = next(i for i, block in enumerate(blocks.items) if block.get("id") == "aim")
    blocks.apply("update", aim, {"text": "Updated {{author.name}}"})
    source = read(tmp_path / "content/intro.json")
    assert source[aim]["text"] == "Updated {{author.name}}"
    assert source[aim]["id"] == "aim"
    assert (tmp_path / "document.json").read_bytes() == original
    state.perform("build")
    assert any(p.text.startswith("Updated ") for p in Document(tmp_path / "output/diploma.docx").paragraphs)
    slides = Presentation(tmp_path / "output/defense.pptx").slides
    assert any("Updated " in getattr(s, "text", "") for slide in slides for s in slide.shapes)


def test_changes_use_the_original_array_and_raw_slide_order(tmp_path):
    state = Workspace()
    state.create(tmp_path, "research")
    data = read(tmp_path / "content/slides.json")
    state.collection("slides").apply("add", 1, {"type": "thanks", "title": "End"})
    state.collection("slides").apply("move", 1, destination=len(data))
    assert read(tmp_path / "content/slides.json") == data + [{"type": "thanks", "title": "End"}]
    state.collection("slides").apply("remove", len(data))
    assert read(tmp_path / "content/slides.json") == data
    state.collection("components", parent=3).apply("update", 1, {"text": "{{title}}"})
    assert read(tmp_path / "content/slides.json")[3]["components"][1]["text"] == "{{title}}"


def test_invalid_deletion_checks_all_targets_before_replacing_file(tmp_path):
    state = Workspace()
    state.create(tmp_path, "research")
    file = tmp_path / "content/intro.json"
    original = file.read_bytes()
    sections = state.collection("sections").items
    intro = next(i for i, s in enumerate(sections) if s.get("content_file") == "content/intro.json")
    with pytest.raises(ValueError, match="aim"):
        state.collection("blocks", parent=intro).apply("remove", 0)
    assert file.read_bytes() == original


def test_resource_edits_preserve_bindings_and_reject_missing_ref(tmp_path):
    state = Workspace()
    state.create(tmp_path, "research")
    source = tmp_path / "resources/objects.json"
    original = source.read_bytes()
    with pytest.raises(ValueError):
        state.collection("charts", "document").apply("remove", 0)
    assert source.read_bytes() == original
    state.collection("charts").apply("update", 0, {"title": "Time"})
    assert read(source)["figures"][0]["dataset"] == "times"
    assert read(source)["figures"][0]["title"] == "Time"
    assert "resources" not in read(tmp_path / "presentation.json")
    with pytest.raises(ValueError):
        state.collection("charts", "presentation").apply("remove", 0)


def test_inherited_section_order_updates_structure_source(tmp_path):
    state = Workspace()
    state.create(tmp_path, "vsu/diploma-work@1")
    path = tmp_path / "structure.json"
    initial = read(path)
    section = {"type": "content", "title": "Glossary", "content": []}
    state.collection("sections").apply("add", 4, section)
    assert read(path)["sections"][4] == section
    assert "sections" not in read(tmp_path / "document.json")
    state.collection("sections").apply("remove", 4)
    assert read(path) == initial


def test_edit_stale_file_and_invalid_positions_do_not_write(tmp_path):
    state = Workspace()
    state.create(tmp_path, "document")
    source = tmp_path / "document.json"
    before = source.read_bytes()
    blocks = state.collection("blocks", parent=0)
    for position in (-1, 1, False, None):
        with pytest.raises(ValueError):
            blocks.apply("remove", position)
    with pytest.raises(ValueError):
        blocks.apply("add", item={"type": "paragraph", "text": "Hello", "spacing_typo": 3})
    assert source.read_bytes() == before
    source.write_bytes(before + b"\n")
    with pytest.raises(ValueError, match="изменил"):
        blocks.apply("replace", 0, {"type": "paragraph", "text": "New"})
    assert source.read_bytes() == before + b"\n"


def test_changed_symlink_cannot_redirect_edit_outside_root(tmp_path):
    state = Workspace()
    root = tmp_path / "safe"
    state.create(root, "research")
    slides = state.collection("slides")
    path = root / "content/slides.json"
    outside = tmp_path / "outside.json"
    before = path.read_bytes()
    path.rename(outside)
    path.symlink_to(outside)
    with pytest.raises(ValueError):
        slides.apply("remove", 1)
    assert outside.read_bytes() == before


def test_markdown_is_preserved_and_preflighted_in_memory(tmp_path):
    state = Workspace()
    state.create(tmp_path, "vsu/diploma-work@1")
    sections = state.collection("sections").items
    chapter = next(i for i, s in enumerate(sections) if s.get("content_file") == "content/theory.md")
    body = tmp_path / "content/theory.md"
    original = body.read_bytes()
    blocks = state.collection("blocks", parent=chapter)
    assert blocks.markdown and blocks.items[0]["text"] == original.decode()
    with pytest.raises(ValueError):
        blocks.apply("update", 0, {"text": "Invalid {{cite:missing}}."})
    assert body.read_bytes() == original
    restored = "# Heading\n\nText with {{title}}.\n"
    blocks.apply("update", 0, {"text": restored})
    assert body.read_text() == restored


def test_inline_slides_and_new_resource_arrays_are_editable(tmp_path):
    state = Workspace("presentation")
    state.create(tmp_path, "presentation")
    chart = {"type": "line", "id": "test", "labels": ["A", "B"], "values": [1, 3]}
    state.collection("charts").apply("add", item=chart)
    state.collection("slides").apply("add", item={"type": "chart", "ref": "test"})
    state.perform("build")
    assert Presentation(tmp_path / "presentation.pptx").slides[-1].shapes[-1].has_chart
    with pytest.raises(ValueError):
        state.collection("sections")


def test_inline_resources_override_parent_path_instead_of_mutating_unused_file(tmp_path):
    base = tmp_path / "resources.json"
    initial = json.dumps({"figures": [{"type": "bar", "id": "original", "labels": ["A"], "values": [1]}]})
    base.write_text(initial)
    (tmp_path / "base.json").write_text(json.dumps({"kind": "document", "resources": "resources.json"}))
    source = tmp_path / "document.json"
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "template": "base.json",
                "resources": {"tables": []},
                "sections": [{"type": "content", "content": []}],
            }
        )
    )
    state = Workspace()
    state.open(tmp_path)
    charts = state.collection("charts")
    assert charts.items == []
    charts.apply("add", item={"type": "line", "id": "new", "labels": ["A"], "values": [2]})
    assert read(source)["resources"]["figures"][0]["id"] == "new"
    assert base.read_text() == initial


def test_single_target_starter_filters_the_workspace(tmp_path):
    state = Workspace("presentation")
    state.create(tmp_path, "research")
    assert list(state.targets) == ["presentation"]
    state.perform("build")
    assert (tmp_path / "output/defense.pptx").exists()
    assert not (tmp_path / "output/report.docx").exists()
