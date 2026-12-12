# Автоматизация

[На главную](../../README.ru.md) · [English](AUTOMATION.md)

## Командная строка

Для справки о команде выполните `docgen build --help`. Если команда `docgen` не найдена, попробуйте `python -m docgen`. Для одного формата в корне репозитория выполните `python -m pip install '.[document]'` или `python -m pip install '.[presentation]'`. Базовая установка включает диаграммы. В `all` входят оба формата, преобразование LaTeX (`math`) и сервер MCP (`mcp`).

Для скриптов у команд `validate`, `check`, `inspect`, `preview` и `build` есть флаг `--json`. Код завершения `0` означает успех, `1` — ошибку, `2` — неверный синтаксис команды.

## Отдельные пакеты

Скачайте компоненты одной версии из [GitHub Releases](https://github.com/h33h/docgen/releases) и положите их в папку `wheels`. Используйте отдельное виртуальное окружение. Компоненты занимают те же пути импорта, что и полный пакет.

```bash
python -m pip install --find-links ./wheels ./wheels/docgen_slides-*.whl
docgen-slides build ./report
```

`docgen-slides` читает связанный документ без установки генератора Word. Для DOCX установите `docgen-doc`. Оба генератора можно установить вместе. Каждый подтянет `docgen-core` и `docgen-charts`. Для одних диаграмм достаточно `docgen-charts` и команды `docgen-charts export ./report --format svg`.

## MCP

Установите дополнение `mcp` и создайте папку `projects`. Поместите туда только проекты, к которым нужен доступ клиенту. Настройте в клиенте запуск локального сервера через стандартный ввод и вывод.

```bash
docgen mcp --root ./projects
```

Серверу не нужны открытый сетевой порт, модель или ключ API. Используйте относительные пути внутри выбранной папки. Переход через `..` и ссылки за её пределы запрещены. Клиент получает содержимое проектов. Сборка заменяет настроенные выходные файлы, а правки могут менять подключённые исходники.

| Инструмент | Действие |
|---|---|
| `list_templates()` | Показать встроенные шаблоны |
| `get_schema(kind)` | Получить схему для `project`, `document`, `presentation`, `chart` или `charts` |
| `create_project(path, kind, template)` | Создать проект в новой или пустой папке. По умолчанию создаётся документ |
| `read_project(path)` | Прочитать исходный JSON и рассчитанные показатели |
| `validate_project(path)` | Проверить входные файлы без сборки |
| `check_document(path)` | Получить список замечаний по выбранным форматам |
| `build_project(path, only)` | Собрать проект целиком или один формат |
| `build_document(path)`, `build_presentation(path)` | Собрать документ или презентацию |
| `read_collection(collection, path, target, parent)` | Прочитать список элементов, путь и версию файла |
| `edit_collection(collection, operation, path, target, parent, index, item, destination, revision)` | Добавить, изменить, переместить или удалить элемент |
| `add_section(section, path, index, revision)` | Вставить раздел документа |
| `add_block(section, block, path, index, revision)` | Вставить блок в главу JSON |
| `update_block(section, index, changes, path, revision)` | Изменить указанные поля блока |
| `add_chart(chart, path, target, index, revision)` | Добавить диаграмму к ресурсам |
| `add_slide(slide, path, index, revision)` | Вставить слайд |

## Как изменять содержимое

Для связанного проекта укажите папку с `project.json`, чтобы перед записью проверялись оба формата. Путь к отдельной конфигурации ограничивает проверку одним форматом. По умолчанию путь к существующему проекту — корневая папка сервера.

Сначала прочитайте список через `read_collection`. В ответе будут исходные элементы до подстановок, нумерации и разворачивания `outline`. Нумерация позиций начинается с нуля.

- Доступны `sections`, `blocks`, `slides`, `components`, `charts`, `tables` и `references`. В `charts` входят и изображения из `resources.figures`.
- Для блоков укажите в `parent` индекс раздела, для компонентов — индекс исходного слайда. Общие ресурсы меняйте в документе, который их задаёт.
- При записи передайте полученную `revision`, чтобы обнаружить внешнее изменение файла. После правки прочитайте список заново.

Пример меняет первый абзац первого раздела в проекте `paper` через уже подключённый клиент.

```python
view = await client.call_tool("read_collection", {"path": "paper", "collection": "blocks", "parent": 0})
result = await client.call_tool("update_block", {
    "path": "paper", "section": 0, "index": 0,
    "changes": {"text": "Обновлённое введение."},
    "revision": view.structured_content["revision"],
})
```

В `edit_collection` выберите операцию по задаче.

| Операция | Действие |
|---|---|
| `add` | Добавить в конец или перед `index` |
| `update` | Обновить поля верхнего уровня из `item` |
| `replace` | Заменить элемент целиком |
| `move` | Перенести элемент на итоговую позицию `destination` в том же списке |
| `remove` | Удалить выбранный элемент |

Добавляйте ресурсы до ссылок на них. Перед удалением проверьте, где они используются. Внешняя глава Markdown представлена одним элементом с индексом 0. Менять можно только его `text`.

После проверки проекта сервер атомарно заменяет один исходный файл. Унаследованный список меняется там, где он определён. Другие проекты с тем же файлом нужно проверить отдельно.

## Расширения

По умолчанию сторонние расширения отключены. Для включения укажите в `DOCGEN_PLUGINS` через запятую имена установленных дистрибутивов. Имя дистрибутива может отличаться от имени модуля. Проект не может включить расширение самостоятельно. Разрешайте только доверенный код, он выполняется с правами текущего пользователя.

Чтобы добавить проверку и шаблон, укажите точки входа в `pyproject.toml` своего пакета.

```toml
[project.entry-points."docgen.checks"]
editorial = "report_tools:review"

[project.entry-points."docgen.templates"]
annual-report = "report_tools:starter"
```

В модуле `report_tools.py` опишите проверку и путь к папке шаблона.

```python
from pathlib import Path
from docgen.checks import Issue

def review(project):
    if project.config.kind == "presentation" and len(project.config.slides) > 20:
        yield Issue(code="deck_length", source=str(project.source), path="slides",
                    message="Попробуйте сократить презентацию.")

def starter():
    return Path(__file__).parent / "annual-report"
```

Функция проверки получает `LoadedProject` и возвращает последовательность объектов `Issue` или словарей с теми же полями. Функция шаблона вызывается без аргументов и возвращает папку без символьных ссылок и специальных файлов. Имена в одной группе должны быть уникальными.

```bash
DOCGEN_PLUGINS=report-tools docgen check ./project
```

`docgen plugins list` показывает метаданные без запуска фабрик. Для добавления блоков, разделов, слайдов и диаграмм см. [руководство по SDK](SDK.ru.md).
