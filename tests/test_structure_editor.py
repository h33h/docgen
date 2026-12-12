"""User journeys through source-level collection editors."""

import asyncio
import json
import subprocess
import sys

import pytest

from docgen.project.starters import init_project


def test_terminal_edits_block_and_moves_section_without_rewriting_variables(tmp_path):
    from textual.widgets import Select, TextArea

    from docgen.interfaces.interactive import DocgenApp

    init_project(tmp_path, "project", "research")

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test(size=(98, 32)) as pilot:

            async def settle():
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()

            await settle()
            await pilot.press("f4")
            await settle()
            assert app.screen is not app.screen_stack[0]
            category = app.screen.query_one("#category", Select)
            category.value = "blocks.0"
            await settle()
            editor = app.screen.query_one("#item", TextArea)
            assert json.loads(editor.text)["id"] == "aim"
            editor.load_text('{"type":"paragraph","id":"aim","text":"New {{title}}"}')
            await pilot.press("ctrl+s")
            await settle()
            intro = tmp_path / "content/intro.json"
            assert json.loads(intro.read_text())[0]["text"] == "New {{title}}"
            app.screen.query_one("#preset", Select).value = "Список"
            await pilot.click("#insert")
            await pilot.pause()
            assert json.loads(editor.text)["type"] == "bullet_list"
            editor.load_text('{"type":"paragraph","text":"Added"}')
            await pilot.click("#commit")
            await settle()
            assert json.loads(intro.read_text())[-1]["text"] == "Added"
            await pilot.click("#earlier")
            await settle()
            assert json.loads(intro.read_text())[1]["text"] == "Added"
            await pilot.click("#remove")
            await pilot.pause()
            await pilot.click("#confirm-remove")
            await settle()
            assert len(json.loads(intro.read_text())) == 2
            category.value = "sections"
            await settle()
            await pilot.click("#later")
            await settle()
            assert json.loads((tmp_path / "structure.json").read_text())["sections"][1]["role"] == "intro"
            await pilot.press("escape")
            await settle()
            assert app.screen is app.screen_stack[0]

    asyncio.run(journey())


def test_terminal_invalid_user_json_stays_open_for_correction(tmp_path):
    from textual.widgets import TextArea

    from docgen.interfaces.interactive import DocgenApp

    source = init_project(tmp_path, "presentation")
    before = source.read_bytes()

    async def journey():
        app = DocgenApp(tmp_path)
        async with app.run_test(size=(74, 25)) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            await pilot.click("#structure")
            await pilot.pause()
            assert app.screen is not app.screen_stack[0]
            editor = app.screen.query_one("#item", TextArea)
            bad = '{"type":"text","title":"A","ttext":"B"}'
            editor.load_text(bad)
            await pilot.press("ctrl+s")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert source.read_bytes() == before and editor.text == bad
            editor.load_text('{"type":"text","title":"A","text":"B"}')
            await pilot.press("ctrl+s")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert json.loads(source.read_text())["slides"][0]["text"] == "B"

    asyncio.run(journey())


def test_tk_source_preview_form_and_drag_drop(tmp_path):
    pytest.importorskip("tkinter")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
from pathlib import Path
from runpy import run_path
import sys
run_path(sys.argv[1])["_desktop_editor"](Path(sys.argv[2]))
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


