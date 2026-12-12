"""Linked presentation slides consume plain document data, independent of Word."""

import pytest
from pydantic import ValidationError

from docgen.config import presentation


def resolve(slides, blocks, **options):
    config = presentation.PresentationConfig.model_validate({
        "kind": "presentation", "title": "Defense", "source_document": "document.json",
        "slides": slides, **options,
    })
    return presentation.resolve_slides(config, blocks)


def test_typed_links_preserve_overrides_and_outline_follows_source_order():
    config = resolve([
        {"type": "title"},
        {"type": "bullets", "source": "document.goals", "title": "Objectives", "notes": "Read"},
        {"type": "linked", "source": "topic"},
        {"type": "outline", "roles": ["summary", "result"], "duration_seconds": 30},
    ], [
        {"type": "paragraph", "id": "topic", "text": "Test topic"},
        {"type": "bullet_list", "id": "goals", "items": ["One", "Two"]},
        {"type": "figure", "role": "result", "id": "plot", "ref": "plotData"},
        {"type": "paragraph", "text": "Ignored"},
        {"type": "paragraph", "role": "summary", "text": "Conclusions"},
    ], resources={"figures": [
        {"id": "plotData", "type": "bar", "values": [100], "labels": ["X"]},
    ]})
    assert [s.type for s in config.slides] == ["title", "bullets", "text", "figure", "text"]
    assert config.slides[1].title == "Objectives"
    assert config.slides[1].notes == "Read"
    assert config.slides[1].items == ["One", "Two"]
    assert config.slides[2].text == "Test topic"
    assert config.slides[3].ref == "plotData"
    assert config.slides[4].text == "Conclusions"
    assert config.slides[3].duration_seconds == config.slides[4].duration_seconds == 30


def test_section_projection_summarizes_text_and_lists_as_bullets():
    config = resolve([{"type": "linked", "source": "tasks"}], [
        {"type": "content", "id": "tasks", "title": "Tasks", "content": [
            {"type": "paragraph", "text": "A"},
            {"type": "numbered_list", "items": ["B", "C"]},
            {"type": "page_break"},
        ]},
    ])
    assert config.slides[0].title == "Tasks"
    assert config.slides[0].items == ["A", "B", "C"]


@pytest.mark.parametrize(("spec", "error"), [
    ({"type": "linked", "source": "missing"}, "missing"),
    ({"type": "bullets", "title": "Tasks", "source": "a"}, "bullets"),
    ({"type": "outline", "roles": ["missing"]}, "outline"),
    ({"type": "linked", "source": "table"}, "unknown table"),
])
def test_bad_projections_fail_before_render(spec, error):
    with pytest.raises(ValueError, match=error):
        resolve([spec], [
            {"type": "paragraph", "text": "One", "id": "a"},
            {"type": "table", "ref": "absent", "id": "table"},
        ])


@pytest.mark.parametrize("spec", [
    {"type": "bullets", "title": "header", "items": ["a"], "source": "a"},
    {"type": "text", "title": "header", "text": "a", "source": "a"},
    {"type": "bullets", "title": "header"},
    {"type": "text", "title": "header"},
])
def test_inputs_are_either_literal_or_linked(spec):
    with pytest.raises(ValidationError, match="exactly one"):
        resolve([spec], [])
