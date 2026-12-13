"""Tests for v1.6.0 TUI/GUI updates: presets, named targets, profiles, actions, and issue focus."""

from __future__ import annotations

import asyncio
import json

import pytest
from docx import Document

from docgen.interfaces.structure import Structure, resolve_issue_location
from docgen.interfaces.workspace import ACTIONS, EXTRAS, Workspace
from docgen.project.starters import init_project


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("target", "subject", "preset", "expected_type"),
    [
        ("document", "blocks.0", "Листинг", "code"),
        ("document", "blocks.0", "Цитата", "blockquote"),
        ("document", "blocks.0", "Врезка", "callout"),
        ("document", "blocks.0", "Формула", "formula"),
        ("document", "sections", "Глоссарий", "glossary"),
        ("document", "sections", "Список иллюстраций", "list_of_figures"),
        ("document", "sections", "Список таблиц", "list_of_tables"),
        ("document", "sections", "Список листингов", "list_of_listings"),
        ("presentation", "slides", "Разделитель раздела", "section_divider"),
        ("presentation", "slides", "Формула", "formula"),
        ("presentation", "slides", "Код", "code"),
        ("presentation", "slides", "Две колонки", "two_column"),
        ("presentation", "slides", "Содержание", "contents"),
        ("presentation", "slides", "Источники", "sources"),
    ],
)
def test_presets_cover_all_v11_to_v15_entities_and_validate(tmp_path, target, subject, preset, expected_type):
    state = Workspace()
    state.create(tmp_path, target)
    view = Structure(state)
    view.open(subject)
    view.create(preset)
    view.write(view.text)
    assert view.collection.items[-1]["type"] == expected_type
    state.perform("build")


def test_figure_group_preset_and_glossary_drilldown_editing(tmp_path):
    state = Workspace()
    state.create(tmp_path, "research")
    view = Structure(state, "document")
    view.open("blocks.0")
    assert "Составной рисунок" in view.presets
    view.create("Составной рисунок")
    view.write(view.text)
    assert view.collection.items[-1]["type"] == "figure_group"

    # Add a glossary section and drill into its entries collection
    view.open("sections")
    view.create("Глоссарий")
    view.write(view.text)
    glossary_idx = len(view.items) - 1
    assert f"glossary.{glossary_idx}" in view.menu
    view.open(f"glossary.{glossary_idx}")
    assert view.items and view.items[0]["term"]
    view.create("Термин")
    view.write(json.dumps({"term": "API", "definition": "Application Programming Interface"}))
    assert any(item["term"] == "API" for item in view.items)
    state.perform("build", "document")


def test_named_targets_profile_selection_typography_fix_and_speech_action(tmp_path):
    _write(
        tmp_path / "main.json",
        {
            "kind": "document",
            "output": "output/main.docx",
            "variables": {"edition": "full"},
            "sections": [
                {
                    "type": "content",
                    "title": "Глава {{edition}}",
                    "content": [
                        {"type": "paragraph", "text": "См. рис. 1 и № 5."},
                        {"type": "paragraph", "text": "Внутренняя заметка", "tags": ["internal"]},
                    ],
                }
            ],
        },
    )
    _write(
        tmp_path / "handout.json",
        {
            "kind": "document",
            "output": "output/handout.docx",
            "variables": {"edition": "full"},
            "sections": [
                {
                    "type": "content",
                    "title": "Раздатка {{edition}}",
                    "content": [{"type": "paragraph", "text": "Кратко"}],
                }
            ],
        },
    )
    _write(
        tmp_path / "talk.json",
        {
            "kind": "presentation",
            "output": "output/talk.pptx",
            "variables": {"edition": "full"},
            "title": "Доклад {{edition}}",
            "slides": [
                {"type": "title", "notes": "Вступительное слово", "duration_seconds": 30},
                {"type": "text", "title": "Суть", "text": "Основная идея", "notes": "Пояснение"},
            ],
        },
    )
    _write(
        tmp_path / "project.json",
        {
            "kind": "project",
            "targets": {"report": "main.json", "handout": "handout.json", "deck": "talk.json"},
            "profiles": {
                "public": {"exclude_tags": ["internal"], "variables": {"edition": "public"}},
            },
        },
    )

    assert "typography_fix" in ACTIONS
    assert "fix_tables" in ACTIONS
    assert "speech" in ACTIONS
    assert "manifest" in EXTRAS

    state = Workspace()
    state.open(tmp_path)
    assert set(state.targets) == {"all", "report", "handout", "deck"}
    assert "public" in state.profiles

    # Select profile and build named target
    state.set_profile("public")
    state.perform("build", "report")
    doc = Document(tmp_path / "output/main.docx")
    joined = "\n".join(p.text for p in doc.paragraphs)
    assert "Глава public" in joined
    assert "Внутренняя заметка" not in joined

    # Typography fix action rewrites non-breaking spaces in source JSON
    lines = state.perform("typography_fix", "report")
    assert any("main.json" in line for line in lines)
    updated_text = json.loads((tmp_path / "main.json").read_text(encoding="utf-8"))["sections"][0]["content"][0]["text"]
    assert "рис.\u00a01" in updated_text
    assert "№\u00a05" in updated_text

    # Speech export action builds speech DOCX directly for presentation target
    speech_lines = state.perform("speech", "deck")
    speech_docx = tmp_path / "output/talk-speech.docx"
    assert speech_docx.is_file()
    assert any("talk-speech.docx" in line for line in speech_lines)


