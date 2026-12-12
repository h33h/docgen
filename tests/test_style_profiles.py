import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from docgen.config.document import DocumentConfig
from docgen.config.loader import ConfigLoadError, load_project
from docgen.config.presentation import PresentationConfig


def project(kind, **updates):
    if kind == "document":
        data = {"kind": kind, "sections": [{"type": "content", "content": []}]}
    else:
        data = {"kind": kind, "title": "Demo", "slides": [{"type": "title"}]}
    return data | updates


@pytest.mark.parametrize("kind,model", [("document", DocumentConfig), ("presentation", PresentationConfig)])
def test_projects_have_neutral_style_profiles(kind, model):
    config = model.model_validate(project(kind))
    assert config.style_profile.kind == f"{kind}_style"
    if kind == "document":
        assert config.style_profile.styles.body.font_name == "Arial"
        assert config.style_profile.styles.body.font_size_pt == 11
        assert config.style_profile.page.margins.left_cm == 2
    else:
        assert config.style_profile.font_name == "Arial"
        assert config.style_profile.slide_width_inches == 13.333


@pytest.mark.parametrize("kind,model", [("document", DocumentConfig), ("presentation", PresentationConfig)])
def test_starter_profile_matches_implicit_defaults_and_edits_are_local(tmp_path, kind, model):
    from docgen.project.starters import init_project

    source = init_project(tmp_path, kind)
    explicit = load_project(source).config.style_profile
    implicit = model.model_validate(project(kind)).style_profile
    assert explicit == implicit
    implicit.styles.body.font_size_pt = 48
    assert model.model_validate(project(kind)).style_profile == explicit


def test_partial_document_role_overrides_retain_other_role_defaults():
    config = DocumentConfig.model_validate(project("document", style_profile={
        "kind": "document_style",
        "styles": {"body": {"font_name": "Times New Roman"}, "heading_1": {"alignment": "center"}},
    }))
    styles = config.style_profile.styles
    assert styles.body.font_name == "Times New Roman"
    assert styles.body.font_size_pt == 11
    assert styles.heading_1.font_size_pt == 18
    assert styles.heading_1.bold is True
    assert styles.heading_1.alignment == "center"


def test_partial_presentation_role_and_layout_overrides_retain_defaults():
    config = PresentationConfig.model_validate(project("presentation", style_profile={
        "kind": "presentation_style", "styles": {"title": {"italic": True}},
        "layout": {"content": {"x": 0.1, "width": 0.8}},
    }))
    assert config.style_profile.styles.title.font_size_pt == 30
    assert config.style_profile.styles.title.bold is True
    assert config.style_profile.styles.title.italic is True
    assert config.style_profile.layout.content.x == 0.1
    assert config.style_profile.layout.content.height > 0


@pytest.mark.parametrize("profile", [
    {"kind": "presentation_style"},
    {"kind": "document_style", "unknown": 1},
    {"kind": "document_style", "styles": {"body": {"font_size_pt": 0}}},
    {"kind": "document_style", "styles": {"body": {"color": "red"}}},
    {"kind": "document_style", "styles": {"body": {"font_size_pt": float("inf")}}},
    {"kind": "document_style", "styles": {"misspelled": {}}},
    {"kind": "document_style", "page": {"margins": {"left_cm": 15, "right_cm": 15}}},
    {"kind": "document_style", "lists": {"hanging_cm": 3, "indent_cm": 1}},
])
def test_invalid_document_profiles_are_rejected(profile):
    with pytest.raises(ValidationError):
        DocumentConfig.model_validate(project("document", style_profile=profile))


@pytest.mark.parametrize("profile", [
    {"kind": "document_style"},
    {"kind": "presentation_style", "background_color": "blue"},
    {"kind": "presentation_style", "styles": {"title": {"color_role": "missing"}}},
    {"kind": "presentation_style", "styles": {"body": {"font_size_pt": -1}}},
    {"kind": "presentation_style", "slide_width_inches": float("nan")},
    {"kind": "presentation_style", "layout": {"content": {"x": 0.9, "width": 0.5}}},
    {"kind": "presentation_style", "layout": {"column_gap": 1}},
    {"kind": "presentation_style", "slide_width_inches": 0.5},
    {"kind": "presentation_style", "slide_height_inches": 57},
    {"kind": "presentation_style", "styles": {"body": {"font_size_pt": 0.5}}},
    {"kind": "presentation_style", "styles": {"body": {"font_size_pt": 4001}}},
    {"kind": "presentation_style", "text_margin_inches": 5},
    {"kind": "presentation_style", "styles": {"body": {"line_spacing": 133}}},
    {"kind": "presentation_style", "styles": {"body": {"space_after_pt": 1600}}},
    {"kind": "presentation_style", "layout": {"column_title_height": 0.001}},
])
def test_invalid_presentation_profiles_are_rejected(profile):
    with pytest.raises(ValidationError):
        PresentationConfig.model_validate(project("presentation", style_profile=profile))


@pytest.mark.parametrize("kind,legacy", [("document", {"formatting": {}}), ("presentation", {"theme": "classic"})])
def test_removed_formatting_fields_are_rejected(kind, legacy):
    model = DocumentConfig if kind == "document" else PresentationConfig
    with pytest.raises(ValidationError, match="extra_forbidden"):
        model.model_validate(project(kind, **legacy))


@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_loader_resolves_external_style_profile(tmp_path: Path, kind):
    (tmp_path / "styles").mkdir()
    profile = {"kind": f"{kind}_style"}
    if kind == "document":
        profile["styles"] = {"body": {"font_name": "Times New Roman", "font_size_pt": 14}}
    else:
        profile["font_name"] = "Verdana"
    profile_path = tmp_path / "styles/profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    source = tmp_path / "project.json"
    source.write_text(json.dumps(project(kind, style_profile="styles/profile.json")), encoding="utf-8")
    loaded = load_project(source)
    assert loaded.config.style_profile.kind == f"{kind}_style"
    if kind == "document":
        assert loaded.config.style_profile.styles.body.font_size_pt == 14
    else:
        assert loaded.config.style_profile.font_name == "Verdana"


@pytest.mark.parametrize("kind", ["document", "presentation"])
def test_bad_external_profile_reports_profile_file_and_field(tmp_path: Path, kind):
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps({"kind": f"{kind}_style", "styles": {"body": {"font_size_pt": -2}}}), encoding="utf-8")
    source = tmp_path / "project.json"
    source.write_text(json.dumps(project(kind, style_profile="profile.json")), encoding="utf-8")
    with pytest.raises(ConfigLoadError) as error:
        load_project(source)
    assert str(profile_path) in str(error.value)
    assert "font_size_pt" in str(error.value)


@pytest.mark.parametrize("path_kind", ["missing", "parent", "symlink"])
def test_style_profile_paths_obey_project_root(tmp_path: Path, path_kind):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text('{"kind":"document_style"}', encoding="utf-8")
    if path_kind == "symlink":
        (root / "profile.json").symlink_to(outside)
        relative = "profile.json"
    else:
        relative = "missing.json" if path_kind == "missing" else "../outside.json"
    source = root / "document.json"
    source.write_text(json.dumps(project("document", style_profile=relative)), encoding="utf-8")
    with pytest.raises(ConfigLoadError, match="not found" if path_kind == "missing" else "outside project root"):
        load_project(source)
