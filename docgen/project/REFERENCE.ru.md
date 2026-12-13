# Проекты, общие данные, оформление и PDF

[На главную](../../README.ru.md) · [English](REFERENCE.md) · **Русский**

Объединяйте документ Word и презентацию PowerPoint в одном рабочем проекте, переиспользуйте шаблоны и стили через наследование и экспортируйте PDF через LibreOffice или Microsoft Office.

**На этой странице:**
[Связанный проект](#связанный-проект) · [Структура проекта](#структура-проекта) · [Профили стилей и наследование](#профили-стилей-и-наследование) · [Повторное использование шаблонов](#повторное-использование-шаблонов) · [Сборка, проверка и диагностика](#сборка-проверка-и-диагностика) · [PDF](#pdf)

---

## Связанный проект

После [установки docgen](../../README.ru.md#установка) создайте проект отчёта и презентации в новой или пустой папке:

```bash
docgen init ./report --template research
docgen build ./report --html
```

В `report/output/` появятся `report.docx`, `slides.pptx` и два автономных HTML-предпросмотра. Чтобы проект пересобирался автоматически при каждом сохранении, запустите:

```bash
docgen watch ./report --html
```

![Связанный проект: общие CSV и JSON формируют DOCX и PPTX](../../assets/showcase-overview-ru.png)

---

## Структура проекта

Составной проект использует `project.json` как манифест, связывающий конфигурации документа и презентации:

```mermaid
flowchart TB
    P["project.json<br/>(манифест проекта)"] --> D["document.json"]
    P --> S["presentation.json"]
    V["variables.json"] --> D
    C["resources/results.csv<br/>metrics.json · objects.json"] --> D
    ST["styles/document.json<br/>styles/charts.json"] --> D
    D -. "source_document<br/>(общие тексты, таблицы, графики, метрики)" .-> S
    PS["styles/presentation.json"] --> S
```

| Файл в `report/` | За что отвечает |
|---|---|
| `project.json` | Связывает `document.json` и `presentation.json`, задаёт список `exports` по умолчанию |
| `variables.json` | Общие название, автор и пользовательские переменные для обоих файлов (включая колонтитулы DOCX и нижнюю строку PPTX) |
| `structure.json` | Базовый порядок и нумерация разделов, подключаемые через `template` |
| `content/intro.json`, `results.json`, `conclusion.json` | Главы отчёта, списки и вставки таблиц и рисунков |
| `content/slides.json` | Порядок слайдов и ссылки (`linked` / `source`) на блоки документа |
| `resources/results.csv` | Исходные числа для таблицы, диаграммы и расчётов |
| `resources/metrics.json`, `resources/objects.json` | Формулы показателей, определения таблиц (включая декларативное форматирование `column_formats`) и графиков |
| `document.json`, `presentation.json` | Корневые конфиги форматов, объединяющие стили, правила, ресурсы и пути вывода |

### Мультицелевые проекты (`targets`)

Чтобы собрать полный комплект материалов к защите (диплом, презентация, раздаточный материал и автореферат) в одном проекте, перечислите именованные цели в поле `targets` файла `project.json` вместо `document`/`presentation`:

```json
{
  "kind": "project",
  "targets": {
    "thesis": "thesis.json",
    "slides": "slides.json",
    "handout": "handout.json",
    "abstract": "abstract.json"
  },
  "exports": ["html", "speech", "report"]
}
```

- Дополнительные документы (`handout.json`, `abstract.json`) и презентации (`slides.json`) могут указывать `"source_document": "thesis.json"` и наследовать `variables`, `datasets`, `metrics`, `units`, `resources` и `references` из единого источника.
- Флаг `--only` принимает имя цели (`--only handout`, `--only slides`) или тип формата (`--only document`, `--only presentation`).
- `docgen watch` отслеживает зависимости по целям и пересобирает только затронутые артефакты.
- Коллизии путей вывода и циклы `source_document` проверяются до рендеринга.

### Экспорт речи доклада (`--speech`)

Передайте флаг `--speech` в `docgen build` / `docgen watch` / `docgen preview` / `docgen serve` (или добавьте `"speech"` в `Workspace.exports`), чтобы из каждой презентации генерировался редактируемый `<slides>-speech.docx` (и `<slides>-speech.html` вместе с `--html`):

- В шапке выводятся итоговое число слайдов и суммарная длительность выступления.
- Перед заметками каждого слайда выводится заголовок с номером, интервалом тайминга из `duration_seconds` (например `Слайд 3 · 01:15–02:00`) и названием слайда, далее — текст заметок `notes`.
- Оформление берётся из `DocumentStyleProfile` связанного `source_document` (или нейтрального профиля по умолчанию), а `python-docx` импортируется лениво.

### Профили сборки, теги и переопределение переменных

Собирайте несколько редакций (например публичную и внутреннюю, краткую и полную) из одного набора исходников без дублирования файлов:

- Добавьте опциональное поле `"tags": ["public", "short"]` на любой раздел, блок DOCX или слайд PPTX.
- Опишите именованные `"profiles"` в `project.json` или конфиге цели (`include_tags`, `exclude_tags`, `variables`; конфликтующие теги отклоняются до рендеринга):

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "profiles": {
    "public": {
      "include_tags": ["public"],
      "exclude_tags": ["internal"],
      "variables": {"edition": "Public 2026"}
    }
  }
}
```

- Передавайте `--profile <имя>`, повторяемые `--tag <тег>`, `--exclude-tag <тег>` и `--var KEY=VALUE` (с вложенными ключами через точку, например `--var author.name=Alice`) в `build`, `preview`, `check`, `validate`, `inspect`, `watch`, `serve` и `bundle`.
- Фильтрация по тегам выполняется до нумерации, счётчиков и цитат без изменения исходников на диске; ссылка `{{ref:...}}` на отфильтрованный элемент или пустой результат фильтрации дают понятную ошибку.

### Локальный live-reload сервер (`docgen serve`)

Запустите локальный сервер предпросмотра на стандартной библиотеке Python (по умолчанию бинд только на `127.0.0.1`):

```bash
docgen serve ./report --host 127.0.0.1 --port 8765 --speech --open
```

Сервер отдаёт только отрендеренные в памяти вкладки со строгим CSP (`document`, `presentation`/именованные цели, опционально `speech`, `report` и `metrics`), показывает статус сборки и ошибки валидации и автоматически обновляет активную вкладку по SSE при правке отслеживаемых файлов.

### Быстрый старт из готовых файлов (`extract-style` и `import`)

| Задача | Команда |
|---|---|
| Извлечь валидный профиль стиля из шаблона DOCX или PPTX | `docgen extract-style ./template.docx -o ./styles/document.json` · `docgen extract-style ./deck.pptx -o ./styles/presentation.json` |
| Импортировать существующий `.docx` в редактируемый проект | `docgen import docx ./draft.docx -o ./project` |
| Разбить Markdown-файл по заголовкам `# ` в проект | `docgen import markdown ./book.md -o ./project` |

`extract-style` валидирует извлечённый `DocumentStyleProfile` или `PresentationStyleProfile` до атомарной записи (с безопасным clamping placeholders PPTX в `SlideBox` `layout.compositions`). `import docx` извлекает заголовки, inline-разметку, списки, таблицы с `merges` и встроенные изображения в `assets/`; `import markdown` разбивает файл по заголовкам уровня 1 вне fenced-блоков и безопасно переносит локальные картинки, отклоняя `..` и симлинки наружу.

### Попробуйте внести правку

1. Измените любое значение в столбце `after` файла `resources/results.csv` и пересоберите проект — таблица в отчёте и диаграмма на четвёртом слайде обновятся синхронно.
2. Отредактируйте абзац с `"id": "summary"` в `content/conclusion.json` — текст на слайде «Выводы» обновится сам.

> [!NOTE]
> Слайды читают исходный `document.json` напрямую — предварительно собирать `.docx` не нужно. Если вы переименуете ID блоков (`aim`, `goals`, `summary`), обновите ссылки в `content/slides.json` и проверьте связи командой `docgen validate ./report`.

---

## Профили стилей и наследование

Все настройки дизайна хранятся в папке `report/styles/`:
- `styles/document.json` — [параметры страниц, колонтитулы, таблицы, подсветка кода и стили Word](../document/REFERENCE.ru.md#оформление)
- `styles/presentation.json` — [шрифты, палитра и сетка слайдов](../presentation/REFERENCE.ru.md#оформление)
- `styles/charts.json` — [палитра и разрешение диаграмм Matplotlib](../data/REFERENCE.ru.md#оформление)

### Частичное переопределение

В профиле достаточно указать обязательный `kind` и только те свойства, которые вы хотите изменить — остальные сохранят нейтральные значения по умолчанию. Например, этот `styles/document.json` меняет только шрифт и цвет заголовков первого уровня:

```json
{
  "kind": "document_style",
  "styles": {
    "heading_1": {"font_name": "Verdana", "color": "#245B85"}
  }
}
```

### Многослойное наследование через `extends`

Чтобы сделать несколько вариантов оформления на единой базе, переименуйте исходный `styles/presentation.json` в `styles/base.json` и создайте новый `styles/presentation.json` со ссылкой на него:

```json
{
  "kind": "presentation_style",
  "extends": "styles/base.json",
  "accent_color": "#245B85",
  "styles": {
    "title": {"color_role": "accent", "alignment": "left"}
  }
}
```

> [!TIP]
> **Как работают пути и слияние:**
> - Пути в `template`, `extends` и `style_profile` считаются от папки с основной конфигурацией формата (здесь `report/`) и не могут выходить за её пределы.
> - Объекты объединяются рекурсивно, массивы заменяются целиком.
> - Команда `docgen inspect ./report --json` показывает в поле `style_sources`, из какого файла пришло каждое свойство.

В [интерактивных редакторах](../interfaces/INTERACTIVE.ru.md) выберите формат и откройте **Оформление**: `Ctrl+S` сохраняет изменения, `F6` запускает проверку, `F5` собирает проект.

---

## Повторное использование шаблонов

| Задача | Как выполнить |
|---|---|
| Перенести только дизайн | Скопируйте файлы `styles/*.json` или подключите их через `extends` |
| Скопировать проект целиком | `docgen init ./new-report --from ./report` |
| Посмотреть доступные стартовые шаблоны | `docgen templates list` |
| Проинспектировать стили/маркеры DOCX или макеты/заполнители PPTX | `docgen inspect-template ./template.docx` · `docgen inspect-template ./template.pptx --json` |
| Унаследовать структуру и настройки проекта | Задайте `"template": "base.json"` в `document.json` или `presentation.json` |
| Использовать готовый фирменный файл Office | Укажите `base_template` для [Word](../document/REFERENCE.ru.md#шаблон-word) или [PowerPoint](../presentation/REFERENCE.ru.md#шаблон-powerpoint) |

### Внешний пакет шаблонов и правил вуза (`docgen.templates` + `extends`)

Ядро `docgen` намеренно содержит только нейтральные стартовые шаблоны (`document`, `presentation`, `research`). Требования конкретного вуза, ГОСТ-стили, фирменные `.docx`/`.pptx` (`base_template`) и комплекты защиты выносятся в отдельный Python-пакет с точкой входа `docgen.templates`:

1. **Соберите автономный каталог шаблона** внутри пакета (без символических ссылок), используя `"extends"` в `styles/*.json` и `rules/*.json` для наложения кафедральных правил поверх общих вузовских:

   ```text
   my_university_kit/
   ├── __init__.py
   └── starter/
       ├── project.json          # комплект: thesis + slides + handout + abstract
       ├── thesis.json           # style_profile: "styles/thesis.json", rules: ["rules/department.json"]
       ├── slides.json           # source_document: "thesis.json"
       ├── handout.json          # source_document: "thesis.json"
       ├── styles/
       │   ├── university-base.json   # общие шрифты, поля, нумерация
       │   └── thesis.json            # {"kind": "document_style", "extends": "styles/university-base.json", ...}
       └── rules/
           ├── university-rules.json  # общие лимиты, заголовки, пунктуация
           └── department.json        # {"extends": "rules/university-rules.json", ...}
   ```

2. **Зарегистрируйте шаблон в `pyproject.toml`** и верните путь (опционально с описанием):

   ```toml
   [project.entry-points."docgen.templates"]
   university-diploma = "my_university_kit:starter"
   ```

   ```python
   from pathlib import Path

   def starter():
       return {
           "path": Path(__file__).parent / "starter",
           "description": "Комплект диплома вуза (пояснительная записка, слайды, раздатка, речь)",
       }
   ```

3. **Установите пакет и явно разрешите его** через `DOCGEN_PLUGINS`:

   ```bash
   python -m pip install ./my-university-kit
   DOCGEN_PLUGINS=my-university-kit docgen templates list
   DOCGEN_PLUGINS=my-university-kit docgen init ./my-thesis --template university-diploma
   ```

Подробнее о границах доверия плагинов и сочетании шаблонов с внешними проверками `docgen.checks` — в разделе [Расширения](../interfaces/AUTOMATION.ru.md#расширения).

> [!IMPORTANT]
> `docgen init --from` копирует каталог целиком, включая прошлые сборки из `output/`. Удалите лишние артефакты заранее, если не хотите переносить их. Папка назначения должна находиться за пределами шаблона; символические ссылки и специальные файлы не допускаются.

---

## Сборка, проверка и диагностика

| Задача | Команда |
|---|---|
| Проверить JSON, входные файлы, пути и ссылки | `docgen validate ./report` |
| Проверить правила проекта, типографику и переполнение слайдов | `docgen check ./report` |
| Посмотреть итоговую конфигурацию, метрики, единицы и `style_sources` | `docgen inspect ./report --json` |
| Собрать только одну цель или формат из общего проекта | `docgen build ./report --only slides` · `docgen build ./report --only document` |
| Сохранить один файл за пределами папки проекта | `docgen build ./report --only document -o ./result.docx` |
| Добавить HTML-просмотр, речь доклада, отчёт проверки, PNG-диаграммы и манифест релиза | `docgen build ./report --html --speech --report --charts --release-manifest` |
| Упаковать проект и все зависимости в воспроизводимый `.zip` | `docgen bundle ./report -o ./report-src.zip` |
| Отключить контентно-адресуемый кэш диаграмм (`DOCGEN_CACHE_DIR`) | `docgen build ./report --no-cache` · `docgen charts export ./report --no-cache` |
| Посмотреть допустимые поля для схемы или компонента | `docgen schema document` · `docgen describe slide composition` |

### Дополнительные экспорты и манифест релиза

Добавьте `"exports"` (`html`, `pdf`, `report`, `charts`, `speech`, `manifest`, `update_fields`) в `project.json`, чтобы нужные файлы создавались при каждой сборке:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "exports": ["html", "report", "manifest"]
}
```

Флаг `--release-manifest` (или `"manifest"` в `exports`) атомарно записывает рядом с артефактами `release-manifest.json` со списком файлов, их размерами, SHA-256, версией `docgen`, профилем/тегами сборки и итоговыми метриками. Отрендеренные диаграммы кэшируются локально по SHA-256 содержимого (каталог задаётся `DOCGEN_CACHE_DIR`, отключение — флагом `--no-cache`).

### Безопасность путей и сборка черновиков

- Все входные файлы и пути `output` в конфиге должны находиться внутри каталога соответствующей конфигурации.
- Выйти за пределы папки проекта разрешено только через явный флаг `-o` / `--output` при сборке одного формата.
- Черновики с **замечаниями к содержанию или правилам** (`docgen check`) можно собирать. Ошибки JSON, отсутствующие файлы и битые ссылки (`docgen validate`) останавливают сборку до записи.

> [!WARNING]
> **`docgen check ./report --fix` изменяет исходные файлы JSON и подключённые `.md` на диске**, нормализуя пробелы в абзацах, списках, `blockquote` и `callout` (с флагом `--typography` также применяются русские кавычки, тире, неразрывные пробелы и формат чисел без изменения fenced-блоков, формул, таблиц и URL). Проверьте изменения перед публикацией. Подробнее — в руководстве [Проверки, правила и контроль вёрстки](../checks/REFERENCE.ru.md).

---

## PDF

Для экспорта `.pdf` и проверки разметки (`docgen check --layout`) нужен **LibreOffice** или **Microsoft Office на macOS или Windows**. Сначала выполните `docgen doctor` — диагностика покажет выбранный движок для каждого формата, не открывая приложения и не запрашивая разрешений:

```bash
docgen doctor
docgen build ./report --pdf --report
docgen check ./report --layout
```

### Приоритет выбора движка

| Приоритет | Параметр | Поведение |
|---|---|---|
| 1 (высший) | `--engine auto \| libreoffice \| microsoft` | Явный флаг CLI для текущего запуска |
| 2 | Переменная окружения `DOCGEN_PDF_ENGINE` | Выбор движка по умолчанию |
| 3 | Переменная окружения `DOCGEN_SOFFICE` | Явный путь к исполняемому файлу LibreOffice (выбирает `libreoffice`, если движок не задан) |
| 4 (по умолчанию) | Режим `auto` | На macOS и Windows независимо выбирает Word и PowerPoint; при отсутствии приложения или запрете автоматизации macOS переходит на LibreOffice |

### Настройка движков

- **LibreOffice (`--engine libreoffice`):** работает в фоновом режиме на Linux, macOS и Windows. Укажите `DOCGEN_SOFFICE`, если бинарный файл `soffice` не найден в стандартных путях.
- **Microsoft Office на macOS (`--engine microsoft`):**
  1. Войдите в Microsoft Word / PowerPoint на macOS.
  2. В «Системных настройках» → **Конфиденциальность и безопасность → Автоматизация** разрешите терминалу или редактору управлять Word и PowerPoint.
  3. При запросе **Grant File Access** подтвердите доступ к предложенной папке `~/Library/Caches/docgen/word-pdf` или `powerpoint-pdf`. Не удаляйте эти папки, чтобы разрешения сохранились для следующих сборок.
- **Microsoft Office на Windows (`--engine microsoft`):**
  1. Установите локальный Microsoft Word и/или PowerPoint. `docgen doctor` определяет `WINWORD.EXE` и `POWERPNT.EXE` через реестр Windows (`App Paths`) и стандартные пути без запуска приложений.
  2. Конвертация выполняется через PowerShell и COM-автоматизацию (`Word.Application` / `PowerPoint.Application`) на приватных временных копиях с обновлением оглавления/полей Word, гарантированным закрытием в `try/finally`, таймаутом и атомарной заменой выходного PDF.

> [!NOTE]
> Используйте **один и тот же движок PDF и одинаковый набор шрифтов** при экспорте и при проверке `--layout`, чтобы разбиение на страницы совпадало. При сбое конвертации предыдущие файлы сохраняются нетронутыми.

---

**Дальше:** [Документы Word](../document/REFERENCE.ru.md) · [Презентации PowerPoint](../presentation/REFERENCE.ru.md) · [Данные и диаграммы](../data/REFERENCE.ru.md) · [Проверки и правила](../checks/REFERENCE.ru.md)
