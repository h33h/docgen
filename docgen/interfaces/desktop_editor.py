"""Desktop source editor with parameter fields, a structure list and in-memory previews."""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import messagebox, ttk

from .desktop_preview import Preview
from .editing import json_text
from .structure import Structure, label
from .workspace import ERRORS

_LABELS = {
    "type": "Тип",
    "title": "Заголовок",
    "subtitle": "Подзаголовок",
    "text": "Текст",
    "notes": "Заметки",
    "id": "Идентификатор",
    "role": "Роль",
    "tags": "Теги",
    "slot": "Область",
    "caption": "Подпись",
    "note": "Примечание",
    "level": "Уровень",
    "ref": "Ресурс",
    "source": "Источник",
    "content_file": "Файл содержимого",
    "duration_seconds": "Время, с",
    "code": "Код",
    "language": "Язык",
    "line_numbers": "Нумерация строк",
    "lines_per_page": "Строк на страницу",
    "break_before_lines": "Разрывы перед строками",
    "expression": "Формула",
    "format": "Формат",
    "punctuation": "Знак препинания",
    "explanations": "Пояснения",
    "explanations_prefix": "Префикс пояснений",
    "variant": "Вариант",
    "attribution": "Авторство",
    "subfigures": "Подрисунки",
    "columns": "Колонок",
    "entries": "Термины",
    "term": "Термин",
    "definition": "Определение",
    "sort": "Сортировка",
    "layout": "Макет",
    "number": "Номер",
    "markup": "Разметка",
    "math": "Формулы",
    "list_style": "Стиль списка",
    "include_in_toc": "В оглавлении",
    "numbered": "Нумерация",
    "appendix_status": "Статус приложения",
    "items": "Элементы",
    "left": "Левая колонка",
    "right": "Правая колонка",
    "left_title": "Заголовок слева",
    "right_title": "Заголовок справа",
    "components": "Компоненты",
    "width_inches": "Ширина, дюймы",
    "rows_per_page": "Строк на страницу",
    "break_before_rows": "Разрывы перед строками",
    "number_columns": "Нумеровать столбцы",
    "repeat_column_numbers": "Повторять номера столбцов",
    "column_alignments": "Выравнивание столбцов",
    "zebra_fill_color": "Цвет зебры",
    "highlight_rows": "Выделенные строки",
    "highlight_columns": "Выделенные столбцы",
}


