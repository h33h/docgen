# docgen

[English](README.md) · **Русский**

docgen собирает документы Word и презентации PowerPoint из JSON.
Для отчёта и слайдов можно использовать одни и те же тексты, таблицы и диаграммы.

## Установка

Понадобится Python 3.10 или новее. Активируйте виртуальное окружение и выполните команду в корне репозитория.

```bash
python -m pip install '.[all]'
```

Можно [установить только один генератор](docgen/interfaces/AUTOMATION.ru.md#командная-строка). Готовые пакеты и инструкции по установке есть в [GitHub Releases](https://github.com/h33h/docgen/releases).
**Пакет `docgen` на PyPI относится к другому проекту.**

## Первый отчёт и презентация

Выберите новую или пустую папку. Для создания DOCX и PPTX устанавливать Office не нужно.

```bash
docgen init ./report --template research
docgen build ./report
```

Откройте **`report/output/report.docx`** и **`report/output/slides.pptx`**.
Измените название в поле `title` файла `report/variables.json` и снова выполните `docgen build ./report`. Название обновится в обоих файлах.

| Что изменить | Где искать в папке `report/` |
|---|---|
| Текст отчёта и слайды | `content/` |
| Числа в таблице и на диаграмме | `resources/results.csv` |
| Шрифты, поля и макеты слайдов | [styles/document.json](docgen/document/REFERENCE.ru.md#оформление) и [styles/presentation.json](docgen/presentation/REFERENCE.ru.md#оформление) |
| Цвета диаграмм | [styles/charts.json](docgen/data/REFERENCE.ru.md#оформление) |

Редактор можно открыть в терминале командой `docgen ui ./report` или в отдельном окне командой `docgen gui ./report`.

## Частые задачи

| Задача | Команда |
|---|---|
| Создать проект документа | `docgen init ./paper` |
| Создать проект презентации | `docgen init ./slides --kind presentation` |
| Проверить проект | `docgen check ./report` |
| Посмотреть результат в HTML | `docgen preview ./report` |
| Пересобирать при каждом сохранении | `docgen watch ./report --html` |
| [Получить PDF](docgen/project/REFERENCE.ru.md#pdf) через LibreOffice или Office на macOS | `docgen build ./report --pdf` |

<details>
<summary>Как начать со своих JSON-файлов</summary>

Сохраните **document.json** и выполните `docgen build document.json`. Получится `document.docx`.

```json
{
  "kind": "document",
  "sections": [{"type": "content", "content": [
    {"type": "paragraph", "text": "Обработка заняла 80 секунд."}
  ]}]
}
```

Сохраните **presentation.json** и выполните `docgen build presentation.json`. Получится `presentation.pptx`.

```json
{
  "kind": "presentation",
  "title": "Результаты",
  "slides": [{"type": "text", "title": "Время обработки", "text": "Обработка заняла 80 секунд."}]
}
```

Чтобы собрать оба файла одной командой, добавьте рядом **project.json** и выполните в этой папке `docgen build .`.

```json
{"kind": "project", "document": "document.json", "presentation": "presentation.json"}
```

Если текст должен обновляться в обоих файлах, [свяжите слайд с абзацем](docgen/presentation/REFERENCE.ru.md#слайды-из-документа).

</details>

## Руководства

- [Общие данные, оформление и PDF](docgen/project/REFERENCE.ru.md) · [Редактор в терминале и в окне](docgen/interfaces/INTERACTIVE.ru.md)
- [Документы Word](docgen/document/REFERENCE.ru.md) · [Презентации PowerPoint](docgen/presentation/REFERENCE.ru.md) · [Данные и диаграммы](docgen/data/REFERENCE.ru.md)
- [Автоматизация и MCP](docgen/interfaces/AUTOMATION.ru.md) · [Расширения и SDK](docgen/interfaces/SDK.ru.md) · [История версий на английском](CHANGELOG.md)
