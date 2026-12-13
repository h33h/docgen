"""Tests for build profiles, node/slide tags, and CLI variable overrides."""

from __future__ import annotations

import json

import pytest
from docx import Document
from pptx import Presentation
from pydantic import ValidationError

from docgen.application import load_targets
from docgen.cli import main
from docgen.config.document import DocumentConfig
from docgen.config.paths import ConfigLoadError
from docgen.config.presentation import PresentationConfig
from docgen.config.project import BuildOptions, BuildProfile, Workspace, parse_var_overrides
from docgen.watch import Watcher


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_build_profile_model_validation():
    profile = BuildProfile(include_tags=["public"], exclude_tags=["draft"], variables={"edition": "web"})
    assert profile.include_tags == ["public"]
    assert profile.exclude_tags == ["draft"]
    assert profile.variables == {"edition": "web"}

    with pytest.raises(ValidationError, match="conflicting tags"):
        BuildProfile(include_tags=["public", "draft"], exclude_tags=["draft"])

    with pytest.raises(ValidationError):
        BuildProfile(include_tags=["public"], unknown_field=1)

    ws = Workspace.model_validate(
        {
            "kind": "project",
            "document": "document.json",
            "profiles": {
                "public": {"include_tags": ["public"], "exclude_tags": ["internal"], "variables": {"v": "1"}}
            },
        }
    )
    assert "public" in ws.profiles


def test_document_node_and_slide_tags_validation():
    doc = DocumentConfig.model_validate(
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "title": "Intro",
                    "tags": ["public", "short"],
                    "content": [{"type": "paragraph", "text": "Hello", "tags": ["detail"]}],
                }
            ],
        }
    )
    assert doc.sections[0].tags == ["public", "short"]
    assert doc.sections[0].content[0].tags == ["detail"]

    with pytest.raises(ValidationError):
        DocumentConfig.model_validate(
            {
                "kind": "document",
                "sections": [{"type": "content", "tags": ["bad tag!"], "content": []}],
            }
        )

    pres = PresentationConfig.model_validate(
        {
            "kind": "presentation",
            "title": "Deck",
            "slides": [{"type": "title", "tags": ["short"]}],
        }
    )
    assert pres.slides[0].tags == ["short"]


def test_parse_var_overrides_supports_nested_keys_and_rejects_bad_input():
    parsed = parse_var_overrides(["title=Report", "author.name=Alice", "author.org=ACME=Labs"])
    assert parsed == {"title": "Report", "author": {"name": "Alice", "org": "ACME=Labs"}}

    for bad in ("missing_equals", "=value", ".lead=1", "trail.=1", "a..b=1"):
        with pytest.raises(ValueError):
            parse_var_overrides([bad])

    with pytest.raises(ValueError, match="conflict"):
        parse_var_overrides(["author=Alice", "author.name=Bob"])


