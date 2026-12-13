"""Keyboard and mouse project management in a local terminal."""

from __future__ import annotations

import asyncio
from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Grid, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import (
    Button,
    Checkbox,
    Footer,
    Header,
    Input,
    Log,
    OptionList,
    Select,
    Static,
    TextArea,
    Tree,
)

from .workspace import ACTIONS, ERRORS, EXTRAS, PDF_ENGINES, Edit, Workspace


class ProjectDialog(ModalScreen):
    BINDINGS = [("escape", "cancel", "Назад")]

    def __init__(self, templates=None):
        super().__init__()
        self.templates = templates

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static("Новый проект" if self.templates else "Открыть проект", classes="heading")
            if self.templates:
                yield Select(
                    [(value, key) for key, value in self.templates.items()],
                    value=next(iter(self.templates)),
                    allow_blank=False,
                    id="template",
                )
            label = "Путь к новой или пустой папке" if self.templates else "Папка или JSON-файл"
            yield Input(placeholder=label, id="path")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Отмена", id="cancel")
                yield Button("Создать" if self.templates else "Открыть", variant="primary", id="confirm")

    def on_mount(self):
        self.query_one("#path", Input).focus()

    def action_cancel(self):
        self.dismiss(None)

    def on_input_submitted(self):
        self.confirm()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "confirm":
            self.confirm()
        else:
            self.action_cancel()

    def confirm(self):
        value = self.query_one("#path", Input).value.strip()
        if not value:
            self.notify("Укажите путь", severity="warning")
            return
        preset = self.query_one("#template", Select).value if self.templates else None
        self.dismiss((Path(value), preset))


