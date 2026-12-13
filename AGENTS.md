# AGENTS.md

## Назначение и границы

`docgen` — универсальный Python-инструмент для генерации DOCX и PPTX из строгих JSON-конфигураций. Он не предполагает конкретную организацию, предметную область или тип документа. Состав DOCX задаётся секциями и блоками; PPTX — типизированными слайдами.

Этот корневой файл действует на весь репозиторий. Вложенные `AGENTS.md` не создавайте: контекст намеренно хранится в одном месте.

## Установка и команды

Требуется Python 3.10 или новее.

```bash
python -m pip install -e '.[dev]'
python -m pytest -q
python -m compileall -q docgen
```

Пользовательский CLI:

```bash
docgen init ./project
docgen init ./slides --kind presentation
docgen init ./report --template research
docgen init ./new-work --from ./starter
docgen templates list
docgen plugins list
docgen doctor --json
docgen engines list
docgen ui ./report
docgen gui ./report
docgen validate ./report
docgen check ./report --json
docgen inspect ./report
docgen inspect-template ./template.pptx --json
docgen extract-style ./template.docx -o ./styles/document.json
docgen build ./report --html --speech --report --charts --release-manifest
docgen build ./report --only handout --profile public --var edition=2026
docgen build ./report --pdf --report --engine auto --no-cache
docgen build ./report --update-fields --engine auto
docgen bundle ./report -o ./report-src.zip
docgen serve ./report --host 127.0.0.1 --port 8765 --speech
docgen check ./report --layout --engine libreoffice
docgen check ./report --layout --fix-tables
docgen schema document -o ./schemas/document.schema.json
docgen import references ./refs.bib -o ./references.json
docgen import docx ./draft.docx -o ./imported-project
docgen import markdown ./book.md -o ./md-project
docgen watch ./report --html
docgen-doc build ./report
docgen-slides build ./report
docgen-charts export ./report --format svg
docgen build ./project/document.json
docgen build ./project/document.json -o ./result.docx
docgen build ./slides/presentation.json -o ./result.pptx
docgen --help
docgen --version
python -m docgen --help
```

Основная точка входа — команда `docgen` либо `python -m docgen`. Не используйте прямой запуск внутренних модулей как пользовательский API.

Полную установку даёт `.[all]`, отдельные движки доступны через `.[document]` и `.[presentation]`, а опциональная подсветка синтаксиса `Pygments` — через `.[highlight]`. Следите за ленивыми импортами. В отдельном окружении сборка одного формата должна проходить без второго движка и без `Pygments`, включая связанный PPTX по JSON документа.

Для PDF и `check --layout` используйте `docgen.pdf`. Приоритет выбора задают `--engine`, затем `DOCGEN_PDF_ENGINE`, затем явный путь `DOCGEN_SOFFICE` для LibreOffice. По умолчанию `auto` независимо выбирает Word и PowerPoint на macOS и Windows (COM через PowerShell с `try/finally` и таймаутом), с переходом на LibreOffice при отсутствии приложения или известной проблеме доступа macOS до конвертации. При ошибке конвертации сохраняйте предыдущие файлы и сообщайте об ошибке. Один экземпляр `PdfRenderer` должен обслуживать полную и текстовую версии одной цели. Диагностика `doctor` не запускает приложения и не запрашивает разрешений (на Windows проверяет реестр и стандартные пути Office).

Для раздельной поставки запустите `python tools/build_packages.py --out dist/components` с установленными `uv` и `.[dev]`. Пакеты `docgen-core`, `docgen-charts`, `docgen-doc`, `docgen-slides` одной версии владеют разными файлами пространства `docgen`. Проверяйте их в чистых окружениях, отдельно от монолитного пакета. Экспорт графиков из составного проекта должен работать без библиотек Office. Общий код обработки ссылок находится в `project/citations.py`.

При подготовке выпуска собирайте wheel и sdist из одного коммита. В `MANIFEST.in` сохраняйте `tools/build_packages.py` и `CHANGELOG.md`. Проверьте запуск тестов из распакованного sdist и установку из wheel вне репозитория. Пакет `docgen` на PyPI относится к другому проекту. Для установки этого выпуска используйте файлы GitHub Releases.

## Источники истины

При расхождениях используйте такой приоритет:

