"""User journeys through the terminal project manager and shared editor."""

import asyncio
import json

import pytest
from docx import Document
from pptx import Presentation

from docgen.application import load_targets
from docgen.project.starters import init_project


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_variable_edits_preflight_every_reference_and_preserve_failed_input(tmp_path):
    from docgen.interfaces.workspace import Workspace

    values = write(tmp_path / "values.json", {"name": "First"})
    source = write(tmp_path / "document.json", {
        "kind": "document", "variables": "values.json",
        "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{name}}"}]}],
    })
    state = Workspace()
    state.open(tmp_path)
    edit = state.edit("variables")
    assert edit.path == values.resolve()
    before = values.read_bytes()
    with pytest.raises(ValueError, match="name"):
        edit.save("{}")
    assert values.read_bytes() == before
    assert load_targets(source)[0].config.variables == {"name": "First"}
    edit.save('{"name": "Second"}')
    assert load_targets(source)[0].config.variables == {"name": "Second"}
    assert json.loads(source.read_text())["variables"] == "values.json"


def test_invalid_profile_or_concurrent_edit_never_destroys_source(tmp_path):
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, "presentation")
    edit = state.edit("style_profile")
    before = edit.path.read_bytes()
    with pytest.raises(ValueError):
        edit.save('{"kind":"presentation_style","text_margin_inches":5000}')
    assert edit.path.read_bytes() == before
    edit.path.write_text('{"kind":"presentation_style","font_name":"Verdana"}')
    with pytest.raises(ValueError):
        edit.save('{"kind":"presentation_style","font_name":"Arial"}')
    assert load_targets(tmp_path)[0].config.style_profile.font_name == "Verdana"


def test_edited_asset_replaced_by_symlink_cannot_escape(tmp_path):
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path / "root", "presentation")
    edit = state.edit("style_profile")
    other = tmp_path / "outside.json"
    before = edit.path.read_bytes()
    other.write_bytes(before)
    edit.path.unlink()
    edit.path.symlink_to(other)
    with pytest.raises(ValueError):
        edit.save('{"kind":"presentation_style","font_name":"Some Font"}')
    assert other.read_bytes() == before


def test_presentation_tool_can_only_create_or_build_its_own_format(tmp_path):
    from docgen.interfaces.workspace import Workspace

    state = Workspace("presentation")
    with pytest.raises(ValueError):
        state.create(tmp_path / "not-allowed", "document")
    assert not (tmp_path / "not-allowed").exists()
    state.create(tmp_path / "slides", "presentation")
    with pytest.raises(ValueError):
        state.perform("build", "document")
    assert not list(tmp_path.rglob("*.docx"))


def test_interactive_create_check_and_build(tmp_path):
    from textual.widgets import Input, Log, Select, Tree

    from docgen.interfaces.interactive import DocgenApp

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test(size=(90, 28)) as pilot:
            await pilot.click("#new")
            app.screen.query_one("#path", Input).value = str(tmp_path / "talk")
            app.screen.query_one("#template", Select).value = "presentation"
            await pilot.click("#confirm")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert (tmp_path / "talk" / "presentation.json").is_file()
            assert app.query_one(Tree).root.children
            await pilot.press("f6")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert "Ошибок" in "\n".join(app.query_one(Log).lines)
            await pilot.click("#build")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert len(Presentation(tmp_path / "talk" / "presentation.pptx").slides) == 2

    asyncio.run(journey())


def test_interactive_select_target_and_edit_inline_variables(tmp_path):
    from textual.widgets import Select, TextArea

    from docgen.interfaces.interactive import DocgenApp

    write(tmp_path / "document.json", {
        "kind": "document", "variables": {"title": "Original"},
        "sections": [{"type": "content", "content": [{"type": "paragraph", "text": "{{title}}"}]}],
    })
    write(tmp_path / "presentation.json", {
        "kind": "presentation", "title": "Short", "slides": [{"type": "title"}],
    })
    write(tmp_path / "project.json", {
        "kind": "project", "document": "document.json", "presentation": "presentation.json",
    })

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            app.query_one("#target", Select).value = "document"
            await pilot.click("#variables")
            app.screen.query_one(TextArea).load_text('{"title":"Updated"}')
            await pilot.press("ctrl+s")
            await app.workers.wait_for_complete()
            await pilot.pause()
            await pilot.press("f5")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert Document(tmp_path / "document.docx").paragraphs[0].text == "Updated"
            assert not (tmp_path / "presentation.pptx").exists()
            app.query_one("#target", Select).value = "all"
            await pilot.press("f5")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert len(Presentation(tmp_path / "presentation.pptx").slides) == 1

    asyncio.run(journey())


