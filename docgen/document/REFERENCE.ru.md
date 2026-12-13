# Документы Word (DOCX)

[На главную](../../README.ru.md) · [English](REFERENCE.md) · **Русский**

Создавайте редактируемые документы Word (`.docx`) с нативными стилями абзацев, автоматической нумерацией и перекрёстными ссылками, бланками, таблицами с объединением ячеек, формулами Office Math, главами в Markdown, сносками, списком источников и поддержкой фирменных шаблонов Word.

```bash
docgen init ./paper
docgen build ./paper
```

Откройте `paper/document.docx`, отредактируйте `paper/document.json` и повторите сборку. Поле `output` задаёт путь к выходному файлу, а `metadata` — свойства документа (`title`, `author`, `keywords`).

![Пример документа Word: нумерованные заголовки, таблица с объединением ячеек, формула, график, бланк подписи, сноски и список источников](../../assets/document-preview.png)

**На этой странице:**
[Разделы и блоки](#разделы-и-блоки) · [Оформление](#оформление) · [Нумерация и ссылки](#нумерация-и-ссылки) · [Страницы и бланки](#страницы-и-бланки) · [Таблицы](#таблицы) · [Формулы и диаграммы](#формулы-и-диаграммы) · [Markdown](#markdown) · [Сноски](#сноски) · [Список источников](#список-источников) · [Шаблон Word](#шаблон-word)

---

## Разделы и блоки

Перечислите разделы в порядке чтения в массиве `sections`:

| Тип раздела (`type`) | Назначение | Основные поля |
|---|---|---|
| `content` | Обычный раздел или глава | `title`, опционально `id` / `role`, и **ровно одно** из `content` (массив блоков) или `content_file` (`.json` или `.md`) |
| `toc` | Поле оглавления Word | Опционально `title`, `min_level`, `max_level`, `page_break_before` |
| `list_of_figures`, `list_of_tables`, `list_of_listings` | Списки рисунков, таблиц и листингов | Опционально `title`, `include_in_toc` (`false` по умолчанию), `page_break_before`; ставит закладки на подписи и формирует записи с `PAGEREF` |
| `glossary` | Перечень сокращений и глоссарий | Опционально `title`, `entries` (список `{term, definition}` или путь к JSON-файлу), `sort: "alphabetical" \| "none"`, `layout: "list" \| "table"` |
| `bibliography` | Список процитированных источников | Опционально `title`, `prefix` (например `"[{number}] "`) |

```json
{"type": "content", "title": "Результаты", "content_file": "content/results.md", "page_break_before": true}
```

### Поддерживаемые блоки

| Тип блока (`type`) | Основные поля | Примечания |
|---|---|---|
| `paragraph` | `text` | Поддерживает `markup: "markdown"`, `math`, `{{ref:...}}`, `{{pageref:...}}`, `{{cite:...}}`, `{{footnote:...}}` |
| `heading` | `text`, `level` (`1`–`6`) | Опционально `numbered`, `include_in_toc`, `alignment` |
| `bullet_list`, `numbered_list` | `items` (список строк) | Вложенность уровней `0`–`8`; нумерованные списки поддерживают `start` и `format: "decimal" \| "letter"` |
| `blockquote` | `text` | Цитата с отступом и левой акцентной линией; опционально `attribution`, `markup`, `math` |
| `callout` | `text` или `content` | Выделенная врезка с `variant` (`"note" \| "tip" \| "important" \| "warning" \| "caution"`), опционально `title`, `markup`, `math` |
| `table`, `figure` | `ref` (ID ресурса) | Ссылается на `resources.tables` или `resources.figures`; таблицы поддерживают `markup`, `math`, `number_columns`, `repeat_column_numbers` и `note`; рисунки поддерживают `note` |
| `figure_group` | `subfigures` (2+ элемента) | Составной рисунок в сетке `columns` (`alphabet`, `caption`, `note`) с общей нумерацией и ссылками `{{ref:...}}` на группу и подрисунки |
| `code` | `code` или `content_file` | Листинг кода с опциональными `language`, `caption`, `line_numbers`, `lines_per_page`, `break_before_lines` и подсветкой синтаксиса Pygments |
| `form` | `rows` | Редактируемый бланк с `column_span`, `row_span`, `markup`, `math` и вставкой `image` в ячейку (см. [Страницы и бланки](#страницы-и-бланки)) |
| `formula` | `expression` | Редактируемая формула Office Math с опциональными `punctuation`, `explanations_prefix`, `explanations_markup`, `explanations_math` |
| `page_break` | *(только тип)* | Вставляет явный разрыв страницы Word |

> [!TIP]
> Посмотреть все поля отдельного блока можно командой `docgen describe block code`. Для вывода счётчиков объектов в тексте доступны подстановки `{{count:figures}}`, `{{count:tables}}`, `{{count:formulas}}`, `{{count:listings}}`, `{{count:references}}` и `{{count:appendices}}`, в том числе со склонением (`{{count:figures|plural:рисунок,рисунка,рисунков}}` для ru/be/uk или 2 формы для en). Корневые JSON-файлы также принимают `"$schema"` для подсказок в IDE (`docgen schema document -o document.schema.json`).

---

## Оформление

Редактируйте `styles/document.json` или задайте `style_profile` прямо в `document.json`. Полный список семантических ролей и нейтральных значений показан в [стандартном профиле](../config/defaults/document.json).

В этом коротком профиле меняются только шрифт основного текста, заголовок 1-го уровня и заливка шапки таблицы:

```json
{
  "kind": "document_style",
  "styles": {
    "body": {"font_name": "Verdana", "font_size_pt": 11},
    "heading_1": {"font_size_pt": 18, "color": "#245B85"}
  },
  "tables": {"header_fill_color": "#E7EFF5"}
}
```

### Как работает наследование стилей

- **Нативные стили абзацев Word и локализация имён:** `docgen` настраивает настоящие стили Word для ролей `body`, `heading_1`–`heading_6`, `list`, `table_header`, `table_cell`, `table_caption`, `figure`, `figure_caption`, `listing_caption`, `code`, `form`, `formula`, `formula_explanation`, `toc_entry`, `appendix_label`, `bibliography`, `glossary`, `note`, `footnote`, `page_number`, `header`, `footer`, `blockquote`, `blockquote_attribution`, `callout` и `callout_title` вместо ручного перекрашивания отдельных фрагментов. Для любой роли доступны `all_caps` (OOXML `<w:caps/>` и CSS `text-transform: uppercase`) и межстрочный интервал: множитель `line_spacing` либо значение в пунктах `line_spacing_pt` + `line_spacing_rule: "exact" | "at_least"` (по умолчанию `"exact"` при заданном `line_spacing_pt`; роли `figure` и `formula` по умолчанию используют одинарный интервал `1`, чтобы изображения и высокие формулы не обрезались при точном интервале основного текста). Поля `style_locale: "en" | "ru"` (по умолчанию `"en"`) и `style_names` в `DocumentStyleProfile` позволяют русифицировать или переименовать пользовательские стили Word (встроенные `Normal` и `Heading 1`–`6` Word локализует автоматически).
- **Колонтитулы (`header` / `footer`):** Настройте три зоны (`left`, `center`, `right`, поддерживается многострочный текст `\n`) с переменными `{{var:...}}`, полями `{{field:page}}` / `{{field:page_count}}`, опциональным локальным логотипом `logo` (`path`, `position`, `width_cm`, `height_cm` с проверкой границ и валидацией изображения), переопределением текста `style`, разделительной линией (`border_color`, `border_width_pt`), `show_on_first_page`, отдельной полосой `first` только для первой страницы (например, город и год в нижнем колонтитуле титульного листа при `page_number.show_on_first_page: false`) и `different_odd_even` (явный блок `even` или зеркалирование `<w:evenAndOddHeaders/>`). Конфликт активного колонтитула с `page_number.position` отклоняется до рендеринга, кроме разделов с `page.show_number: false` (и `first` при `page_number.show_on_first_page: false`).
- **Цитаты, врезки и блоки кода:** В профиле настраиваются `blockquote` (`indent_cm`, `border_color`, `border_width_pt`, `background_color`, `padding_cm`), `callout` (`indent_cm`, `border_width_pt`, `padding_cm` и цвета для вариантов `note`/`tip`/`important`/`warning`/`caution`) и `code` (`background_color`, `border_color`, `border_width_pt`, `padding_cm`, `syntax_highlight: true`, `syntax_theme: "light" | "dark" | "monochrome"`).
- **Таблицы 2.0 (`tables`):** Поддерживаются `borders: "grid" | "none" | "booktabs"` (горизонтальные линии сверху, под шапкой и снизу без вертикальной сетки), `border_color`, `border_width_pt`, `header_fill_color`, `zebra_fill_color` и `cell_padding_cm`.
- **Частичное переопределение:** Пропущенные свойства сохраняют значения своей роли. Чтобы вторичная роль наследовала свойство от `body`, укажите `null` (например `"heading_1": {"font_size_pt": null}`).
- **Приоритет:** Явные настройки блока перекрывают настройки ресурса, а те — настройки профиля (например, ширина рисунка берётся из блока → ресурса → профиля).
- **Разбиение абзацев:** `keep_with_next` удерживает заголовок со следующим абзацем, `keep_together` не разрывает абзац между страницами, `widow_control` убирает висячие строки.
- **Списки:** В `lists` настраиваются `indent_cm`, `level_indent_cm`, `hanging_cm`, `bullet`, `number_format` (`"decimal"` или `"letter"`), `number_suffix`, `letter_alphabet`, `letter_suffix` и поуровневые переопределения `levels` (`"0"`–`"8"`).

---

## Нумерация и ссылки

Задайте блоку или разделу уникальный `id` (буквы, цифры, подчёркивания, точки, дефисы) и вставьте `{{ref:id}}` в текст. Все номера и буквы приложений пересчитываются при сборке, включая ссылки вперёд.

В полном примере ниже один ресурс таблицы (`times`) вставлен дважды и получает разные подписи — **Таблица 1.1 – Первый запуск** и **Таблица А.1 – Исходные данные**.

<details>
<summary><strong>Полный пример: нумерация и перекрёстные ссылки (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {
    "headings": true,
    "figures": "chapter",
    "tables": "chapter",
    "formulas": "global",
    "figure_label": "Рисунок",
    "table_label": "Таблица",
    "appendix_label": "Приложение",
    "alphabet": "АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ",
    "separator": " – "
  },
  "resources": {
    "tables": [{"id": "times", "headers": ["Метод", "мс"], "rows": [["A", "15"]]}]
  },
  "sections": [
    {"type": "toc", "title": "Содержание"},
    {"type": "content", "role": "intro", "title": "Введение", "content": [
      {"type": "paragraph", "text": "См. таблицу {{ref:first-run}} и приложение {{ref:details}}."}
    ]},
    {"type": "content", "role": "chapter", "id": "results", "title": "Результаты", "content": [
      {"type": "heading", "level": 2, "text": "Измерения"},
      {"type": "table", "id": "first-run", "ref": "times", "caption": "Первый запуск"}
    ]},
    {"type": "content", "role": "appendix", "id": "details", "title": "Подробности",
     "title_alignment": "center", "page_break_before": true, "content": [
      {"type": "table", "id": "repeat", "ref": "times", "caption": "Исходные данные"}
    ]}
  ]
}
```

</details>

### Параметры нумерации

| Параметр | Допустимые значения | Поведение |
|---|---|---|
| `numbering.headings` | `true` / `false` | Включает нумерацию заголовков и озаглавленных разделов без роли либо с ролью `chapter` / `appendix`. Переопределяется полем `numbered`. Для нумерации подзаголовка нужен пронумерованный родитель |
| `chapter_prefix`, `appendix_in_toc` | Строка (по умолчанию `""`), `bool` (по умолчанию `false`) | Добавляет префикс к главам 1-го уровня (например `"ГЛАВА "`); при `appendix_in_toc: true` запись в оглавлении Word и HTML включает `Приложение А` перед названием |
| `appendix_status` | Необязательная строка в разделе `content` (`role: "appendix"`) | Выводит строку статуса приложения (например `"(обязательное)"` или `"(справочное)"`) стилем `appendix_label` |
| `figures`, `tables`, `formulas`, `listings` | `"off"` (по умолчанию), `"global"`, `"chapter"` | В приложениях счётчики сбрасываются (`А.1`, `Б.1`, ...). При `single_global: true` единственный объект вне приложений получает номер `1` |
| Подписи и алфавит | `figure_label`, `table_label`, `table_continuation_label`, `listing_label`, `listing_continuation_label`, `appendix_label`, `alphabet`, `subfigure_alphabet`, `subfigure_label_suffix`, `subfigure_ref_separator`, `separator` | По умолчанию используются русские подписи (`Рисунок`, `Таблица`, `Листинг`, `Приложение`) и кириллические алфавиты. Для других языков переопределяйте их вместе |
| `{{ref:id}}` и `link_references` | ID раздела/блока (или ID ресурса для единственной вставки); `numbering.link_references: true` | Подставляет только номер или букву — слово «таблицу» и пунктуацию оставьте в тексте. При `link_references: true` ссылка в DOCX становится кликабельной (`<w:hyperlink w:anchor="...">`), а в HTML — `<a href="#...">` |
| `{{pageref:id}}` | ID раздела/блока (или уникальный ID ресурса) | Подставляет номер страницы цели через закладку Word и поле `PAGEREF` (сохраняется при экспорте PDF) и якорную ссылку в HTML; существование ID проверяется до рендеринга |

> [!TIP]
> При многократной вставке одного ресурса задавайте блокам явные `id`. Поле `role` (`intro`, `chapter`, `appendix`, `finding`) помогает настраивать [правила проверок](../checks/REFERENCE.ru.md) и [связанные слайды](../presentation/REFERENCE.ru.md#слайды-из-документа).

---

## Страницы и бланки

Для обычного разрыва страницы достаточно `"page_break_before": true`. Чтобы поменять формат листа, поля, ориентацию или нумерацию страниц, используйте объект `page` раздела; для титульных листов и бланков подписей — блок `form`.

<details>
<summary><strong>Полный пример: бланк с подписью, оглавление и альбомный лист A3 (document.json)</strong></summary>

```json
{
  "kind": "document",
  "style_profile": {
    "kind": "document_style",
    "page_number": {"position": "footer"},
    "styles": {"form": {"font_size_pt": 12}, "toc_entry": {"line_spacing": 1.5}}
  },
  "sections": [
    {"type": "content", "page": {"show_number": false, "start": 1}, "content": [
      {"type": "form", "widths": [2, 1, 2], "padding_cm": 0.1,
       "row_heights_cm": [2.4, 1.2], "rows": [
        [{"text": "Заголовок", "column_span": 3, "bold": true, "alignment": "center", "vertical_alignment": "center"}],
        [{"text": "Автор"}, {"text": "", "signature_line": true}, {"text": "Алексей Смирнов", "alignment": "right"}]
      ]}
    ]},
    {"type": "content", "page": {"show_number": false}, "content": [
      {"type": "form", "borders": "grid", "widths": [1, 3], "rows": [
        [{"text": "Дата"}, {"text": "Задача"}],
        [{"text": ""}, {"text": "Собрать результаты"}]
      ]}
    ]},
    {"type": "content", "page": {"start": 2}, "title": "Краткое описание", "include_in_toc": false,
     "content": [{"type": "paragraph", "text": "Последняя страница {{field:page_count}}."}]},
    {"type": "toc", "title": "Содержание", "page_break_before": true},
    {"type": "content", "title": "Данные", "page": {"size": "A3", "orientation": "landscape"},
     "content": [{"type": "paragraph", "text": "Измерения"}]}
  ]
}
```

</details>

### Справочник по страницам и оглавлению

| Задача | Как настроить |
|---|---|
| Показать номера страниц | В `style_profile` укажите `page_number.position`: `"footer"` или `"header"` |
| Начать новый раздел Word | Добавьте `page: {...}` разделу (имеет приоритет над `page_break_before`). `page: {}` возвращает параметры профиля и продолжает нумерацию |
| Скрыть или сбросить нумерацию | `page.show_number: false` скрывает номер для всего раздела Word; `page.start: <N>` задаёт новый отсчёт |
| Изменить формат, ориентацию, поля | `page.size` (`"A3"`, `"A4"`, `"LETTER"`), `page.orientation` (`"portrait"`, `"landscape"`), `page.margins` (`left_cm`, `right_cm`, `top_cm`, `bottom_cm`), `page.header_distance_cm`, `page.footer_distance_cm` |
| Переопределить колонтитулы в разделе | `page.header` / `page.footer` у раздела (`enabled: false` отключает колонтитул в этом разделе Word; пропущенные поля наследуются из `style_profile`; разрешено в той же полосе, что и `page_number.position`, если задано `page.show_number: false` — например, год в нижнем колонтитуле титульного листа) |
| Добавить списки рисунков, таблиц, листингов | Вставьте разделы `{"type": "list_of_figures"}`, `{"type": "list_of_tables"}` или `{"type": "list_of_listings"}` в `sections` (ставят закладки на подписи и строят кэш с `PAGEREF`) |
| Исключить заголовок из оглавления | `include_in_toc: false` сохраняет оформление заголовка и выставляет уровень структуры Word `9` |
| Выровнять только заголовок раздела | `title_alignment` на разделе `content` (подпись приложения сохраняет собственный стиль) |
| Вывести число страниц в тексте | `{{field:page_count}}` (логический номер последнего абзаца) или `{{field:pages}}` (поле `NUMPAGES` Word с учётом возможных пустых страниц). В HTML показано `…` |

> [!NOTE]
> Оглавление Word и `{{pageref:...}}` — динамические поля. Запустите `docgen build ./project --update-fields` (или `docgen build ./project --pdf`, либо добавьте `"update_fields"` в `Workspace.exports`) при установленном Word или LibreOffice, чтобы записать рассчитанные кэшированные номера страниц прямо в `.docx` и показывать их сразу без обновления полей при открытии. При экспорте в PDF через LibreOffice вертикальное выравнивание целой страницы (`vertical_alignment`) может игнорироваться; для точной геометрии титульных листов задавайте `row_heights_cm`, вертикальное выравнивание ячеек в `form` или нижний колонтитул `page.footer` для города и года.

### Бланки (`form`)

Блок `form` — редактируемая таблица Word без границ по умолчанию (`borders: "grid"` включает сетку).
- **Свойства таблицы:** `width_cm`, `alignment`, `padding_cm`, `widths` (относительные доли столбцов), `row_heights_cm` (высота каждой строки или `null` для автоподбора), `height_rule` (`"at_least"` по умолчанию или `"exact"`, который может обрезать лишний текст), а также `markup: "markdown"` и `math: "unicode" | "latex"` по умолчанию для ячеек.
- **Свойства ячейки:** `text` (по умолчанию `""`), `alignment`, `vertical_alignment` (`top` / `center` / `bottom`), `bold`, `italic`, `font_size_pt`, `space_before_pt`, `space_after_pt`, `column_span`, `row_span` (проверка пересечений и границ до рендеринга), `markup`, `math`, `image` (локальный файл или ID ресурса рисунка с опциональными `image_width_cm`/`image_height_cm`, проверкой границ и preflight) и `signature_line: true` (линия подписи по нижнему краю).

---

## Таблицы

Таблицы поддерживают объединение ячеек в шапке и теле, а также явный перенос на новую страницу с повторением шапки и подписью продолжения.

<details>
<summary><strong>Полный пример: объединённые ячейки и перенос таблицы (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {"tables": "global", "table_label": "Таблица", "table_continuation_label": "Продолжение таблицы"},
  "resources": {"tables": [{
    "id": "results",
    "caption": "Результаты измерений",
    "headers": ["Группа", "Время, мс", ""],
    "rows": [["A", "15", "18"], ["", "17", "20"], ["B", "29", "21"]],
    "merges": [
      {"row": 0, "column": 1, "column_span": 2},
      {"row": 1, "column": 0, "row_span": 2}
    ]
  }]},
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "text": "См. таблицу {{ref:results}}."},
    {"type": "table", "ref": "results", "rows_per_page": 2,
     "column_alignments": ["left", "right", "right"]}
  ]}]
}
```

</details>

- **Inline-разметка и форматирование датасетов (`column_formats`):** Задайте `markup: "markdown"` и/или `math: "unicode" | "latex"` в `TableResource` или переопределите на уровне `TableBlock`. Заголовки и ячейки участвуют в обходе `{{cite:...}}`, `{{ref:...}}`, `{{pageref:...}}` и `{{footnote:...}}` в порядке чтения. В `DatasetTable` поле `column_formats: {"col": {"precision": 2, "comma": true, "space": true, "plus": true, "prefix": "", "suffix": "%"}}` форматирует числовые столбцы без изменения исходного датасета для метрик и графиков.
- **Публикационное оформление таблиц:** `style_profile.tables.borders: "booktabs"` включает академические горизонтальные линии (верхняя, под шапкой и нижняя без вертикальной сетки), а `border_color`, `border_width_pt`, `zebra_fill_color` и `cell_padding_cm` применяются в DOCX OOXML, HTML CSS и окне Tk.
- **Нумерация граф и примечания ГОСТ:** Задайте `number_columns: true` на `TableBlock` для строки номеров граф `1, 2, 3, ...` под шапкой; добавьте `repeat_column_numbers: true`, чтобы на страницах продолжения после `Продолжение таблицы N` повторялась только строка номеров граф вместо полной шапки. Поле `note` выводит примечание под таблицей, удерживаемое с последней строкой (стиль `note`).
- **Составные рисунки (`figure_group`):** Объединяйте 2+ ресурса в сетке `columns` (`1×2`, `2×2` и др.) с локальными подписями `а)`, `б)`, `в)` (настраивается алфавитом `alphabet`), общей нумерацией `Рисунок 2.1 – ...`, опциональным `note` и перекрёстными ссылками как на всю группу (`{{ref:group}}`), так и на подрисунки (`{{ref:sub-a}}`). Одиночный блок `figure` также поддерживает `note`.
- **Координаты в `merges`:** Отсчёт с нуля по всей таблице **включая строку шапки** (если она есть). Текст записывается в верхнюю левую ячейку, в остальные ячейки объединённой области передавайте `""`. Области не должны пересекаться, выходить за таблицу и объединять шапку с данными.
- **Явный перенос между страницами:** Задайте `rows_per_page` (число строк данных на лист) **либо** `break_before_rows` (возрастающие индексы строк данных с нуля без шапки, например `[2]`). Разрыв не может рассекать объединённую ячейку. Каждый фрагмент повторяет шапку и получает `table_continuation_label` с исходным номером таблицы.
- Автоматический перенос между явными разрывами выполняет сам Word (шапка может повториться без подписи продолжения — это проверяет `docgen check --layout`).

---

## Формулы и диаграммы

Вставляйте редактируемые формулы Office Math (отдельным блоком или внутри абзаца) и редактируемые диаграммы Word со встроенной книгой данных.

<details>
<summary><strong>Полный пример: формула и редактируемая диаграмма (document.json)</strong></summary>

```json
{
  "kind": "document",
  "numbering": {"formulas": "global"},
  "resources": {"figures": [
    {"type": "bar", "id": "durations", "labels": ["A", "B"], "values": [15, 21]}
  ]},
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "math": "unicode", "text": "Сравните \\(x < y\\) с формулой ({{ref:energy}})."},
    {"type": "formula", "id": "energy", "expression": "E = mc²", "explanations": ["m — масса"]},
    {"type": "figure", "native": true, "ref": "durations", "width_inches": 5}
  ]}]
}
```

</details>

### Формулы Office Math (`formula` и строчный `math`)

| Режим | Как указать | Требования |
|---|---|---|
| Линейный Unicode (по умолчанию) | `{"type": "formula", "expression": "E = mc²"}` или в абзаце `"math": "unicode"` с `\\(...\\)` | Встроено |
| Подмножество LaTeX | `{"type": "formula", "format": "latex", "expression": "\\frac{a}{b} = \\sqrt{x^2+y^2}"}` или в абзаце `"math": "latex"` | Дополнение `.[math]` (входит в `.[all]`). Установка TeX не требуется |

- Ограничение на длину LaTeX-выражения — 4096 символов; макросы и внешние команды TeX не поддерживаются. В HTML-просмотре формулы выводятся текстом.
- **Пунктуация и пояснения («где …»):** Задайте `punctuation` (`","`, `"."`, `";"`), `explanations_prefix` (например `"где "` — выравнивает символы всех строк пояснений по вертикали через висячий отступ и табуляцию), `explanations_markup` и `explanations_math`. Пояснения используют стиль `formula_explanation` и поддерживают `{{ref:...}}`, `{{cite:...}}` и `{{footnote:...}}`.
- **Листинги кода (`code`) и подсветка синтаксиса:** Задайте встроенный `code` или локальный `content_file`, а также опциональные `language`, `caption`, `line_numbers: true` и разбиение по строкам (`lines_per_page` или `break_before_lines`). Оформляются стилями `code` и `listing_caption`, нумеруются через `numbering.listings`. Включите `style_profile.code.syntax_highlight: true` (`syntax_theme: "light" | "dark" | "monochrome"`, `background_color`, `border_color`) и установите дополнение `.[highlight]` (`Pygments`, входит в `.[all]`) для цветной подсветки в DOCX и HTML — без `Pygments` или для неизвестного языка выполняется детерминированный переход на обычный монохромный текст.

### Редактируемые диаграммы (`"native": true`) и векторный SVG (`"vector": true`)

Задайте `"native": true` у блока `figure`, чтобы вставить нативную диаграмму Word со встроенной таблицей данных вместо статического PNG, либо `"vector": true` (`chart_style.vector: true`, а также `.svg`-изображения) для встраивания безопасного SVG (`<asvg:svgBlip>`) с автоматическим PNG-fallback.
- **Поддерживаемые нативные типы:** `bar`, `horizontal_bar`, `line`, `multi_line`, `area`, `pie`, `donut`, `grouped_bar`, `stacked_bar`, `combo` (со второй осью), `scatter`.
- Сохраняются данные, подписи осей, `xlim`/`ylim`, сетка, палитра, подписи значений/процентов (`value_decimals`, `value_suffix`), `legend: "off"` и пропорции из `options.figsize`.
- Без `"native"` (PNG по умолчанию или `"vector": true` для SVG+PNG) доступны все возможности Matplotlib (`reference_lines`, `error_bars`, `bands`, `annotations`, `xscale`/`yscale`) и остальные типы (`radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter`, `heatmap`, `waterfall`, `pareto`, `gantt`, `sequence`, `er`, `class`, `state`, `mermaid`).

---

## Markdown

Укажите в `content_file` путь к локальному файлу `.md` или `.markdown`, чтобы писать большие главы в привычном текстовом формате:

````markdown
## Измерения

**Метод А** проверили *трижды* в серии `batch-1`. См. [данные](https://example.org/data).

1. Подготовить оборудование
   - Проверить настройки
2. Провести измерения

| Метод | Время |
|:------|------:|
| А     |    17 |
| Б     |    29 |

```math
\frac{17}{29}
```
````

### Поддерживаемые конструкции Markdown

| Синтаксис | Что получится в DOCX |
|---|---|
| Заголовки `#`–`######`, полужирный `**`, курсив `*`, зачёркнутый `~~`, надстрочный `^`, подстрочный `~`, код `` ` ``, HTTP(S)-ссылки | Стилизованные заголовки и фрагменты (`run.font.strike`, `superscript`, `subscript`; настраиваются в `style_profile.inline`: `code_font_name`, `link_color`, `link_underline`) |
| Цитаты (`> ...`) и GitHub-врезки (`> [!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`) | Блоки `blockquote` и `callout` со стилями `style_profile.blockquote` / `callout`, поддержкой `{{cite}}`, `{{ref}}`, `{{pageref}}`, `{{footnote}}` и `--typography --fix` |
| Вложенные списки уровней `0`–`8` | Нумерация продолжается после вложенных списков (один абзац на пункт) |
| Таблицы с выравниванием в шапке | Общий ресурс `md-<раздел>-<таблица>` с `markup: "markdown"` и сохранением inline-разметки (нумерация с 1; для стабильных ID при перестановке разделов используйте `{{table:id}}`) |
| Отдельные строки `{{figure:id}}`, `{{figure:id\|Подпись}}`, `{{table:id}}`, `{{table:id\|Подпись}}`, `{{page_break}}` | Вставка ресурсов проекта (с опциональной подписью) или разрыва страницы (черта `---` также вставляет разрыв) |
| Блоки кода `math` / `latex` или `math-unicode` | Блок формулы Office Math (`math`/`latex` требует `.[math]`) |
| Обычные fenced-блоки (` ```python `, ` ``` ` и т. д.) | Блок `code` со стилем `style_profile.styles.code` (код никогда не исполняется) |

> [!TIP]
> **Разметка Markdown внутри JSON:** Включите `"markup": "markdown"` в абзаце, заголовке, списке, `blockquote`, `callout`, `form`, таблице или в `explanations_markup` формулы для полужирного, курсива, зачёркнутого (`~~`), надстрочного (`^`), подстрочного (`~`), моноширинного кода и HTTP(S)-ссылок. Не разрывайте подстановки `{{...}}` разметкой. Сырой HTML выводится как обычный текст, внешние ссылки при сборке не загружаются.

---

## Сноски

Опишите тексты сносок в `footnotes` (встроенный объект `{id: текст}` или путь к JSON-файлу) и ставьте `{{footnote:id}}` в абзацах, списках, ячейках таблиц или пояснениях к формулам (за пределами формул).

<details>
<summary><strong>Полный пример: сноска со ссылкой на статью (document.json)</strong></summary>

```json
{
  "kind": "document",
  "footnotes": {"method": "Описание метода см. в {{cite:paper@21}}."},
  "bibliography_style": {
    "templates": {"article": "{authors} ({year}). {title}. {journal}, {issue}, {pages}."},
    "author_separator": " & ",
    "page_label": "с. "
  },
  "references": [
    {"id": "paper", "type": "article", "authors": ["А. Иванов", "Б. Орлов"], "title": "Учёт времени",
     "journal": "Измерения", "year": 2024, "issue": "5(20)", "pages": "20–30"}
  ],
  "sections": [
    {"type": "content", "content": [{"type": "paragraph", "text": "Повторные измерения{{footnote:method}}."}]},
    {"type": "bibliography", "title": "Источники"}
  ]
}
```

</details>

- Каждое упоминание создаёт настоящую сноску Word с автоматической нумерацией.
- Внутри сноски работают `{{cite:...}}` и `{{ref:...}}`; вложенные сноски и поля страниц не поддерживаются.
- В HTML-просмотре сноски собираются в конце документа; на связанные слайды маркеры сносок не переносятся.

---

## Список источников

Добавьте записи в `references` (встроенный JSON-массив, локальный `.json` или внешний файл `.bib` BibTeX, `.ris` либо `.csl.json`, автоматически отслеживаемый в `docgen watch`), ссылайтесь на них через `{{cite:id}}` (поддерживаются составные ссылки `{{cite:a;b@45}}` и вторичное цитирование `{{cite:via:c@12–13}}`) и добавьте раздел `bibliography`. Для конвертации `.bib`, `.ris` и `.csl.json` в редактируемый JSON используйте `docgen import references ./refs.bib -o ./references.json`. В список попадают только процитированные источники; повторные ссылки сохраняют свой номер.

<details>
<summary><strong>Полный пример: группировка по языкам и ссылки на страницы (document.json)</strong></summary>

```json
{
  "kind": "document",
  "bibliography_style": {"order": "appearance", "language_order": ["ru", "en"]},
  "references": [
    {"id": "a", "text": "Example reference.", "language": "en"},
    {"id": "b", "type": "book", "title": "Название", "authors": ["Автор А. А."],
     "city": "Минск", "publisher": "Книга", "year": 2024, "pages": 135, "language": "ru"},
    {"id": "c", "type": "web", "title": "Источник", "url": "https://example.org/study",
     "accessed": "2025-01-21", "language": "ru"}
  ],
  "sections": [
    {"type": "content", "content": [
      {"type": "paragraph", "text": "См. {{cite:a;b@45}} и {{cite:via:c@12–13}}."}
    ]},
    {"type": "bibliography", "title": "Источники"}
  ]
}
```

</details>

Результат примера: `См. [3; 1, с. 45] и [цит. по: 2, с. 12–13].`

### Пресеты, двуязычные локали, сортировка и стиль (`bibliography_style`)

Поле `bibliography_style` принимает встроенный объект или путь к JSON-файлу:
- **Международные пресеты (`preset`):** Выберите `"gost"`, `"apa7"`, `"ieee"`, `"harvard"` или `"vancouver"` — пресет задаёт готовые шаблоны записей, пунктуацию, `citation_style`, `citation_open`/`close`, `et_al_label` и `page_label`, а любые явно указанные поля перекрывают пресет.
- **Двуязычные локали (`locale_overrides`):** Словарь по коду языка (например `"ru"`, `"en"`) с полями `BibliographyLocaleStyle` (`page_label`, `pages_prefix`, `pages_suffix`, `accessed_label`, `volume_label`, `issue_label`, `patent_label`, `ipc_label`, `author_separator`, `max_authors`, `et_al_label`, `date_format`, `templates`), чтобы в одном документе `ru`-источники использовали `С.`, `с.`, `[и др.]`, `дата обращения:`, а `en`-источники — `P.`, `p.`, `et al.`, `accessed:`.
- **Порядок:** `"order": "appearance"` (по умолчанию — по первому упоминанию) или `"alphabetical"` (по алфавиту без учёта регистра внутри каждой группы).
- **Группировка по языкам (выберите один способ):**
  - `language_order`: например `["ru", "en"]` — каждый язык образует отдельную группу.
  - `language_groups`: например `[["be", "ru", "uk"], ["en", "de"]]` — языки внутри одной группы сортируются *совместно*. Остальные языки идут в конце; каждый язык указывается один раз.
- **Режим, свёртка и нарративные ссылки:** Задайте `citation_style: "numeric"` (по умолчанию) или `"author_year"` (с автоматическим различением `2024a`/`2024b`), `sort_citations: true` для сортировки групп ссылок, `collapse_ranges: true` для свёртки 3+ подряд идущих номеров (`{{cite:a;b;c}}` → `[1–3]`, сохраняя ссылки со страницами `@45`), `max_authors` / `et_al_label` (по умолчанию `" [и др.]"`), а также `page_label`, `via_label`, `citation_open`, `citation_close` и `citation_separator`. Для нарративных цитат используйте `{{cite:id|narrative}}` (или `{{cite:id@45|narrative}}`): в режиме `author_year` это даёт `Иванов (2024)` / `Smith (2024)` вместо `(Иванов, 2024)`.
- **Префикс записи:** Поле `prefix` у раздела `bibliography` (например `"[{number}] "`). Поддерживается только `{number}`; литеральные фигурные скобки экранируются как `{{` и `}}`.
- **Шаблоны форматов:** В `templates` можно задать форматную строку для каждого типа источника по именам полей из таблицы ниже. Необязательный `repository_url` (HTTP/S) дописывает адрес репозитория, если его ещё нет в описании.

<details>
<summary><strong>Полный пример: колонтитулы, списки объектов, callout, booktabs и двуязычный APA7 (document.json)</strong></summary>

```json
{
  "kind": "document",
  "variables": {"doc_title": "Отчёт о публикации"},
  "numbering": {
    "headings": true,
    "tables": "global",
    "listings": "global",
    "table_label": "Таблица",
    "listing_label": "Листинг",
    "link_references": true
  },
  "style_profile": {
    "kind": "document_style",
    "header": {
      "left": "{{var:doc_title}}",
      "right": "Стр. {{field:page}} из {{field:page_count}}",
      "show_on_first_page": false,
      "border_color": "#CBD5E1"
    },
    "tables": {"borders": "booktabs", "border_color": "#334155", "zebra_fill_color": "#F8FAFC", "cell_padding_cm": 0.12},
    "code": {"background_color": "#F8FAFC", "border_color": "#CBD5E1", "syntax_highlight": true, "syntax_theme": "light"}
  },
  "datasets": {
    "bench": {"columns": ["method", "delta"], "rows": [["Базовый", 12.345], ["Новый", -4.5]]}
  },
  "resources": {
    "tables": [{
      "id": "perf",
      "dataset": "bench",
      "headers": ["Метод", "Изменение"],
      "caption": "Сводка производительности",
      "column_formats": {"delta": {"precision": 1, "comma": true, "plus": true, "suffix": "%"}}
    }]
  },
  "bibliography_style": {
    "preset": "apa7",
    "locale_overrides": {"ru": {"page_label": "с. ", "et_al_label": " и др."}}
  },
  "references": [
    {"id": "smith", "type": "article", "authors": ["J. Smith"], "title": "Fast pipelines", "journal": "Systems",
     "year": 2024, "volume": 12, "issue": "3", "pages": "10–18", "doi": "10.1000/sys.2024", "language": "en"},
    {"id": "ivanov", "type": "book", "authors": ["А. А. Иванов"], "title": "Алгоритмы",
     "city": "Минск", "publisher": "Наука", "year": 2023, "pages": 240, "isbn": "978-5-00000-000-0", "language": "ru"}
  ],
  "sections": [
    {"type": "list_of_tables", "title": "Список таблиц"},
    {"type": "list_of_listings", "title": "Список листингов"},
    {"type": "content", "id": "overview", "title": "Обзор", "content": [
      {"type": "paragraph", "markup": "markdown",
       "text": "{{cite:smith|narrative}} сравнивает ~~старый~~ O(n^2^) и H~2~O; см. таблицу {{ref:perf-tbl}} на с. {{pageref:perf-tbl}} и {{cite:ivanov@15}}."},
      {"type": "blockquote", "text": "Измеряйте перед оптимизацией.", "attribution": "Инженерное правило"},
      {"type": "callout", "variant": "tip", "title": "Воспроизводимость",
       "text": "Храните сырые числа в CSV и форматируйте вывод через column_formats."},
      {"type": "table", "id": "perf-tbl", "ref": "perf"},
      {"type": "code", "id": "snippet", "language": "python", "caption": "Вспомогательная функция", "line_numbers": true,
       "code": "def scale(x):\n    return x * 2\n"}
    ]},
    {"type": "bibliography", "title": "Источники"}
  ]
}
```

</details>

### Типы источников и обязательные поля

Готовая строка `{"id": "a", "text": "Описание источника."}` выводится дословно. Для структурированной записи нужны `id`, `type` и перечисленные ниже поля (плюс опциональные `language`, `repository_url`, `doi`, а также `volume`, `edition`, `isbn`, `issn` для соответствующих типов — все они сохраняются при импорте `.bib`, `.ris` и `.csl.json`):

| `type` | Обязательные поля (и опциональные библиографические поля) |
|---|---|
| `book` | `authors`, `title`, `city`, `publisher`, `year`, `pages` (опционально: `volume`, `edition`, `isbn`, `doi`) |
| `web` | `title`, `url`, `accessed` (опционально: `authors`, `year`, `site`, `doi`) |
| `article` | `authors`, `title`, `journal`, `year`, `pages`, а также `issue` и/или `volume` (опционально: `issn`, `doi`) |
| `conference` | `authors`, `title`, `proceedings`, `city`, `year`, `pages` (опционально: `volume`, `isbn`, `issn`, `doi`) |
| `chapter` | `authors`, `title`, `book_title`, `city`, `publisher`, `year`, `pages` (опционально: `volume`, `edition`, `isbn`, `doi`) |
| `thesis` | `authors`, `title`, `degree`, `institution`, `city`, `year`, `pages` (опционально: `doi`) |
| `standard` | `designation`, `title`, `city`, `publisher`, `year`, `pages` (опционально: `edition`, `isbn`, `doi`) |
| `law` | `title`, `kind`, `number`, `adopted`, `source` (опционально: `url`, `accessed`, `doi`) |
| `patent` | `authors`, `title`, `number`, `country`, `year` (опционально: `ipc`, `doi`) |

> [!NOTE]
> `authors` — массив строк, склеиваемый через `author_separator` (при превышении `max_authors` сокращается с `et_al_label`). Дату `accessed` (и ISO-дату `adopted`) задавайте в формате ISO (`"2025-01-21"`): формат вывода задаётся `date_format` (по умолчанию и в `gost` — `DD.MM.YYYY`, в пресетах `apa7`/`ieee`/`harvard`/`vancouver` — `YYYY-MM-DD`, можно переопределить в `locale_overrides`). Для `article`, `conference` и `chapter` поле `pages` — строка диапазона (`"21–23"`), для остальных типов — целое положительное число. Перед сдачей проверьте пунктуацию списка на соответствие требованиям вашей организации.

---

## Шаблон Word

Чтобы собирать документ на основе готового фирменного `.docx`, укажите его в `base_template` (файл внутри проекта) и задайте отдельный путь в `output`:

1. **Единая область вставки:** Поместите в основной текст шаблона отдельный абзац `{{content}}` — туда вставятся все разделы подряд.
2. **Несколько именованных областей:** Вместо `{{content}}` расставьте отдельные абзацы вида `{{content:intro}}`, `{{content:chapter}}`, `{{content:bibliography}}` в точном порядке разделов JSON (между областями могут оставаться исходные абзацы, таблицы и разрывы разделов; смешивать безымянный и именованные маркеры нельзя).
3. **Привязка разделов:** Задайте `template_slot` у раздела явно или позвольте `docgen` найти область автоматически по цепочке `id` → `role` → `type`. Несколько соседних разделов могут попасть в одну область. Пропущенные, лишние, дублирующиеся или переставленные маркеры не пройдут валидацию.
4. **Переменные в шаблоне:** В абзацах, таблицах и колонтитулах шаблона работают `{{author.name}}`, `{{var:author.name}}`, `{{upper:title}}` и `{{metric:average}}` (если Word разбил маркер на несколько фрагментов, замена сохраняет форматирование первого).

> [!TIP]
> Уберите `style_profile` из конфигурации, если хотите полностью сохранить исходные стили и поля шаблона Word. Явный `style_profile` применит свои стили к сгенерированной части и может затронуть соседние абзацы с теми же именами стилей Word. В HTML-просмотре отображается только добавленное содержимое.

---

**Дальше:** [Данные и диаграммы](../data/REFERENCE.ru.md) · [Связать презентацию с документом](../presentation/REFERENCE.ru.md#слайды-из-документа) · [Проверки и правила](../checks/REFERENCE.ru.md)