class StructureWindow:
    def __init__(self, desktop, target, *, initial_key: str | None = None, initial_index: int = 0):
        self.desktop = desktop
        self.view = Structure(desktop.state, target, initial_key=initial_key, initial_index=initial_index)
        self.drag_index = self.drag_slot = None
        self.pending = None
        window = self.window = tk.Toplevel(desktop.root, name="structure")
        window.title("docgen · Структура и содержимое")
        window.geometry("1140x684")
        window.minsize(860, 500)
        window.transient(desktop.root)
        window.grab_set()
        window.protocol("WM_DELETE_WINDOW", self.close)
        bar = ttk.Frame(window, padding=(12, 12, 12, 6))
        bar.pack(fill="x")
        self.menu = ttk.Combobox(bar, state="readonly", width=39)
        self.menu.pack(side="left")
        self.menu.bind("<<ComboboxSelected>>", self._category)
        self.inside = ttk.Button(bar, text="Открыть содержимое", command=lambda: self.open(self.view.child))
        self.inside.pack(side="left", padx=8)
        for text, command in (("Закрыть", self.close), ("Сохранить", self.save), ("Просмотр", self.preview)):
            ttk.Button(bar, text=text, command=command).pack(side="right", padx=2)
        self.filename = ttk.Label(window, padding=(14, 0, 14, 8))
        self.filename.pack(fill="x")
        self.status = ttk.Label(window, padding=(14, 6, 14, 10), wraplength=800)
        self.status.pack(side="bottom", fill="x")
        body = ttk.Panedwindow(window, orient="horizontal")
        body.pack(fill="both", expand=True, padx=12)
        sidebar = ttk.Frame(body, padding=(0, 0, 6, 0))
        body.add(sidebar, weight=1)
        self.buttons = {}
        actions = ttk.Frame(sidebar)
        actions.pack(side="bottom", fill="x", pady=(6, 0))
        self.preset = ttk.Combobox(sidebar, state="readonly")
        self.preset.pack(side="bottom", fill="x", pady=(6, 0))
        for name, title, function, width in (
            ("add", "+ Новый", self.add, 7),
            ("up", "↑", lambda: self.move(self.view.index - 1), 2),
            ("down", "↓", lambda: self.move(self.view.index + 1), 2),
            ("remove", "Удалить", self.remove, 7),
        ):
            button = ttk.Button(actions, text=title, command=function, width=width)
            button.pack(side="left", expand=True, fill="x")
            self.buttons[name] = button
        self.tree = ttk.Treeview(sidebar, show="tree", selectmode="browse")
        self.tree.column("#0", width=233)
        self.tree.tag_configure("drop", background="#abd9d9")
        scroll = ttk.Scrollbar(sidebar, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._select)
        self.tree.bind("<Double-1>", lambda event: self.open(self.view.child))
        self.tree.bind("<ButtonPress-1>", self._press)
        self.tree.bind("<B1-Motion>", self._motion)
        self.tree.bind("<ButtonRelease-1>", self._drop)

        middle = ttk.Frame(body, padding=(6, 0))
        body.add(middle, weight=2)
        self.raw = tk.BooleanVar(master=window, value=False)
        self.toggle = ttk.Checkbutton(middle, text="Исходный JSON", variable=self.raw, command=self._switch)
        self.toggle.pack(anchor="w", pady=(0, 6))
        self.json = tk.Text(middle, font="TkFixedFont", width=32, wrap="word", undo=True, padx=8, pady=8)
        self.scroll = ttk.Frame(middle)
        fields_canvas = self.fields_canvas = tk.Canvas(self.scroll, width=312, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.scroll, command=fields_canvas.yview)
        scrollbar.pack(side="right", fill="y")
        fields_canvas.configure(yscrollcommand=scrollbar.set)
        fields_canvas.pack(fill="both", expand=True)
        self.form = ttk.Frame(fields_canvas)
        pane = fields_canvas.create_window(0, 0, window=self.form, anchor="nw")
        self.form.bind(
            "<Configure>", lambda e: fields_canvas.configure(scrollregion=fields_canvas.bbox("all"))
        )
        fields_canvas.bind("<Configure>", lambda e: fields_canvas.itemconfigure(pane, width=e.width))

        right = ttk.Frame(body, padding=(6, 0, 0, 0))
        body.add(right, weight=3)
        ttk.Label(right, text="Эскиз · обновить по F7", font="TkHeadingFont").pack(anchor="w", pady=(0, 8))
        self.canvas = Preview(right)
        scroll = ttk.Scrollbar(right, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._start_slot)
        self.canvas.bind("<B1-Motion>", self._hover_slot)
        self.canvas.bind("<ButtonRelease-1>", self._drop_slot)
        self.canvas.bind("<Configure>", self._schedule)
        window.bind("<Control-s>", lambda event: self.save())
        window.bind("<Command-s>", lambda event: self.save())
        window.bind("<F7>", lambda event: self.preview())
        window.bind("<Escape>", lambda event: self.cancel())
        self.refresh()

    def message(self, text):
        self.status.configure(text=text[:440])

    def _category(self, event):
        self.open(list(self.view.menu)[self.menu.current()])

    def open(self, key):
        if not key:
            return
        if self._clean():
            try:
                self.view.open(key)
            except ERRORS as error:
                self.message(str(error))
            else:
                self.refresh()
                return
        self.menu.current(list(self.view.menu).index(self.view.key))

    def refresh(self):
        view = self.view
        self.menu.configure(values=list(view.menu.values()))
        self.menu.current(list(view.menu).index(view.key))
        self.preset.configure(values=list(view.presets))
        self.preset.current(0)
        self.filename.configure(text=str(view.collection.path))
        self.tree.delete(*self.tree.get_children())
        for i, item in enumerate(view.items):
            self.tree.insert("", "end", iid=str(i), text=f"{i + 1}   {label(item)}")
        self._restore_selection()
        self._fields()

    def _restore_selection(self):
        if self.view.index is not None:
            pos = str(self.view.index)
            self.tree.selection_set(pos)
            self.tree.focus(pos)
            self.tree.see(pos)

    def _select(self, event):
        if self.tree.selection():
            index = int(self.tree.selection()[0])
            if self.view.index != index:
                if not self._clean():
                    self._restore_selection()
                    return
                self.view.select(index)
                self._fields()

    def _fields(self):
        view = self.view
        self.raw.set(False)
        self.json.pack_forget()
        self.scroll.pack(fill="both", expand=True)
        self.toggle.configure(
            state="normal" if view.item is not None and not view.collection.markdown else "disabled"
        )
        self.preset.configure(state="disabled" if view.collection.markdown or view.adding else "readonly")
        self.inside.configure(state="normal" if view.child and not view.adding else "disabled")
        for name, allowed in (
            ("add", True),
            ("remove", view.index is not None),
            ("up", bool(view.index)),
            ("down", view.index not in (None, len(view.items) - 1)),
        ):
            self.buttons[name].configure(
                state="normal" if allowed and not view.collection.markdown and not view.adding else "disabled"
            )
        self._populate(view.item or {})
        self.canvas.reset()
        self._schedule()
        if view.adding:
            self.message("Новый элемент. При сохранении будет добавлен в конец списка.")
        elif view.collection.subject == "components":
            self.message(
                "Перетащите элемент в другую область на эскизе. Занятые области поменяются содержимым."
            )
        else:
            self.message(
                "Перетащите строку для смены порядка. Ctrl+S сохраняет изменения. Esc отменяет ввод."
            )

    def _populate(self, item):
        for child in self.form.winfo_children():
            child.destroy()
        self.fields = {}
        self.values = item
        self.fields_canvas.yview_moveto(0)
        if not item:
            ttk.Label(self.form, text="Добавьте первый элемент").pack(pady=14)
        for key, value in item.items():
            if self.view.collection.markdown and key == "type":
                continue
            title = _LABELS.get(key, key) + ("" if isinstance(value, str) else " · JSON")
            ttk.Label(self.form, text=title, font="TkHeadingFont").pack(anchor="w", pady=(6, 3))
            text = value if isinstance(value, str) else json_text(value).strip()
            multiline = (
                key in ("text", "notes", "code", "expression", "attribution", "definition")
                or isinstance(value, (list, dict))
                or "\n" in text
            )
            if multiline:
                height = 22 if self.view.collection.markdown else min(12, max(5, text.count("\n") + 2))
                widget = tk.Text(self.form, height=height, width=10, wrap="word", undo=True, padx=5, pady=5)
                widget.insert("1.0", text)
            else:
                widget = ttk.Entry(self.form)
                widget.insert(0, text)
            widget.pack(fill="x", padx=(0, 6), pady=(0, 6))
            self.fields[key] = widget

    def _object(self):
        result = self.values.copy()
        for key, field in self.fields.items():
            value = field.get("1.0", "end-1c") if isinstance(field, tk.Text) else field.get()
            result[key] = value if isinstance(result[key], str) else json.loads(value)
        return result

    def _switch(self):
        try:
            if self.raw.get():
                self.json.replace("1.0", "end", json_text(self._object()))
                self.scroll.pack_forget()
                self.json.pack(fill="both", expand=True)
            else:
                item = json.loads(self.json.get("1.0", "end-1c"))
                if not isinstance(item, dict):
                    raise ValueError("Нужен JSON-объект.")
                self._populate(item)
                self.json.pack_forget()
                self.scroll.pack(fill="both", expand=True)
        except ERRORS as error:
            self.raw.set(not self.raw.get())
            self.message(str(error))

    def _item(self):
        if self.raw.get():
            return json.loads(self.json.get("1.0", "end-1c"))
        return self._object()

    def _clean(self):
        try:
            if not self.view.adding and (self.view.item is None or self._item() == self.view.item):
                return True
        except ValueError:
            pass
        self.message("Сначала сохраните изменения (Ctrl+S) или отмените их (Esc).")
        return False

    def _schedule(self, event=None):
        if self.pending:
            self.window.after_cancel(self.pending)
        self.pending = self.window.after(150, self.preview)

    def preview(self):
        if self.pending:
            self.window.after_cancel(self.pending)
            self.pending = None
        if self.view.item is None:
            return
        try:
            collection = self.view.collection
            project, index = collection.preview(None if self.view.adding else self.view.index, self._item())
            self.canvas.show(collection, project, index)
        except (*ERRORS, tk.TclError) as error:
            self.canvas.reset()
            self.message(str(error))

    def _perform(self, function, *args):
        try:
            function(*args)
        except ERRORS as error:
            self.message(str(error))
            return
        self.refresh()
        self.message("Изменения сохранены. Проект проверен.")

    def save(self):
        if self.view.item is None:
            return
        try:
            value = self._item()
            text = value["text"] if self.view.collection.markdown else json_text(value)
        except ERRORS as error:
            self.message(str(error))
            return
        self._perform(self.view.write, text)

    def add(self):
        if self._clean():
            try:
                self.view.create(self.preset.get())
            except ERRORS as error:
                self.message(str(error))
            else:
                self._fields()

    def remove(self):
        if self._clean() and messagebox.askyesno(
            "Удалить элемент?", label(self.view.item), parent=self.window
        ):
            self._perform(self.view.remove)

    def move(self, destination):
        if self._clean():
            self._perform(self.view.move, destination)

    def _press(self, event):
        self.drag_index = self.tree.identify_row(event.y)

    def _motion(self, event):
        if self.drag_index:
            row = self.tree.identify_row(event.y)
            for i in self.tree.get_children():
                self.tree.item(i, tags=("drop",) if row == i else ())
            return "break"

    def _drop(self, event):
        index, self.drag_index = self.drag_index, None
        row = self.tree.identify_row(event.y)
        for i in self.tree.get_children():
            self.tree.item(i, tags=())
        if row and index and row != index and self._clean():
            self.view.select(int(index))
            self._perform(self.view.move, int(row))

    def _start_slot(self, event):
        self.drag_slot = self.canvas.slot_at(event)
        if self.drag_slot:
            self.canvas.configure(cursor="fleur")

    def _hover_slot(self, event):
        if self.drag_slot:
            target = self.canvas.slot_at(event)
            for slot in self.canvas.slots:
                self.canvas.itemconfigure("slot:" + slot, width=3 if slot == target else 1)

    def _drop_slot(self, event):
        start, self.drag_slot = self.drag_slot, None
        self.canvas.configure(cursor="")
        end = self.canvas.slot_at(event)
        for slot in self.canvas.slots:
            self.canvas.itemconfigure("slot:" + slot, width=1)
        if start and end and start != end and self._clean():

            def move():
                self.view.collection.move_slot(start, end)
                self.view.reload(next(i for i, item in enumerate(self.view.items) if item["slot"] == start))

            self._perform(move)

    def cancel(self):
        if self._clean():
            self.close()
        else:
            self.view.select(self.view.index or 0)
            self._fields()

    def close(self):
        if not self._clean() and not messagebox.askyesno(
            "Закрыть редактор?", "Отменить несохранённые изменения?", parent=self.window
        ):
            return
        if self.pending:
            self.window.after_cancel(self.pending)
        self.window.destroy()
        self.desktop.open(self.desktop.state.source, keep_profile=True)