1. Тесты и фактическая реализация в `docgen/` — поведение runtime.
2. Pydantic-модели в `docgen/config/` — единственный контракт JSON.
3. Быстрый старт и минимальные примеры находятся в `README.md` и `README.ru.md`. В `docgen/` у каждого руководства есть английская (`.md`) и русская (`.ru.md`) версии. Обновляйте обе версии вместе. Тесты собирают примеры из самих руководств.

Ручных JSON Schema нет. Не добавляйте параллельный контракт, который придётся синхронизировать с Pydantic.

## Архитектура

Оба формата используют общий поток до выбора генератора:

```text
CLI / Textual / Tk / локальный MCP
  -> application.load_targets(source, only)
  -> project.json либо отдельные конфигурации
  -> load_project(config_path)
  -> выбор модели по kind
  -> template, source_document, style_profile и rules
  -> переменные, данные, метрики, внешние блоки и ресурсы
  -> Pydantic, проверка ссылок, цитат и безопасности путей
  -> LoadedProject с источниками настроек, зависимостями, метриками и единицами
  -> check либо build_loaded
  -> DocumentGenerator или PresentationGenerator
  -> дополнительные экспорты и атомарная замена файлов
```

DOCX:

```text
DocumentGenerator
  -> DocumentFormatter
  -> SectionRendererRegistry
  -> BlockRendererRegistry
  -> ResourceRegistry / CitationRegistry / DiagramRegistry
  -> python-docx
```

PPTX:

```text
PresentationGenerator
  -> PresentationStyleProfile
  -> typed slide dispatch
  -> SlideFactory
  -> ResourceRegistry / DiagramRegistry
  -> python-pptx
```

Генераторы оркестрируют процесс. Они не должны содержать предметные ветки или логику конкретного вида документа.

## Карта репозитория

```text
docgen/
├── cli.py                 # argparse и отдельные точки входа
├── application.py         # выбор целей, загрузка, сборка
├── project/               # шаблоны, внешние файлы, переменные, Markdown, импорт Markdown
├── interfaces/            # общие команды интерфейсов, Textual, Tk, MCP
├── checks/                # диагностика, типографика, PDF-разметка, авторазбиение таблиц
├── export.py              # HTML, отчёт
├── speech.py              # генерация речи доклада DOCX/HTML из PresentationConfig
├── serve.py               # локальный live-reload веб-сервер предпросмотра (stdlib HTTP + SSE)
├── bundle.py              # воспроизводимая упаковка .zip и release-manifest.json
├── pdf/                   # выбор движка, LibreOffice, Word/PowerPoint (macOS/Windows), растеризация PNG
├── watch.py               # отслеживание входных файлов по целям (update и poll_loaded)
├── plugins.py             # разрешённые entry points, внешние проверки и шаблоны
├── sdk.py                 # публичный контракт Component API 1
├── components.py          # расширение типизированных моделей и вызов обработчиков
├── data/                  # наборы данных и вычисления
├── highlight.py           # ленивый модуль подсветки синтаксиса (Pygments + детерминированный fallback)
├── charts.py              # отдельный пакетный экспорт графиков
├── resources.py           # общий поиск ресурсов по ID
├── io.py                  # атомарное сохранение
├── config/
│   ├── common.py          # строгая базовая модель и enums
│   ├── document.py        # DOCX, секции и блоки
│   ├── resources.py       # общие модели таблиц, изображений и диаграмм
│   ├── schema.py          # JSON Schema из Pydantic
│   ├── paths.py           # границы проекта и учёт зависимостей
│   ├── presentation.py    # PPTX и discriminated slide unions
│   ├── document_style.py  # DOCX: страницы и семантические стили
│   ├── presentation_style.py # PPTX: типографика, палитра и геометрия
│   ├── style_common.py    # типы значений и частичные overrides ролей
│   ├── defaults/          # нейтральные JSON-профили DOCX и PPTX
│   ├── citations.py       # общий синтаксис и обход цитат
│   ├── images.py          # preflight изображений для выбранного формата
│   ├── svg.py             # безопасная XML-санитизация SVG и PNG-fallback для Office
│   └── loader.py          # JSON, внешнее содержимое, пути, graph validation
├── document/
│   ├── generator.py       # DOCX orchestration
│   ├── formatter.py       # страницы, колонтитулы, стили, номера страниц
│   ├── citations.py       # {{cite:id}} -> [N]
│   ├── field_cache.py     # чтение/запись кэшированных номеров страниц в PAGEREF/NUMPAGES
│   ├── resources.py       # lookup по ID
│   ├── style_extract.py   # извлечение DocumentStyleProfile из .docx
│   ├── docx_import.py     # импорт существующего .docx в проект docgen
│   ├── sections/          # content, toc, lists (figures/tables/listings), glossary, bibliography
│   └── blocks/            # обработчики блоков (включая callout.py для blockquote/callout)
├── diagrams/              # chart registry, Matplotlib renderers и контентно-адресуемый кэш (cache.py)
└── presentation/          # PPTX generator, style_extract.py и slides с профилем оформления
tests/                     # unit, integration, CLI и smoke tests
```

