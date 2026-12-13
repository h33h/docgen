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
| `glossary` | Перечень сокращений и глоссарий | Опционально `title`, `entries` (список `{term, definition}` или путь к JSON-файлу), `sort: "alphabetical" \| "none"`, `layout: "list" \| "table"` |
| `bibliography` | Список процитированных источников | Опционально `title`, `prefix` (например `"[{number}] "`) |

```json
{"type": "content", "title": "Результаты", "content_file": "content/results.md", "page_break_before": true}
```

### Поддерживаемые блоки

| Тип блока (`type`) | Основные поля | Примечания |
|---|---|---|
| `paragraph` | `text` | Поддерживает `markup: "markdown"`, `math`, `{{ref:...}}`, `{{cite:...}}`, `{{footnote:...}}` |
| `heading` | `text`, `level` (`1`–`6`) | Опционально `numbered`, `include_in_toc`, `alignment` |
| `bullet_list`, `numbered_list` | `items` (список строк) | Вложенность уровней `0`–`8`; нумерованные списки поддерживают `start` и `format: "decimal" \| "letter"` |
| `table`, `figure` | `ref` (ID ресурса) | Ссылается на `resources.tables` или `resources.figures`; таблицы поддерживают `markup`, `math`, `number_columns`, `repeat_column_numbers` и `note`; рисунки поддерживают `note` |
| `figure_group` | `subfigures` (2+ элемента) | Составной рисунок в сетке `columns` (`alphabet`, `caption`, `note`) с общей нумерацией и ссылками `{{ref:...}}` на группу и подрисунки |
| `code` | `code` или `content_file` | Листинг кода с опциональными `language`, `caption`, `line_numbers`, `lines_per_page`, `break_before_lines` |
| `form` | `rows` | Редактируемый бланк (см. [Страницы и бланки](#страницы-и-бланки)) |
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

- **Нативные стили абзацев Word:** `docgen` настраивает настоящие стили Word для ролей `body`, `heading_1`–`heading_6`, `list`, `table_header`, `table_cell`, `table_caption`, `figure_caption`, `listing_caption`, `code`, `form`, `formula`, `formula_explanation`, `toc_entry`, `appendix_label`, `bibliography`, `glossary`, `note`, `footnote` и `page_number` вместо ручного перекрашивания отдельных фрагментов. Для любой роли доступно свойство `all_caps` (OOXML `<w:caps/>` и CSS `text-transform: uppercase`).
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
| `{{ref:id}}` | ID раздела/блока (или ID ресурса для единственной вставки) | Подставляет только номер или букву — слово «таблицу» и пунктуацию оставьте в тексте. Работает в абзацах, заголовках, списках, ячейках таблиц и бланков, подписях и пояснениях к формулам |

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
| Изменить формат, ориентацию, поля | `page.size` (`"A3"`, `"A4"`, `"LETTER"`), `page.orientation` (`"portrait"`, `"landscape"`), `page.margins` (`left_cm`, `right_cm`, `top_cm`, `bottom_cm`) |
| Исключить заголовок из оглавления | `include_in_toc: false` сохраняет оформление заголовка и выставляет уровень структуры Word `9` |
| Выровнять только заголовок раздела | `title_alignment` на разделе `content` (подпись приложения сохраняет собственный стиль) |
| Вывести число страниц в тексте | `{{field:page_count}}` (логический номер последнего абзаца) или `{{field:pages}}` (поле `NUMPAGES` Word с учётом возможных пустых страниц). В HTML показано `…` |

> [!NOTE]
> Оглавление Word является динамическим полем — при открытии `.docx` обновите поля, если номера страниц устарели. При экспорте в PDF через LibreOffice вертикальное выравнивание целой страницы (`vertical_alignment`) может игнорироваться; для точной геометрии титульных листов задавайте `row_heights_cm` и вертикальное выравнивание ячеек в `form`.

### Бланки (`form`)

Блок `form` — редактируемая таблица Word без границ по умолчанию (`borders: "grid"` включает сетку).
- **Свойства таблицы:** `width_cm`, `alignment`, `padding_cm`, `widths` (относительные доли столбцов), `row_heights_cm` (высота каждой строки или `null` для автоподбора), `height_rule` (`"at_least"` по умолчанию или `"exact"`, который может обрезать лишний текст).
- **Свойства ячейки:** `text`, `alignment`, `vertical_alignment` (`top` / `center` / `bottom`), `bold`, `italic`, `font_size_pt`, `space_before_pt`, `space_after_pt`, `column_span` (суммарное число столбцов в каждой строке должно совпадать) и `signature_line: true` (линия подписи по нижнему краю).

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

- **Inline-разметка в ячейках:** Задайте `markup: "markdown"` и/или `math: "unicode" | "latex"` в `TableResource` или переопределите на уровне `TableBlock`. Заголовки и ячейки участвуют в обходе `{{cite:...}}`, `{{ref:...}}` и `{{footnote:...}}` в порядке чтения.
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
- **Листинги кода (`code`):** Задайте встроенный `code` или локальный `content_file`, а также опциональные `language`, `caption`, `line_numbers: true` и разбиение по строкам (`lines_per_page` или `break_before_lines`). Оформляются стилями `code` и `listing_caption`, нумеруются через `numbering.listings`.

### Редактируемые диаграммы (`"native": true`)

Задайте `"native": true` у блока `figure`, чтобы вставить нативную диаграмму Word со встроенной таблицей данных вместо статического PNG.
- **Поддерживаемые типы:** `bar`, `horizontal_bar`, `line`, `multi_line`, `pie`, `donut`, `grouped_bar`, `stacked_bar`, `scatter`.
- Сохраняются данные, подписи осей, палитра, подписи значений/процентов и пропорции из `options.figsize`.
- Без `"native"` (PNG по умолчанию) доступны все возможности Matplotlib и остальные типы (`combo`, `heatmap`, `waterfall`, `pareto`, `gantt`, `sequence`, `er`, `mermaid`).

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
| Заголовки `#`–`######`, полужирный `**`, курсив `*`, код `` ` ``, HTTP(S)-ссылки | Стилизованные заголовки и фрагменты (настраиваются в `style_profile.inline`: `code_font_name`, `link_color`, `link_underline`) |
| Вложенные списки уровней `0`–`8` | Нумерация продолжается после вложенных списков (один абзац на пункт) |
| Таблицы с выравниванием в шапке | Общий ресурс `md-<раздел>-<таблица>` с `markup: "markdown"` и сохранением inline-разметки (нумерация с 1; для стабильных ID при перестановке разделов используйте `{{table:id}}`) |
| Отдельные строки `{{figure:id}}`, `{{table:id}}`, `{{page_break}}` | Вставка ресурсов проекта или разрыва страницы (черта `---` также вставляет разрыв) |
| Блоки кода `math` / `latex` или `math-unicode` | Блок формулы Office Math (`math`/`latex` требует `.[math]`) |
| Обычные fenced-блоки (` ```python `, ` ``` ` и т. д.) | Блок `code` со стилем `style_profile.styles.code` (код никогда не исполняется) |

> [!TIP]
> **Разметка Markdown внутри JSON:** Включите `"markup": "markdown"` в абзаце, заголовке, списке, таблице или в `explanations_markup` формулы для полужирного, курсива, моноширинного кода и HTTP(S)-ссылок. Не разрывайте подстановки `{{...}}` разметкой. Сырой HTML выводится как обычный текст, внешние ссылки при сборке не загружаются.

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

### Настройки сортировки и стиля (`bibliography_style`)

Поле `bibliography_style` принимает встроенный объект или путь к JSON-файлу:
- **Порядок:** `"order": "appearance"` (по умолчанию — по первому упоминанию) или `"alphabetical"` (по алфавиту без учёта регистра внутри каждой группы).
- **Группировка по языкам (выберите один способ):**
  - `language_order`: например `["ru", "en"]` — каждый язык образует отдельную группу.
  - `language_groups`: например `[["be", "ru", "uk"], ["en", "de"]]` — языки внутри одной группы сортируются *совместно*. Остальные языки идут в конце; каждый язык указывается один раз.
- **Режим и свёртка ссылок в тексте:** Задайте `citation_style: "numeric"` (по умолчанию) или `"author_year"` (с автоматическим различением `2024a`/`2024b`), `sort_citations: true` для сортировки групп ссылок, `collapse_ranges: true` для свёртки 3+ подряд идущих номеров (`{{cite:a;b;c}}` → `[1–3]`, сохраняя ссылки со страницами `@45`), `max_authors` / `et_al_label` (по умолчанию `" [и др.]"`), а также `page_label`, `via_label`, `citation_open`, `citation_close` и `citation_separator`.
- **Префикс записи:** Поле `prefix` у раздела `bibliography` (например `"[{number}] "`). Поддерживается только `{number}`; литеральные фигурные скобки экранируются как `{{` и `}}`.
- **Шаблоны форматов:** В `templates` можно задать форматную строку для каждого типа источника по именам полей из таблицы ниже. Необязательный `repository_url` (HTTP/S) дописывает адрес репозитория, если его ещё нет в описании.

### Типы источников и обязательные поля

Готовая строка `{"id": "a", "text": "Описание источника."}` выводится дословно. Для структурированной записи нужны `id`, `type` и перечисленные ниже поля (плюс опциональные `language` и `repository_url`):

| `type` | Обязательные поля (и доступные плейсхолдеры шаблона) |
|---|---|
| `book` | `authors`, `title`, `city`, `publisher`, `year`, `pages` |
| `web` | `title`, `url`, `accessed` (опционально: `authors`, `year`, `site`) |
| `article` | `authors`, `title`, `journal`, `year`, `issue`, `pages` |
| `conference` | `authors`, `title`, `proceedings`, `city`, `year`, `pages` |
| `chapter` | `authors`, `title`, `book_title`, `city`, `publisher`, `year`, `pages` |
| `thesis` | `authors`, `title`, `degree`, `institution`, `city`, `year`, `pages` |
| `standard` | `designation`, `title`, `city`, `publisher`, `year`, `pages` |
| `law` | `title`, `kind`, `number`, `adopted`, `source` (опционально: `url`, `accessed`) |
| `patent` | `authors`, `title`, `number`, `country`, `year` (опционально: `ipc`) |

> [!NOTE]
> `authors` — массив строк, склеиваемый через `author_separator` (при превышении `max_authors` сокращается с `et_al_label`). Дату `accessed` (и ISO-дату `adopted`) задавайте в формате ISO (`"2025-01-21"`), в документе она выводится как `DD.MM.YYYY`. Для `article`, `conference` и `chapter` поле `pages` — строка диапазона (`"21–23"`), для остальных типов — целое положительное число. Перед сдачей проверьте пунктуацию списка на соответствие требованиям вашей организации.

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
