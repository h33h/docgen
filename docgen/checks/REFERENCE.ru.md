# Проверки, правила и контроль вёрстки

[На главную](../../README.ru.md) · [English](REFERENCE.md) · **Русский**

Настраивайте требования к структуре документа, объёму текста и страниц, стилю заголовков, типографике и фактической PDF-вёрстке декларативно в JSON — без выполнения пользовательского кода.

**На этой странице:**
[Отличие validate от check](#отличие-validate-от-check) · [Декларативные правила](#декларативные-правила) · [Лимиты объёма и страниц](#лимиты-объёма-и-страниц) · [Типографика и автоисправление](#типографика-и-автоисправление) · [Проверка PDF-вёрстки](#проверка-pdf-вёрстки) · [HTML-отчёт проверки](#html-отчёт-проверки)

---

## Отличие validate от check

В `docgen` целостность входных данных отделена от редакционных и оформительских требований:

| Команда | Что проверяет | Останавливает `docgen build`? |
|---|---|---|
| `docgen validate ./report` | Синтаксис JSON, строгие схемы Pydantic (`extra="forbid"`), границы путей, наличие изображений и таблиц, совместимость единиц измерения, ссылки `{{ref:...}}` / `{{cite:...}}` / `ref` | **Да** — сборка прерывается до записи файлов |
| `docgen check ./report` | Всё из `validate` **плюс** профили правил `rules`, пробелы/типографику и оценку переполнения или пересечения областей на слайдах | **Нет** — черновики с замечаниями можно собирать |
| `docgen check ./report --layout` | Всё из `check` **плюс** анализ реальных страниц PDF (лимиты `pages` / `text_pages`, висячие заголовки, переносы таблиц, пропавший текст на слайдах) | **Нет** — возвращает код `1` при ошибках для CI |

```bash
docgen validate ./report
docgen check ./report --json
docgen check ./report --layout --engine auto
```

---

## Декларативные правила

Подключите один или несколько наборов правил в поле `rules` файла `document.json` или `presentation.json`. Каждый элемент массива может быть **встроенным объектом** или **путём к внешнему JSON-файлу** (который сам может наследовать другой файл правил через `"extends"`).

<details>
<summary><strong>Пример rules.json для структурированного отчёта</strong></summary>

```json
{
  "required_variables": ["title", "author.name"],
  "required_sections": ["intro", "chapter", "conclusion"],
  "order": ["intro", "chapter", "conclusion"],
  "require_mentions": true,
  "mentions_before": true,
  "require_figure_captions": true,
  "minimum_image_dpi": 150,
  "minimum_font_pt": 11,
  "headings": {
    "hierarchy": true,
    "initial_capital": true,
    "no_final_period": true,
    "min_lines_after": 3,
    "min_subsections": 2,
    "forbid_consecutive": true
  },
  "list_punctuation": true,
  "check_abbreviations": true,
  "ignore_abbreviations": ["ГОСТ", "HTML"],
  "forbid_unused": ["references", "tables", "figures", "footnotes"],
  "section_rules": {
    "intro": {"unique": true, "title": true, "uppercase_blocks": ["keywords"]},
    "chapter": {"new_page": true, "title": true, "required_blocks": ["summary"]}
  },
  "limits": [
    {"measure": "words", "role": "intro", "minimum": 150, "maximum": 600, "severity": "warning"},
    {"measure": "citations", "minimum": 5, "severity": "error"},
    {"measure": "text_pages", "minimum": 10, "exclude_roles": ["appendix"], "severity": "error"}
  ]
}
```

</details>

### Основные поля набора правил

| Поле | Форматы | Что проверяет |
|---|---|---|
| `required_variables` | DOCX, PPTX | Пути переменных (например `"author.name"`), которые должны быть непустыми |
| `required_sections` | DOCX | Роли (или типы) разделов, которые обязаны присутствовать |
| `order` | DOCX | Обязательный относительный порядок ролей разделов (без повторов) |
| `section_rules` | DOCX | Индивидуальные ограничения для каждой роли раздела (см. ниже) |
| `headings` | DOCX | Регистр, точка в конце, пропуски уровней, число подразделов, подряд идущие и висячие заголовки |
| `list_punctuation` | DOCX | `true` или `{lowercase_start, item_semicolon, final_period}` — проверяет строчную букву в начале пункта, `;` у промежуточных пунктов и `.` у последнего (с учётом вложенных списков) |
| `check_abbreviations`, `ignore_abbreviations` | DOCX | Находит аббревиатуры из 2+ заглавных букв, не описанные в `glossary` и не расшифрованные при первом упоминании в тексте |
| `forbid_unused` | DOCX, PPTX | Список из `["references", "tables", "figures", "footnotes"]` (`tables` и `figures` работают и в PPTX) — отмечает неиспользованные ресурсы, источники и сноски как ошибки |
| `require_mentions` | DOCX | Каждая вставленная таблица, рисунок (`figure` / `figure_group`) и листинг кода должны упоминаться через `{{ref:...}}` |
| `mentions_before` | DOCX | Первое упоминание `{{ref:...}}` должно идти **до** вставки таблицы, рисунка (`figure` / `figure_group`) или листинга |
| `require_figure_captions` | DOCX | У каждого блока `figure` или `figure_group` (или ресурса) должна быть непустая подпись |
| `minimum_image_dpi` | DOCX | Минимальное разрешение DPI для растровых изображений |
| `minimum_font_pt` | DOCX, PPTX | Нижний порог кегля шрифта в стилях |
| `require_slide_notes` | PPTX | Выдаёт предупреждение (`missing_slide_notes`) для каждого слайда без заметок `notes` (полезно при экспорте речи доклада `--speech`) |
| `style` | DOCX, PPTX | Требуемые значения свойств из `style_profile` |
| `limits` | DOCX, PPTX | Минимальные и максимальные ограничения на число слов, объектов, слайдов, секунд или страниц |

### Параметры `headings`

| Свойство | По умолчанию | Назначение |
|---|---|---|
| `hierarchy` | `false` | Запрещает скачки уровней заголовков (например сразу с уровня 1 на уровень 4) |
| `initial_capital` | `false` | Требует, чтобы заголовок начинался с заглавной буквы |
| `no_final_period` | `false` | Предупреждает о точке в конце заголовка |
| `min_lines_after` | `3` | Используется в `--layout`: проверяет, что под заголовком внизу страницы осталось достаточно строк текста |
| `min_subsections` | `null` | Минимальное число подразделов (`>= 2`), если раздел делится на подразделы (например выявляет единственный `1.1` без `1.2`) |
| `forbid_consecutive` | `false` | Выдаёт ошибку, если два заголовка идут подряд без содержимого между ними |

### Параметры `section_rules.<роль>`

| Свойство | Назначение |
|---|---|
| `unique` | Раздел с этой ролью может встречаться не более одного раза |
| `title` | У раздела должен быть непустой `title` |
| `new_page` | Раздел (кроме первого) должен начинаться с `page_break_before: true` или `page` |
| `required_blocks` | Список ролей (или типов) блоков, обязательных внутри раздела |
| `uppercase_blocks` | Роли блоков, текст которых должен быть написан ПРОПИСНЫМИ буквами |
| `last_block` | Требуемая роль/тип последнего блока в разделе |
| `show_number`, `start` | Требуемые значения `page.show_number` или `page.start` для раздела |

---

## Лимиты объёма и страниц

Каждый элемент `limits` задаёт метрику `measure`, хотя бы одну границу `minimum` или `maximum` и необязательную важность `severity` (`"error"` по умолчанию или `"warning"`).

| `measure` | Формат | Допустимые фильтры | Примечание |
|---|---|---|---|
| `sections` | DOCX | `role` | Количество подходящих разделов |
| `characters`, `words`, `keywords` | DOCX | `role`, `block_role` | Объём текста в выбранных разделах/блоках |
| `tables`, `figures`, `formulas`, `listings` | DOCX | `role`, `block_role` | Количество вставленных объектов |
| `citations` | DOCX | Весь документ | Количество процитированных источников |
| `pages` | DOCX (`--layout`) | `role` | Реальное число страниц в PDF |
| `text_pages` | DOCX (`--layout`) | `role`, `exclude_roles` | Число страниц PDF во временной сборке **без рисунков, таблиц и разделов из `exclude_roles`** |
| `slides` | PPTX | Вся презентация | Общее количество слайдов |
| `seconds` | PPTX | Вся презентация | Суммарная длительность по полям `duration_seconds` |

> [!TIP]
> Ограничения `pages` и `text_pages` проверяются только с флагом `--layout` (или при сборке с `--pdf --report`). Для подсчёта `text_pages` docgen создаёт отдельную временную копию DOCX без визуальных объектов и никогда не затрагивает итоговый файл.

---

## Типографика и автоисправление

Команда `docgen check` автоматически находит лишние пробелы (двойные пробелы, пробелы перед знаками препинания и т. п.). Два дополнительных флага расширяют эту проверку:

```bash
# Проверить кавычки («»), тире (—) и неразрывные пробелы (единицы, инициалы, сокращения, №, §)
docgen check ./report --typography

# Автоматически исправить пробелы в абзацах и списках исходных JSON и Markdown-файлов
docgen check ./report --fix

# Применить и исправление пробелов, и русскую типографику прямо в файлах (JSON и подключённых .md)
docgen check ./report --fix --typography
```

В режиме `--typography` расставляются неразрывные пробелы (`\u00a0`) для инициалов (`А. А. Иванов`), сокращений (`рис.`, `табл.`, `с.`, `г.`, `гг.`, `т. е.`, `т. д.`, `и др.`), знаков `№` и `§`, а также чисел с единицами измерения — с защитой плейсхолдеров `{{...}}`, inline math, кода и URL. В подключённых `.md` файлах fenced-блоки кода, math-блоки, заголовки, таблицы и URL не затрагиваются.

> [!WARNING]
> Флаг `--fix` **перезаписывает исходные JSON и Markdown-файлы на диске**. Обязательно проверьте diff (например через `git diff`) перед сохранением результата.

---

## Проверка PDF-вёрстки

Статическая проверка JSON не видит, как Word или PowerPoint реально переносят текст по страницам. Запустите `--layout`, чтобы конвертировать временные файлы через выбранный [движок PDF](../project/REFERENCE.ru.md#pdf) и проверить фактический макет:

```bash
docgen check ./report --layout
docgen check ./report --layout --engine libreoffice
docgen check ./report --layout --fix-tables
```

Что проверяет `--layout`:
- **DOCX:**
  - Лимиты `pages` и `text_pages` из `rules`
  - Пустые страницы без извлекаемого текста (`empty_page`)
  - Висячие заголовки у нижнего края страницы (`short_after_heading`, по порогу `headings.min_lines_after`)
  - Многостраничные таблицы с автоматическим повтором шапки без подписи «Продолжение таблицы» (`table_continuation`) — добавьте `--fix-tables`, чтобы итеративно вычислить минимальный корректный набор `break_before_rows` (без рассечения вертикальных `merges`) и атомарно обновить исходный JSON через `save_candidate`
- **PPTX:**
  - Совпадение числа отрендеренных слайдов с моделью (`page_count`)
  - Присутствие текста каждой не-медиа области на отрендеренном слайде (`missing_text`, помогает заметить обрезанное переполнение)

---

## HTML-отчёт проверки

Добавьте флаг `--report` при сборке (или укажите `"report"` в `exports` файла `project.json`), чтобы рядом с готовыми документами создавался наглядный `validation-report.html`:

```bash
docgen build ./report --pdf --report
```

![HTML-отчёт проверки с ошибками, предупреждениями, кодами правил и путями JSON](../../assets/validation-report.png)

Каждая карточка показывает уровень (`Ошибка` / `Предупреждение`), код правила (`heading_period`, `figure_caption`, `limit.words`), пояснение, имя файла и точный путь в JSON.

---

**См. также:** [Проекты и движки PDF](../project/REFERENCE.ru.md#pdf) · [Документы Word](../document/REFERENCE.ru.md) · [CLI и автоматизация](../interfaces/AUTOMATION.ru.md)
