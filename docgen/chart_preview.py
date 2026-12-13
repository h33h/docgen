"""Offline, keyboard-accessible inspection of chart values in both HTML previews."""

from __future__ import annotations

from html import escape
from itertools import zip_longest

from docgen.config import resources as models

CHART_STYLE = """<style>
details.dg-chart{margin:.65rem 0 1.25rem;font:14px/1.45 system-ui;text-align:left;
  color:#183747;white-space:normal;background:#fff;border:1px solid #d5e0e5;border-radius:6px}
.dg-chart>summary,.dg-chart>label{display:block;cursor:pointer;padding:.55rem .85rem}
.dg-chart>summary{display:list-item;color:#0f5264;font-weight:600}
.dg-chart>label{border-top:1px solid #dae3e8;color:#49626b}
.dg-chart>label input{accent-color:#147577}
.dg-chart>.dg-grid{max-height:24rem;overflow:auto}
details.dg-chart table{height:auto;table-layout:auto;font-variant-numeric:tabular-nums}
details.dg-chart :is(td,th){border:1px solid #dbe5e8;padding:.35rem .65rem;text-align:right;
  vertical-align:middle;white-space:normal;overflow-wrap:anywhere;min-width:5rem}
details.dg-chart th:first-child{text-align:left}
.dg-chart thead th{position:sticky;top:0;background:#e8f1f3;z-index:1}
.dg-chart tbody th{font-weight:500}
.dg-chart tbody tr:hover{background:#e8f5f2}
.dg-chart td i{display:block;height:.38em;margin-top:.14rem;background:#167570;border-radius:1px}
.dg-chart td i[data-negative]{background:#bb5236}
.dg-chart:has(input:not(:checked)) i{display:none}
</style>"""


def _data(figure):
    """Use resolved resource values so previews follow filtering and computations."""
    if isinstance(figure, models.MultiSeriesFigure):
        return ["Категория", *figure.series], zip(figure.labels, *figure.series.values())
    if isinstance(figure, models.ComboFigure):
        all_series = dict(figure.bar_series())
        for name, values in figure.line_series().items():
            key = f"{name} (линия)" if name in all_series else name
            all_series[key] = values
        return ["Категория", *all_series], zip(figure.labels, *all_series.values())
    if isinstance(figure, models.SequenceFigure):
        labels = {p.id: p.label for p in figure.participants}
        rows = []
        for event in figure.events:
            if isinstance(event, models.SequenceMessage):
                rows.append((labels[event.from_id], labels[event.to_id], event.text))
            else:
                target = ", ".join(labels[p] for p in event.participants)
                rows.append((f"Заметка ({event.position})", target, event.text))
        return ["Источник", "Получатель", "Событие"], rows
    if isinstance(figure, models.ErFigure):
        rows = [
            (rel.left, f"{rel.left_cardinality}..{rel.right_cardinality}", rel.right, rel.label)
            for rel in figure.relations
        ]
        if not rows:
            rows = [(e.name, "", "", ", ".join(a.name for a in e.attributes)) for e in figure.entities]
        return ["Сущность", "Связь", "Цель", "Описание"], rows
    if isinstance(figure, models.PieFigure):
        # Normalize before adding to avoid overflow on very large finite values.
        peak = max(figure.values)
        total = sum(v / peak for v in figure.values)
        shares = [f"{v / peak / total:.4%}".rstrip("%").rstrip("0").rstrip(".") + "%" for v in figure.values]
        return ["Категория", "Значение", "Доля"], zip(figure.labels, figure.values, shares)
    if isinstance(figure, models.CategoryFigure):
        return ["Категория", "Значение"], zip(figure.labels, figure.values)
    if isinstance(figure, models.ScatterFigure):
        return ["№", figure.options.xlabel or "X", figure.options.ylabel or "Y"], (
            (i, x, y) for i, (x, y) in enumerate(zip(figure.x, figure.y), 1)
        )
    if isinstance(figure, models.HistogramFigure):
        return ["№", "Наблюдение"], enumerate(figure.values, 1)
    if isinstance(figure, models.BoxPlotFigure):
        return ["№", *figure.series], (
            (i, *row) for i, row in enumerate(zip_longest(*figure.series.values(), fillvalue=""), 1)
        )
    if isinstance(figure, models.HeatmapFigure):
        return ["Строка", *figure.columns], (
            (name, *values) for name, values in zip(figure.rows, figure.values)
        )
    if isinstance(figure, models.GanttFigure):
        return ["Этап", "Начало", "Длительность"], zip(figure.labels, figure.starts, figure.durations)
    if isinstance(figure, models.StructureFigure):
        labels = {node.id: node.label for node in figure.nodes}
        links = {node.id: [] for node in figure.nodes}
        for edge in figure.connections:
            links[edge.from_id].append((labels[edge.to_id], edge.label or ""))
        return ["Элемент", "Переход к", "Связь"], (
            (labels[key], target, description)
            for key in labels
            for target, description in links[key] or [("", "")]
        )
    return None


def _text(value):
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    return escape(str(value))


def _extent(values):
    numbers = [n for n in values if isinstance(n, (int, float))]
    if not numbers:
        return None
    low, high = min(min(numbers), 0), max(max(numbers), 0)
    scale = max(abs(low), high) or 1
    low, high = low / scale, high / scale
    return scale, low, high - low or 1


def _bar(value, extent):
    if not extent or not isinstance(value, (int, float)):
        return ""
    scale, low, span = extent
    scaled = value / scale
    left = (min(scaled, 0) - low) / span
    length = abs(scaled) / span
    marker = " data-negative" if value < 0 else ""
    return (
        f'<i aria-hidden="true"{marker} style="margin-left:{100 * left:.6g}%;width:{100 * length:.6g}%"></i>'
    )


def chart_details(figure) -> str:
    """Expose the underlying data of built-in charts without client-side scripts."""
    data = _data(figure)
    if data is None:
        return ""
    headers, values = data
    rows = list(values)
    scales = [_extent(row[c] for row in rows) for c in range(1, len(headers))]
    label = getattr(figure, "title", None) or figure.caption or figure.id
    parts = ['<details class="dg-chart">', f"<summary>Данные · {_text(label)}</summary>"]
    if any(scales):
        parts.append('<label><input type="checkbox" checked> Показывать шкалу каждого столбца</label>')
    parts.append('<div class="dg-grid"><table><thead><tr>')
    parts.extend(f'<th scope="col">{_text(h)}</th>' for h in headers)
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append(f'<tr><th scope="row">{_text(row[0])}</th>')
        parts.extend(
            f"<td>{_text(value)}{_bar(value, extent)}</td>" for value, extent in zip(row[1:], scales)
        )
        parts.append("</tr>")
    parts.append("</tbody></table></div></details>")
    return "".join(parts)
