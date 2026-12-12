"""Source-level editing in the terminal."""

import asyncio

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.containers import Grid, Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, OptionList, Select, Static, TextArea

from .structure import Structure, label
from .workspace import ERRORS


class ConfirmDelete(ModalScreen):
    BINDINGS = [("escape", "cancel", "Назад")]

    def __init__(self, name):
        super().__init__()
        self.name_to_delete = name

    def compose(self):
        with Vertical(classes="dialog"):
            yield Static("Удалить элемент?", classes="heading")
            yield Static(self.name_to_delete, markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Отмена", id="keep")
                yield Button("Удалить", variant="error", id="confirm-remove")

    def action_cancel(self):
        self.dismiss(False)

    def on_button_pressed(self, event):
        event.stop()
        self.dismiss(event.button.id == "confirm-remove")


class StructureEditor(ModalScreen):
    BINDINGS = [("escape", "cancel", "Назад"), ("ctrl+s", "save", "Сохранить")]

    CSS = """
    StructureEditor #outline {width: 98%; height: 97%; padding: 0 1}
    StructureEditor #menus {height: 3}
    StructureEditor #category {width: 3fr}
    StructureEditor #preset {width: 2fr}
    StructureEditor #entries {width: 35%; margin-right: 1}
    StructureEditor #split {height: 1fr}
    StructureEditor #item {width: 1fr; height: 100%}
    StructureEditor #outline-buttons {height: 3; grid-size: 7 1; grid-columns: 2fr 2fr 1fr 1fr 2fr 2fr 2fr}
    StructureEditor #outline-buttons Button {width: 1fr; min-width: 5}
    StructureEditor #feedback {height: auto; max-height: 3; overflow-y: auto}
    StructureEditor #filename {height: 1; text-overflow: ellipsis; color: #91abc6}
    """

    def __init__(self, view: Structure):
        super().__init__()
        self.view = view
        self.changed_source = False
        self.busy = False

    def compose(self) -> ComposeResult:
        with Vertical(id="outline", classes="dialog"):
            with Horizontal(id="menus"):
                yield Select(
                    [(Text(title), key) for key, title in self.view.menu.items()],
                    value=self.view.key,
                    allow_blank=False,
                    id="category",
                )
                yield Select([(f"+ {key}", key) for key in self.view.presets], allow_blank=False, id="preset")
            yield Static("", id="filename", markup=False)
            with Horizontal(id="split"):
                yield OptionList(id="entries")
                yield TextArea(id="item", show_line_numbers=True)
            yield Static("", id="feedback", markup=False)
            with Grid(id="outline-buttons"):
                yield Button("+ Новый", id="insert")
                yield Button("Внутрь", id="inside")
                yield Button("↑", id="earlier")
                yield Button("↓", id="later")
                yield Button("Удалить", id="remove")
                yield Button("Записать", id="commit", variant="primary")
                yield Button("Назад", id="back")

    def on_mount(self):
        self.refresh_list()

    def refresh_list(self, message=None):
        select = self.query_one("#category", Select)
        with select.prevent(Select.Changed):
            select.set_options([(Text(title), key) for key, title in self.view.menu.items()])
            select.value = self.view.key
        preset = self.query_one("#preset", Select)
        with preset.prevent(Select.Changed):
            preset.set_options([(f"+ {key}", key) for key in self.view.presets])
        selection = self.query_one("#entries", OptionList)
        selection.set_options([Text(f"{i + 1}  {label(item)}") for i, item in enumerate(self.view.items)])
        selection.highlighted = self.view.index
        self.refresh_item(message)

    def refresh_item(self, message=None):
        view = self.view
        self.query_one("#filename", Static).update(str(view.collection.path))
        editor = self.query_one(TextArea)
        editor.load_text(view.text)
        editor.disabled = view.item is None
        self.query_one("#insert").disabled = view.collection.markdown or view.adding
        self.query_one("#preset").disabled = view.collection.markdown or view.adding
        self.query_one("#commit").disabled = view.item is None
        self.query_one("#inside").disabled = not view.child or view.adding
        self.query_one("#remove").disabled = view.collection.markdown or view.item is None or view.adding
        self.query_one("#earlier").disabled = not view.index or view.adding
        self.query_one("#later").disabled = view.index in (None, len(view.items) - 1) or view.adding
        self.message(message or "Enter  Выбрать     Ctrl+S  Сохранить     Esc  Отменить или выйти")

    def message(self, text):
        self.query_one("#feedback", Static).update(text)

    def dirty(self):
        return self.view.adding or self.query_one(TextArea).text != self.view.text

    def can_navigate(self):
        if self.busy:
            return False
        if self.dirty():
            self.message("Сначала сохраните изменения (Ctrl+S) или отмените их (Esc).")
            return False
        return True

    def on_select_changed(self, event: Select.Changed):
        event.stop()
        if event.select.id != "category" or event.value == self.view.key or event.value not in self.view.menu:
            return
        if self.can_navigate():
            try:
                self.view.open(event.value)
            except ERRORS as error:
                self.message(str(error))
            else:
                self.refresh_list()
                return
        event.select.value = self.view.key

    def on_option_list_option_selected(self, event: OptionList.OptionSelected):
        if self.can_navigate():
            self.view.select(event.option_index)
            self.refresh_item()
            self.query_one(TextArea).focus()
        else:
            event.option_list.highlighted = self.view.index

    def action_cancel(self):
        if not self.busy:
            if self.dirty():
                self.view.select(self.view.index or 0)
                self.refresh_item("Изменения отменены.")
            else:
                self.dismiss(self.changed_source)

    def action_save(self):
        if not self.busy and self.view.item is not None:
            self._apply(self.view.write, self.query_one(TextArea).text)

    @work
    async def _apply(self, function, *args):
        if self.busy:
            return
        self.busy = True
        content = self.query_one("#outline")
        content.disabled = True
        self.message("Проверяю проект…")
        try:
            await asyncio.to_thread(function, *args)
        except ERRORS as error:
            self.message(str(error))
        else:
            self.changed_source = True
            self.refresh_list("Сохранено. Входные файлы проверены.")
        finally:
            self.busy = False
            content.disabled = False

    def on_button_pressed(self, event: Button.Pressed):
        event.stop()
        key = event.button.id
        if key == "back":
            self.action_cancel()
        elif key == "commit":
            self.action_save()
        elif self.can_navigate():
            if key == "insert":
                try:
                    self.view.create(self.query_one("#preset", Select).value)
                except ERRORS as error:
                    self.message(str(error))
                else:
                    self.refresh_item("Новый элемент. При сохранении будет добавлен в конец списка.")
                    self.query_one(TextArea).focus()
            elif key in ("earlier", "later"):
                self._apply(self.view.move, self.view.index + (1 if key == "later" else -1))
            elif key == "inside":
                self.query_one("#category", Select).value = self.view.child
            elif key == "remove":
                self.app.push_screen(ConfirmDelete(label(self.view.item)), self._confirmed)

    def _confirmed(self, confirmed):
        if confirmed:
            self._apply(self.view.remove)