## Контракты конфигурации

Корневое поле `kind` обязательно:

- `document` выбирает `DocumentConfig` и выход `.docx`;
- `presentation` выбирает `PresentationConfig` и выход `.pptx`.
- `project` выбирает `Workspace` с одной или двумя целями (`document`/`presentation`) либо именованным словарём `targets: dict[Key, Path]`, опциональными `exports` (`html`, `pdf`, `report`, `charts`, `speech`, `manifest`, `update_fields`) и опциональными `profiles: dict[Key, BuildProfile]`.
- `charts` выбирает `ChartsConfig` для `docgen charts export`.

`template` задаёт наследование конфигурации, `extends` задаёт наследование профиля оформления или правил, `base_template` указывает исходный файл Office. Пути считаются от каталога JSON соответствующей цели. Объекты объединяются рекурсивно, массивы заменяются целиком. Требования к структуре, объёму и оформлению находятся в `rules`. Предметные данные храните в шаблонах (или внешних пакетах `docgen.templates`). `source_document` связывает презентации и вторичные документы (раздатка, автореферат) с исходным документом, наследуя `variables`, `datasets`, `metrics`, `units`, `resources` и `references` с защитой от циклов. `--only` принимает имя цели или формат (`document`/`presentation`); `watch` пересобирает только затронутые цели. Профили сборки (`profiles` в `Workspace`/`ProjectBase`, `tags: list[Key]` на `DocumentNode`/`Slide`, CLI-флаги `--profile`, `--tag`, `--exclude-tag`, `--var KEY=VALUE`) фильтруют секции/блоки/слайды до разрешения нумерации, счётчиков и цитат без изменения исходников на диске, выдавая понятную ошибку при ссылке на отфильтрованный элемент или пустом результате.

Кэш рендера диаграмм (`docgen/diagrams/cache.py`, каталог `DOCGEN_CACHE_DIR` или системный кэш пользователя) адресует файлы по SHA-256 от версии `docgen`, канонического JSON модели графика (без `id`), `ChartStyle`, формата и параметров рендера с атомарной записью `os.replace`, перегенерацией повреждённых файлов и флагом `--no-cache`. `docgen serve` работает строго на стандартной библиотеке (`ThreadingHTTPServer` + SSE, бинд `127.0.0.1`, строгий CSP, только отрендеренные в памяти вкладки) и отслеживает изменения через `Watcher.poll_loaded()`. `docgen bundle` упаковывает проект и реальные зависимости в воспроизводимый `.zip` с защитой от zip-slip; `--release-manifest` (и `"manifest"` в `exports`) атомарно пишет `release-manifest.json` с размерами, SHA-256, версией, профилем и метриками. `docgen extract-style` и `docgen import docx` лениво импортируют `python-docx`/`python-pptx`, а `docgen import markdown` работает без библиотек Office.

`inspect --json` показывает `style_sources`, `metric_units`, `profile` и `tags` по имени каждой цели. Сохраняйте происхождение унаследованных свойств, проверяйте совместимость объявленных `units` до рендеринга. Правила `section_rules`, `headings` (включая `min_subsections` и `forbid_consecutive`), `list_punctuation`, `mentions_before`, `require_figure_captions`, `check_abbreviations`/`ignore_abbreviations`, `forbid_unused` и `require_slide_notes` (предупреждение для слайдов без `notes`) применяются в `check`. Для `pages` и `text_pages` нужна проверка PDF. Объём `text_pages` оценивается отдельной временной сборкой без рисунков, таблиц и исключённых ролей. `--layout --fix-tables` после PDF-прогона находит таблицы с `table_continuation`, итеративно вычисляет минимальный набор `break_before_rows` без рассечения `merges` и атомарно обновляет JSON через `save_candidate`. `--typography --fix` расставляет `\u00a0` для инициалов, сокращений (`рис.`, `табл.`, `с.`, `г.`, `гг.`, `т. е.`, `т. д.`, `и др.`), `№`, `§` и безопасно обрабатывает подключённые `.md` файлы без изменения fenced-блоков, math-блоков, таблиц и URL. `--speech` (и `"speech"` в `exports`) собирает редактируемую речь доклада `.docx` (и HTML при `--html`) с таймингом из `duration_seconds`, заметками `notes` и `DocumentStyleProfile` через ленивый импорт `python-docx`.

