# Презентации PowerPoint

[На главную](../../README.ru.md) · [English](REFERENCE.md)

```bash
docgen init ./slides --kind presentation
docgen build ./slides
```

Откройте `slides/presentation.pptx`. Измените `slides/presentation.json` и повторите сборку. Команда `docgen check ./slides` предупредит о пересечениях и возможном переполнении. Длинный текст нужно разделить на несколько слайдов самостоятельно.

## Как выбрать слайд

Перечислите слайды в `slides` или укажите путь к JSON с их массивом. Допустимые поля одного типа покажет `docgen describe slide two_column`.

| Задача | Тип слайда |
|---|---|
| Открыть или завершить презентацию | `title`, `contents`, `sources`, `thanks` |
| Показать текст или список | `text`, `bullets`, `two_column`, `quote` |
| Вставить [таблицу, изображение или диаграмму](../data/REFERENCE.ru.md#таблицы-и-рисунки) | `table`, `figure`, `chart`, `gallery`, `charts` |
| Показать [числа, этапы или даты](#числа-этапы-и-даты) | `metrics`, `steps`, `timeline` |
| [Разместить несколько элементов](#диаграмма-и-текст-на-одном-слайде) | `composition` |
| [Взять текст из документа](#слайды-из-документа) | `linked`, `outline` |

Каждый пункт списка становится отдельным абзацем. Для переноса строки внутри пункта вставьте `\n`. Любому слайду можно добавить заметки `notes` и целое положительное число секунд `duration_seconds` до автоматического перехода. Для ручного переключения пропустите время.

## Оформление

Измените `styles/presentation.json` или задайте `style_profile` в самой презентации. В [стандартном профиле](../config/defaults/presentation.json) перечислены все текстовые роли и области. В этом примере заголовки выровнены по левому краю и используют акцентный цвет.

```json
{
  "kind": "presentation_style",
  "font_name": "Verdana",
  "accent_color": "#245B85",
  "styles": {"title": {"color_role": "accent", "alignment": "left"}},
  "layout": {"content": {"x": 0.08, "width": 0.84}}
}
```

- `color_role` выбирает цвет палитры — `text`, `title` или `accent`. Явный `color`, например `"#324152"`, имеет приоритет. Значение `null` вернёт цвет палитры.
- `cover_title` управляет заголовком титульного слайда, `title` — обычного, `closing_title` — заключительного. Размер шрифта задаётся в пунктах, размер слайда — в дюймах.
- В `layout` координаты `x`, `y` и размеры `width`, `height` задаются в долях ширины и высоты слайда. Область должна помещаться на слайде. Для слайда с подзаголовком настройте `content_with_subtitle`, для промежутка между колонками — `column_gap`.
- `text_margin_inches` задаёт отступы в текстовых блоках и ячейках, `bullet` — маркер списка. Заливка шапки и ячеек задаётся в `table_header_fill_color` и `table_cell_fill_color`.

## Диаграмма и текст на одном слайде

Для редактирования данных в PowerPoint используйте `{"type":"chart","ref":"time"}`. Для вставки готового изображения диаграммы укажите `{"type":"figure","ref":"time"}`. В обоих случаях `time` — ID ресурса в `resources.figures`.

<details>
<summary>Пример презентации с диаграммой и пояснением</summary>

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

Редактируемые диаграммы доступны для `bar`, `horizontal_bar`, `grouped_bar`, `stacked_bar`, `line`, `scatter`, `pie` и `donut`. Можно задать границы числовых осей `xlim` и `ylim`, подписи и сетку. Для столбцов и линий есть `value_decimals` и `value_suffix`, для сгруппированных столбцов и столбцов с накоплением — `legend: "off"`. Для других типов и настроек Matplotlib используйте `figure`.

В `composition` выберите макет `single` с областью `content` или `two-columns` с областями `left` и `right`. В каждую область `slot` помещается один компонент — `text`, `bullets`, `figure`, `chart`, `table`, `metric`, `step` или `quote`. Для текста можно выбрать `role` из `body`, `column_title`, `subtitle` и `caption`.

Чтобы определить свой макет, добавьте его в профиль. В примере для слайда нужно указать `"layout": "wide-plot"`, а для компонентов — `"slot": "plot"` и `"slot": "summary"`.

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

## Числа, этапы и даты

Вместо готовых значений можно использовать расчёт `{{metric:name}}` или переменную `{{name}}`.

<details>
<summary>Готовая презентация с шестью типами слайдов</summary>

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

| Тип | Что указать |
|---|---|
| `metrics` | В каждом элементе `items` задайте число или строку `value`, подпись `label` и по желанию `detail` |
| `steps`, `timeline` | Заголовок `title` и необязательное пояснение `detail`. Шаги нумеруются автоматически. Для события и компонента `step` укажите `label` |
| `quote` | Текст `text` вместе с кавычками и необязательное поле `attribution` для имени автора |
| `gallery` | В `items` укажите `ref` и при необходимости `caption`. Картинки сохраняют пропорции |
| `charts` | По умолчанию диаграммы доступны для редактирования. Для картинки укажите у элемента `"native": false` |

Если пропустить `caption`, подпись берётся из ресурса или его заголовка. Пустая строка скроет её. Для сетки задайте `columns`. Элементы заполняют строки слева направо.

В `layout.presets` можно настроить число колонок для показателей (`metrics_columns`), шагов и дат (`steps_columns`), изображений и диаграмм (`media_columns`). Промежутки `gap_x`, `gap_y` и высота подписи `caption_height` задаются в долях слайда. Области внутри ячейки, например `metric_value` и `step_title`, задаются в долях самой ячейки. Цвет линии между номером и названием шага задаёт `accent_color`.

## Слайды из документа

Сохраните рядом два файла. В `document.json` дайте списку ID `goals`, а абзацу — роль `result`.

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

В `presentation.json` укажите путь к документу. Слайд `linked` возьмёт список по ID, а `outline` добавит слайды для всех элементов с ролью `result` в порядке документа.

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

Выполните `docgen build presentation.json`. Собирать DOCX заранее не требуется. Если в презентации нет своих ресурсов, она берёт их из документа.

- `linked` превращает абзац в текстовый слайд, список — в пункты, заголовок — в название слайда. Таблицы и рисунки сохраняют ссылки на ресурсы. Явный `title` заменяет полученное название.
- При ссылке на целый раздел его заголовки, абзацы и списки становятся пунктами. Если их нет, используется название раздела.
- Для `text` и `bullets` вместо `text` или `items` можно задать `"source": "document.goals"`. Тип содержимого должен подходить слайду.
- Без `roles` в `outline` попадут все поддерживаемые элементы с ID или ролью. Чтобы содержимое не повторялось, выбирайте либо разделы, либо отдельные блоки.

## Шаблон PowerPoint

В `base_template` укажите путь к PPTX внутри проекта и выберите отдельный файл для результата. docgen сохранит исходные слайды и добавит новые в конец. Если нужны только образцы и макеты, заранее удалите слайды из копии шаблона. Размер слайда и фон берутся из шаблона.

В `template_layout` укажите уникальное имя макета. Для явного размещения элементов используйте `template_bindings`. В этом примере диаграмма займёт левую область, а пояснение — правую.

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

Укажите индекс заполнителя (`p:ph/@idx` в XML макета) или его точное имя в макете. Оно может отличаться от имени на слайде. Каждому заполнителю назначается один элемент. Если область не найдена или её тип не подходит, проверка сообщит об ошибке.

- Простые области называются по полям — `title`, `text`, `items`, `ref`, `caption`, `lines`, `left_title`.
- В композиции используйте имя области или `components.0`. Для вложенных полей подходят пути `components.1.label`, `items.0.value` и `items.1.ref`. Отсчёт начинается с нуля.
- Заполнитель объекта принимает текст, изображение, таблицу или диаграмму. Изображение вписывается целиком. Если границы выходят за пределы слайда, используется видимая часть.

Для точной проверки установите используемые шрифты. Команда `docgen check` оценивает высоту текста и пересечения с учётом отступов и размеров ячеек. В HTML видны только новые слайды. Итог проверьте в PowerPoint.

См. также [объединение ячеек](../document/REFERENCE.ru.md#таблицы) и [добавление своих типов слайдов](../interfaces/SDK.ru.md).
