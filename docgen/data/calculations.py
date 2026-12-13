"""Deterministic calculations using a closed set of operations and acyclic views."""

from __future__ import annotations

import math
import operator
import statistics
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from docgen.config.data import (
    AggregateMetric,
    Cell,
    ComputedColumn,
    DataConfig,
    Dataset,
    DatasetFile,
    DatasetJoin,
    DatasetView,
    DerivedMetric,
    FilterPredicate,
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
    if isinstance(value, bool):
        raise ValueError(f"expected a finite numeric value, got {value!r}")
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


def _cell_equals(cell: Cell, target: Cell) -> bool:
    if isinstance(target, (int, float)) and not isinstance(target, bool):
        try:
            return number(cell) == float(target)
        except ValueError:
            return False
    return display(cell) == display(target)


def _matches_predicate(cell: Cell, predicate: FilterPredicate) -> bool:
    if (
        predicate.gt is not None
        or predicate.gte is not None
        or predicate.lt is not None
        or predicate.lte is not None
    ):
        value = number(cell)
        if predicate.gt is not None and not (value > predicate.gt):
            return False
        if predicate.gte is not None and not (value >= predicate.gte):
            return False
        if predicate.lt is not None and not (value < predicate.lt):
            return False
        if predicate.lte is not None and not (value <= predicate.lte):
            return False
    if predicate.ne is not None and _cell_equals(cell, predicate.ne):
        return False
    if predicate.in_ is not None and not any(_cell_equals(cell, candidate) for candidate in predicate.in_):
        return False
    if predicate.contains is not None and predicate.contains not in display(cell):
        return False
    return True


def _filtered(dataset: Dataset, where: Where) -> list:
    checks = []
    for name, expected in where.items():
        idx = column_index(dataset, name)
        if isinstance(expected, FilterPredicate):
            checks.append((idx, expected))
        else:
            checks.append((idx, display(expected)))
    return [
        row
        for row in dataset.rows
        if all(
            _matches_predicate(row[index], target)
            if isinstance(target, FilterPredicate)
            else display(row[index]) == target
            for index, target in checks
        )
    ]


_REDUCTIONS = {"min": min, "max": max, "mean": statistics.mean, "median": statistics.median, "sum": math.fsum}

_DERIVED = {
    "add": operator.add,
    "subtract": operator.sub,
    "multiply": operator.mul,
    "divide": operator.truediv,
    "percent": lambda a, b: (a / b) * 100,
    "percent_change": lambda before, after: ((after - before) / before) * 100,
}


def _percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (p / 100.0) * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def _aggregate(
    rows: list,
    index: int,
    operation: str,
    *,
    p: float | None = None,
    allow_text: bool = False,
):
    if operation == "count":
        return len(rows)
    if not rows:
        raise ValueError("cannot aggregate an empty selection")
    if operation in ("first", "last"):
        raw = rows[0][index] if operation == "first" else rows[-1][index]
        if allow_text:
            try:
                return number(raw)
            except ValueError:
                return raw
        return number(raw)
    if operation in ("stdev", "variance"):
        if len(rows) < 2:
            raise ValueError(f"{operation} requires at least 2 observations")
        vals = [number(row[index]) for row in rows]
        fn = statistics.stdev if operation == "stdev" else statistics.variance
        return number(fn(vals))
    if operation == "percentile":
        assert p is not None
        vals = [number(row[index]) for row in rows]
        return number(_percentile(vals, float(p)))
    return number(_REDUCTIONS[operation]([number(row[index]) for row in rows]))


def _rounded(value, precision):
    if isinstance(value, str):
        return value
    result = value if precision is None else round(value, precision)
    if isinstance(result, float) and result.is_integer() and abs(result) <= 2**53:
        return int(result)
    return result


def _join_datasets(left: Dataset, right: Dataset, spec: DatasetJoin) -> Dataset:
    keys = [spec.on] if isinstance(spec.on, str) else list(spec.on)
    if len(set(keys)) != len(keys):
        raise ValueError("join keys must be unique")
    left_key_indexes = [column_index(left, name) for name in keys]
    right_key_indexes = [column_index(right, name) for name in keys]
    key_set = set(keys)
    left_cols = set(left.columns)

    right_val_indexes: list[int] = []
    out_columns = list(left.columns)
    for idx, col in enumerate(right.columns):
        if col in key_set:
            continue
        out_name = col if col not in left_cols else f"{col}{spec.right_suffix}"
        if out_name in out_columns:
            raise ValueError(f"join column collision: {out_name!r}")
        out_columns.append(out_name)
        right_val_indexes.append(idx)

    right_index: dict[tuple[str, ...], list[list]] = {}
    for row in right.rows:
        k = tuple(display(row[i]) for i in right_key_indexes)
        right_index.setdefault(k, []).append(row)

    out_rows: list[list] = []
    empty_right = [""] * len(right_val_indexes)
    for lrow in left.rows:
        k = tuple(display(lrow[i]) for i in left_key_indexes)
        matches = right_index.get(k)
        if matches:
            for rrow in matches:
                out_rows.append([*lrow, *(rrow[i] for i in right_val_indexes)])
        elif spec.how == "left":
            out_rows.append([*lrow, *empty_right])

    if not out_rows:
        raise ValueError("join produced an empty dataset")
    return Dataset(columns=out_columns, rows=out_rows)


def _apply_computed_columns(
    columns: list[str], rows: list[list], specs: dict[str, ComputedColumn]
) -> tuple[list[str], list[list]]:
    if not specs:
        return columns, rows
    existing = set(columns)
    for name in specs:
        if name in existing:
            raise ValueError(f"computed column {name!r} already exists")
    graph = {
        name: [operand for operand in (spec.left, spec.right) if isinstance(operand, str)]
        for name, spec in specs.items()
    }
    order = _ordered(graph, "column", existing)
    base_count = len(columns)
    computed_names = list(specs)
    out_columns = [*columns, *computed_names]
    col_pos = {col: i for i, col in enumerate(out_columns)}
    out_rows = [[*row, *([None] * len(computed_names))] for row in rows]
    for name in order:
        spec = specs[name]
        fn = _DERIVED[spec.operation]
        left_idx = col_pos[spec.left] if isinstance(spec.left, str) else None
        right_idx = col_pos[spec.right] if isinstance(spec.right, str) else None
        target_idx = col_pos[name]
        for row in out_rows:
            a = number(row[left_idx]) if left_idx is not None else float(spec.left)
            b = number(row[right_idx]) if right_idx is not None else float(spec.right)
            try:
                val = number(fn(a, b))
            except ArithmeticError as error:
                raise ValueError(f"computed column {name!r}: {error}") from error
            row[target_idx] = _rounded(val, spec.round)
    assert len(out_columns) == base_count + len(computed_names)
    return out_columns, out_rows


def _split_computed_columns(spec: DatasetView) -> tuple[dict[str, ComputedColumn], dict[str, ComputedColumn]]:
    if not spec.computed_columns or not spec.aggregates:
        return dict(spec.computed_columns), {}
    needed: set[str] = set()
    frontier = [
        name
        for name in (*spec.group_by, *(agg.column for agg in spec.aggregates.values()))
        if name in spec.computed_columns
    ]
    while frontier:
        name = frontier.pop()
        if name in needed:
            continue
        needed.add(name)
        comp = spec.computed_columns[name]
        for operand in (comp.left, comp.right):
            if isinstance(operand, str) and operand in spec.computed_columns and operand not in needed:
                frontier.append(operand)
    pre = {k: v for k, v in spec.computed_columns.items() if k in needed}
    post = {k: v for k, v in spec.computed_columns.items() if k not in needed}
    return pre, post


def _make_view(spec: DatasetView, datasets: dict[str, Dataset]) -> Dataset:
    data = datasets[spec.source]
    if spec.join is not None:
        data = _join_datasets(data, datasets[spec.join.right], spec.join)
    rows = _filtered(data, spec.where)
    columns = list(data.columns)
    pre_computed, post_computed = _split_computed_columns(spec)
    if pre_computed:
        columns, rows = _apply_computed_columns(columns, rows, pre_computed)
    if spec.aggregates:
        working = Dataset(columns=columns, rows=rows) if rows else None
        if working is None:
            # Allow pure count aggregate over empty selection if no group_by
            if not spec.group_by and all(agg.operation == "count" for agg in spec.aggregates.values()):
                for agg in spec.aggregates.values():
                    if agg.column not in columns:
                        raise ValueError(f"unknown column {agg.column!r}")
                columns = list(spec.aggregates)
                rows = [[0 for _ in spec.aggregates]]
            else:
                raise ValueError("cannot aggregate an empty selection")
        else:
            indexes = [column_index(working, name) for name in spec.group_by]
            groups = {}
            for row in rows:
                groups.setdefault(tuple(row[i] for i in indexes), []).append(row)
            columns = [*spec.group_by, *spec.aggregates]
            out_rows = []
            for group, members in groups.items():
                results = [
                    _rounded(
                        _aggregate(
                            members,
                            column_index(working, agg.column),
                            agg.operation,
                            p=agg.p,
                            allow_text=agg.round is None,
                        ),
                        agg.round,
                    )
                    for agg in spec.aggregates.values()
                ]
                out_rows.append([*group, *results])
            rows = out_rows
    if post_computed:
        columns, rows = _apply_computed_columns(columns, rows, post_computed)
    if spec.sort_by:
        if spec.sort_by not in columns:
            raise ValueError(f"unknown column {spec.sort_by!r}")
        index = columns.index(spec.sort_by)
        try:
            rows.sort(key=lambda row: number(row[index]), reverse=spec.descending)
        except ValueError:
            rows.sort(key=lambda row: display(row[index]), reverse=spec.descending)
    if spec.limit is not None:
        rows = rows[: spec.limit]
    if not rows:
        raise ValueError("view produced an empty dataset")
    return Dataset(columns=columns, rows=rows)


def load_datasets(
    config: DataConfig, root: Path, base: dict[str, Dataset] | None = None
) -> dict[str, Dataset]:
    graph: dict[str, list[str]] = {}
    for name, spec in config.datasets.items():
        if isinstance(spec, DatasetView):
            deps = [spec.source]
            if spec.join is not None:
                deps.append(spec.join.right)
            graph[name] = deps
        else:
            graph[name] = []
    result = dict(base) if base else {}
    for key in _ordered(graph, "dataset", set(result)):
        source = config.datasets[key]
        try:
            if isinstance(source, DatasetFile):
                result[key] = load_dataset(source, root)
            elif isinstance(source, DatasetView):
                result[key] = _make_view(source, result)
            else:
                result[key] = source
        except (ValueError, OverflowError) as error:
            raise ValueError(f"dataset {key!r}: {error}") from error
    return result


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
                    _filtered(dataset, metric.where),
                    column_index(dataset, column),
                    metric.operation,
                    p=metric.p,
                )
            else:
                values = known | result
                a, b = [values[v] if isinstance(v, str) else v for v in (metric.source, metric.other)]
                value = number(_DERIVED[metric.operation](a, b))
            result[key] = _rounded(value, metric.round)
        except (ValueError, ArithmeticError) as error:
            raise ValueError(f"metric {key!r}: {error}") from error
    return result