Оформление обоих форматов задаёт `style_profile`: inline объект либо путь к JSON от project root. Маркер профиля обязателен: `kind="document_style"` или `kind="presentation_style"`. Нейтральные значения берите из `config/defaults/document.json` и `config/defaults/presentation.json`. Эти же файлы `docgen init` копирует в `styles/`. В проекте `research` палитра и разрешение диаграмм вынесены в `styles/charts.json` через `chart_style`. Свойство `foreground_color` задаёт цвет текста, осей и соединительных линий Matplotlib. Режим `monochrome` имеет приоритет.

Профиль описывает только оформление, без обязательных разделов или предметной логики. Поля `formatting`, `theme` и старые классы форматирования удалены; слой обратной совместимости не добавлять.

DOCX использует Word paragraph styles для body, заголовков 1–6, списков, ячеек/подписей таблиц, рисунков (`figure`), подписей рисунков и листингов, блоков кода, формул (`formula`) и пояснений к ним, глоссария, примечаний (`note`), цитат (`blockquote`, `blockquote_attribution`), врезок (`callout`, `callout_title`), колонтитулов (`header`, `footer`), библиографии и номеров страниц (включая `all_caps` через `<w:caps/>`, точный/минимальный интервал в пунктах `line_spacing_pt` + `line_spacing_rule: "exact" | "at_least"`, а также `style_locale: "en" | "ru"` и `style_names` для локализации/переименования пользовательских стилей Word при сохранении встроенных `Normal`/`Heading 1–6`). Роли `figure` и `formula` по умолчанию используют `line_spacing: 1`, предотвращая обрезание изображений и дробей при точном интервале `body`. Не подменяйте профиль прямым форматированием runs. `None` у вторичного свойства означает наследование body; явно заданные параметры блока имеют приоритет. Исключённый из TOC заголовок сохраняет оформление и получает outline level 9. `DocumentListStyle` поддерживает форматы `decimal` и `letter` (`letter_alphabet`, `letter_suffix`) и поуровневые переопределения `levels` для уровней 0–8. `DocumentStyleProfile` задаёт колонтитулы `header`/`footer` (зоны `left`/`center`/`right` с поддержкой многострочного текста `\n`, `{{var:...}}`, `{{field:page}}`, `{{field:page_count}}`, локальный `logo` с проверкой границ и `validate_image`, опциональный `style` зоны, `show_on_first_page`, отдельную полосу `first` только для 1-й страницы, `different_odd_even` с `<w:evenAndOddHeaders/>`, `border_color`/`border_width_pt`, переопределения на `SectionPage` включая `header_distance_cm`/`footer_distance_cm` и разрешение колонтитула в разделах с `show_number: false`), оформление `code` (`background_color`, `border_color`, `border_width_pt`, `padding_cm`, `syntax_highlight`, `syntax_theme`), `blockquote`, `callout` и `tables` (`borders: "grid" | "none" | "booktabs"`, `border_color`, `border_width_pt`, `zebra_fill_color`, `cell_padding_cm`). `--update-fields` (и экспорт `"update_fields"`, а также `--pdf` для `.docx`) записывает рассчитанные локальным Word/LibreOffice кэшированные номера страниц в поля `PAGEREF`/`NUMPAGES` (оглавление, списки объектов, `{{pageref:...}}`, `{{field:page_count}}`) через `docgen/document/field_cache.py`.

Для PPTX свойство роли `color_role` выбирает цвет палитры (`text`, `title`, `accent`). Явный `color` имеет приоритет. Для HTML и Tk используйте те же профили и наследование, что и для вывода Office.

PPTX использует типизированные текстовые роли и `SlideBox` с координатами/размерами в долях слайда. Не возвращайте фиксированные координаты и размеры шрифтов в `SlideFactory`. Геометрия, размер слайда, палитра, padding и стили должны проходить валидацию до рендеринга. Переполнение длинным текстом не решается автоматическим разбиением.

Частичное переопределение роли или layout box сохраняет остальные defaults этой роли; Pydantic-модели остаются единственным контрактом. Новые свойства профиля должны иметь реального consumer и проверку результата DOCX/PPTX, а не только тест модели.

