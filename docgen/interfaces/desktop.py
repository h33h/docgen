"""Small native Tk frontend over the same project operations as the terminal."""

import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, ttk

from .workspace import ACTIONS, ERRORS, EXTRAS, PDF_ENGINES, Workspace


def _text(parent, **kwargs):
    return tk.Text(
        parent,
        font="TkFixedFont",
        wrap="word",
        borderwidth=0,
        padx=12,
        pady=10,
        highlightthickness=1,
        **kwargs,
    )


class Desktop:
    def __init__(self, root: tk.Tk, source: Path, tool: str | None = None):
        self.root, self.state = root, Workspace(tool)
        self.busy = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        root.title("docgen · Документы и презентации")
        root.geometry("1000x640")
        root.minsize(790, 480)
        root.bind("<Destroy>", self._stop, add=True)
        bar = ttk.Frame(root, padding=(12, 12, 12, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="docgen", font=("TkDefaultFont", 20, "bold")).pack(side="left", padx=(0, 20))
        self.buttons = [
            ttk.Button(bar, text=title, command=callback)
            for title, callback in (
                ("Открыть файл", lambda: self.choose(False)),
                ("Открыть папку", lambda: self.choose(True)),
                ("Создать…", self.new),
            )
        ]
        for button in self.buttons:
            button.pack(side="left", padx=2)
        self.selector = ttk.Combobox(bar, state="disabled", width=25)
        self.selector.pack(side="right")
        self.profile_selector = ttk.Combobox(bar, state="disabled", width=22)
        self.profile_selector.pack(side="right", padx=(0, 6))
        self.profile_selector.bind("<<ComboboxSelected>>", self.select_profile)
        self.location = ttk.Label(root, text="Укажите файл или папку проекта", padding=(16, 0, 16, 8))
        self.location.pack(fill="x")
        body = ttk.Panedwindow(root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        sidebar = ttk.Frame(body)
        body.add(sidebar, weight=1)
        self.tree = ttk.Treeview(sidebar, show="tree", selectmode="browse")
        self.tree.column("#0", width=275)
        scroll = ttk.Scrollbar(sidebar, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        actions = ttk.Frame(body, padding=(12, 0, 0, 0))
        body.add(actions, weight=3)
        self.summary = ttk.Label(actions, text="Создайте первый проект из шаблона.", padding=(0, 8))
        self.summary.pack(fill="x")
        controls = ttk.Frame(actions)
        controls.pack(fill="x")
        controls.columnconfigure((0, 1, 2), weight=1, uniform="action")
        self.actions = []
        for i, (key, label) in enumerate(ACTIONS.items()):
            button = ttk.Button(controls, text=label, command=lambda name=key: self.perform(name))
            button.grid(row=i // 3, column=i % 3, padx=2, pady=2, sticky="ew")
            self.actions.append(button)
        tools = ttk.Frame(actions, padding=(0, 8))
        tools.pack(fill="x")
        self.status = ttk.Label(tools, text="Команды проекта", font="TkHeadingFont")
        self.status.pack(side="left")
        self.show = ttk.Button(tools, text="Открыть HTML", state="disabled", command=self.show_preview)
        self.show.pack(side="right")
        export = ttk.Button(tools, text="Экспорт…", command=self.export)
        export.pack(side="right", padx=4)
        self.actions.append(export)
        structure = ttk.Button(tools, text="Структура", command=self.structure)
        structure.pack(side="right", padx=4)
        self.actions.append(structure)
        root.bind("<F2>", lambda event: self.choose(True))
        root.bind("<F3>", lambda event: self.new())
        root.bind("<F4>", lambda event: self.structure())
        self.issues_frame = ttk.Frame(actions)
        self.issues_list = ttk.Treeview(self.issues_frame, show="tree", selectmode="browse", height=5)
        issues_scroll = ttk.Scrollbar(self.issues_frame, command=self.issues_list.yview)
        issues_scroll.pack(side="right", fill="y")
        self.issues_list.configure(yscrollcommand=issues_scroll.set)
        self.issues_list.pack(fill="both", expand=True)
        self.issues_list.bind("<Double-1>", lambda event: self.open_selected_issue())
        self.issues_list.bind("<Return>", lambda event: self.open_selected_issue())
        self.log = _text(actions, height=8, width=35, state="disabled")
        self.log.pack(fill="both", expand=True)
        for key, task in (("F5", "build"), ("F6", "check"), ("F7", "preview")):
            root.bind(f"<{key}>", lambda event, name=task: self.perform(name))
        root.bind("<F8>", lambda event: self.export())
        self._toggle(False)
        source = source.expanduser()
        if not source.is_dir() or any(
            (source / name).is_file() for name in ("project.json", "document.json", "presentation.json")
        ):
            self.open(source)

    def _stop(self, event):
        if event.widget is self.root:
            self.pool.shutdown(wait=False)

    def _message(self, title, *lines):
        self.status.configure(text=title)
        self.log.configure(state="normal")
        self.log.replace("1.0", "end", "\n\n".join(lines))
        self.log.configure(state="disabled")

    def _toggle(self, busy):
        self.busy = busy
        for button in self.buttons:
            button.configure(state="disabled" if busy else "normal")
        for button in self.actions:
            button.configure(state="normal" if not busy and self.state.projects else "disabled")
        self.selector.configure(state="readonly" if not busy and len(self.state.targets) > 1 else "disabled")
        self.profile_selector.configure(
            state="readonly" if not busy and len(self.state.profiles) > 1 else "disabled"
        )
        self.show.configure(state="normal" if self.state.previews and not busy else "disabled")

    def select(self, event):
        if self.tree.selection() and not self.busy:
            kind = self.tree.item(self.tree.selection()[0], "tags")[0]
            self.selector.set(self.state.targets[kind])

    def select_profile(self, event=None):
        if self.busy or not self.state.projects:
            return
        idx = self.profile_selector.current()
        if idx < 0:
            return
        chosen = list(self.state.profiles)[idx] or None
        if chosen == self.state.profile:
            return
        try:
            lines = self.state.set_profile(chosen)
        except ERRORS as error:
            profile_map = self.state.profiles
            active_key = self.state.profile or ""
            active_idx = list(profile_map).index(active_key) if active_key in profile_map else 0
            self.profile_selector.current(active_idx)
            self._message("Ошибка", str(error))
            return
        self._refresh_view()
        self._toggle(False)
        self._message("Профиль", *lines)

    def open(self, source, template=None, *, keep_profile: bool = False) -> bool:
        try:
            if template:
                lines = self.state.create(source, template)
            else:
                lines = self.state.open(source, keep_profile=keep_profile)
        except ERRORS as error:
            self._message("Ошибка", str(error))
            return False
        self._refresh_view()
        self._toggle(False)
        self._message(
            "Проект", *lines, "F5   Сборка   ·   F6   Проверка   ·   F7   Просмотр HTML   ·   F8   Экспорт"
        )
        return True

    def _refresh_issues(self):
        self.issues_list.delete(*self.issues_list.get_children())
        issues = self.state.last_issues
        if issues:
            for idx, issue in enumerate(issues):
                mark = "×" if issue.severity == "error" else "!"
                self.issues_list.insert(
                    "",
                    "end",
                    iid=str(idx),
                    text=f"{mark}  {Path(issue.source).name} · {issue.path}   {issue.message}",
                )
            if not self.issues_frame.winfo_ismapped():
                self.issues_frame.pack(fill="x", pady=(0, 6), before=self.log)
        elif self.issues_frame.winfo_ismapped():
            self.issues_frame.pack_forget()

    def _refresh_view(self):
        self.location.configure(text=str(self.state.source))
        self.summary.configure(text=self.state.summary)
        self.tree.delete(*self.tree.get_children())
        for kind, filename, labels in self.state.structure():
            parent = self.tree.insert("", "end", text=filename, tags=(kind,), open=True)
            for label in labels:
                self.tree.insert(parent, "end", text=label, tags=(kind,))
        options = list(self.state.targets.values())
        self.selector.configure(values=options)
        if self.selector.get() not in options:
            self.selector.current(0)
        profile_map = self.state.profiles
        profile_options = list(profile_map.values())
        self.profile_selector.configure(values=profile_options)
        active_key = self.state.profile or ""
        active_idx = list(profile_map).index(active_key) if active_key in profile_map else 0
        self.profile_selector.current(active_idx)
        self._refresh_issues()

    def choose(self, folder):
        if self.busy or self.root.grab_current():
            return
        name = (
            filedialog.askdirectory(parent=self.root)
            if folder
            else filedialog.askopenfilename(parent=self.root, filetypes=[("JSON", "*.json")])
        )
        if name:
            self.open(Path(name))

    def new(self):
        if self.busy or self.root.grab_current():
            return
        window = tk.Toplevel(self.root)
        window.title("Создать проект")
        window.transient(self.root)
        window.grab_set()
        ttk.Label(window, text="Шаблон проекта", padding=12).pack(anchor="w")
        choice = ttk.Combobox(window, values=list(self.state.templates.values()), state="readonly", width=60)
        choice.current(0)
        choice.pack(padx=12)
        ttk.Label(window, text="Путь к новой или пустой папке", padding=12).pack(anchor="w")
        path = tk.StringVar()
        row = ttk.Frame(window)
        row.pack(fill="x", padx=12)
        entry = ttk.Entry(row, textvariable=path)
        entry.pack(side="left", fill="x", expand=True)
        entry.focus_set()

        def select_folder():
            folder = filedialog.askdirectory(parent=window)
            if folder:
                path.set(folder)

        def create():
            if path.get().strip():
                template = list(self.state.templates)[choice.current()]
                window.destroy()
                self.open(Path(path.get().strip()), template)

        ttk.Button(row, text="Папка…", command=select_folder).pack(side="right")
        ttk.Button(window, text="Создать", command=create).pack(anchor="e", padx=12, pady=12)
        window.bind("<Return>", lambda event: create())
        window.bind("<Escape>", lambda event: window.destroy())

    def structure(self, target=None, *, initial_key: str | None = None, initial_index: int = 0):
        if self.busy or not self.state.projects or self.root.grab_current():
            return
        chosen_target = target if target is not None else list(self.state.targets)[self.selector.current()]
        try:
            from .desktop_editor import StructureWindow

            return StructureWindow(
                self, chosen_target, initial_key=initial_key, initial_index=initial_index
            )
        except ERRORS as error:
            self._message("Ошибка", str(error))

    def open_selected_issue(self):
        selection = self.issues_list.selection()
        if selection:
            return self.open_issue(int(selection[0]))
        return None

    def open_issue(self, index: int):
        if self.busy or index < 0 or index >= len(self.state.last_issues):
            return None
        from .structure import resolve_issue_location

        location = resolve_issue_location(self.state, self.state.last_issues[index])
        if location is None:
            return None
        kind, target, key, item_index = location
        if kind == "field":
            self.edit(key, target)
            return None
        return self.structure(target=target, initial_key=key, initial_index=item_index or 0)

    def edit(self, field, target):
        try:
            proposal = self.state.edit(field, target)
        except ERRORS as error:
            self._message("Ошибка", str(error))
            return
        window = tk.Toplevel(self.root, name="editor")
        window.title(ACTIONS[field])
        window.transient(self.root)
        window.grab_set()
        ttk.Label(window, text=str(proposal.path), padding=12).pack(anchor="w")
        text = _text(window, name="json", undo=True)
        text.insert("1.0", proposal.text)
        text.pack(fill="both", expand=True, padx=12)
        text.focus_set()
        status = ttk.Label(window, text="Изменения проверяются перед записью.", wraplength=680, padding=12)
        status.pack(anchor="w")

        def save():
            try:
                proposal.save(text.get("1.0", "end-1c"))
            except ERRORS as error:
                status.configure(text=str(error).splitlines()[0][:400])
                return
            window.destroy()
            if self.open(self.state.source, keep_profile=True):
                self._message("Сохранено", str(proposal.path))

        ttk.Button(window, text="Сохранить", command=save, name="save").pack(side="right", padx=12, pady=12)
        ttk.Button(window, text="Отменить", command=window.destroy).pack(side="right")
        window.bind("<Control-s>", lambda event: save())
        window.bind("<Command-s>", lambda event: save())
        window.bind("<Escape>", lambda event: window.destroy())

    def export(self):
        if self.busy or not self.state.projects or self.root.grab_current():
            return
        window = tk.Toplevel(self.root, name="export")
        window.title("Экспорт")
        window.transient(self.root)
        window.grab_set()
        ttk.Label(window, text="Дополнительно к файлам Office", padding=12).pack()
        options = {}
        for key, label in EXTRAS.items():
            options[key] = tk.BooleanVar()
            ttk.Checkbutton(window, name=key, text=label, variable=options[key]).pack(anchor="w", padx=12)
        engine = ttk.Combobox(window, name="engine", state="readonly", values=list(PDF_ENGINES.values()), width=30)
        engine.current(0)
        engine.pack(fill="x", padx=12, pady=6)

        def start():
            extras = tuple(k for k, v in options.items() if v.get())
            selected = list(PDF_ENGINES)[engine.current()]
            window.destroy()
            self.perform("build", extras, None if selected == "default" else selected)

        ttk.Button(window, text="Собрать", command=start, name="run").pack(side="right", padx=12, pady=12)
        ttk.Button(window, text="Отменить", command=window.destroy).pack(side="right")
        window.bind("<Escape>", lambda event: window.destroy())

    def perform(self, action, extras=(), engine=None):
        if self.busy or not self.state.projects or self.root.grab_current():
            return
        target = list(self.state.targets)[self.selector.current()]
        if action in ("variables", "style_profile"):
            self.edit(action, target)
            return
        self._toggle(True)
        self._message(ACTIONS[action] + "…")
        future = self.pool.submit(self.state.perform, action, target, extras, engine)

        def complete():
            if not future.done():
                self.root.after(50, complete)
                return
            try:
                lines = future.result()
                self._refresh_view()
                self._message(ACTIONS[action], *lines)
            except ERRORS as error:
                self._message("Ошибка", str(error))
            finally:
                self._toggle(False)

        self.root.after(50, complete)

    def show_preview(self):
        for path in self.state.previews:
            webbrowser.open(path.as_uri())


def run(source: Path = Path("."), tool: str | None = None) -> int:
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise RuntimeError(f"Tk requires a desktop display: {error}") from error
    Desktop(root, source, tool)
    root.mainloop()
    return 0
