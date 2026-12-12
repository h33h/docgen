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
| `variables.json` | Общие название, автор и пользовательские переменные для обоих файлов |
| `structure.json` | Базовый порядок и нумерация разделов, подключаемые через `template` |
| `content/intro.json`, `results.json`, `conclusion.json` | Главы отчёта, списки и вставки таблиц и рисунков |
| `content/slides.json` | Порядок слайдов и ссылки (`linked` / `source`) на блоки документа |
| `resources/results.csv` | Исходные числа для таблицы, диаграммы и расчётов |
| `resources/metrics.json`, `resources/objects.json` | Формулы показателей, определения таблиц и графиков |
| `document.json`, `presentation.json` | Корневые конфиги форматов, объединяющие стили, правила, ресурсы и пути вывода |

### Попробуйте внести правку

1. Измените любое значение в столбце `after` файла `resources/results.csv` и пересоберите проект — таблица в отчёте и диаграмма на четвёртом слайде обновятся синхронно.
2. Отредактируйте абзац с `"id": "summary"` в `content/conclusion.json` — текст на слайде «Выводы» обновится сам.

> [!NOTE]
> Слайды читают исходный `document.json` напрямую — предварительно собирать `.docx` не нужно. Если вы переименуете ID блоков (`aim`, `goals`, `summary`), обновите ссылки в `content/slides.json` и проверьте связи командой `docgen validate ./report`.

---

## Профили стилей и наследование

Все настройки дизайна хранятся в папке `report/styles/`:
- `styles/document.json` — [параметры страниц и стили Word](../document/REFERENCE.ru.md#оформление)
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
| Унаследовать структуру и настройки проекта | Задайте `"template": "base.json"` в `document.json` или `presentation.json` |
| Использовать готовый фирменный файл Office | Укажите `base_template` для [Word](../document/REFERENCE.ru.md#шаблон-word) или [PowerPoint](../presentation/REFERENCE.ru.md#шаблон-powerpoint) |

> [!IMPORTANT]
> `docgen init --from` копирует каталог целиком, включая прошлые сборки из `output/`. Удалите лишние артефакты заранее, если не хотите переносить их. Папка назначения должна находиться за пределами шаблона; символические ссылки и специальные файлы не допускаются.

---

## Сборка, проверка и диагностика

| Задача | Команда |
|---|---|
| Проверить JSON, входные файлы, пути и ссылки | `docgen validate ./report` |
| Проверить правила проекта, типографику и переполнение слайдов | `docgen check ./report` |
| Посмотреть итоговую конфигурацию, метрики, единицы и `style_sources` | `docgen inspect ./report --json` |
| Собрать только один формат из общего проекта | `docgen build ./report --only presentation` |
| Сохранить один файл за пределами папки проекта | `docgen build ./report --only document -o ./result.docx` |
| Добавить HTML-просмотр, отчёт проверки и PNG-диаграммы | `docgen build ./report --html --report --charts` |
| Посмотреть допустимые поля для схемы или компонента | `docgen schema document` · `docgen describe slide composition` |

### Дополнительные экспорты по умолчанию

Добавьте `"exports"` в `project.json`, чтобы нужные файлы создавались при каждой сборке:

```json
{
  "kind": "project",
  "document": "document.json",
  "presentation": "presentation.json",
  "exports": ["html", "report"]
}
```

### Безопасность путей и сборка черновиков

- Все входные файлы и пути `output` в конфиге должны находиться внутри каталога соответствующей конфигурации.
- Выйти за пределы папки проекта разрешено только через явный флаг `-o` / `--output` при сборке одного формата.
- Черновики с **замечаниями к содержанию или правилам** (`docgen check`) можно собирать. Ошибки JSON, отсутствующие файлы и битые ссылки (`docgen validate`) останавливают сборку до записи.

> [!WARNING]
> **`docgen check ./report --fix` изменяет исходные JSON-файлы на диске**, нормализуя пробелы в абзацах и списках (с флагом `--typography` также применяются русские кавычки, тире и формат чисел). Проверьте изменения перед публикацией. Подробнее — в руководстве [Проверки, правила и контроль вёрстки](../checks/REFERENCE.ru.md).

---

## PDF

Для экспорта `.pdf` и проверки разметки (`docgen check --layout`) нужен **LibreOffice** или **Microsoft Office на macOS**. Сначала выполните `docgen doctor` — диагностика покажет выбранный движок для каждого формата, не открывая приложения и не запрашивая разрешений:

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
| 4 (по умолчанию) | Режим `auto` | На macOS независимо выбирает Word и PowerPoint; при отсутствии приложения или запрете автоматизации переходит на LibreOffice |

### Настройка движков

- **LibreOffice (`--engine libreoffice`):** работает в фоновом режиме на Linux, macOS и Windows. Укажите `DOCGEN_SOFFICE`, если бинарный файл `soffice` не найден в стандартных путях.
- **Microsoft Office на macOS (`--engine microsoft`):**
  1. Войдите в Microsoft Word / PowerPoint на macOS.
  2. В «Системных настройках» → **Конфиденциальность и безопасность → Автоматизация** разрешите терминалу или редактору управлять Word и PowerPoint.
  3. При запросе **Grant File Access** подтвердите доступ к предложенной папке `~/Library/Caches/docgen/word-pdf` или `powerpoint-pdf`. Не удаляйте эти папки, чтобы разрешения сохранились для следующих сборок.

> [!NOTE]
> Используйте **один и тот же движок PDF и одинаковый набор шрифтов** при экспорте и при проверке `--layout`, чтобы разбиение на страницы совпадало. При сбое конвертации предыдущие файлы сохраняются нетронутыми.

---

**Дальше:** [Документы Word](../document/REFERENCE.ru.md) · [Презентации PowerPoint](../presentation/REFERENCE.ru.md) · [Данные и диаграммы](../data/REFERENCE.ru.md) · [Проверки и правила](../checks/REFERENCE.ru.md)