Для DOCX:

- секции: `content`, `toc`, `list_of_figures`, `list_of_tables`, `list_of_listings`, `glossary`, `bibliography`;
- блоки: `paragraph`, `heading`, `bullet_list`, `numbered_list`, `blockquote`, `callout`, `table`, `figure`, `figure_group`, `code`, `form`, `formula`, `page_break`;
- `content`-секция содержит ровно одно из `content` или `content_file`; для `role == "appendix"` допускается `appendix_status`;
- `list_of_figures`, `list_of_tables` и `list_of_listings` ставят Word-закладки на подписи объектов, генерируют кэшированные записи с табуляцией и `PAGEREF` (с поддержкой `prepare_for_pdf`), отображаются в HTML/Tk и учитываются в `rules`/`structure`/`inspect`;
- `blockquote` (`text`, `attribution`, `markup`, `math`) и `callout` (`variant: "note" | "tip" | "important" | "warning" | "caution"`, `title`, `text` или `content`, `markup`, `math`) поддерживаются в JSON и Markdown (`> ...`, `> [!NOTE]`..`> [!CAUTION]`), участвуют в обходе `{{cite:...}}`, `{{ref:...}}`, `{{pageref:...}}`, `{{footnote:...}}`, `{{var:...}}`, проверках и `--typography --fix`;
- `glossary`-секция принимает встроенный список `entries` (`{term, definition}`) либо путь к JSON-файлу, `sort` (`none` / `alphabetical`) и `layout` (`list` / `table`);
- внешний content использует тот же массив блоков либо поддерживаемое подмножество Markdown (включая `~~strikethrough~~`, `^superscript^`, `~subscript~`, цитаты и GitHub alerts, fenced-блоки кода, inline-разметку в ячейках таблиц и блочные директивы с опциональной подписью `{{figure:id|Подпись}}` и `{{table:id|Подпись}}`);
- таблицы и рисунки вставляются явно по `ref`, совпадающему с resource ID; таблицы поддерживают `markup`, `math`, `number_columns`, `repeat_column_numbers`, `note`, обход `{{cite:...}}`, `{{ref:...}}`, `{{pageref:...}}`, `{{footnote:...}}`, стили `booktabs`/zebra/padding в OOXML и CSS, а `DatasetTable` поддерживает `column_formats` (`precision`, `comma`, `space`, `plus`, `prefix`, `suffix`) без изменения сырого датасета; `FormCell`/`FormBlock` поддерживают `row_span` (с валидацией пересечений и границ), `markup`, `math` и вставку `image` (локальный путь или ресурс с проверкой границ и preflight); составные рисунки `figure_group` поддерживают сетку `columns`, подписи подрисунков (`subfigure_alphabet`, `subfigure_label_suffix`, `subfigure_ref_separator`), `note` и ссылки на группу/подрисунок;
- блоки `code` принимают `code` или локальный `content_file`, поддерживают нумерацию `listings`, `{{count:listings}}`, `line_numbers`, разбиение `lines_per_page` / `break_before_lines`, заливку/рамку (`w:shd`, `w:pBdr`) и ленивую подсветку синтаксиса через `docgen/highlight.py` (`Pygments` в `.[highlight]`) с детерминированным fallback;
- формулы поддерживают `punctuation`, выравнивание пояснений с `explanations_prefix`, а также `explanations_markup` и `explanations_math`;
- `{{cite:id}}` ссылается на источник (поддерживаются `preset: "gost" | "apa7" | "ieee" | "harvard" | "vancouver"`, `locale_overrides: dict[str, BibliographyLocaleStyle]`, нарративные ссылки `{{cite:id|narrative}}`, `sort_citations`, `collapse_ranges`, `max_authors`, `et_al_label`, `citation_style: "numeric" | "author_year"`, структурированные типы `book`, `web`, `article`, `conference`, `chapter`, `thesis`, `standard`, `law`, `patent` с опциональными `doi`, `volume`, `edition`, `isbn`, `issn`, а также прямое подключение `.bib`, `.ris`, `.csl.json` и `docgen import references`); `{{ref:id}}` подставляет номер объекта или раздела (при `numbering.link_references: true` — кликабельный `<w:hyperlink w:anchor="...">` в DOCX и `<a href="#...">` в HTML), `{{pageref:id}}` вставляет номер страницы через Word bookmark + `PAGEREF` и HTML-якорь; `DocumentNumbering` поддерживает `chapter_prefix` и `appendix_in_toc` (Word `TC` field + `\f C` для изоляции от списков объектов `F`/`T`/`L`, кэш TOC и HTML). Нумерацию и цитаты разрешайте до рендеринга.
- `{{count:...|plural:...}}` поддерживает 2 формы (en) и 3 формы (ru/be/uk); `{{metric:...}}` поддерживает безопасные комбинируемые модификаторы `+`, `comma`, `space` (`\u00a0`) и `.Nf` (например `{{metric:delta|+comma:.1f}}`). Сохраняйте в `LoadedProject.metrics` числовые значения и используйте один синтаксис переменных в текстах и шаблонах Word.
- данные (`config/data.py`, `data/`): `DatasetFile` поддерживает `.csv`, `.tsv`, `.json`, `.xlsx`; `DatasetView` и `AggregateMetric` поддерживают декларативные предикаты `where` (`gt`, `gte`, `lt`, `lte`, `ne`, `in`, `contains` без `eval`); `DatasetView` поддерживает `join` (`inner`/`left` с проверкой зависимостей/циклов), `computed_columns` (бинарные операции с контролем деления на ноль, конечности и единиц) и `limit`; `Operation` включает `stdev`, `variance`, `first`, `last` и параметризованный `percentile` (`p` 0..100) с проверкой минимального числа наблюдений.
- диаграммы поддерживают `radar`, `stacked_horizontal_bar`, `stacked_bar_100`, `multi_scatter` (с `trendline`), `multi_line`, `area`, `combo` (столбцы + линия, опционально `secondary_ylabel`/`secondary_ylim`), `NATIVE_CHARTS` включает `area` и `combo` со вторичной осью OOXML; `ChartOptions` поддерживает `xscale`/`yscale` (`linear`/`log` с pre-render проверкой положительности), `xtick_rotation`, `annotations`, `bands` (`line`/`multi_line`), `reference_lines` и `error_bars` (`bar`, `horizontal_bar`, `grouped_bar`, `line`, `multi_line`, `combo`); векторный SVG поддерживается через `.svg` в `ImageFigure` и `vector: bool` (`<asvg:svgBlip>` + PNG-fallback, санитизация XML без `lxml` в `config/svg.py`); офлайн-парсер `data/mermaid.py` и рендереры `diagrams/structure.py`, `diagrams/mermaid_diagrams.py` поддерживают `flowchart`/`graph` (`subgraph`, `-.->`/`==>`, `[(DB)]`/`([...])`), `sequenceDiagram` (`alt`/`else`/`opt`/`loop`, активации `activate`/`deactivate`/`+`/`-`), `erDiagram`, `classDiagram` (`ClassFigure`) и `stateDiagram-v2` (`StateFigure`) без Node.js/JS.
- `{{footnote:id}}` в абзацах, списках, ячейках таблиц и пояснениях к формулам создаёт сноску Word. `footnotes` и `bibliography_style` принимают объект или путь к JSON. `language_order` и `language_groups` задают разные способы группировки. `repository_url` дополняет запись адресом репозитория.
- В `base_template` для Word используйте либо `{{content}}`, либо упорядоченные `{{content:имя}}`. Поддерживайте `template_slot`, геометрию бланков, объединения ячеек и явные разрывы таблиц `rows_per_page` или `break_before_rows` при изменениях предпросмотра.
- Библиография содержит только использованные источники. По умолчанию действует порядок первого упоминания.
- `prefix` библиографии допускает только поле `{number}`; литеральные скобки экранируются как `{{` и `}}`;
- уровни списков 0–8 имеют явные OOXML-определения; каждый блок нумерованного списка получает независимый счётчик.

