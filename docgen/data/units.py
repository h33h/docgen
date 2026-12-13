"""Carry explicitly declared units through views and metric calculations."""

from __future__ import annotations

from docgen.config.data import AggregateMetric, ComputedColumn, DataConfig, Dataset, DatasetView

from .calculations import _ordered, _split_computed_columns, column_index


def _binary_unit(operation: str, left: str | None, right: str | None, context: str) -> str | None:
    if operation in ("add", "subtract", "percent", "percent_change"):
        if left and right and left != right:
            raise ValueError(f"{context}: incompatible units {left!r} and {right!r}")
        return "%" if operation.startswith("percent") else left or right
    if operation == "multiply":
        return f"{left}·{right}" if left and right else left or right
    return None if left == right else (f"{left or '1'}/{right}" if right else left)


def _aggregate_unit(operation: str, source_unit: str | None) -> str | None:
    if operation == "count" or not source_unit:
        return None
    if operation == "variance":
        return f"{source_unit}²"
    return source_unit


def _propagate_computed_units(
    col_units: dict[str, str],
    available_cols: set[str],
    specs: dict[str, ComputedColumn],
    dataset_name: str,
) -> None:
    if not specs:
        return
    graph = {
        name: [op for op in (comp.left, comp.right) if isinstance(op, str)]
        for name, comp in specs.items()
    }
    for col in _ordered(graph, "column", available_cols):
        comp = specs[col]
        left = col_units.get(comp.left) if isinstance(comp.left, str) else None
        right = col_units.get(comp.right) if isinstance(comp.right, str) else None
        unit = _binary_unit(comp.operation, left, right, f"dataset {dataset_name!r} column {col!r}")
        if unit:
            col_units[col] = unit
        available_cols.add(col)


def metric_units(
    spec: DataConfig,
    datasets: dict[str, Dataset],
    metrics: dict,
    *,
    base_units: dict[str, str] | None = None,
    base_dataset_units: dict[str, str] | None = None,
    dataset_units_out: dict[str, str] | None = None,
) -> dict[str, str]:
    overridden_datasets = set(spec.datasets)
    units = {
        key: value
        for key, value in (base_dataset_units or {}).items()
        if key.split(".", 1)[0] not in overridden_datasets
    }
    units.update(spec.units)
    for key in spec.units:
        dataset, column = key.split(".", 1)
        if dataset not in datasets:
            raise ValueError(f"unknown dataset in units: {key}")
        column_index(datasets[dataset], column)
    view_graph: dict[str, list[str]] = {}
    for name, item in spec.datasets.items():
        if isinstance(item, DatasetView):
            deps = [item.source]
            if item.join is not None:
                deps.append(item.join.right)
            view_graph[name] = deps
    for name in _ordered(view_graph, "dataset", set(datasets)):
        view = spec.datasets[name]
        if not isinstance(view, DatasetView):
            continue
        dataset = datasets[name]
        source_ds = datasets[view.source]
        base_cols = list(source_ds.columns)
        col_units: dict[str, str] = {}
        for col in base_cols:
            if (u := units.get(f"{view.source}.{col}")) is not None:
                col_units[col] = u
        if view.join is not None:
            right_ds = datasets[view.join.right]
            join_keys = {view.join.on} if isinstance(view.join.on, str) else set(view.join.on)
            left_set = set(base_cols)
            for col in right_ds.columns:
                if col in join_keys:
                    continue
                out_name = col if col not in left_set else f"{col}{view.join.right_suffix}"
                base_cols.append(out_name)
                if (u := units.get(f"{view.join.right}.{col}")) is not None:
                    col_units[out_name] = u
        pre_computed, post_computed = _split_computed_columns(view)
        available = set(base_cols)
        _propagate_computed_units(col_units, available, pre_computed, name)
        if view.aggregates:
            agg_units: dict[str, str] = {}
            for col in view.group_by:
                if col in col_units:
                    agg_units[col] = col_units[col]
            for col, agg in view.aggregates.items():
                unit = _aggregate_unit(agg.operation, col_units.get(agg.column))
                if unit:
                    agg_units[col] = unit
            col_units = agg_units
            available = set(view.group_by) | set(view.aggregates)
        _propagate_computed_units(col_units, available, post_computed, name)
        for column in dataset.columns:
            if column in col_units:
                units.setdefault(f"{name}.{column}", col_units[column])
    if dataset_units_out is not None:
        dataset_units_out.update(units)
    # calculate_metrics returns dependencies before consumers.
    known_units = dict(base_units or {})
    overridden = set(spec.metrics)
    output = {}
    for name in metrics:
        item = spec.metrics[name]
        if isinstance(item, AggregateMetric):
            unit = _aggregate_unit(item.operation, units.get(item.source))
        else:
            left = output.get(item.source) if item.source in overridden else known_units.get(item.source)
            right = output.get(item.other) if item.other in overridden else known_units.get(item.other)
            unit = _binary_unit(item.operation, left, right, f"metric {name!r}")
        if unit:
            output[name] = unit
    return output