def test_open_invalid_project_keeps_previous_selection(tmp_path):
    from textual.widgets import Input, Log, Select

    from docgen.interfaces.interactive import DocgenApp

    source = init_project(tmp_path / "initial", "document")

    async def journey():
        app = DocgenApp(source, "document")
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            await pilot.press("f2")
            app.screen.query_one("#path", Input).value = str(tmp_path / "missing.json")
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert "missing.json" in "\n".join(app.query_one(Log).lines)
            assert app.query_one("#target", Select).value == "document"
            await pilot.press("f5")
            await app.workers.wait_for_complete()
            assert source.with_suffix(".docx").exists()

    asyncio.run(journey())


def test_terminal_vsu_template_has_two_targets_and_html(tmp_path):
    from textual.widgets import Input, Log, Select

    from docgen.interfaces.interactive import DocgenApp

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test(size=(72, 26)) as pilot:
            await pilot.press("f3")
            app.screen.query_one("#template", Select).value = "vsu/diploma-work@1"
            app.screen.query_one("#path", Input).value = str(tmp_path / "thesis")
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert app.query_one("#target", Select).value == "all"
            await pilot.press("f7")
            await app.workers.wait_for_complete()
            assert (tmp_path / "thesis/output/defense.html").is_file()
            assert (tmp_path / "thesis/output/diploma.html").is_file()
            assert all("F3" not in line for line in app.query_one(Log).lines)

    asyncio.run(journey())


def test_desktop_build_selection_and_edit_variables(tmp_path):
    # Tk and Matplotlib's macOS backend both own NSApplication. A CLI process
    # normally only initializes one, and this test needs that same isolation.
    import subprocess
    import sys

    pytest.importorskip("tkinter")
    result = subprocess.run(
        [sys.executable, "-c", """
from pathlib import Path
from runpy import run_path
import sys
run_path(sys.argv[1])["_desktop_demo"](Path(sys.argv[2]))
""", __file__, str(tmp_path)], capture_output=True, text=True, timeout=30,
    )
    if result.returncode == 77:
        pytest.skip("Tk requires an available desktop display")
    assert result.returncode == 0, result.stderr


def _desktop_demo(tmp_path):
    import time
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        raise SystemExit(77)
    root.withdraw()
    try:
        from docgen.interfaces.desktop import Desktop

        source = init_project(tmp_path, "project", "research")
        interface = Desktop(root, source)
        assert interface.tree.get_children() and len(interface.state.projects) == 2
        interface.selector.current(1)
        interface.export()
        options = root.nametowidget(".export")
        options.withdraw()
        engine = options.nametowidget("engine")
        assert engine.current() == 0
        engine.set("PDF · LibreOffice")
        assert engine.current() >= 1
        options.nametowidget("report").invoke()
        options.nametowidget("run").invoke()
        deadline = time.monotonic() + 15
        while interface.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(.02)
        assert (tmp_path / "output/report.docx").is_file()
        assert (tmp_path / "output/validation-report.html").is_file()
        assert not (tmp_path / "output/defense.pptx").exists()
        interface.perform("variables")
        editor = root.nametowidget(".editor")
        editor.withdraw()
        text = editor.nametowidget("json")
        text.replace("1.0", "end", text.get("1.0", "end").replace("Имя Отчество Фамилия", "Тест"))
        editor.nametowidget("save").invoke()
        assert json.loads((tmp_path / "variables.json").read_text())["author"]["name"] == "Тест"
    finally:
        root.destroy()


def test_terminal_exports_extra_files_for_selected_target(tmp_path):
    from textual.widgets import Checkbox, Select

    from docgen.interfaces.interactive import DocgenApp

    init_project(tmp_path, "project", "research")

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test() as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            app.query_one("#target", Select).value = "presentation"
            await pilot.press("f8")
            for key in ["charts", "html", "report"]:
                app.screen.query_one(f"#{key}", Checkbox).value = True
            await pilot.click("#export-files")
            await app.workers.wait_for_complete()
            folder = tmp_path / "output"
            assert (folder / "defense.pptx").is_file()
            assert (folder / "defense.html").is_file()
            assert (folder / "charts/chart-001.png").is_file()
            assert (folder / "validation-report.html").is_file()
            assert not (folder / "report.docx").exists()
            assert not list(folder.glob("*.pdf"))

    asyncio.run(journey())


def test_workspace_refreshes_after_external_change_and_returns_current_previews(tmp_path):
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, "presentation")
    source = tmp_path / "presentation.json"
    old = json.loads(source.read_text())
    old["slides"].append({"type": "thanks", "title": "End"})
    write(source, old)
    state.perform("validate")
    assert len(state.projects[0].config.slides) == 3
    state.perform("preview")
    assert state.previews == [tmp_path.resolve() / "presentation.html"]
    state.perform("build")
    assert state.previews == []
