# Terminal & Desktop Editors

[Home](../../README.md) · **English** · [Русский](INTERACTIVE.ru.md)

Edit variables, styles, document sections, slide decks, and resources visually without manually editing JSON files — either inside your terminal (`docgen ui`) or in a native desktop window (`docgen gui`).

```bash
docgen ui ./report    # Terminal editor (Textual TUI)
docgen gui ./report   # Desktop window (requires Python with Tk)
```

> [!NOTE]
> Running bare `docgen` in an interactive terminal launches the terminal editor automatically. When stdin/stdout is redirected (e.g. in scripts or pipes), `docgen` prints CLI help instead.

![docgen terminal editor (docgen ui ./report) showing project tree, target switcher, live check status, and shortcut bar](../../assets/tui-editor.png)

**On this page:**
[Quick workflow](#quick-workflow) · [Keyboard shortcuts](#keyboard-shortcuts) · [Editing structure & content](#editing-structure-and-content) · [Validation, preview & export](#validation-preview-and-export) · [Safe saving & external files](#safe-saving-and-external-files)

---

## Quick workflow

1. **Open or create:** Choose **Создать** (`F3`) to scaffold a project into a new/empty folder, or **Открыть** (`F2`) for an existing directory or JSON file. For [paired report + slide projects](../project/REFERENCE.md), open the folder containing `project.json` so edits are validated across both formats.
2. **Choose target scope:** Pick **Документ** (Word), **Презентация** (PowerPoint), or **Оба формата** (both). Standalone tools (`docgen-doc`, `docgen-slides`) display only their own format.
3. **Edit project:** Open **Переменные** for variables, **Оформление** for styles, and **Структура** (`F4`) to edit sections, blocks, slides, and resources. *(When both formats are active, these editors open the document.)*
4. **Check & build:** Run **Проверить** (`F6`), then **Собрать** (`F5`). Output paths appear in the log panel; rebuilding atomically replaces previous files.

---

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `F2` / `F3` | Open an existing project / create a new project from a starter |
| `F4` | Open the structure editor (sections, blocks, slides, resources) |
| `F5` | Build the selected format(s) |
| `F6` | Run editorial rules and overflow checks (`check`) |
| `F7` | Generate standalone HTML preview (or refresh unsaved preview inside desktop editor) |
| `F8` | Open export dialog (HTML, PNG charts, validation report, PDF + engine choice) |
| `Ctrl+S` | Validate open project and save edits |
| `Esc` | Discard unsaved changes (press again to close editor/dialog) |
| `Ctrl+Q` | Quit the terminal editor |

---

## Editing structure and content

- **Drill into containers:** Select a section or slide and choose **Внутрь** (TUI) or **Открыть содержимое** (desktop) to edit its blocks or composition components. In the terminal, press `Enter` to select a row. External Markdown chapters open as a single editable text item.
- **Add, reorder, delete:** Choose an item type and click **+ Новый** — saving appends to the list. Arrow controls reorder immediately; deletion always prompts for confirmation.
- **Add figures and tables in order:** Register the resource under **Графики и изображения** (or tables) *first*, then insert a `figure` or `table` block pointing to its `ref` ID. Edit shared resources in the document that owns them.
- **Desktop GUI extras (`docgen gui`):**
  - Edit fields individually via form controls or toggle **Исходный JSON** to inspect/edit raw properties (enter arrays and nested objects as JSON).
  - Press `F7` inside the editor to preview unsaved edits live.
  - Drag rows to reorder; inside **Компоненты**, drag components directly between layout slots on the visual preview (dropping onto an occupied slot swaps the two components and saves immediately).

---

## Validation, preview and export

| Button / Action | What it does |
|---|---|
| **Валидация** | Checks JSON schemas, files, paths, and references (`docgen validate`) |
| **Проверить** (`F6`) | Runs full project rules and slide overflow estimation (`docgen check`). For rendered PDF page checks, run `docgen check ./report --layout` in CLI |
| **Просмотр** (`F7`) | Writes self-contained HTML previews; in the desktop app, **Открыть HTML** opens them directly in your browser |
| **Экспорт** (`F8`) | Adds PNG charts, HTML, validation report, or [PDF](../project/REFERENCE.md#pdf) for the current build. Selecting a PDF engine applies to that build only (**По умолчанию** follows environment variables). Formats listed under `exports` in `project.json` are always generated |

---

## Safe saving and external files

> [!IMPORTANT]
> Every save (`Ctrl+S`) **validates the entire open project in memory before writing** and performs an atomic file replacement. If validation fails, your source files remain untouched. If a file was modified externally on disk while open, reopen the editor before saving.

- The path banner above the editor always shows the exact file that will be written.
- External JSON/Markdown files and inherited lists are edited in place where they are defined — if other projects share those files, validate them separately.
- Placeholders (`{{var}}`, `{{ref:...}}`, `{{metric:...}}`) are preserved verbatim without expanding them. Edit shared variables in the document, or override them locally in the presentation's `variables`.

---

**Next steps:** [Projects & Styling](../project/REFERENCE.md) · [CLI & MCP Automation](AUTOMATION.md)
