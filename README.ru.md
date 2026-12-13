# docgen

[English](README.md) · **Русский**

Собирает структурированные документы Word (`.docx`) и презентации PowerPoint (`.pptx`) из строгих JSON-конфигураций.
Отчёт, слайды, таблицы, диаграммы и расчётные показатели обновляются из единого локального источника — без необходимости устанавливать Microsoft Office или LibreOffice для генерации DOCX и PPTX.

![Единый источник данных в docgen: CSV и JSON собирают связанный отчёт Word и слайд PowerPoint](assets/showcase-overview-ru.png)

## Зачем нужен docgen

- **Единый источник данных** — общие таблицы CSV/TSV/JSON/Excel (с декларативными `join`, `computed_columns`, предикатами `where` и статистическими метриками вроде `{{metric:change|+comma:.1f}}` и `percentile`), диаграммы, библиография (`.bib`, `.ris`, `.csl.json`) и текстовые блоки для комплекта материалов (диплом, слайды, раздатка, автореферат, речь доклада).
- **Редактируемые файлы Office** — создаёт нативные `.docx` (стили абзацев Word, настраиваемые колонтитулы, списки рисунков/таблиц/листингов, цитаты и врезки-callout, листинги с подсветкой синтаксиса, таблицы `booktabs`/«зебра», кликабельные ссылки и `{{pageref:id}}`, формулы Office Math, сноски, редактируемые диаграммы включая `area`/`combo`, векторный SVG `<asvg:svgBlip>`, расширенные бланки, международная и двуязычная Библиография 3.0) и `.pptx` (типизированные слайды включая `code` с подсветкой синтаксиса, цветовые варианты `variant` и карточки, вложенные/нумерованные списки, Таблицы 2.0, Markdown-разметка, формулы OMML, цитаты `{{cite:...}}` из `source_document`, навигация с полосой прогресса и заголовком раздела, встроенные таблицы данных, векторный SVG, заметки докладчика).
- **Строгая проверка до рендеринга** — валидация всех полей по схемам Pydantic (`extra="forbid"`), контроль границ путей, проверка ссылок и настраиваемые правила оформления.
- **Удобно и вручную, и в автоматизации** — импортируйте существующие `.docx`/`.md` (`docgen import`), извлекайте профили стилей из шаблонов Office (`docgen extract-style`), редактируйте проект в терминале (`docgen ui`) или окне (`docgen gui`), смотрите живой предпросмотр в браузере (`docgen serve`), собирайте версии по профилям/тегам/`--var`, упаковывайте воспроизводимые `.zip`-архивы (`docgen bundle`) и подключайте CLI `--json`, `--release-manifest`, локальный MCP и Python-расширения.

```mermaid
flowchart LR
    A["Исходники<br/>JSON · Markdown · CSV · XLSX"] --> B["Проверка и расчёты<br/>Схемы · Метрики · Ссылки · Единицы"]
    B --> C["report.docx<br/>Документ Word"]
    B --> D["slides.pptx<br/>Связанные слайды"]
    B --> E["Диаграммы<br/>PNG и SVG"]
    B --> F["HTML-просмотр<br/>и отчёт проверки"]
    C -. "опционально PDF" .-> G["PDF и проверка вёрстки"]
    D -. "опционально PDF" .-> G
```

## Установка

Понадобится **Python 3.10+** в виртуальном окружении. Выполните команду из корня репозитория:

```bash
python -m pip install '.[all]'
```

