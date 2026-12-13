# Презентации PowerPoint (PPTX)

[На главную](../../README.ru.md) · [English](REFERENCE.md) · **Русский**

Создавайте редактируемые презентации PowerPoint (`.pptx`) из строго типизированных моделей слайдов — с относительной координатной сеткой, нативными редактируемыми графиками, композициями из нескольких областей, карточками KPI и таймлайнами, прямой связью с документом Word и поддержкой фирменных шаблонов PowerPoint.

```bash
docgen init ./slides --kind presentation
docgen build ./slides
```

Откройте `slides/presentation.pptx`, отредактируйте `slides/presentation.json` и повторите сборку. Команда `docgen check ./slides` заранее предупредит о переполнении текста и пересечении областей.

![Примеры 6 типов слайдов PowerPoint из docgen: metrics, steps, timeline, charts, composition и quote](../../assets/slides-showcase.png)

**На этой странице:**
[Как выбрать слайд](#как-выбрать-слайд) · [Оформление и координатная сетка](#оформление) · [Диаграмма и текст на одном слайде](#диаграмма-и-текст-на-одном-слайде) · [Числа, этапы и даты](#числа-этапы-и-даты) · [Слайды из документа](#слайды-из-документа) · [Шаблон PowerPoint](#шаблон-powerpoint)

---

## Как выбрать слайд

Перечислите слайды в порядке показа в поле `slides` (встроенный массив или путь к JSON-файлу). Каждый тип слайда имеет строгую схему с ровно своими полями — посмотреть их можно командой `docgen describe slide two_column`.

| Задача | Типы слайдов |
|---|---|
| Открыть, разбить на разделы, структурировать или завершить выступление | `title`, `section_divider`, `contents`, `sources`, `thanks` |
| Показать текст, список, две колонки, формулу или цитату | `text`, `bullets`, `two_column`, `formula`, `quote` |
| Вставить [таблицу, изображение или диаграмму](../data/REFERENCE.ru.md#таблицы-и-рисунки) | `table`, `figure`, `chart`, `gallery`, `charts` |
| Показать [KPI-показатели, этапы или сроки](#числа-этапы-и-даты) | `metrics`, `steps`, `timeline` |
| [Скомбинировать несколько элементов](#диаграмма-и-текст-на-одном-слайде) | `composition` |
| [Взять содержимое напрямую из документа](#слайды-из-документа) | `linked`, `outline` |

> [!NOTE]
> - Каждый пункт списка остаётся **одним абзацем**; для переноса строки внутри пункта используйте `\n`.
> - Задайте `"markup": "markdown"` в `text`, `bullets`, `two_column`, `quote` и компонентах `text` / `bullets` / `quote` внутри `composition` для нативных run'ов PowerPoint (**жирный**, *курсив*, `код`, безопасные HTTP(S)-ссылки), корректного учёта переполнения и HTML-превью.
> - Используйте `section_divider` (`title`, опционально `subtitle` и `number`) для разделителей глав и `formula` (`expression`, `format: "unicode" | "latex"`, опционально `caption` / `explanations`) как отдельный слайд или компонент композиции для нативных формул OMML в PowerPoint.
> - Любому слайду можно добавить заметки докладчика `notes` и целое положительное число секунд `duration_seconds` (для автоперехода, проверки длительности и экспорта речи доклада через `docgen build --speech`).
> - Длинный текст **не разбивается автоматически** на дополнительные слайды — отслеживайте переполнение с помощью `docgen check`.

---

## Оформление

Редактируйте `styles/presentation.json` или укажите `style_profile` прямо в презентации. Полный список текстовых ролей и областей приведён в [стандартном профиле](../config/defaults/presentation.json).

![Относительные координаты 0.0–1.0 для стандартных областей слайда и пользовательских слотов композиции](../../assets/slide-layout-grid.png)

Этот короткий профиль меняет шрифт на Verdana, выравнивает заголовки слайдов по левому краю акцентным цветом и расширяет область содержимого:

```json
{
  "kind": "presentation_style",
  "font_name": "Verdana",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}},
  "layout": {"content": {"x": 0.08, "width": 0.84}}
}
```

### Правила типографики и геометрии

| Настройка | Как работает |
|---|---|
| `color_role` и `color` | `color_role` (`"text"`, `"title"` или `"accent"`) берёт цвет из палитры профиля. Явный hex-цвет `color` (например `"#324152"`) имеет приоритет; `"color": null` возвращает цвет палитры |
| Роли заголовков | `cover_title` оформляет титульный слайд, `title` — обычные слайды, `divider_number` / `divider_title` / `divider_subtitle` — слайд `section_divider`, а `closing_title` — заключительный слайд `thanks` |
| Сквозные элементы (`slide_number`, `footer`, `logo`) | Настройте `slide_number` (`enabled`, `format: "{number} / {total}"`, `box`, `show_on_first`, `show_on_last`), `footer` (`text`, `box`, `show_on_first`, `show_on_last`) и `logo` (`path`, `box`, `show_on_first`, `show_on_last` с проверкой project root и preflight изображения). Оформление текста задаётся в `styles.slide_number` и `styles.footer` |
| Относительные координаты (`layout`) | `x`, `y`, `width`, `height` задаются в долях (`0.0`–`1.0`) ширины и высоты слайда и должны помещаться на нём. Для слайдов с подзаголовком используется `content_with_subtitle`, для зазора между колонками — `column_gap` |
| Частичное переопределение | Изменение одного свойства роли или области сохраняет остальные значения этой роли по умолчанию |
| Размеры и отступы | `slide_width_inches` / `slide_height_inches` (`1`–`56` дюймов), шрифты (`1`–`4000` пт), `text_margin_inches`, `bullet`, `table_header_fill_color`, `table_cell_fill_color` |
| Изображения и таблицы | Картинки центрируются с сохранением пропорций; столбцы таблиц масштабируются под область; [объединение ячеек](../document/REFERENCE.ru.md#таблицы) сохраняется в PPTX и HTML |

---

## Диаграмма и текст на одном слайде

Комбинируйте редактируемые диаграммы PowerPoint (со встроенной таблицей данных) со списками, KPI, таблицами и пояснениями на слайдах типа `composition`.

<details>
<summary><strong>Полный пример: презентация с диаграммой и пояснением (presentation.json)</strong></summary>

```json
{
  "kind": "presentation",
  "title": "Время обработки",
  "resources": {
    "figures": [
      {
        "type": "bar", "id": "time", "title": "Секунды",
        "labels": ["До", "После"], "values": [120, 80],
        "colors": ["#65758A", "#007562"]
      }
    ]
  },
  "slides": [
    {"type": "title", "notes": "Опишите условия измерений.", "duration_seconds": 25},
    {
      "type": "composition", "title": "Обработка ускорилась на 40 секунд",
      "layout": "two-columns",
      "components": [
        {"type": "chart", "slot": "left", "ref": "time"},
        {"type": "bullets", "slot": "right", "items": ["Те же данные", "Тот же компьютер"]}
      ]
    }
  ]
}
```

</details>

### Редактируемый `chart` или растровый `figure`?

| Слайд / компонент | Что создаётся в PPTX | Когда выбирать |
|---|---|---|
| `{"type": "chart", "ref": "time"}` | Нативная диаграмма PowerPoint со встроенной таблицей | `bar`, `horizontal_bar`, `grouped_bar`, `stacked_bar`, `line`, `multi_line`, `scatter`, `pie`, `donut` — редактируется в PowerPoint, поддерживает `xlim`/`ylim`, подписи осей, сетку, `value_decimals`, `value_suffix` и `legend: "off"` |
| `{"type": "figure", "ref": "time"}` | Изображение PNG высокой чёткости из Matplotlib | Полное визуальное совпадение с Word, специфические опции Matplotlib (`reference_lines`, `error_bars`) и остальные типы (`combo`, `heatmap`, `waterfall`, `pareto`, `gantt`, `sequence`, `er`, `mermaid` и др.) |

### Встроенные и пользовательские макеты `composition`

- **Встроенные макеты:** `"single"` (слот `content`) и `"two-columns"` (слоты `left`, `right`). Каждый слот используется не более одного раза.
- **Доступные компоненты:** `text` (опциональные `role`: `body`, `column_title`, `subtitle` или `caption` и `markup: "markdown"`), `bullets` (опционально `markup: "markdown"`), `formula` (`expression`, `format`, опционально `caption`), `figure`, `chart`, `table`, `metric`, `step` и `quote` (опционально `markup: "markdown"`).
- **Собственные макеты:** Опишите именованные области в долях слайда в `style_profile.layout.compositions` и укажите `"layout": "wide-plot"` на слайде:

```json
{
  "kind": "presentation_style",
  "layout": {
    "compositions": {
      "wide-plot": {
        "plot": {"x": 0.06, "y": 0.22, "width": 0.54, "height": 0.62},
        "summary": {"x": 0.64, "y": 0.22, "width": 0.30, "height": 0.62}
      }
    }
  }
}
```

---

## Числа, этапы и даты

Оформляйте итоговые показатели, планы работ и сетки графиков в единой палитре. Любую строку можно заменить на расчёт `{{metric:name}}` или переменную `{{name}}`.

<details>
<summary><strong>Полный пример: презентация с шестью типами слайдов (presentation.json)</strong></summary>

```json
{
  "kind": "presentation",
  "title": "Проверка",
  "resources": {
    "figures": [
      {"id": "time", "type": "bar", "labels": ["До", "После"], "values": [102, 60]},
      {"id": "rate", "type": "line", "labels": ["Неделя 1", "Неделя 2", "Неделя 3"], "values": [40, 60, 82]}
    ]
  },
  "style_profile": {
    "kind": "presentation_style",
    "accent_color": "#0E7774",
    "styles": {"metric_value": {"font_size_pt": 34}, "title": {"alignment": "left"}},
    "layout": {"presets": {"gap_x": 0.04, "media_columns": 2}}
  },
  "slides": [
    {"type": "metrics", "title": "Результаты проверки", "items": [
      {"value": "60 мс", "label": "Время ответа", "detail": "Было 102 мс"},
      {"value": "82%", "label": "Готовность"},
      {"value": 3, "label": "Недели"}
    ]},
    {"type": "steps", "title": "План проверки", "items": [
      {"title": "Замер", "detail": "Замерить время ответа"},
      {"title": "Настройка", "detail": "Включить кеш"},
      {"title": "Сравнение", "detail": "Повторить замер"}
    ]},
    {"type": "timeline", "title": "Сроки", "items": [
      {"label": "Май", "title": "Проверка"},
      {"label": "Июль", "title": "Запуск"}
    ]},
    {"type": "charts", "title": "Результаты проверки", "items": [
      {"ref": "time", "caption": "Время ответа в мс"},
      {"ref": "rate", "caption": "Доля завершённых задач в процентах"}
    ]},
    {"type": "composition", "title": "Готовность", "components": [
      {"type": "metric", "slot": "left", "value": "82%", "label": "Готовность"},
      {"type": "chart", "slot": "right", "ref": "rate"}
    ]},
    {"type": "quote", "text": "«Страница загрузилась быстро».", "attribution": "Участник проверки"}
  ]
}
```

</details>

| Тип слайда | Поля элемента | Сетка по умолчанию и особенности |
|---|---|---|
| `metrics` | `value` (число или строка), `label`, опционально `detail` | `metrics_columns: 3` |
| `steps` | `title`, опционально `detail` (автонумерация `01`, `02`, ...) | `steps_columns: 4` (в `composition` компонент `step` требует явный `label`) |
| `timeline` | `label` (дата/этап), `title`, опционально `detail` | `steps_columns: 4` |
| `gallery` | `ref` (картинка или диаграмма), опционально `caption` | `media_columns: 2`; сохраняет пропорции изображений |
| `charts` | `ref`, опционально `caption`, `"native": false` для PNG | `media_columns: 2`; без `caption` берётся подпись/заголовок ресурса, `""` скрывает её |
| `quote` | `text` (дословно вместе с кавычками), опционально `attribution` | Центрированный полноэкранный макет |

- **Настройка сетки:** Поле `columns` переопределяет число колонок на конкретном слайде. Глобальные значения `metrics_columns`, `steps_columns`, `media_columns`, `gap_x`, `gap_y` и `caption_height` задаются в `layout.presets` (в долях слайда).
- **Области и стили внутри ячеек:** Текстовые роли `metric_value`, `metric_label`, `metric_detail`, `step_label`, `step_title`, `step_detail`, `quote` и `attribution` настраиваются в `styles`, а их локальные рамки (и разделитель `step_rule`) — в `layout.presets` в долях ячейки. Цвет акцента `accent_color` управляет линиями шагов и акцентными ролями.

---

## Слайды из документа

Укажите `"source_document": "document.json"` в `presentation.json`, чтобы подтягивать тексты, списки, таблицы, графики и метрики напрямую из исходного документа — **предварительно собирать `.docx` (и даже устанавливать `python-docx`) не требуется**.

```mermaid
flowchart LR
    subgraph D["document.json"]
      B1["bullet_list<br/>id: 'goals'"]
      B2["paragraph<br/>role: 'result'"]
      R1["Ресурсы и метрики"]
    end
    subgraph P["presentation.json"]
      S1["linked<br/>source: 'goals'"]
      S2["outline<br/>roles: ['result']"]
      S3["Общие таблицы,<br/>графики и метрики"]
    end
    B1 --> S1
    B2 --> S2
    R1 -. "наследуются автоматически" .-> S3
```

**1. Пометьте элементы в `document.json` стабильными `id` или ролями `role`:**

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "title": "Измерения", "content": [
      {"type": "bullet_list", "id": "goals", "items": ["Измерить", "Сравнить"]},
      {"type": "paragraph", "role": "result", "text": "Обработка заняла 80 секунд."}
    ]}
  ]
}
```

**2. Подключите их в `presentation.json`:**

```json
{
  "kind": "presentation",
  "title": "Итоги измерений",
  "source_document": "document.json",
  "slides": [
    {"type": "title"},
    {"type": "linked", "source": "goals", "title": "Задачи"},
    {"type": "outline", "roles": ["result"]},
    {"type": "thanks", "title": "Спасибо!"}
  ]
}
```

### Способы привязки

| Синтаксис | Что происходит |
|---|---|
| `{"type": "linked", "source": "<id>"}` | Абзац становится текстовым слайдом, список — пунктами, заголовок — названием, формула — слайдом `formula`, рисунок/таблица сохраняют ссылку на ресурс, а раздел собирается в список пунктов. Явный `title` заменяет вычисленный заголовок |
| `{"type": "bullets", "source": "document.<id>"}` (или `text`) | Привязывает конкретный тип слайда к совместимому блоку документа без дублирования текста |
| `{"type": "outline", "roles": ["result"]}` | Разворачивает все элементы с указанными ролями в порядке документа (без `roles` включаются все поддерживаемые элементы с ID или ролью — не помечайте одновременно раздел и его дочерние блоки, чтобы избежать повторов) |
| `{"type": "contents", "from_document": true}` | Автоматически собирает план выступления из заголовков уровня 1 документа `source_document` |
| `{"type": "sources", "from_document": true}` | Автоматически подставляет использованную библиографию из `source_document` |

> [!TIP]
> Если в `presentation.json` не указан свой блок `resources`, презентация автоматически использует каталог ресурсов исходного документа.

---

## Шаблон PowerPoint

Укажите в `base_template` путь к локальному `.pptx` внутри проекта и выберите отдельный файл в `output`:

- **Инспекция шаблона перед настройкой:** Команда `docgen inspect-template ./template.pptx --json` выводит все макеты, их индексы и все заполнители (`idx`, `name`, `type`, относительный `SlideBox`), готовые для `template_bindings`. (Для шаблонов Word команда `docgen inspect-template ./template.docx` показывает стили абзацев/таблиц и маркеры `{{content}}` / `{{content:...}}` в порядке следования.)
- **Сохранение образцов:** Исходные слайды шаблона сохраняются, а новые добавляются в конец (если нужны только образцы и макеты, удалите демонстрационные слайды из копии шаблона). Размер слайда и фон берутся из шаблона.
- **Выбор макета (`template_layout`):** Укажите уникальное имя макета PowerPoint — подходящие заполнители заголовка и текста заполнятся автоматически, а для остальных сработают области профиля.
- **Явная привязка (`template_bindings`):** Свяжите имена областей с индексом заполнителя (`p:ph/@idx` в XML макета) или точным именем заполнителя в макете:

```json
{
  "type": "composition",
  "title": "Результаты",
  "template_layout": "Two Content",
  "template_bindings": {"left": 1, "right": "Content Placeholder 3"},
  "components": [
    {"type": "chart", "slot": "left", "ref": "time"},
    {"type": "text", "slot": "right", "text": "Время ответа сократилось на 42 мс."}
  ]
}
```

### Правила привязки и проверка макета

- **Имена областей:** Соответствуют полям слайда (`title`, `text`, `items`, `ref`, `caption`, `lines`, `left_title`), имени слота или `components.0` для одиночных компонентов композиции и путям с отсчётом от нуля (`components.1.label`, `items.0.value`, `items.1.ref`) для вложенных областей и сеток.
- **Строгая проверка:** Один заполнитель можно назначить только одному элементу; отсутствующие, неоднозначные или несовместимые привязки вызывают ошибку до записи. Заполнитель объекта принимает текст, изображение, таблицу или диаграмму; заполнитель картинки вписывает изображение целиком без обрезки.
- **Контроль переполнения:** `docgen check` проверяет все итоговые области (включая привязанные заполнители) на пересечения и оценивает высоту текста по метрикам установленных шрифтов. Установите используемые шрифты локально и проверяйте графику образцов и исходные слайды в PowerPoint (в HTML видны только сгенерированные слайды).

---

**Дальше:** [Данные и диаграммы](../data/REFERENCE.ru.md) · [Проверки и контроль вёрстки](../checks/REFERENCE.ru.md) · [Собственные типы слайдов через SDK](../interfaces/SDK.ru.md)
