# CLI, отдельные пакеты, MCP и расширения

[На главную](../../README.ru.md) · [English](AUTOMATION.md) · **Русский**

Встраивайте `docgen` в скрипты, CI/CD, минимальные установки под один формат, локальные сценарии MCP и собственные Python-пакеты проверок и шаблонов.

**На этой странице:**
[Командная строка](#командная-строка) · [Отдельные пакеты](#отдельные-пакеты) · [Локальный MCP-сервер](#mcp) · [Редактирование через MCP](#как-изменять-содержимое) · [Расширения](#расширения)

---

## Командная строка

Полную справку по флагам любой команды выводит `docgen <команда> --help` (если `docgen` нет в `PATH`, используйте `python -m docgen`).

### Варианты установки (extras)

| Дополнение | Команда (из корня репозитория) | Что устанавливается |
|---|---|---|
| Базовое | `python -m pip install .` | Загрузчик, валидация, диаграммы (`docgen charts`), HTML-просмотр, TUI/GUI |
| `document` | `python -m pip install '.[document]'` | База + генератор Word (`.docx`) (`python-docx`, `XlsxWriter`) |
| `presentation` | `python -m pip install '.[presentation]'` | База + генератор PowerPoint (`.pptx`) (`python-pptx`, `XlsxWriter`) |
| `math` | `python -m pip install '.[math]'` | Конвертация LaTeX в Office Math (`latex2mathml`, `mathml2omml`) |
| `highlight` | `python -m pip install '.[highlight]'` | Подсветка синтаксиса кода в DOCX/PPTX/HTML (`Pygments`) |
| `mcp` | `python -m pip install '.[mcp]'` | Локальный MCP-сервер через stdio (`docgen mcp`) |
| `all` | `python -m pip install '.[all]'` | Всё перечисленное |

### Флаг `--json`, профили, кэширование и артефакты выпуска

Команды `validate`, `check`, `inspect`, `inspect-template`, `extract-style`, `preview`, `build`, `bundle`, `doctor` и `engines list` поддерживают `--json` для машиночитаемого вывода в `stdout`.

- **Профили, теги и переменные:** Флаги `--profile <имя>`, повторяемые `--tag <тег>`, `--exclude-tag <тег>` и `--var KEY=VALUE` (с вложенными ключами через точку) работают в `build`, `preview`, `check`, `validate`, `inspect`, `watch`, `serve` и `bundle` без изменения исходников на диске.
- **Упаковка и манифест релиза:** `docgen bundle ./report -o ./archive.zip [--only <цель>]` упаковывает проект и реальные зависимости (`project.dependencies`) в воспроизводимый `.zip` с защитой от zip-slip; `docgen build ./report --release-manifest` (или `"manifest"` в `Workspace.exports`) атомарно записывает `release-manifest.json` с размерами, SHA-256, версией `docgen`, профилем и метриками.
- **Кэш рендера диаграмм:** Отрендеренные PNG/SVG кэшируются локально по SHA-256 содержимого (каталог задаётся `DOCGEN_CACHE_DIR`; флаг `--no-cache` поддерживается в `build`, `preview`, `check`, `watch`, `serve` и `charts export`).
- **Импорт и извлечение стилей:** `docgen extract-style <template.docx|pptx> [-o style.json]` извлекает валидные профили оформления; `docgen import docx <file.docx> -o <dir>` и `docgen import markdown <file.md> -o <dir>` создают валидный проект из готовых черновиков.
- **Локальный live-сервер:** `docgen serve [config] [--host 127.0.0.1] [--port 8765] [--speech] [--open]` отдаёт вкладки из памяти через stdlib HTTP + SSE со строгим CSP.

| Код выхода | Значение |
|---|---|
| `0` | Успех (нет ошибок валидации и правил) |
| `1` | Ошибка валидации, правил, генерации или ввода-вывода (диагностика в `stderr`, либо в `stdout` с `--json`) |
| `2` | Неверный синтаксис аргументов CLI (`argparse`) |

---

## Отдельные пакеты

Если в окружении нужен только один формат, скачайте компонентные wheel-файлы одной версии из [GitHub Releases](https://github.com/h33h/docgen/releases) в одну папку (например `./wheels`) и установите их в **чистое виртуальное окружение** отдельно от монолитного пакета `docgen` (компоненты разделяют пространство имён `docgen.*`):

```bash
python -m pip install --find-links ./wheels ./wheels/docgen_slides-*.whl
docgen-slides build ./report
```

| Пакет | Команда | Зависимости и назначение |
|---|---|---|
| `docgen-core` | `docgen` | Загрузчик, проверка схем и правил, CLI и редакторы |
| `docgen-charts` | `docgen-charts` | `docgen-core` + рендереры Matplotlib (`docgen-charts export ./report --format svg`) |
| `docgen-doc` | `docgen-doc` | `docgen-charts` + генератор DOCX и HTML-просмотр |
| `docgen-slides` | `docgen-slides` | `docgen-charts` + генератор PPTX и HTML-просмотр (умеет читать связанный `document.json` без `docgen-doc`) |

`docgen-doc` и `docgen-slides` можно устанавливать вместе в одном компонентном окружении.

---

## MCP

Установите дополнение `mcp`, соберите в отдельную папку только те проекты, к которым нужен доступ клиенту, и настройте клиент на запуск локального stdio-сервера:

```bash
docgen mcp --root ./projects
```

> [!IMPORTANT]
> **Модель безопасности:**
> - Только локальный stdio — без сетевого порта, облачной модели и ключей API.
> - Все пути считаются от `--root`; выход через `..` и символические ссылки за пределы корня отклоняются.
> - Произвольный `-o`, выполнение команд оболочки и произвольный Python недоступны.
> - Сборка заменяет настроенные выходные файлы, а инструменты редактирования правят подключённые исходники — выбирайте `--root` с учётом конфиденциальности данных.

### Инструменты MCP

| Группа | Инструмент | Действие |
|---|---|---|
| **Поиск и создание** | `list_templates()` | Список встроенных и разрешённых плагинных шаблонов `docgen.templates` |
| | `get_schema(kind)` | Полная JSON Schema для `project`, `document`, `presentation`, `chart`, `charts`, `document_style`, `presentation_style` или `rules` |
| | `describe_component(category, name)` | Компактная JSON Schema для одного `block`, `section`, `slide`, `component` или `chart` (только используемые `$defs`) |
| | `create_project(path, kind, template)` | Создать проект в новой или пустой папке (по умолчанию `kind="document"`) |
| **Чтение и сборка** | `read_project(path)` | Прочитать проверенный JSON и рассчитанные метрики (включая именованные цели) |
| | `validate_project(path)` | Проверить конфиг и входные файлы без записи |
| | `check_document(path, layout, typography, engine)` | Вернуть замечания правил, типографики, переполнения и (опционально) PDF-вёрстки |
| | `render_preview_pages(path, target, pages, engine, output_dir, dpi)` | Отрендерить страницы DOCX или слайды PPTX в PNG (до 20 страниц за вызов, во временную папку или `output_dir` внутри `--root`) |
| | `build_project(path, only)` | Собрать все цели или выбранное имя цели / формат |
| | `build_document(path)` / `build_presentation(path)` | Собрать цели DOCX или PPTX |
| **Правка структуры** | `read_collection(collection, path, target, parent)` | Прочитать исходные элементы, путь к файлу и текущую `revision` |
| | `edit_collection(collection, operation, path, target, parent, index, item, destination, revision)` | Добавить, обновить, заменить, переместить или удалить элемент |
| | `read_config_field(field, path, target, key_path)` | Прочитать `variables`, `datasets`, `metrics`, `units`, `footnotes`, `style_profile`, `rules` или `profiles` (включая вложенный `key_path` и внешние JSON-файлы) с `revision` |
| | `edit_config_field(field, value, operation, path, target, key_path, revision)` | Выполнить `set`, `merge` или `delete` для поля конфигурации или вложенного пути с проверкой `revision` |
| | `batch_edit(operations, path, revisions)` | Транзакционно применить серию правок коллекций и полей конфигурации по одному или нескольким файлам с единой валидацией проекта и атомарным `staged_outputs` |
| | `add_section`, `add_block`, `update_block`, `add_chart`, `add_slide` | Удобные операции записи с проверкой `revision` и опциональным `target` |

---

## Как изменять содержимое

Каждая правка через MCP проходит цикл **чтение → полная проверка в памяти → атомарная запись** с оптимистичной проверкой `revision`:

```mermaid
sequenceDiagram
    participant Client as MCP-клиент
    participant Server as docgen mcp
    participant Disk as Файлы проекта
    Client->>Server: read_collection("blocks", parent=0)
    Server-->>Client: элементы + путь файла + revision
    Client->>Server: update_block(..., revision)
    Server->>Server: Проверка revision и валидация всего проекта
    alt Проект валиден
      Server->>Disk: Атомарная замена одного исходного файла
      Server-->>Client: Результат записи
    else Устаревшая revision или ошибка
      Server-->>Client: Диагностическая ошибка (диск не затронут)
    end
```

### Пример последовательности вызовов

```python
view = await client.call_tool("read_collection", {"path": "paper", "collection": "blocks", "parent": 0})
result = await client.call_tool("update_block", {
    "path": "paper", "section": 0, "index": 0,
    "changes": {"text": "Обновлённое введение."},
    "revision": view.structured_content["revision"],
})

# Транзакционная правка нескольких файлов (добавить график + слайд со ссылкой за один шаг)
batch = await client.call_tool("batch_edit", {
    "path": "report",
    "revisions": {charts["source"]: charts["revision"], slides["source"]: slides["revision"]},
    "operations": [
        {"collection": "charts", "target": "document", "operation": "add",
         "item": {"id": "speedup", "type": "bar", "labels": ["До", "После"], "values": [100, 40]}},
        {"collection": "slides", "target": "presentation", "operation": "add",
         "item": {"type": "figure", "ref": "speedup", "title": "Ускорение"}},
    ],
})
```

### Коллекции и операции

- **Область проверки:** Для связанного проекта передавайте папку с `project.json`, чтобы проверялись оба формата (путь к отдельному конфигу проверяет только его; по умолчанию `path` указывает на корень сервера).
- **Доступные коллекции (индексы с 0):** `sections`, `blocks` (`parent` — индекс раздела), `glossary` (`parent` — индекс раздела глоссария), `slides`, `components` (`parent` — индекс исходного слайда), `charts` (`resources.figures`, включая изображения), `tables` и `references`. Общие ресурсы редактируйте в документе-владельце.
- **Операции `edit_collection`:**
  - `add` — добавить в конец или перед `index`
  - `update` — объединить поля верхнего уровня из `item`
  - `replace` — заменить объект целиком
  - `move` — перенести элемент на итоговую позицию `destination` в том же списке
  - `remove` — удалить элемент (сначала уберите ссылки на ресурс или связанный слайдом блок)
- **Внешние и унаследованные файлы:** Подключённые JSON-файлы и унаследованные списки редактируются на месте в ближайшем определяющем файле. Внешняя глава Markdown представлена одним элементом с индексом `0`, у которого редактируется только `text`. После каждой записи заново вызывайте `read_collection` для свежей `revision`.

---

## Расширения

Сторонние Python-расширения **отключены по умолчанию**. Чтобы включить доверенный пакет, передайте в `DOCGEN_PLUGINS` список точных имён установленных **дистрибутивов** через запятую (имя дистрибутива может отличаться от имени модуля; JSON проекта никогда не может включить расширение сам).

Объявите точки входа в `pyproject.toml` вашего пакета:

```toml
[project.entry-points."docgen.checks"]
editorial = "report_tools:review"

[project.entry-points."docgen.templates"]
annual-report = "report_tools:starter"
```

Реализуйте функции в `report_tools.py`:

```python
from pathlib import Path
from docgen.checks import Issue

def review(project):
    if project.config.kind == "presentation" and len(project.config.slides) > 20:
        yield Issue(
            code="deck_length",
            source=str(project.source),
            path="slides",
            message="Попробуйте сократить презентацию.",
        )

def starter():
    return {
        "path": Path(__file__).parent / "annual-report",
        "description": "Стартовый шаблон отчёта с общими стилями и правилами",
    }
```

Запуск с разрешённым пакетом:

```bash
DOCGEN_PLUGINS=report-tools docgen check ./project
docgen plugins list
```

> [!WARNING]
> **Граница доверия:** `DOCGEN_PLUGINS` управляет только обнаружением, а не изоляцией — разрешённый код выполняется с правами текущего пользователя. Если MCP-сервер должен работать только со встроенными проверками, запускайте его в чистом окружении без `DOCGEN_PLUGINS`.

- Функция проверки получает `LoadedProject` и возвращает итератор объектов `Issue` (или словарей с теми же полями).
- Функция шаблона вызывается без аргументов и возвращает каталог обычных файлов (`Path`), кортеж `(path, description)` или словарь `{"path": path, "description": "..."}` (без символических ссылок и специальных файлов). Сочетайте `docgen.templates` с `"extends"` в `styles/*.json` и `rules/*.json`, чтобы оформлять шаблоны вуза или организации внешним пакетом (см. [Внешний пакет шаблонов и правил вуза](../project/REFERENCE.ru.md#повторное-использование-шаблонов)).
- Повторяющиеся имена в одной группе отклоняются. `docgen plugins list` читает только метаданные без импорта кода.
- Чтобы добавить собственные типизированные **блоки, разделы, слайды или графики**, см. [Расширения и SDK](SDK.ru.md).

---

**Дальше:** [Расширения и SDK (API 1)](SDK.ru.md) · [Проверки и правила](../checks/REFERENCE.ru.md) · [Интерактивные редакторы](INTERACTIVE.ru.md)