def test_document_tag_filtering_runs_before_numbering_counts_and_citations(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "variables": {"title": "Base", "author": {"name": "Default"}},
            "profiles": {
                "public": {
                    "include_tags": ["public"],
                    "exclude_tags": ["internal"],
                    "variables": {"title": "Public Edition", "author": {"name": "Public Team"}},
                }
            },
            "numbering": {"headings": True, "tables": "global"},
            "resources": {
                "tables": [
                    {"id": "t_internal", "caption": "Internal", "rows": [["a"]]},
                    {"id": "t_public", "caption": "Public", "rows": [["b"]]},
                ]
            },
            "references": [
                {"id": "ref_internal", "text": "Secret Source"},
                {"id": "ref_public", "text": "Open Source"},
            ],
            "sections": [
                {
                    "type": "content",
                    "title": "Overview {{title}} by {{author.name}}",
                    "content": [
                        {"type": "paragraph", "text": "Tables total: {{count:tables}}"},
                        {"type": "paragraph", "text": "Secret {{cite:ref_internal}}", "tags": ["internal"]},
                        {"type": "table", "ref": "t_internal", "tags": ["internal"]},
                        {"type": "paragraph", "text": "See table {{ref:t_public}} {{cite:ref_public}}"},
                        {"type": "table", "ref": "t_public", "tags": ["public"]},
                        {
                            "type": "callout",
                            "variant": "note",
                            "content": [
                                {"type": "paragraph", "text": "Internal callout line", "tags": ["internal"]},
                                {"type": "paragraph", "text": "Public callout line", "tags": ["public"]},
                            ],
                        },
                    ],
                },
                {
                    "type": "content",
                    "title": "Internal Chapter",
                    "tags": ["internal"],
                    "content": [{"type": "paragraph", "text": "Hidden"}],
                },
                {"type": "bibliography", "title": "Sources"},
            ],
        },
    )
    original_bytes = doc_path.read_bytes()

    assert (
        main(
            [
                "build",
                str(doc_path),
                "--profile",
                "public",
                "--var",
                "author.name=CLI Author",
            ]
        )
        == 0
    )
    # Source file on disk is untouched
    assert doc_path.read_bytes() == original_bytes

    word = Document(tmp_path / "document.docx")
    texts = [p.text for p in word.paragraphs]
    joined = "\n".join(texts)
    assert "Overview Public Edition by CLI Author" in joined
    assert "Tables total: 1" in joined
    assert "See table 1 [1]" in joined
    assert "Public callout line" in joined
    assert "Internal callout line" not in joined
    assert "Internal Chapter" not in joined
    assert "Secret Source" not in joined
    assert "Open Source" in joined


def test_dangling_ref_to_filtered_block_gives_clear_error(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "numbering": {"tables": "global"},
            "resources": {"tables": [{"id": "t1", "caption": "Data", "rows": [["1"]]}]},
            "sections": [
                {
                    "type": "content",
                    "title": "Main",
                    "content": [
                        {"type": "paragraph", "text": "As shown in table {{ref:t1}}."},
                        {"type": "table", "ref": "t1", "tags": ["draft"]},
                    ],
                }
            ],
        },
    )
    with pytest.raises(ConfigLoadError, match=r"t1.*tag|filtered"):
        load_targets(doc_path, options=BuildOptions(exclude_tags=("draft",)))


def test_filtering_all_sections_or_all_slides_raises_clear_error(tmp_path):
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "sections": [{"type": "content", "title": "Only", "tags": ["draft"], "content": []}],
        },
    )
    with pytest.raises(ConfigLoadError, match=r"all .*sections.*filtered|filtered out"):
        load_targets(doc_path, options=BuildOptions(exclude_tags=("draft",)))

    pres_path = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "title": "Deck",
            "slides": [{"type": "title", "tags": ["internal"]}],
        },
    )
    with pytest.raises(ConfigLoadError, match=r"all .*slides.*filtered|filtered out"):
        load_targets(pres_path, options=BuildOptions(include_tags=("public",)))


