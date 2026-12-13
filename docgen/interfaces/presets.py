"""Editable starter values for the insert menu. The project loader validates all changes."""

from docgen.config.native_charts import NATIVE_CHARTS


def _charts(key):
    pairs = {
        "Столбцы": "bar",
        "Горизонтальные столбцы": "horizontal_bar",
        "Линия": "line",
        "С областями": "area",
        "Каскадная": "waterfall",
        "Парето": "pareto",
        "Круговая": "pie",
        "Кольцевая": "donut",
    }
    labels, values = ["А", "Б"], [10, 20]
    series = {"До": values, "После": [12, 16]}
    samples = {label: {"type": name, "labels": labels, "values": values} for label, name in pairs.items()}
    samples.update(
        {
            "Группы столбцов": {"type": "grouped_bar", "labels": labels, "series": series},
            "С накоплением": {"type": "stacked_bar", "labels": labels, "series": series},
            "Горизонтальный стек": {"type": "stacked_horizontal_bar", "labels": labels, "series": series},
            "100% стек": {"type": "stacked_bar_100", "labels": labels, "series": series},
            "Несколько линий": {"type": "multi_line", "labels": labels, "series": series},
            "Лепестковая": {
                "type": "radar",
                "labels": ["А", "Б", "В"],
                "series": {"До": [8, 7, 6], "После": [9, 8, 8]},
            },
            "Комбинированная": {
                "type": "combo",
                "labels": labels,
                "bars": values,
                "line": [12, 16],
                "options": {"ylabel": "Столбцы", "secondary_ylabel": "Линия"},
            },
            "Точечная": {"type": "scatter", "x": [1, 2], "y": values},
            "Точечная (серии)": {
                "type": "multi_scatter",
                "series": {"А": {"x": [1, 2], "y": [10, 20]}, "Б": {"x": [1, 2], "y": [14, 18]}},
            },
            "Гистограмма": {"type": "histogram", "values": [1, 3, 5, 6, 8, 8], "bins": 3},
            "Размах": {"type": "boxplot", "series": series},
            "Тепловая карта": {
                "type": "heatmap",
                "columns": labels,
                "rows": ["1", "2"],
                "values": [values, [6, 12]],
            },
            "Диаграмма Ганта": {"type": "gantt", "labels": labels, "starts": [0, 3], "durations": [3, 2]},
            "Схема": {
                "type": "structure",
                "nodes": [{"id": "a", "label": "А"}, {"id": "b", "label": "Б"}],
                "connections": [{"from": "a", "to": "b"}],
                "options": {"layout": "tree"},
            },
            "Mermaid": {"type": "mermaid", "source": "flowchart LR\nA[Начало] --> B[Конец]"},
            "Диаграмма классов": {
                "type": "mermaid",
                "source": "classDiagram\nclass Base {\n+run() void\n}\nclass Impl\nBase <|-- Impl",
            },
            "Диаграмма состояний": {
                "type": "mermaid",
                "source": "stateDiagram-v2\n[*] --> Idle\nIdle --> Running : start\nRunning --> [*]",
            },
        }
    )
    return {name: {"id": key, **data} for name, data in samples.items()}


