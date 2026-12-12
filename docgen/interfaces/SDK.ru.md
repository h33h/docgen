# Расширения docgen, API 1

[На главную](../../README.ru.md) · [English](SDK.md)

Можно добавить тип блока, раздела, слайда или диаграммы отдельным Python-пакетом. Для новых наборов требований обычно достаточно JSON. Для дополнительных проверок или каталога готовых проектов см. [руководство по автоматизации](AUTOMATION.ru.md).

## Минимальный пакет

Создайте отдельную папку для расширения. В `pyproject.toml` объявите группу и имя типа.

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "report-blocks"
version = "1.0"
requires-python = ">=3.10"

[project.entry-points."docgen.blocks"]
alert = "report_blocks:alert"

[tool.setuptools]
py-modules = ["report_blocks"]
```

В `report_blocks.py` опишите модель и поведение блока. Фабрика получает базовый класс категории от docgen.

```python
from typing import Literal
from docgen.sdk import Component

def alert(base):
    class Alert(base):
        type: Literal["alert"]
        text: str

    def validate(node, config):
        if not node.text.strip():
            raise ValueError("Укажите текст предупреждения")

    def preview(node):
        return "Внимание! " + node.text

    def render(node, context):
        context.doc.add_paragraph(preview(node))

    return Component(Alert, render, preview=preview, validate=validate)
```

В этой же папке сохраните пробный `document.json`.

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "content": [{"type": "alert", "text": "Сверьте единицы измерения."}]}
  ]
}
```

Используйте окружение с установленным движком DOCX. Включайте только проверенные дистрибутивы. Расширение выполняется с правами текущего пользователя.

```bash
python -m pip install .
export DOCGEN_PLUGINS=report-blocks
docgen plugins list
docgen describe block alert
docgen validate document.json
docgen build document.json --html
```

`plugins list` читает только метаданные. Остальные команды, работающие с моделями, загружают разрешённые фабрики. Список имён дистрибутивов задаётся через запятую. После изменения списка перезапустите CLI, редактор или MCP. Проект не может включить расширение самостоятельно.

## Контракт компонента

| Группа | Вызов | Результат |
|---|---|---|
| `docgen.blocks` | `render(node, context)` | Вставляет блок в `context.doc` |
| `docgen.sections` | `render(node, context)` | Выводит раздел Word в `context.doc` |
| `docgen.slides` | `render(node, context)` | Создаёт ровно один слайд через `context.factory` и возвращает его или `None` |
| `docgen.charts` | `render(node, axes)` | Рисует на переданном Matplotlib Axes. Docgen сохраняет PNG или SVG |

Например, для слайда с полями `title` и `text` обработчик может вернуть `context.factory.add_text_slide(node.title, node.text)`. Для диаграммы с массивом `points` вызовите `axes.plot(node.points, "o")` и задайте элементы массива через Pydantic `FiniteFloat`. Такие диаграммы доступны как рисунки. Редактируемые диаграммы Office поддерживают отдельный набор типов.

- У модели должен быть ровно один `type: Literal["имя"]`, соответствующий имени точки входа. Для имени используйте `[a-z][a-z0-9_-]*`. Повторы и подмена встроенных типов запрещены. У диаграмм поле `dataset` зарезервировано.
- Сохраняйте `extra="forbid"`. Схемы CLI формируются из модели. Зависимости конкретного формата импортируйте внутри обработчика, чтобы загрузка модели работала в автономном окружении другого движка.
- Необязательный `validate(node, config)` вызывается после разрешения данных и ссылок до записи результатов. Проверяйте собственные ссылки и ограничения, при нарушениях выбрасывайте `ValueError`. Для файлов проекта используйте `resolve_project_path` из `docgen.config.paths` с корнем проекта.
- Необязательный `preview(node)` возвращает обычную строку для HTML-просмотра блоков, разделов и слайдов. Docgen экранирует её. Без обработчика отображается имя типа в скобках.
- Версия `Component.api_version` по умолчанию равна 1. Внешнему модулю достаточно зависимости от `docgen.sdk` и переданного базового класса. Примеры всех четырёх категорий есть в [интеграционных тестах](../../tests/test_component_sdk.py).