class ExportDialog(ModalScreen):
    BINDINGS = [("escape", "cancel", "Назад")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static("Дополнительно к файлам Office", classes="heading")
            for key, label in EXTRAS.items():
                yield Checkbox(label, id=key, compact=True)
            yield Select(
                [(label, key) for key, label in PDF_ENGINES.items()],
                value="default", allow_blank=False, id="pdf-engine",
            )
            with Horizontal(classes="dialog-buttons"):
                yield Button("Отмена", id="cancel")
                yield Button("Собрать", id="export-files", variant="primary")

    def action_cancel(self):
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "export-files":
            extras = tuple(c.id for c in self.query(Checkbox) if c.value)
            engine = self.query_one("#pdf-engine", Select).value
            self.dismiss((extras, None if engine == "default" else engine))
        else:
            self.action_cancel()


class Editor(ModalScreen):
    BINDINGS = [("escape", "cancel", "Отменить"), ("ctrl+s", "save", "Сохранить")]

    def __init__(self, edit: Edit, field: str):
        super().__init__()
        self.edit = edit
        self.field = field

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="edit-dialog"):
            yield Static(ACTIONS[self.field], classes="heading")
            yield Static(str(self.edit.path), markup=False, classes="file-name")
            yield TextArea(self.edit.text, show_line_numbers=True, id="json")
            yield Static("Изменения проверяются перед записью.", id="editor-status", markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Esc  Отменить", id="discard")
                yield Button("Ctrl+S  Сохранить", id="save", variant="primary")

    def on_mount(self):
        self.query_one(TextArea).focus()

    def action_cancel(self):
        if not self.query_one("#save").disabled:
            self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "save":
            self.action_save()
        else:
            self.action_cancel()

    @work
    async def action_save(self):
        save = self.query_one("#save")
        if save.disabled:
            return
        editor = self.query_one(TextArea)
        status = self.query_one("#editor-status", Static)
        editor.read_only = save.disabled = True
        status.update("Проверяю проект…")
        try:
            await asyncio.to_thread(self.edit.save, editor.text)
        except ERRORS as error:
            status.update(str(error))
            editor.read_only = save.disabled = False
            editor.focus()
        else:
            self.dismiss(self.edit.path)


class DocgenApp(App):
    TITLE = "docgen"
    SUB_TITLE = "Документы и презентации"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        ("f2", "open", "Открыть"),
        ("f3", "new", "Создать"),
        ("f4", "structure", "Структура"),
        ("f5", "task('build')", "Сборка"),
        ("f6", "task('check')", "Проверка"),
        ("f7", "task('preview')", "HTML"),
        ("f8", "export", "Экспорт"),
        ("ctrl+q", "quit", "Выход"),
    ]

    CSS = """
    Screen {background: #101923; color: #e4ecf7}
    Header, Footer {background: #1b2b3c}
    #tools {height: 3; margin: 0 1}
    Button {min-width: 10; width: 1fr}
    #tools Button {width: 12}
    #tools Select {width: 1fr}
    #location {height: 1; text-overflow: ellipsis; margin: 0 2; color: #91abc6}
    #body {margin: 1; height: 1fr}
    #tree {width: 31%; background: #152331; margin-right: 1; padding: 0 1}
    #details {width: 1fr}
    #summary {height: auto; min-height: 2; color: #77dfcc}
    #actions {grid-size: 3 3; grid-gutter: 0 1; height: auto}
    #issues {height: auto; max-height: 6; background: #18293a; margin-bottom: 1}
    #log {height: 1fr; min-height: 2; background: #152331; padding: 0 1}
    #status {height: 1; margin: 1 0 0 0; text-style: bold; color: #77dfcc}
    #status.failed {color: #ff9988}
    #build, #confirm, #save {background: #196c65; color: #ffffff}
    ModalScreen {align: center middle; background: #080e16 68%}
    .dialog {height: auto; width: 72; max-width: 96%; padding: 1 2; background: #192b3b;
             border: round #60c6b6}
    .heading {text-style: bold; margin-bottom: 1; color: #77dfcc}
    .dialog-buttons {height: 3; margin-top: 1; align-horizontal: right}
    .dialog-buttons Button {width: auto; min-width: 12; margin-left: 1}
    #edit-dialog {width: 95%; height: 95%}
    #edit-dialog .heading {margin: 0}
    .file-name {text-overflow: ellipsis; height: 1; color: #91abc6}
    #editor-status {height: auto; max-height: 4; overflow-y: auto}
    #json {height: 1fr; margin-top: 1}
    """

    def __init__(self, source: Path, tool: str | None = None):
        super().__init__()
        self.state = Workspace(tool)
        self.initial = source.expanduser()
        self.busy = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Horizontal(id="tools"):
            yield Button("Открыть", id="open")
            yield Button("Создать", id="new")
            yield Button("Структура", id="structure", disabled=True)
            yield Button("Экспорт", id="export", disabled=True)
            yield Select([("Формат", "none")], disabled=True, id="target", allow_blank=False)
            yield Select([("Профиль · по умолчанию", "")], value="", disabled=True, id="profile", allow_blank=False)
        yield Static("Локальная сборка", markup=False, id="location")
        with Horizontal(id="body"):
            yield Tree("Структура", id="tree")
            with Vertical(id="details"):
                yield Static("Создайте проект или откройте папку с конфигурацией.", id="summary")
                with Grid(id="actions", disabled=True):
                    for key, label in ACTIONS.items():
                        yield Button(label, id=key, compact=True)
                yield Static("Начало работы", id="status", markup=False)
                yield OptionList(id="issues")
                yield Log(max_lines=500, id="log")
        yield Footer()

    def on_mount(self):
        self.query_one("#tree").display = self.size.width >= 70
        self.query_one("#issues").display = False
        self.query_one(Log).write_line("F2  Выбрать папку или JSON-файл\nF3  Создать проект из шаблона")
        if self.initial.is_dir() and not any(
            (self.initial / name).is_file() for name in ("project.json", "document.json", "presentation.json")
        ):
            self.query_one("#new").focus()
        else:
            self._open((self.initial, None))

    def on_resize(self, event):
        if self.is_mounted and self.screen is self.screen_stack[0] and self.query("#tree"):
            self.query_one("#tree").display = event.size.width >= 70

    def _active(self):
        return not self.busy and self.screen is self.screen_stack[0]

    def _refresh_issues(self):
        issues_widget = self.query_one("#issues", OptionList)
        issues = self.state.last_issues
        if issues:
            issues_widget.set_options(
                [
                    Text(
                        f"{'×' if i.severity == 'error' else '!'}  {Path(i.source).name} · {i.path}  {i.message}"
                    )
                    for i in issues
                ]
            )
            issues_widget.display = True
        else:
            issues_widget.clear_options()
            issues_widget.display = False

    def _refresh_view(self):
        tree = self.query_one("#tree", Tree)
        tree.clear()
        for kind, filename, labels in self.state.structure():
            parent = tree.root.add(Text(filename), data=kind, expand=True)
            for label in labels:
                parent.add_leaf(Text(label), data=kind)
        tree.root.expand()
        target = self.query_one("#target", Select)
        previous = target.value
        choices = self.state.targets
        with target.prevent(Select.Changed):
            target.set_options([(value, key) for key, value in choices.items()])
            target.value = previous if previous in choices else next(iter(choices))
        profile = self.query_one("#profile", Select)
        profile_choices = self.state.profiles
        active_profile = self.state.profile or ""
        with profile.prevent(Select.Changed):
            profile.set_options([(value, key) for key, value in profile_choices.items()])
            profile.value = active_profile if active_profile in profile_choices else ""
        self.query_one("#location", Static).update(str(self.state.source))
        self.query_one("#summary", Static).update(self.state.summary)
        self._refresh_issues()

    def _toggle(self, busy: bool):
        self.busy = busy
        self.query_one("#actions").disabled = busy or not self.state.projects
        self.query_one("#tools").disabled = busy
        self.query_one("#export").disabled = busy or not self.state.projects
        self.query_one("#structure").disabled = busy or not self.state.projects
        self.query_one("#target").disabled = busy or len(self.state.projects) <= 1
        self.query_one("#profile").disabled = busy or len(self.state.profiles) <= 1

    def _status(self, label: str, *lines: str, error=False):
        status = self.query_one("#status", Static)
        status.update(label)
        status.set_class(error, "failed")
        self.query_one(Log).clear().write_lines(lines)

    @work
    async def _execute(self, title, function, *args, refresh=False, **kwargs):
        if not self._active():
            return
        self._toggle(True)
        self._status(title + "…")
        try:
            lines = await asyncio.to_thread(function, *args, **kwargs)
            if refresh:
                self._refresh_view()
            self._status(title, *lines)
        except ERRORS as error:
            if refresh and self.state.projects:
                profile = self.query_one("#profile", Select)
                active_profile = self.state.profile or ""
                with profile.prevent(Select.Changed):
                    profile.value = active_profile if active_profile in self.state.profiles else ""
            self._status("Ошибка", str(error), error=True)
        finally:
            self._toggle(False)

    def _open(self, choice):
        if choice:
            path, template = choice
            if template:
                self._execute("Новый проект", self.state.create, path, template, refresh=True)
            else:
                self._execute("Проект", self.state.open, path, refresh=True)

    def action_open(self):
        if self._active():
            self.push_screen(ProjectDialog(), self._open)

    def action_new(self):
        if self._active():
            self.push_screen(ProjectDialog(self.state.templates), self._open)

    def action_structure(self, target=None, initial_key: str | None = None, initial_index: int = 0):
        if self._active() and self.state.projects:
            from .structure import Structure
            from .terminal_editor import StructureEditor

            chosen_target = target if target is not None else self.query_one("#target", Select).value
            try:
                view = Structure(
                    self.state, chosen_target, initial_key=initial_key, initial_index=initial_index
                )
            except ERRORS as error:
                self._status("Ошибка", str(error), error=True)
            else:
                self.push_screen(StructureEditor(view), self._edited)

    def open_issue(self, index: int):
        """Open the structure or field editor focused on the given check issue index."""
        if not self._active() or index < 0 or index >= len(self.state.last_issues):
            return
        from .structure import resolve_issue_location

        issue = self.state.last_issues[index]
        location = resolve_issue_location(self.state, issue)
        if location is None:
            return
        kind, target, key, item_index = location
        if kind == "field":
            try:
                edit = self.state.edit(key, target)
            except ERRORS as error:
                self._status("Ошибка", str(error), error=True)
            else:
                self.push_screen(Editor(edit, key), self._edited)
        else:
            self.action_structure(target=target, initial_key=key, initial_index=item_index or 0)

    def action_export(self):
        if self._active() and self.state.projects:
            self.push_screen(ExportDialog(), self._export)

    def _export(self, options):
        if options is not None:
            target = self.query_one("#target", Select).value
            self._execute("Экспорт", self.state.perform, "build", target, *options, refresh=True)

    def _edited(self, path):
        if path:
            self._execute("Сохранено", self.state.open, self.state.source, refresh=True, keep_profile=True)

    def action_task(self, key: str):
        if not self._active() or not self.state.projects:
            return
        target = self.query_one("#target", Select).value
        if key in ("variables", "style_profile"):
            try:
                edit = self.state.edit(key, target)
            except ERRORS as error:
                self._status("Ошибка", str(error), error=True)
            else:
                self.push_screen(Editor(edit, key), self._edited)
        else:
            self._execute(ACTIONS[key], self.state.perform, key, target, refresh=True)

    def on_select_changed(self, event: Select.Changed):
        if event.select.id == "profile" and self._active() and self.state.projects:
            chosen = event.value or None
            if chosen != self.state.profile:
                self._execute("Профиль", self.state.set_profile, chosen, refresh=True)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        if event.option_list.id == "issues":
            self.open_issue(event.option_index)

    def on_tree_node_selected(self, event: Tree.NodeSelected):
        if event.node.data and self._active():
            self.query_one("#target", Select).value = event.node.data

    def on_button_pressed(self, event: Button.Pressed):
        key = event.button.id
        if key == "open":
            self.action_open()
        elif key == "new":
            self.action_new()
        elif key == "structure":
            self.action_structure()
        elif key == "export":
            self.action_export()
        elif key in ACTIONS:
            self.action_task(key)


def run(source: Path = Path("."), tool: str | None = None) -> int:
    DocgenApp(source, tool).run()
    return 0
