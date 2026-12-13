"""Deterministic calculations using a closed set of operations and acyclic views."""

import math
import operator
import statistics
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from docgen.config.data import (
    AggregateMetric,
    Cell,
    DataConfig,
    Dataset,
    DatasetFile,
    DatasetView,
    DerivedMetric,
    Where,
)

from .sources import load_dataset


def _ordered(graph: dict, kind: str, known: set[str] | None = None) -> tuple:
    available = set(graph) | (known or set())
    for name, dependencies in graph.items():
        for dep in dependencies:
            if dep not in available:
                raise ValueError(f"{kind} {name!r}: unknown {kind} {dep!r}")
    local_graph = {name: [dep for dep in deps if dep in graph] for name, deps in graph.items()}
    try:
        return tuple(TopologicalSorter(local_graph).static_order())
    except CycleError as error:
        raise ValueError(f"{kind} dependency cycle: {' -> '.join(error.args[1])}") from error


def column_index(dataset: Dataset, name: str) -> int:
    try:
        return dataset.columns.index(name)
    except ValueError as error:
        raise ValueError(f"unknown column {name!r}") from error


def number(value: Cell) -> float:
    try:
        result = float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"expected a finite numeric value, got {value!r}") from error
    if not math.isfinite(result):
        raise ValueError(f"expected a finite numeric value, got {value!r}")
    return result


def display(value: Cell) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) <= 2**53:
        return str(int(value))
    return str(value)


def _filtered(dataset: Dataset, where: Where) -> list:
    filters = [(column_index(dataset, name), display(value)) for name, value in where.items()]
    return [row for row in dataset.rows if all(display(row[index]) == value for index, value in filters)]


_REDUCTIONS = {"min": min, "max": max, "mean": statistics.mean, "median": statistics.median, "sum": math.fsum}


def _aggregate(rows: list, index: int, operation: str) -> float:
    if operation == "count":
        return len(rows)
    if not rows:
        raise ValueError("cannot aggregate an empty selection")
    return number(_REDUCTIONS[operation]([number(row[index]) for row in rows]))


def _rounded(value, precision):
    result = value if precision is None else round(value, precision)
    if isinstance(result, float) and result.is_integer() and abs(result) <= 2**53:
        return int(result)
    return result


def _make_view(spec: DatasetView, data: Dataset) -> Dataset:
    rows = _filtered(data, spec.where)
    columns = data.columns
    if spec.aggregates:
        indexes = [column_index(data, name) for name in spec.group_by]
        groups = {}
        for row in rows:
            groups.setdefault(tuple(row[i] for i in indexes), []).append(row)
        columns = [*spec.group_by, *spec.aggregates]
        rows = []
        for group, members in groups.items():
            results = [
                _rounded(_aggregate(members, column_index(data, agg.column), agg.operation), agg.round)
                for agg in spec.aggregates.values()
            ]
            rows.append([*group, *results])
    if spec.sort_by:
        if spec.sort_by not in columns:
            raise ValueError(f"unknown column {spec.sort_by!r}")
        index = columns.index(spec.sort_by)
        try:
            rows.sort(key=lambda row: number(row[index]), reverse=spec.descending)
        except ValueError:
            rows.sort(key=lambda row: display(row[index]), reverse=spec.descending)
    return Dataset(columns=columns, rows=rows)


def load_datasets(
    config: DataConfig, root: Path, base: dict[str, Dataset] | None = None
) -> dict[str, Dataset]:
    graph = {
        name: [spec.source] if isinstance(spec, DatasetView) else [] for name, spec in config.datasets.items()
    }
    result = dict(base) if base else {}
    for key in _ordered(graph, "dataset", set(result)):
        source = config.datasets[key]
        try:
            if isinstance(source, DatasetFile):
                result[key] = load_dataset(source, root)
            elif isinstance(source, DatasetView):
                result[key] = _make_view(source, result[source.source])
            else:
                result[key] = source
        except (ValueError, OverflowError) as error:
            raise ValueError(f"dataset {key!r}: {error}") from error
    return result


_DERIVED = {
    "add": operator.add,
    "subtract": operator.sub,
    "multiply": operator.mul,
    "divide": operator.truediv,
    "percent": lambda a, b: (a / b) * 100,
    "percent_change": lambda before, after: ((after - before) / before) * 100,
}


def calculate_metrics(
    config: DataConfig, datasets: dict[str, Dataset], base: dict[str, float] | None = None
) -> dict[str, float]:
    graph = {
        name: [v for v in (metric.source, metric.other) if isinstance(v, str)]
        if isinstance(metric, DerivedMetric)
        else []
        for name, metric in config.metrics.items()
    }
    known = dict(base) if base else {}
    result = {}
    for key in _ordered(graph, "metric", set(known)):
        metric = config.metrics[key]
        try:
            if isinstance(metric, AggregateMetric):
                name, column = metric.source.split(".", 1)
                if name not in datasets:
                    raise ValueError(f"unknown dataset {name!r}")
                dataset = datasets[name]
                value = _aggregate(
                    _filtered(dataset, metric.where), column_index(dataset, column), metric.operation
                )
            else:
                values = known | result
                a, b = [values[v] if isinstance(v, str) else v for v in (metric.source, metric.other)]
                value = number(_DERIVED[metric.operation](a, b))
            result[key] = _rounded(value, metric.round)
        except (ValueError, ArithmeticError) as error:
            raise ValueError(f"metric {key!r}: {error}") from error
    return result