def test_tui_issue_selection_focuses_structure_editor_and_supports_profile_switch(tmp_path):
    from textual.widgets import OptionList, Select, TextArea

    from docgen.interfaces.interactive import DocgenApp

    _write(
        tmp_path / "document.json",
        {
            "kind": "document",
            "variables": {"edition": "base"},
            "profiles": {"public": {"variables": {"edition": "public"}}},
            "sections": [
                {
                    "type": "content",
                    "title": "First {{edition}}",
                    "content": [
                        {"type": "paragraph", "text": "Good line."},
                        {"type": "paragraph", "text": "Double  space here."},
                    ],
                }
            ],
        },
    )

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test(size=(96, 30)) as pilot:

            async def settle():
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

            await settle()
            profile_select = app.query_one("#profile", Select)
            assert not profile_select.disabled
            profile_select.value = "public"
            await settle()
            assert app.state.profile == "public"

            # Run check -> populates #issues panel
            await pilot.press("f6")
            await settle()
            assert app.state.last_issues
            issues_widget = app.query_one("#issues", OptionList)
            assert issues_widget.display is True
            assert issues_widget.option_count >= 1

            # Selecting the spacing issue jumps straight into StructureEditor on blocks.0 index 1
            loc = resolve_issue_location(app.state, app.state.last_issues[0])
            assert loc == ("structure", "document", "blocks.0", 1)

            app.open_issue(0)
            await settle()
            assert app.screen is not app.screen_stack[0]
            assert app.screen.view.key == "blocks.0"
            assert app.screen.view.index == 1
            editor_text = app.screen.query_one("#item", TextArea).text
            assert "Double  space here." in editor_text

    asyncio.run(journey())


def test_gui_profile_selector_and_issue_focus(tmp_path):
    import subprocess
    import sys

    pytest.importorskip("tkinter")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
from pathlib import Path
from runpy import run_path
import sys
run_path(sys.argv[1])["_gui_v16_demo"](Path(sys.argv[2]))
""",
            __file__,
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode == 77:
        pytest.skip("Tk requires an available desktop display")
    assert result.returncode == 0, result.stderr


def _gui_v16_demo(tmp_path):
    import time
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError:
        raise SystemExit(77)
    root.withdraw()
    try:
        from docgen.interfaces.desktop import Desktop

        _write(
            tmp_path / "document.json",
            {
                "kind": "document",
                "variables": {"edition": "base"},
                "profiles": {"public": {"variables": {"edition": "public"}}},
                "sections": [
                    {
                        "type": "content",
                        "title": "Section {{edition}}",
                        "content": [
                            {"type": "paragraph", "text": "OK line."},
                            {"type": "paragraph", "text": "Bad  spacing."},
                        ],
                    }
                ],
            },
        )
        app = Desktop(root, tmp_path)
        assert len(app.state.profiles) == 2
        app.profile_selector.current(1)
        app.select_profile()
        assert app.state.profile == "public"

        app.perform("check")
        deadline = time.monotonic() + 10
        while app.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        assert app.state.last_issues
        assert app.issues_list.get_children()

        panel = app.open_issue(0)
        assert panel is not None
        assert panel.view.key == "blocks.0"
        assert panel.view.index == 1
        panel.close()
    finally:
        root.destroy()