def test_workspace_profile_applies_to_document_and_presentation_and_cli_commands(tmp_path, capsys):
    _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "output": "output/doc.docx",
            "variables": {"edition": "full"},
            "sections": [
                {
                    "type": "content",
                    "id": "sec_pub",
                    "title": "Edition: {{edition}}",
                    "content": [{"type": "paragraph", "text": "Shared"}],
                },
                {
                    "type": "content",
                    "title": "Internal",
                    "tags": ["internal"],
                    "content": [{"type": "paragraph", "text": "Secret"}],
                },
            ],
        },
    )
    _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "output": "output/deck.pptx",
            "source_document": "document.json",
            "title": "Deck {{edition}}",
            "slides": [
                {"type": "title"},
                {"type": "text", "title": "Public Slide", "text": "Open", "tags": ["public"]},
                {"type": "text", "title": "Internal Slide", "text": "Closed", "tags": ["internal"]},
            ],
        },
    )
    _write(
        tmp_path / "project.json",
        {
            "kind": "project",
            "document": "document.json",
            "presentation": "presentation.json",
            "profiles": {
                "public": {
                    "include_tags": ["public"],
                    "exclude_tags": ["internal"],
                    "variables": {"edition": "public-v1"},
                }
            },
        },
    )

    assert main(["validate", str(tmp_path), "--profile", "public"]) == 0
    assert main(["check", str(tmp_path), "--profile", "public", "--json"]) == 0
    capsys.readouterr()

    assert main(["inspect", str(tmp_path), "--profile", "public", "--var", "edition=public-v2", "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["document"]["profile"] == "public"
    assert inspected["document"]["config"]["variables"]["edition"] == "public-v2"
    assert len(inspected["document"]["config"]["sections"]) == 1
    assert len(inspected["presentation"]["config"]["slides"]) == 2

    assert main(["preview", str(tmp_path), "--profile", "public", "--var", "edition=public-v2"]) == 0
    assert (tmp_path / "output/doc.html").is_file()
    assert "public-v2" in (tmp_path / "output/doc.html").read_text(encoding="utf-8")

    assert main(["build", str(tmp_path), "--profile", "public", "--var", "edition=public-v2"]) == 0
    deck = Presentation(tmp_path / "output/deck.pptx")
    assert len(deck.slides) == 2

    # Conflict between profile include_tags and CLI --exclude-tag fails
    assert main(["validate", str(tmp_path), "--profile", "public", "--exclude-tag", "public"]) == 1
    # Unknown profile fails
    assert main(["validate", str(tmp_path), "--profile", "missing"]) == 1

    # Watcher propagates BuildOptions
    watcher = Watcher(tmp_path, options=BuildOptions(profile="public", variables={"edition": "watch-v1"}))
    built = watcher.update()
    assert len(built) == 2
    word = Document(tmp_path / "output/doc.docx")
    assert any("watch-v1" in p.text for p in word.paragraphs)


def test_pageref_and_linked_slide_to_filtered_target_and_origins_remap(tmp_path):
    _write(tmp_path / "sec0.json", [{"type": "paragraph", "id": "p_hidden", "text": "Hidden"}])
    _write(tmp_path / "sec1.json", [{"type": "paragraph", "text": "Double  space"}])
    doc_path = _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "sections": [
                {"type": "content", "title": "Hidden", "tags": ["internal"], "content_file": "sec0.json"},
                {"type": "content", "title": "Visible", "content_file": "sec1.json"},
            ],
        },
    )
    from docgen.checks import check

    loaded = load_targets(doc_path, options=BuildOptions(exclude_tags=("internal",)))[0]
    issues = check(loaded)
    spacing_issues = [i for i in issues if i.code == "spacing"]
    assert spacing_issues and spacing_issues[0].source.endswith("sec1.json")

    pres_path = _write(
        tmp_path / "presentation.json",
        {
            "kind": "presentation",
            "source_document": "document.json",
            "title": "Linked",
            "slides": [{"type": "linked", "source": "document.p_hidden"}],
        },
    )
    with pytest.raises(ConfigLoadError, match=r"p_hidden.*filtered"):
        load_targets(pres_path, options=BuildOptions(exclude_tags=("internal",)))

    pageref_doc = _write(
        tmp_path / "pageref.json",
        {
            "kind": "document",
            "sections": [
                {
                    "type": "content",
                    "title": "A",
                    "content": [
                        {"type": "paragraph", "text": "See page {{pageref:sec_b}}."},
                    ],
                },
                {
                    "type": "content",
                    "id": "sec_b",
                    "title": "B",
                    "tags": ["draft"],
                    "content": [{"type": "paragraph", "text": "Draft"}],
                },
            ],
        },
    )
    with pytest.raises(ConfigLoadError, match=r"sec_b.*filtered"):
        load_targets(pageref_doc, options=BuildOptions(exclude_tags=("draft",)))

