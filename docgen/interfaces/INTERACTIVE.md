# Terminal and desktop editors

[Home](../../README.md) · [Русский](INTERACTIVE.ru.md)

Run `docgen ui ./report` in a terminal or `docgen gui ./report` for a desktop window. The desktop editor requires Python with Tk. In an interactive terminal, `docgen` alone opens the menu. With redirected input or output it prints help.

## Open a project

1. Choose **Создать** to create a project in a new or empty folder. Choose **Открыть** for an existing folder or JSON file. For a [report and slides](../project/REFERENCE.md), open the folder containing `project.json` so edits are checked against both files.
2. Select **Документ** for Word, **Презентация** for PowerPoint or **Оба формата** for both. The standalone tools `docgen-doc` and `docgen-slides` show only their own format.
3. Edit **Переменные** for variables and **Оформление** for styles. Open **Структура** to edit content. With both formats selected, these editors open the document.
4. Choose **Проверить** to check the project. Build with **Собрать**. The log shows where the files were saved. Building again replaces previous outputs.

## Terminal shortcuts

| Key | Action |
|---|---|
| F2 / F3 | Open a project / create a project |
| F4 | Edit sections, blocks, slides and resources |
| F5 | Build the selected formats |
| F6 | Check content and rules |
| F7 | Write an HTML preview |
| F8 | Choose additional exports for this build |
| Ctrl+S | Check and save edits |
| Esc | Cancel a dialog |
| Ctrl+Q | Quit |

**Валидация** checks configuration and inputs. **Проверить** also evaluates project rules. For page layout, run `docgen check ./report --layout`.

Use **Экспорт** to add PNG charts, HTML, a validation report or [PDF](../project/REFERENCE.md#pdf). The selected PDF engine applies to this build. **По умолчанию** uses the environment settings. Formats in `project.json` under `exports` are always included. In the desktop app, **Открыть HTML** opens the generated previews in your browser.

## Change the content

- Select a section or slide and use **Внутрь** in the terminal or **Открыть содержимое** on the desktop to reach its blocks or components. In the terminal, press Enter to select a row. A Markdown chapter opens as a single text item.
- Pick a type and choose **+ Новый**. Saving appends the item. Arrows reorder items immediately. Deletion requires confirmation.
- To insert an image, add a resource under **Графики и изображения** first. Then add a figure block with its `ref` set to the resource ID. Follow the same order for tables. Edit shared resources in the document that owns them.
- In the desktop editor, edit fields individually or enable **Исходный JSON** to see all properties. Enter arrays and nested values as JSON. F7 inside this editor previews unsaved values. Check the final layout in Office or PDF.
- Drag a row to reorder it. In **Компоненты**, drag a component between slots on the preview. Two occupied slots swap their contents. A successful drop saves immediately.

## Save changes

Ctrl+S validates the open project before writing. Esc discards unsaved input, then closes the editor on a second press. If the file changed on disk, reopen the editor. A failed check leaves the source intact.

The path above the editor identifies the file that will change. External files and inherited lists are edited where they are defined. Check other projects sharing those files separately. Variables and references stay in their original form. Edit shared variables in the document or override them locally using the presentation’s `variables`.
