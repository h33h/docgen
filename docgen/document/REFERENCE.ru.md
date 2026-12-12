# Документы Word

[На главную](../../README.ru.md) · [English](REFERENCE.md)

```bash
docgen init ./paper
docgen build ./paper
```

Откройте `paper/document.docx`. Измените `paper/document.json` и повторите сборку. Поле `output` задаёт имя файла, а `metadata` — свойства документа, например `title`, `author` и `keywords`.

[Оформление](#оформление) · [Нумерация](#нумерация-и-ссылки) · [Страницы](#страницы-и-бланки) · [Таблицы](#таблицы) · [Формулы](#формулы-и-диаграммы) · [Markdown](#markdown) · [Сноски](#сноски) · [Источники](#список-источников) · [Шаблон Word](#шаблон-word)

## Разделы и блоки

В `sections` перечислите разделы в порядке чтения. Для обычного раздела выберите `content`, для оглавления — `toc`, для списка источников — `bibliography`. В обычном разделе укажите либо массив блоков `content`, либо `content_file` с путём к такому массиву в JSON или к главе в Markdown.

```json
{"type": "content", "title": "Результаты", "content_file": "content/results.md", "page_break_before": true}
```

| Блок | Что указать |
|---|---|
| `paragraph`, `heading` | Текст в `text`. Для заголовка нужен ещё уровень `level` от 1 до 6 |
| `bullet_list`, `numbered_list` | Строки в `items`. Каждый нумерованный список начинается с 1, если не задан `start` |
| `table`, `figure` | В `ref` укажите ID из `resources.tables` или `resources.figures` |
| `form` | Строки и ячейки [бланка](#страницы-и-бланки) |
| `formula` | Выражение в `expression` |
| `page_break` | Достаточно указать тип |

Поля отдельного блока покажет `docgen describe block paragraph`. Чтобы вывести количество объектов, вставьте в текст `{{count:figures}}`, `{{count:tables}}`, `{{count:formulas}}`, `{{count:references}}` или `{{count:appendices}}`.

## Оформление

Измените `styles/document.json` или задайте `style_profile` прямо в документе. В [стандартном профиле](../config/defaults/document.json) есть все роли. Чтобы поменять шрифт, заголовок и заливку шапки таблицы, достаточно такого профиля.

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

Пропущенные свойства сохраняют стандартные значения своей роли. Чтобы заголовок взял размер шрифта из `body`, укажите `"heading_1": {"font_size_pt": null}`. Явные параметры блока имеют приоритет. Например, ширину рисунка docgen ищет сначала в блоке, затем в ресурсе и в профиле.

- `keep_with_next` удерживает заголовок рядом с абзацем, `keep_together` сохраняет абзац целиком, `widow_control` убирает висячие строки.
- В `lists` задайте отступ `indent_cm`, шаг вложенности `level_indent_cm`, выступ `hanging_cm`, маркер `bullet` или знак после номера `number_suffix`.

## Нумерация и ссылки

Дайте блоку или разделу уникальный `id`. Вставьте в текст `{{ref:id}}`, чтобы получить его номер или букву приложения. Подпись и знаки препинания оставьте в тексте. При сборке номера пересчитываются.

Один ресурс можно вставить несколько раз. В примере таблица `times` получает две подписи — «Таблица 1.1 – Первый запуск» и «Таблица А.1 – Исходные данные».

<details>
<summary>Пример документа с одной таблицей в двух разделах</summary>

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

- В `id` допустимы буквы, цифры, точки, дефисы и подчёркивания. Для единственной вставки таблицы или рисунка без собственного ID можно сослаться на ID ресурса. Поле `role` помогает находить элементы при проверках и на связанных слайдах.
- Включите `numbering.headings` для заголовков и разделов с названием без роли либо с ролью `chapter` или `appendix`. Поле `numbered` меняет это для отдельного заголовка или раздела. Для нумерации подзаголовка нужен пронумерованный родитель.
- Параметры `figures`, `tables` и `formulas` принимают `off`, `global` или `chapter`. По умолчанию нумерация отключена. В приложении отсчёт начинается заново. С `single_global: true` единственный объект своего типа вне приложений получает номер 1.
- Поле `caption` у блока заменяет подпись ресурса. Для другого языка можно изменить `figure_label`, `table_label`, `appendix_label` и `alphabet`.

## Страницы и бланки

Для обычного разрыва страницы достаточно `page_break_before: true`. Чтобы поменять поля, ориентацию или нумерацию, задайте `page`. В первом разделе `page` настраивает начальный лист. В следующих разделах оно начинает новый раздел Word и имеет приоритет над разрывом страницы. Значение `{}` возвращает параметры профиля и продолжает нумерацию.

<details>
<summary>Пример бланка с подписью, оглавлением и листом A3</summary>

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

| Задача | Параметры |
|---|---|
| Показать номер страницы | В профиле задайте `page_number.position` равным `footer` или `header` |
| Скрыть номер или начать с нужного числа | В `page` укажите `show_number: false` для всего раздела Word или `start` для нового отсчёта |
| Изменить размер и ориентацию | `size` принимает `A3`, `A4`, `LETTER`. Варианты `orientation` — `portrait` и `landscape` |
| Настроить поля | В `page.margins` задайте нужные значения `left_cm`, `right_cm`, `top_cm`, `bottom_cm` |
| Убрать заголовок из оглавления | `include_in_toc: false` сохраняет оформление заголовка. Для выравнивания названия раздела есть `title_alignment` |

В абзаце `{{field:page_count}}` даёт номер страницы последнего абзаца, а `{{field:pages}}` — число страниц Word с учётом возможных пустых листов. В HTML вместо этих полей видно многоточие. Если номера в оглавлении устарели, обновите его в Word или LibreOffice.

Бланк `form` — редактируемая таблица без границ по умолчанию. Включите `borders: "grid"` для сетки. Задайте ширину `width_cm`, пропорции столбцов `widths`, выравнивание `alignment` и отступы в ячейках `padding_cm`. Каждая строка должна занимать одинаковое число столбцов с учётом объединённых ячеек.

- В ячейке можно задать `text`, `alignment`, `bold`, `italic`, `font_size_pt`, `space_before_pt` и `space_after_pt`. Поле `column_span` объединяет столбцы, `signature_line` добавляет линию для подписи.
- В `row_heights_cm` задайте высоту каждой строки или `null` для автоматического подбора. Режим `height_rule: "at_least"` позволяет строке расти. Режим `exact` может обрезать текст.
- Варианты `vertical_alignment` — `top`, `center` и `bottom`. LibreOffice иногда игнорирует вертикальное выравнивание страницы. Для точного размещения задайте высоту строк и выравнивание ячеек.

## Таблицы

В `merges` нумерация строк и столбцов начинается с нуля и учитывает шапку. Значение поместите в верхнюю левую ячейку, в остальные ячейки объединённой области запишите `""`. Области должны помещаться в таблице, не пересекаться и не захватывать шапку вместе с данными.

<details>
<summary>Пример таблицы с общей шапкой и переносом на новую страницу</summary>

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

- `rows_per_page` задаёт число строк данных на странице.
- Вместо него можно перечислить в `break_before_rows` индексы строк, перед которыми нужен разрыв. Отсчёт идёт с нуля без шапки. Значение `[2]` перенесёт третью строку. Разрыв не должен делить объединённую ячейку.

При явном разрыве повторяются шапка и номер таблицы в подписи продолжения. При автоматическом переносе Word может повторить шапку без подписи.

## Формулы и диаграммы

Блок `formula` создаёт редактируемую формулу Office Math. Для линейной записи подходит стандартный формат `unicode`. Для формулы внутри абзаца задайте `math` и заключите выражение в `\\(` и `\\)` в строке JSON.

<details>
<summary>Пример формулы и редактируемой диаграммы</summary>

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

Для дробей, степеней и корней установите дополнение `math`. В блоке задайте `"format": "latex"`, в абзаце — `"math": "latex"`. Например, `"expression": "\\frac{a}{b}"`. Поддерживается часть LaTeX без макросов и внешних команд, до 4096 символов на выражение. В HTML формулы показаны текстом.

С `native: true` у блока `figure` данные диаграммы можно редактировать в Office. Поддерживаются `bar`, `horizontal_bar`, `line`, `pie`, `donut`, `grouped_bar`, `stacked_bar` и `scatter`. Для остальных типов и точного оформления Matplotlib используйте стандартную вставку PNG. См. [данные и диаграммы](../data/REFERENCE.ru.md).

## Markdown

Укажите в `content_file` путь к файлу `.md` или `.markdown`. Например, сохраните этот текст в `content/results.md`.

```markdown
## Измерения

**Метод А** проверили *трижды*. См. [данные](https://example.org/data).

1. Подготовить оборудование
   - Проверить настройки
2. Провести измерения

| Метод | Время |
|:------|------:|
| А     |    17 |
| Б     |    29 |
```

Списки поддерживают уровни 0–8 и один абзац на пункт. После вложенного списка нумерация продолжается. Таблица становится ресурсом `md-<номер раздела>-<номер таблицы>`. Нумерация начинается с 1 и учитывает все разделы. При перестановке разделов ID меняются.

- На отдельной строке можно вставить `{{figure:id}}`, `{{table:id}}` или `{{page_break}}`. Горизонтальная черта тоже создаёт разрыв страницы.
- В блоках кода допустимы `math` и `latex` с дополнением `math` или `math-unicode` для линейной записи. Для изображений используйте ресурсы проекта.
- В абзацах, заголовках и списках JSON включите `"markup": "markdown"` для жирного, курсивного и моноширинного текста и абсолютных HTTP(S)-ссылок. Не разрывайте подстановки и ссылки разметкой. HTML выводится как текст.
- Настройки `inline.code_font_name`, `inline.link_color` и `inline.link_underline` находятся в профиле оформления.

## Сноски

Запишите тексты по ID в `footnotes` или укажите путь к JSON с тем же объектом. Каждая вставка `{{footnote:id}}` в абзаце или списке создаёт сноску Word. Ставьте маркер за пределами формул.

<details>
<summary>Пример сноски со ссылкой на статью</summary>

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

В сноске допустимы ссылки и цитаты. Вложенные сноски и поля страниц не поддерживаются. В HTML сноски собраны в конце документа, а на связанные слайды маркеры не переносятся.

## Список источников

Добавьте запись в `references`, вставьте `{{cite:id}}` в текст и добавьте раздел `bibliography`. В список попадут только процитированные источники. Повторные ссылки сохраняют номер.

<details>
<summary>Пример группировки по языкам и ссылок на страницы</summary>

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

Результат примера — `См. [3; 1, с. 45] и [цит. по: 2, с. 12–13].`

- В `bibliography_style` укажите объект или путь к JSON. По умолчанию записи идут в порядке первого упоминания. Для сортировки по алфавиту внутри групп задайте `order: "alphabetical"`.
- Для отдельных языков используйте `language_order`, для групп — `"language_groups": [["be", "ru", "uk"], ["en", "de"]]`. Выберите один способ. Каждый язык указывается один раз, остальные идут в конце.
- Вид ссылки задают `page_label`, `via_label`, `citation_open`, `citation_close` и `citation_separator`. У раздела `bibliography` есть `prefix`, например `"[{number}] "`. Разрешено только поле `{number}`. Фигурные скобки в тексте удваивайте.
- Для готового описания достаточно `{"id":"a","text":"Описание источника."}`. Для структурированной записи нужны `id`, `type` и поля из таблицы. Их можно использовать в `bibliography_style.templates`. Поля `language` и `repository_url` необязательны.

| Тип | Обязательные поля |
|---|---|
| `book` | `authors`, `title`, `city`, `publisher`, `year`, `pages` |
| `web` | `title`, `url`, `accessed` |
| `article` | `authors`, `title`, `journal`, `year`, `issue`, `pages` |
| `chapter` | `authors`, `title`, `book_title`, `city`, `publisher`, `year`, `pages` |
| `thesis` | `authors`, `title`, `degree`, `institution`, `city`, `year`, `pages` |
| `standard` | `designation`, `title`, `city`, `publisher`, `year`, `pages` |

`authors` — список строк с разделителем `author_separator`. Дату `accessed` записывайте как `2025-01-21`. Для статей и глав `pages` — строка вроде `"21–23"`, в остальных случаях — целое положительное число. Проверьте оформление списка перед публикацией.

## Шаблон Word

1. Сохраните исходный DOCX в проекте и укажите путь в `base_template`. Выберите отдельный путь для результата.
2. Вставьте `{{content}}` отдельным абзацем для всего документа. Для нескольких областей используйте вместо него именованные маркеры, например `{{content:intro}}` и `{{content:chapter}}`. Каждому нужен свой абзац в основной части документа.
3. Для именованных областей задайте разделу `template_slot`. Если поле пропущено, docgen ищет совпадение по `id`, затем `role` и `type`. В одну область могут попасть несколько соседних разделов. Порядок маркеров и разделов должен совпадать.

В абзацах, таблицах и колонтитулах можно использовать `{{author.name}}`, `{{var:author.name}}`, `{{upper:title}}` и `{{metric:average}}`. Если Word разбил переменную на фрагменты, подстановка получает оформление первого.

Чтобы сохранить стили и параметры страниц шаблона, уберите `style_profile` из конфигурации. Явный профиль может изменить и соседние абзацы с теми же стилями Word. В HTML видно только добавленное содержимое.
