# Расширения и Component SDK (API 1)

[На главную](../../README.ru.md) · [English](SDK.md) · **Русский**

Добавляйте собственные строго типизированные блоки и разделы DOCX, типы слайдов PPTX или диаграммы Matplotlib отдельным Python-пакетом через стандартные entry points и класс `docgen.sdk.Component`.

*(Для создания дополнительных проверок и каталогов готовых проектов см. [Расширения](AUTOMATION.ru.md#расширения).)*

**На этой странице:**
[Создаём свой блок за 3 шага](#создаём-свой-блок-за-3-шага) · [Контракт компонента](#контракт-компонента) · [Правила валидации, предпросмотра и безопасности](#правила-валидации-предпросмотра-и-безопасности)

---

## Создаём свой блок за 3 шага

Создайте отдельную пустую папку для пакета расширения и добавьте три файла.

### 1. Объявите точку входа (`pyproject.toml`)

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

### 2. Опишите фабрику компонента (`report_blocks.py`)

Фабрика принимает базовую строгую модель категории от `docgen` и возвращает объект `Component`:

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

### 3. Установите, разрешите и проверьте (`document.json`)

Сохраните пробный `document.json` рядом с пакетом:

```json
{
  "kind": "document",
  "sections": [
    {"type": "content", "content": [{"type": "alert", "text": "Сверьте единицы измерения."}]}
  ]
}
```

Установите пакет в окружение с генератором DOCX и явно разрешите его в `DOCGEN_PLUGINS`:

```bash
python -m pip install .
export DOCGEN_PLUGINS=report-blocks
docgen plugins list
docgen describe block alert
docgen validate document.json
docgen build document.json --html
```

> [!WARNING]
> **Безопасность:** Указывайте в `DOCGEN_PLUGINS` только проверенные дистрибутивы — код расширения выполняется с правами текущего пользователя. JSON проекта никогда не может включить расширение сам. После изменения `DOCGEN_PLUGINS` (список имён дистрибутивов через запятую) перезапустите CLI, редактор или MCP-сервер.

---

## Контракт компонента

| Группа entry points | Сигнатура `render` | Что должен сделать `render` |
|---|---|---|
| `docgen.blocks` | `render(node, context)` | Вставить блок Word в `context.doc` |
| `docgen.sections` | `render(node, context)` | Вывести раздел Word в `context.doc` |
| `docgen.slides` | `render(node, context)` | Создать **ровно один** слайд через `context.factory` и вернуть его (или `None`) |
| `docgen.charts` | `render(node, axes)` | Нарисовать график на переданном Matplotlib `Axes`; PNG или SVG сохранит `docgen` |

### Советы для слайдов и диаграмм

- **Слайды (`docgen.slides`):** Для простого текстового слайда с полями `title` и `text` достаточно вернуть `context.factory.add_text_slide(node.title, node.text)`.
- **Диаграммы (`docgen.charts`):** Типизируйте числовые массивы через Pydantic `FiniteFloat` (например `points: list[FiniteFloat]`) и рисуйте на `axes` (например `axes.plot(node.points, "o")`). Пользовательские диаграммы вставляются как PNG/SVG; нативные редактируемые диаграммы Office поддерживают только встроенный набор типов.

---

## Правила валидации, предпросмотра и безопасности

- **Имена типов:** Объявите ровно одно поле `type: Literal["имя"]`, совпадающее с ключом точки входа. Имя должно соответствовать `[a-z][a-z0-9_-]*`. Повторы и подмена встроенных типов запрещены. В моделях диаграмм поле `dataset` зарезервировано.
- **Строгие схемы и ленивые импорты:** Сохраняйте `extra="forbid"` (наследуется от `base`). Команды `schema` и `describe` автоматически строят документацию из модели. Зависимости конкретного формата (`docx`, `pptx`, `matplotlib`) импортируйте **внутри** `render`, чтобы модель загружалась в автономном окружении другого движка.
- **Дополнительная валидация (`validate(node, config)`):** Необязательный обработчик, запускаемый после разрешения данных и ссылок, но до записи файлов. При ошибках выбрасывайте `ValueError`. Для путей внутри проекта используйте `resolve_project_path` из `docgen.config.paths` от корня проекта.
- **HTML-предпросмотр (`preview(node)`):** Необязательный обработчик, возвращающий обычный текст для блоков, разделов и слайдов (`docgen` экранирует HTML автоматически). Без него выводится имя типа в скобках.
- **Версионирование API:** `Component.api_version` по умолчанию равен `1`. Команда `docgen plugins list` читает только метаданные без импорта кода фабрик.

Рабочие примеры всех четырёх категорий (`blocks`, `sections`, `slides`, `charts`) можно посмотреть в [интеграционных тестах SDK](../../tests/test_component_sdk.py).

---

**См. также:** [CLI, MCP и плагины проверок/шаблонов](AUTOMATION.ru.md#расширения) · [Документы Word](../document/REFERENCE.ru.md) · [Презентации PowerPoint](../presentation/REFERENCE.ru.md)