def _desktop_editor(folder):
    import tkinter as tk

    try:
        root = tk.Tk()
    except tk.TclError:
        raise SystemExit(77)
    root.withdraw()
    try:
        from docgen.interfaces.desktop import Desktop

        source = init_project(folder, "project", "research")
        profile = folder / "styles/document.json"
        profile.write_text(json.dumps({
            "kind": "document_style",
            "styles": {"body": {"font_name": "Verdana", "color": "#2C5861", "italic": True}},
        }))
        app = Desktop(root, source)
        panel = app.structure()
        panel.window.wm_transient("")
        panel.window.attributes("-alpha", 0.0)
        panel.window.deiconify()
        panel.window.update()
        assert panel.tree.get_children() == ("0", "1", "2")
        panel.open("blocks.0")
        field = panel.fields["text"]
        field.replace("1.0", "end", "Revised {{title}}")
        panel.preview()
        canvas = panel.canvas
        text_item = next(
            i for i in canvas.find_all()
            if canvas.type(i) == "text" and "Revised " in canvas.itemcget(i, "text")
        )
        assert canvas.itemcget(text_item, "fill") == "#2C5861"
        font = canvas.itemcget(text_item, "font")
        assert "Verdana" in font and "italic" in font
        assert "Revised" not in (folder / "content/intro.json").read_text()
        panel.save()
        assert json.loads((folder / "content/intro.json").read_text())[0]["text"] == "Revised {{title}}"
        panel.open("sections")
        panel.window.update()
        tree = panel.tree
        _, y1, _, h1 = tree.bbox("0")
        _, y2, _, h2 = tree.bbox("1")
        tree.event_generate("<ButtonPress-1>", x=50, y=y1 + h1 // 2)
        tree.event_generate("<B1-Motion>", x=50, y=y2 + h2 // 2)
        tree.event_generate("<ButtonRelease-1>", x=50, y=y2 + h2 // 2)
        panel.window.update()
        assert json.loads((folder / "structure.json").read_text())["sections"][1]["role"] == "intro"
        panel.open("charts")
        panel.preset.set("Круговая")
        panel.add()
        assert panel.fields["type"].get() == "pie"
        panel.cancel()
        panel.preview()
        assert any(canvas.type(item) == "image" for item in canvas.find_all())
        panel.close()
        app.selector.current(2)
        panel = app.structure()
        panel.window.wm_transient("")
        panel.window.attributes("-alpha", 0.0)
        panel.window.deiconify()
        panel.open("components.3")
        panel.window.update()
        panel.preview()
        canvas = panel.canvas
        left = canvas.bbox("slot:left")
        right = canvas.bbox("slot:right")
        assert left and right
        x1, x2 = (left[0] + left[2]) // 2, (right[0] + right[2]) // 2
        y = (left[1] + left[3]) // 2
        canvas.event_generate("<ButtonPress-1>", x=x1, y=y)
        canvas.event_generate("<B1-Motion>", x=x2, y=y)
        canvas.event_generate("<ButtonRelease-1>", x=x2, y=y)
        panel.window.update()
        elements = json.loads((folder / "content/slides.json").read_text())[3]["components"]
        assert [item["slot"] for item in elements] == ["right", "left"]
    finally:
        root.destroy()


def test_preview_only_selected_source_slide_follows_expanded_outline(tmp_path):
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, "research")
    state.collection("slides").apply("add", 0, {"type": "outline"})
    source = tmp_path / "content/slides.json"
    before = source.read_bytes()
    proposed = {"type": "text", "title": "Changed", "text": "{{metric:after}}"}
    preview, index = state.collection("slides").preview(1, proposed)
    assert preview.config.slides[index].title == "Changed"
    assert preview.config.slides[index].text == "93.3"
    assert source.read_bytes() == before


def test_free_component_uses_actual_layout_slot(tmp_path):
    from docgen.interfaces.structure import Structure
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, "presentation")
    state.collection("slides").apply(
        "add",
        item={
            "type": "composition",
            "components": [{"type": "text", "text": "first", "slot": "left"}],
        },
    )
    view = Structure(state)
    view.open("components.2")
    view.create()
    view.write(view.text)
    assert (
        json.loads((tmp_path / "presentation.json").read_text())["slides"][2]["components"][1]["slot"]
        == "right"
    )


@pytest.mark.parametrize(
    ("target", "subject", "preset", "kind"),
    [
        ("document", "blocks.0", "Список", "bullet_list"),
        ("document", "charts", "С областями", "area"),
        ("document", "sections", "Оглавление", "toc"),
        ("presentation", "slides", "Композиция", "composition"),
        ("presentation", "slides", "Этапы", "steps"),
    ],
)
def test_insert_prepared_items_uses_live_config(target, subject, preset, kind, tmp_path):
    from docgen.interfaces.structure import Structure
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, target)
    view = Structure(state)
    view.open(subject)
    view.create(preset)
    view.write(view.text)
    assert view.collection.items[-1]["type"] == kind
    state.perform("build")
    assert (tmp_path / (target + (".pptx" if target == "presentation" else ".docx"))).stat().st_size > 0


def test_tk_extended_section_with_text_content_uses_sdk_preview(tmp_path):
    import os
    from pathlib import Path

    pytest.importorskip("tkinter")
    dist = tmp_path / "custom_sections-1.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: custom-sections\nVersion: 1\n")
    (dist / "entry_points.txt").write_text(
        "[docgen.sections]\nsubtitle = mysection:install\n[docgen.blocks]\ncounts = mysection:counts\n"
    )
    (tmp_path / "mysection.py").write_text("""
from typing import Literal
from docgen.sdk import Component

def install(base):
    class Subtitle(base):
        type: Literal['subtitle']
        content: str
    return Component(Subtitle, lambda node, ctx: ctx.doc.add_paragraph(node.content),
                     preview=lambda node: 'Title ' + node.content)

def counts(base):
    class Counts(base):
        type: Literal['counts']
        items: list[int]
    return Component(Counts, lambda node, ctx: ctx.doc.add_paragraph(str(sum(node.items))),
                     preview=lambda node: 'Total ' + str(sum(node.items)))
""")
    (tmp_path / "document.json").write_text(
        json.dumps(
            {
                "kind": "document",
                "sections": [
                    {"type": "subtitle", "content": "Project"},
                    {
                        "type": "content",
                        "content": [
                            {"type": "counts", "items": [1, 2]},
                            {"type": "paragraph", "text": "Example {{cite:a}}"},
                        ],
                    },
                ],
                "references": [{"id": "a", "text": "First"}],
            }
        )
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
from pathlib import Path
import tkinter as tk
from docgen.interfaces.workspace import Workspace
from docgen.interfaces.desktop_preview import Preview
try:
    root = tk.Tk()
except tk.TclError:
    raise SystemExit(77)
root.withdraw()
try:
    scene = Preview(root)
    state = Workspace()
    state.open(Path("."))
    sections = state.collection("sections")
    for pos, expected in enumerate((["Title Project"], ["Total 3", "Example [1]"])):
        scene.show(sections, sections.project, pos)
        actual = [scene.itemcget(i, "text") for i in scene.find_all() if scene.type(i) == "text"]
        assert actual == expected, actual
finally:
    root.destroy()
""",
        ],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=os.pathsep.join((str(tmp_path), str(Path.cwd()))),
            DOCGEN_PLUGINS="custom-sections",
        ),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode == 77:
        pytest.skip("Tk requires an available desktop display")
    assert result.returncode == 0, result.stderr


def test_insert_reused_resource_preserves_existing_implicit_reference(tmp_path):
    from docgen.interfaces.structure import Structure
    from docgen.interfaces.workspace import Workspace

    state = Workspace()
    state.create(tmp_path, "research")
    view = Structure(state)
    view.open("blocks.0")
    for choice in ("Рисунок", "Диаграмма Office", "Таблица"):
        view.create(choice)
        view.write(view.text)
    config = state.collection("sections").project.config
    new_ids = [block.id for block in config.sections[0].content[-3:]]
    assert all(new_ids) and len(set(new_ids)) == len(new_ids)
    state.perform("build")
    assert (tmp_path / "output/report.docx").stat().st_size > 0