Для PPTX slide models являются discriminated union (включая `code` с `code`/`content_file`, `language`, `line_numbers` и ленивым `highlight.py`, `section_divider`, `formula`, `from_document` для `contents`/`sources`, `markup: "markdown"` на текстовых/списочных/табличных слайдах и компонентах, вложенные и нумерованные списки `list_style: "bullet" | "numbered"` с уровнями 0..3/`children` в `bullets`/`two_column`, Таблицы 2.0 с `markup`, `math`, `column_alignments`, `zebra_fill_color`, `highlight_rows`/`highlight_columns`, слайдовые цитаты `{{cite:...}}` при подключённом `source_document`, проекцию `CodeBlock` через `LinkedSlide`, а также компоненты `code` и `formula` с нативным OMML). `PresentationStyleProfile` поддерживает `variants: dict[str, SlideVariant]` и поле `variant` на базовом `Slide` (с pre-render проверкой), карточки (`card_fill_color`, `card_border_color`, `card_border_width_pt`, `card_accent_bar` — нейтральный default выключен) для `metrics`/`steps`/`timeline`/`quote`/`composition`, стиль кода (`styles.code`, `code`), навигационный chrome (`slide_number`, `footer`, `logo`, `progress_bar`, `section_header` с автонаследованием заголовка `section_divider`) и нейтральные defaults в `config/defaults/presentation.json`. `docgen inspect-template <path.docx|pptx> [--json]` инспектирует макеты/заполнители PPTX и стили/маркеры `{{content}}` DOCX. Не возвращайтесь к одной модели со множеством необязательных полей: тип слайда должен требовать ровно свои данные.

