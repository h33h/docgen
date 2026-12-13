"""Resolve bound resources to ordinary tables and figures shared by both generators."""

from pathlib import Path

from docgen.config.data import DataConfig, Dataset
from docgen.config.resources import (
    AutoBinding,
    DatasetChart,
    DatasetTable,
    HeatmapBinding,
    MermaidFigure,
    ResourceInputs,
    ResourcesConfig,
)

from .calculations import (
    calculate_metrics,
    column_index,
    display,
    load_datasets,
    number,
)
from .mermaid import structure


def _table(table: DatasetTable, data: Dataset) -> dict:
    columns = table.columns or data.columns
    indexes = [column_index(data, name) for name in columns]
    resource = table.model_dump(exclude={"dataset", "columns"}, exclude_unset=True)
    resource["headers"] = table.headers or columns
    resource["rows"] = [[display(row[i]) for i in indexes] for row in data.rows]
    return resource


def _infer(binding: AutoBinding, data: Dataset) -> dict:
    if binding.purpose == "distribution":
        return {"type": "histogram", "values": data.columns[-1]}
    if len(data.columns) < 2:
        raise ValueError("auto chart requires at least two columns")
    first, second = data.columns[:2]
    if binding.purpose == "relationship":
        return {"type": "scatter", "x": first, "y": second}
    if binding.purpose == "comparison" and len(data.columns) > 2:
        return {"type": "grouped_bar", "labels": first, "series": {c: c for c in data.columns[1:]}}
    kind = {"comparison": "bar", "trend": "line", "composition": "pie"}[binding.purpose]
    return {"type": kind, "labels": first, "values": second}


def _figure(binding: DatasetChart, data: Dataset) -> dict:
    def values(column: str, convert=number):
        index = column_index(data, column)
        return [convert(row[index]) for row in data.rows]

    resource = binding.model_dump(exclude={"dataset", "purpose"}, exclude_unset=True)
    if isinstance(binding, AutoBinding):
        resource.update(_infer(binding, data))
    if isinstance(binding, HeatmapBinding):
        indexes = [column_index(data, name) for name in binding.columns]
        resource["rows"] = values(binding.rows, display)
        resource["values"] = [[number(row[i]) for i in indexes] for row in data.rows]
        return resource
    if "labels" in resource:
        resource["labels"] = values(resource["labels"], display)
    if "series" in resource:
        resource["series"] = {name: values(column) for name, column in resource["series"].items()}
    for key in ("x", "y", "values", "starts", "durations", "bars", "line"):
        if key in resource:
            resource[key] = values(resource[key])
    return resource


def expand_resources(
    config: DataConfig,
    resources: dict,
    datasets: dict[str, Dataset],
    root: Path | None = None,
) -> dict:
    inputs = ResourceInputs.model_validate(resources)
    result = {"tables": [], "figures": []}
    style = config.chart_style.model_dump(exclude_unset=True)
    for name, entries in result.items():
        for item in getattr(inputs, name):
            try:
                if isinstance(item, MermaidFigure):
                    value = structure(item, root)
                elif isinstance(item, (DatasetTable, DatasetChart)):
                    if item.dataset not in datasets:
                        raise ValueError(f"unknown dataset {item.dataset!r}")
                    materialize = _table if isinstance(item, DatasetTable) else _figure
                    value = materialize(item, datasets[item.dataset])
                else:
                    value = item.model_dump(by_alias=True, exclude_unset=True)
                if style and name == "figures" and value["type"] != "image":
                    value["options"] = style | value.get("options", {})
                entries.append(value)
            except ValueError as error:
                raise ValueError(f"{name} {item.id!r}: {error}") from error
    return ResourcesConfig.model_validate(result).model_dump(mode="json", by_alias=True, exclude_unset=True)


def resolve_data(data: DataConfig, resources: dict, root: Path) -> tuple[dict, dict]:
    datasets = load_datasets(data, root)
    metrics = calculate_metrics(data, datasets)
    return expand_resources(data, resources, datasets, root), metrics