def presets(collection, items):
    """Offer references to concrete resources already available in the selected project."""
    subject = collection.subject
    resources = collection.project.config.resources
    used = {item["id"] for item in items if isinstance(item.get("id"), str)}
    used.update(r.id for r in [*resources.tables, *resources.figures])
    if subject == "blocks":
        for section in collection.project.config.sections:
            used.add(section.id)
            if section.type == "content":
                used.update(block.id for block in section.content)
    number = 1
    while f"item-{number}" in used:
        number += 1
    key = f"item-{number}"
    if subject == "charts":
        return _charts(key)
    if subject == "tables":
        return {"Таблица": {"id": key, "headers": ["Название", "Значение"], "rows": [["А", "10"]]}}
    if subject == "references":
        return {
            "Описание": {"id": key, "text": "Источник"},
            "Книга": {
                "type": "book",
                "id": key,
                "authors": ["Автор"],
                "title": "Название",
                "city": "Город",
                "publisher": "Издательство",
                "year": 2026,
                "pages": 100,
            },
        }
    if subject == "sections":
        return {
            "Раздел": {"type": "content", "title": "Новый раздел", "content": []},
            "Оглавление": {"type": "toc", "title": "Содержание"},
            "Список иллюстраций": {"type": "list_of_figures", "title": "Список иллюстраций"},
            "Список таблиц": {"type": "list_of_tables", "title": "Список таблиц"},
            "Список листингов": {"type": "list_of_listings", "title": "Список листингов"},
            "Глоссарий": {"type": "glossary", "title": "Перечень сокращений", "entries": []},
            "Библиография": {"type": "bibliography", "title": "Список источников"},
        }

    links = {}
    if resources.figures:
        links["Рисунок"] = {"type": "figure", "ref": resources.figures[0].id}
        if subject == "blocks" and len(resources.figures) >= 2:
            links["Составной рисунок"] = {
                "type": "figure_group",
                "columns": 2,
                "caption": "Сравнение",
                "subfigures": [
                    {"ref": resources.figures[0].id, "caption": "А"},
                    {"ref": resources.figures[1].id, "caption": "Б"},
                ],
            }
        chart = next((f for f in resources.figures if f.type in NATIVE_CHARTS), None)
        if chart is not None:
            links["Диаграмма Office"] = (
                {"type": "figure", "ref": chart.id, "native": True}
                if subject == "blocks"
                else {"type": "chart", "ref": chart.id}
            )
    if resources.tables:
        links["Таблица"] = {"type": "table", "ref": resources.tables[0].id}
    if subject == "blocks":
        # A second implicit placement would invalidate references to the original.
        for placement in links.values():
            placement["id"] = key
        return {
            "Абзац": {"type": "paragraph", "text": "Новый абзац"},
            "Заголовок": {"type": "heading", "level": 1, "text": "Заголовок"},
            "Список": {"type": "bullet_list", "items": ["Пункт"]},
            "Нумерованный список": {"type": "numbered_list", "items": ["Пункт"]},
            "Формула": {"type": "formula", "expression": "x = 2"},
            "Цитата": {"type": "blockquote", "text": "Цитата", "attribution": "Автор"},
            "Врезка": {"type": "callout", "variant": "note", "title": "Примечание", "text": "Текст врезки"},
            "Листинг": {"type": "code", "code": "print('hello')"},
            "Бланк": {"type": "form", "rows": [[{"text": "Подпись"}, {"text": "", "signature_line": True}]]},
            "Разрыв страницы": {"type": "page_break"},
            **links,
        }
    if subject == "components":
        return {
            "Текст": {"type": "text", "text": "Текст"},
            "Список": {"type": "bullets", "items": ["Пункт"]},
            "Код": {"type": "code", "language": "python", "code": "print('hello')"},
            "Формула": {"type": "formula", "expression": "E = mc²"},
            "Цитата": {"type": "quote", "text": "Цитата"},
            "Показатель": {"type": "metric", "value": "100", "label": "Показатель"},
            **links,
        }
    return {
        "Текст": {"type": "text", "title": "Новый слайд", "text": "Текст"},
        "Обложка": {"type": "title"},
        "Разделитель раздела": {"type": "section_divider", "number": "01", "title": "Новый раздел"},
        "Список": {"type": "bullets", "title": "Задачи", "items": ["Пункт"]},
        "Код": {"type": "code", "title": "Листинг", "language": "python", "code": "print('hello')"},
        "Формула": {"type": "formula", "title": "Формула", "expression": "E = mc²"},
        "Цитата": {"type": "quote", "text": "Цитата", "attribution": "Автор"},
        "Этапы": {"type": "steps", "items": [{"title": "Подготовка"}, {"title": "Результаты"}]},
        "Хронология": {"type": "timeline", "items": [{"label": "2026", "title": "Событие"}]},
        "Показатели": {"type": "metrics", "items": [{"value": "100", "label": "Показатель"}]},
        "Композиция": {
            "type": "composition",
            "layout": "two-columns",
            "title": "Сравнение",
            "components": [{"type": "text", "slot": "left", "text": "Текст"}],
        },
        "Завершение": {"type": "thanks", "title": "Спасибо за внимание"},
        **links,
    }