Области `composition`, `code`, `metrics`, `steps`, `timeline`, `quote`, `gallery`, `charts`, `section_divider`, `formula`, chrome (`progress_bar`, `section_header`, `slide_number`, `footer`, `logo`), карточки и привязки `template_bindings` задаёт `slide_regions` для рендера, проверок и HTML. В PPTX каждый пункт списка остаётся одним абзацем, включая переносы строк внутри пункта. Переполнение оценивается с учётом шрифтов, вложенных отступов и Markdown-спанов. Общие операции редактора структуры F4 и MCP 2.0 (`describe_component`, `read_config_field`/`edit_config_field`, транзакционный `batch_edit`, `check_document`, `render_preview_pages`) должны проверять предлагаемое содержимое через загрузчик до атомарной записи (`staged_outputs`) и обнаруживать устаревшие правки.

Все модели наследуются от `StrictModel` с `extra="forbid"`. Корневые конфиги (`ProjectBase`, `Workspace`, `ChartsConfig`, `DocumentStyleProfile`, `PresentationStyleProfile`, `RuleSet`) наследуются от `RootConfigModel` и принимают необязательный `"$schema"`, сохраняя `extra="forbid"` для всех остальных ключей. Опечатка в JSON должна приводить к понятной ошибке, а не игнорироваться.

## Маршрутизация изменений

- Новый CLI-сценарий: `docgen/cli.py` и CLI-тест.
- Новое или изменённое JSON-поле: соответствующая Pydantic-модель, loader/consumer, негативный и позитивный тест, README.
- Новый тип секции: модель union в `config/document.py`, renderer в `document/sections/`, импорт регистрации в `sections/__init__.py`, тест.
- Новый тип блока: модель union, renderer в `document/blocks/`, импорт регистрации, unit и generator test.
- Новый тип диаграммы: typed resource model, renderer с `DiagramRegistry.register`, импорт в `diagrams/__init__.py`, PNG test и integration test формата-потребителя.
- Новый тип слайда требует отдельную модель, union, регистрацию в `presentation/renderers.py`, поддержку в `SlideFactory`, проверках макета и предпросмотре, тест.
- Форматирование DOCX: `document/formatter.py`; проверяйте значения python-docx и нужный OOXML.
- Профили оформления находятся в `config/document_style.py` и `config/presentation_style.py`. Файлы подключаются через `project/inputs.py`. Стартовые проекты создаёт `project/starters.py`.
- В `project/templates/` храните только универсальные примеры для `document`, `presentation` и `research`. Для своих проектов используйте `--from` или `docgen.templates`. Проверяйте шаблоны и профили в wheel и создание проекта из установленного пакета.
- Для внешних блоков, разделов, слайдов и диаграмм используйте `Component` из `docgen.sdk` и группы `docgen.blocks`, `docgen.sections`, `docgen.slides`, `docgen.charts`. Доступны также `docgen.checks` и `docgen.templates`. Только явно разрешённые дистрибутивы из `DOCGEN_PLUGINS` могут загружать код. `plugins list` читает только метаданные. Проверяйте обнаружение и генерацию в новом процессе.
- Общая запись файлов: `docgen/io.py`; не дублируйте atomic-save реализацию.

Сохраняйте небольшие модули с одной ответственностью. Регистрация должна происходить через package `__init__.py`, иначе renderer не будет обнаружен при обычном импорте.

## Тестирование и проверка

Для feature и bugfix используйте RED → GREEN → REFACTOR: сначала тест и ожидаемое падение, затем минимальная реализация.

Минимальная проверка любого изменения:

```bash
python -m pytest -q
python -m compileall -q docgen
git diff --check
```

Дополнительно:

- изменения моделей: позитивные defaults, `extra_forbidden`, cross-field ошибки и refs;
- loader и paths: обычный путь, `..`, симлинк наружу, отсутствующий файл;
- DOCX: открыть результат через `docx.Document` и проверить абзацы, таблицы, shapes или XML;
- PPTX: открыть результат через `pptx.Presentation` и проверить слайды и shapes;
- диаграммы: проверить непустой PNG каждого типа;
- CLI: проверить return code, stdout/stderr и реальный выходной файл.

Перед завершением сделайте smoke-сборку обоих форматов в `mktemp -d`, а не внутри репозитория. Визуальные изменения дополнительно откройте в Word/LibreOffice или PowerPoint/LibreOffice Impress.

Тест реального экспорта Microsoft на macOS запускается отдельно через `DOCGEN_TEST_MICROSOFT=1 python -m pytest -q tests/test_pdf_engines.py -k microsoft_exports`. Он открывает временные копии в Word и PowerPoint и требует разрешения macOS на автоматизацию. Обычные тесты не должны открывать эти приложения.

Для временных PDF Microsoft Office использует выделенные каталоги `~/Library/Caches/docgen/word-pdf` и `~/Library/Caches/docgen/powerpoint-pdf`. Приложения запоминают разрешение на запись в эти каталоги. Удаляйте только созданный текущей конвертацией файл, включая ошибки. Проверяйте, что повторная сборка и пересчёт `text_pages` не запрашивают доступ к новой папке.

## Ошибки и безопасность путей

- Полная валидация выполняется до рендеринга.
- Значения диаграмм должны быть конечными; значения круговой диаграммы неотрицательны и хотя бы одно положительно. Цвета категорий проверяются до рендеринга.
- Изображения проверяются на корректность и поддержку выбранным форматом до рендеринга; ошибка содержит ID ресурса и путь.
- Относительные input paths разрешаются от директории корневого JSON.
- `..` и симлинки не могут вывести input за project root.
- Неизвестный resource ref или citation ID — ошибка, а не молчаливый пропуск.
- `LoadedProject.output_path` проверяет расширение до создания каталогов экспорта. Конфигурационный output ограничен корнем проекта, явный `-o` может указывать наружу.
- Выход сначала сохраняется во временный файл рядом с target, затем заменяется через `os.replace`.
- Временные диаграммы создаются в `TemporaryDirectory` и удаляются при успехе и исключении.
- Имена файлов диаграмм не зависят от ID ресурсов. Для пакетного экспорта проверяйте пути выбранного формата через `chart_paths`. Внутренние имена временных PNG не являются публичным контрактом.
- Ошибка не должна повреждать уже существующий target.
- Несколько результатов записывайте через `staged_outputs`. Проверьте откат при сбое замены и коллизии путей.
- Изображения в PPTX вписываются в отведённую область с сохранением пропорций и центрированием.

CLI пишет краткую диагностическую ошибку в stderr и возвращает 1. С `--json` диагностика идёт в stdout. Синтаксические ошибки `argparse` возвращают 2. Требования к содержимому проверяет `check`. Черновики с нарушениями правил допускают сборку после успешной валидации входных файлов.

## Гигиена репозитория

- Не коммитьте `.docx`, `.pptx`, временные диаграммы, caches, virtualenv или `*.egg-info`.
- Не добавляйте реальные пользовательские проекты и документы в корень.
- Не создавайте второй самостоятельный файл агентских инструкций.
- При изменении поведения сначала обновляйте модели и тесты, затем `README.md` и `AGENTS.md`.
- Учитывайте уже существующие изменения в рабочем дереве и не перезаписывайте их без проверки.

## Известные ограничения

- TOC является Word field и без `--update-fields` / `--pdf` требует обновления после открытия.
- Прохождение OOXML-тестов не гарантирует визуально корректный макет.
- HTML даёт приближённый просмотр. Проверки страниц зависят от шрифтов и распознавания заголовков в PDF.
- Поддерживаются подмножества Markdown, Mermaid и LaTeX. Сноски не могут быть вложенными.
- Автоматический перенос Word повторяет шапку без подписи продолжения. Для точных бланков в LibreOffice используйте высоты строк и выравнивание ячеек, поскольку вертикальное выравнивание всей страницы может игнорироваться.
- Библиографию и соответствие требованиям конкретной организации нужно проверять вручную.
- Значения по умолчанию нейтральны; специфические требования задаются только конфигурацией.