| Вариант установки | Команда / источник | Что входит |
|---|---|---|
| Полная локальная установка | `python -m pip install '.[all]'` | Word, PowerPoint, диаграммы, формулы LaTeX, подсветка кода Pygments, локальный MCP-сервер |
| Только один движок Office | `python -m pip install '.[document]'` или `'.[presentation]'` | Один генератор + общие диаграммы и CLI (добавьте `'.[document,highlight]'` для подсветки кода) |
| Готовые пакеты выпуска | [GitHub Releases](https://github.com/h33h/docgen/releases) | Полный пакет или раздельные компоненты (`docgen-doc`, `docgen-slides`, `docgen-charts`) |

> [!WARNING]
> **Не устанавливайте `docgen` с PyPI.** Пакет с именем `docgen` на PyPI относится к другому проекту. Используйте локальный репозиторий или файлы из [GitHub Releases](https://github.com/h33h/docgen/releases).

## Быстрый старт

Выберите новую или пустую папку и соберите готовый связанный проект отчёта и презентации:

```bash
docgen init ./report --template research
docgen build ./report
```

В папке появятся **`report/output/report.docx`** и **`report/output/slides.pptx`**.

Попробуйте изменить название в поле `title` файла `report/variables.json` или любое число в `report/resources/results.csv`, а затем снова выполните `docgen build ./report` — документ, таблица, диаграмма, расчёты в тексте и слайды обновятся синхронно.

### Где что редактировать в `report/`

| Что изменить | Файл в папке `report/` | Руководство |
|---|---|---|
| Общее название и автор | `variables.json` | [Проекты и сборка](docgen/project/REFERENCE.ru.md) |
| Главы отчёта и слайды | `content/` | [Word](docgen/document/REFERENCE.ru.md) · [PowerPoint](docgen/presentation/REFERENCE.ru.md) |
| Числа для таблиц, графиков и метрик | `resources/results.csv` | [Данные и диаграммы](docgen/data/REFERENCE.ru.md) |
| Шрифты, поля и макеты слайдов | `styles/document.json`, `styles/presentation.json` | [Стили DOCX](docgen/document/REFERENCE.ru.md#оформление) · [Макеты PPTX](docgen/presentation/REFERENCE.ru.md#оформление) |
| Палитра и разрешение диаграмм | `styles/charts.json` | [Стили диаграмм](docgen/data/REFERENCE.ru.md#оформление) |

> [!TIP]
> Предпочитаете визуальный редактор? Откройте терминальный интерфейс командой `docgen ui ./report` или оконное приложение командой `docgen gui ./report`.

## Частые команды

| Задача | Команда |
|---|---|
| Создать проект документа Word | `docgen init ./paper` |
| Создать проект презентации PowerPoint | `docgen init ./slides --kind presentation` |
| Проверить схемы, пути и ссылки | `docgen validate ./report` |
| Проверить правила проекта и переполнение слайдов | `docgen check ./report` |
| Сгенерировать автономный HTML-предпросмотр | `docgen preview ./report` |
| Запустить локальный live-reload сервер предпросмотра | `docgen serve ./report --open --speech` |
| Пересобирать при каждом сохранении | `docgen watch ./report --html` |
| Извлечь JSON-профиль оформления из шаблона Office | `docgen extract-style ./template.docx -o ./styles/document.json` |
| Импортировать существующий `.docx` или `.md` в проект | `docgen import docx ./draft.docx -o ./project` · `docgen import markdown ./book.md -o ./project` |
| Собрать редакцию по профилю, тегам и переменным | `docgen build ./report --profile public --var edition=2026` |
| Экспортировать PDF (через LibreOffice или Microsoft Office на macOS/Windows) | `docgen build ./report --pdf` |
| Сохранить рассчитанные номера страниц в оглавлении и `PAGEREF` внутри `.docx` | `docgen build ./report --update-fields` |
| Сгенерировать речь доклада DOCX из заметок презентации | `docgen build ./report --speech --html` |
| Упаковать проект и все зависимости в воспроизводимый `.zip` | `docgen bundle ./report -o ./report-src.zip` |
| Записать `release-manifest.json` с SHA-256 и метриками | `docgen build ./report --release-manifest` |
| Автоматически подобрать `break_before_rows` для длинных таблиц | `docgen check ./report --layout --fix-tables` |
| Проинспектировать макеты/заполнители или стили/маркеры шаблона Office | `docgen inspect-template ./template.pptx --json` |
| Выгрузить диаграммы в SVG или PNG | `docgen charts export ./report --format svg` |
| Конвертировать BibTeX / RIS / CSL-JSON в JSON | `docgen import references ./refs.bib -o ./references.json` |
| Сохранить JSON Schema для автодополнения IDE (`$schema`) | `docgen schema document -o ./schemas/document.schema.json` |
| Посмотреть поля любого блока, слайда, компонента или графика | `docgen describe slide composition` |

<details>
<summary><strong>Как начать с нуля со своими минимальными JSON-файлами</strong></summary>

Стартовый шаблон не обязателен. Сохраните **`document.json`** и выполните `docgen build document.json` — получится `document.docx`:

```json
{
  "kind": "document",
  "sections": [
    {
      "type": "content",
      "content": [
        {"type": "paragraph", "text": "Обработка заняла 80 секунд."}
      ]
    }
  ]
}
```

Сохраните **`presentation.json`** и выполните `docgen build presentation.json` — получится `presentation.pptx`:

```json
{
  "kind": "presentation",
  "title": "Результаты",
  "slides": [
    {"type": "text", "title": "Время обработки", "text": "Обработка заняла 80 секунд."}
  ]
}
```

Чтобы собирать оба файла одной командой, добавьте рядом **`project.json`** и выполните `docgen build .`:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json"
}
```

Чтобы правка одного абзаца автоматически обновляла и документ, и презентацию, см. раздел [Слайды из документа](docgen/presentation/REFERENCE.ru.md#слайды-из-документа).

</details>

## Документация

| Раздел | Руководство | О чём рассказывает |
|---|---|---|
| **Проекты** | [Проекты, оформление и PDF](docgen/project/REFERENCE.ru.md) | Парные и мультицелевые проекты `project.json`, профили/теги/`--var`, `extract-style`, `import docx`/`markdown`, live-сервер `serve`, `bundle` и `--release-manifest`, кэш диаграмм, экспорт речи `--speech`, `extends` и `docgen.templates`, движки PDF |
| **Word (DOCX)** | [Документы Word](docgen/document/REFERENCE.ru.md) | Разделы (`content`, `toc`, `list_of_figures`/`tables`/`listings`, `glossary`, `bibliography`), блоки (`blockquote`, `callout`, `figure_group`, `code` с подсветкой), колонтитулы, стили, кликабельные `{{ref}}`/`{{pageref}}`, бланки, Таблицы 2.0 (`booktabs`/«зебра»/`column_formats`), формулы, Markdown (`~~strike~~`/`^sup^`/`~sub~`), сноски, Библиография 3.0 (пресеты и локали), шаблоны Word |
| **PowerPoint (PPTX)** | [Презентации PowerPoint](docgen/presentation/REFERENCE.ru.md) | Каталог слайдов (`code`, `section_divider`, `formula`), варианты `variant` и карточки, вложенные/нумерованные списки, Таблицы 2.0, цитаты `{{cite:...}}`, навигационный chrome (`progress_bar`, `section_header`, номера слайдов/колонтитул/логотип), координатная сетка, редактируемые графики (`area`, `combo`) и векторный SVG, `from_document` для содержания/источников, инспекция шаблонов |
| **Данные и графика** | [Данные, расчёты и диаграммы](docgen/data/REFERENCE.ru.md) | Источники CSV/TSV/JSON/Excel, `join`, `computed_columns`, предикаты `where`, `limit`, метрики `stdev`/`variance`/`percentile`, 21+ типов графиков (`radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter`, `combo`, логарифмические оси, полосы, выноски, векторный SVG), офлайн-Mermaid 2.0 (`flowchart` с `subgraph`, `sequenceDiagram` с блоками/активациями, `erDiagram`, `classDiagram`, `stateDiagram-v2`), экспорт |
| **Контроль качества** | [Проверки, правила и контроль вёрстки](docgen/checks/REFERENCE.ru.md) | Отличие `validate` от `check`, декларативные правила `rules` (включая `require_slide_notes`), лимиты страниц/слов, типографика и `--fix`, PDF `--layout` и `--fix-tables`, HTML-отчёты |
| **Редакторы** | [Редактор в терминале и в окне](docgen/interfaces/INTERACTIVE.ru.md) | `docgen ui` (Textual TUI) и `docgen gui` (оконный Tk), именованные цели и профили сборки, пресеты v1.1–v1.5, действия типографики/таблиц/речи и переход по клику на ошибку |
| **Автоматизация** | [CLI, отдельные пакеты и MCP](docgen/interfaces/AUTOMATION.ru.md) | Машиночитаемый `--json`, раздельные wheel-пакеты, локальный MCP 2.0 (`describe_component`, `batch_edit`, `render_preview_pages`), внешние пакеты `docgen.templates` и проверок |
| **Расширение** | [Расширения и SDK (API 1)](docgen/interfaces/SDK.ru.md) | Создание собственных типов блоков, разделов, слайдов и диаграмм Matplotlib |
| **Выпуски** | [История версий (англ.)](CHANGELOG.md) | Список изменений по версиям |
