# Документ и презентация из одного проекта

[На главную](../../README.ru.md) · [English](REFERENCE.md)

После [установки docgen](../../README.ru.md#установка) создайте проект в новой или пустой папке.

```bash
docgen init ./report --template research
docgen build ./report --html
```

В `report/output/` появятся `report.docx`, `slides.pptx` и два HTML-файла для просмотра. Для пересборки при каждом сохранении запустите `docgen watch ./report --html`.

## Где менять содержимое

| Файл в `report/` | Что изменить |
|---|---|
| `variables.json` | Название отчёта и имя автора в обоих файлах |
| `structure.json` | Состав, порядок и нумерацию разделов |
| `content/intro.json`, `content/results.json`, `content/conclusion.json` | Текст, списки, расположение таблицы и рисунка |
| `content/slides.json` | Состав слайдов и ссылки на блоки документа |
| `resources/results.csv` | Данные для таблицы, диаграммы и расчётов |
| `resources/metrics.json`, `resources/objects.json` | Формулы, подписи и тип диаграммы |
| `document.json`, `presentation.json` | Пути к профилям и результатам, дополнительные проверки |

Попробуйте изменить значение в столбце `after` файла `resources/results.csv`. После сборки сравните таблицу в отчёте с диаграммой на четвёртом слайде. Измените абзац с `"id": "summary"` в `content/conclusion.json`. Текст обновится и на слайде «Выводы».

Слайды читают исходный JSON документа. Если переименуете блоки `aim`, `goals` или `summary`, обновите ссылки в `content/slides.json`. Команда `docgen validate ./report` проверит связи.

## Как настроить оформление

В папке `report/styles/` лежат редактируемые файлы. Для [документа](../document/REFERENCE.ru.md#оформление) измените `document.json`, для [слайдов](../presentation/REFERENCE.ru.md#оформление) — `presentation.json`. В `charts.json` можно менять палитру и разрешение [диаграмм](../data/REFERENCE.ru.md).

Можно оставить в профиле только изменённые свойства и обязательный `kind`. Например, замените содержимое `styles/document.json`, чтобы изменить шрифт и цвет заголовков первого уровня.

```json
{
  "kind": "document_style",
  "styles": {"heading_1": {"font_name": "Verdana", "color": "#245B85"}}
}
```

Чтобы сохранить базовое оформление для нескольких вариантов, переименуйте исходный `styles/presentation.json` в `styles/base.json`. Создайте новый `styles/presentation.json` со ссылкой на него. Путь в `extends` считается от папки с основной конфигурацией. В этом примере это `report/`.

```json
{
  "kind": "presentation_style",
  "extends": "styles/base.json",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}}
}
```

Запустите `docgen inspect ./report --json`, чтобы увидеть источники настроек в `style_sources`. В [редакторе](../interfaces/INTERACTIVE.ru.md) выберите нужный формат и откройте «Оформление». Нажмите Ctrl+S для сохранения, F6 для проверки и F5 для сборки.

## Как использовать свой шаблон

Для повторного использования оформления скопируйте нужные профили в другой проект. Чтобы перенести ещё и структуру с данными, подготовьте папку без результатов прошлых сборок и выполните `docgen init ./new-report --from ./report`. Команда копирует папку целиком. Выберите папку назначения за пределами шаблона. Символьные ссылки и специальные файлы не поддерживаются.

Команда `docgen templates list` показывает доступные шаблоны. Если у вас уже есть файлы Office, подключите их через `base_template` по инструкции для [Word](../document/REFERENCE.ru.md#шаблон-word) или [PowerPoint](../presentation/REFERENCE.ru.md#шаблон-powerpoint).

## Сборка и проверка

| Задача | Команда |
|---|---|
| Проверить JSON, входные файлы и ссылки | `docgen validate ./report` |
| Проверить ещё и правила проекта, найти переполнение на слайдах | `docgen check ./report` |
| Собрать только слайды | `docgen build ./report --only presentation` |
| Сохранить документ по другому пути | `docgen build ./report --only document -o ./result.docx` |
| Добавить HTML, отчёт о проверке и диаграммы PNG | `docgen build ./report --html --report --charts` |
| Посмотреть допустимые поля | `docgen schema document` или `docgen describe slide composition` |

В `project.json` можно добавить `"exports": ["html", "report"]`, чтобы получать эти файлы при каждой сборке. Все входные файлы и пути `output` должны оставаться в папке соответствующей конфигурации. Для одного результата `-o` позволяет выбрать другую папку.

`template` подключает базовую конфигурацию проекта. В профилях оформления и файлах правил `rules` для наследования служит `extends`. Настройки внутри объектов объединяются, массивы заменяются целиком. Черновик можно собрать с замечаниями к содержанию. Ошибки в JSON и ссылках нужно исправить до сборки.

**`docgen check ./report --fix` изменяет исходные JSON-файлы.** Команда исправляет пробелы в абзацах и списках. Добавьте `--typography` для русских кавычек, тире и записи чисел. Проверьте результат перед публикацией.

## PDF

Для экспорта и проверки страниц нужен LibreOffice или Microsoft Office на macOS. Запустите `docgen doctor`, чтобы узнать, какое приложение docgen выберет для каждого формата. Сама диагностика приложения не открывает.

```bash
docgen doctor
docgen build ./report --pdf --report
docgen check ./report --layout
```

`--layout` проверяет число страниц, заголовки, продолжения таблиц и наличие текста на слайдах. Для правила `text_pages` docgen делает временную копию без рисунков, таблиц и разделов из `exclude_roles`. Используйте один движок и одни шрифты при сборке и проверке.

- `--engine auto` выбирает Word и PowerPoint на macOS по отдельности. Если приложения нет или доступ к нему закрыт, docgen пробует LibreOffice.
- `--engine libreoffice` запускает LibreOffice в фоновом режиме. Укажите путь к исполняемому файлу в `DOCGEN_SOFFICE`, если приложение не обнаружено.
- Для `--engine microsoft` войдите в Office на macOS. В настройках «Конфиденциальность и безопасность» → «Автоматизация» разрешите программе, из которой запущен docgen, управлять Word и PowerPoint. Если Office запросит доступ к папке `word-pdf` или `powerpoint-pdf` в `~/Library/Caches/docgen/`, подтвердите его. Сохраните эти папки для следующих сборок.

Явный `--engine` имеет приоритет над `DOCGEN_PDF_ENGINE`. Если оба параметра отсутствуют, `DOCGEN_SOFFICE` выбирает LibreOffice. Без настроек действует `auto`. При ошибке конвертации прежние файлы сохраняются. Для повторной попытки можно выбрать другой движок.
