"""Carry explicitly declared units through views and metric calculations."""

from docgen.config.data import AggregateMetric, DataConfig, Dataset, DatasetView

from .calculations import column_index


def metric_units(
    spec: DataConfig,
    datasets: dict[str, Dataset],
    metrics: dict,
    *,
    base_units: dict[str, str] | None = None,
    base_dataset_units: dict[str, str] | None = None,
    dataset_units_out: dict[str, str] | None = None,
) -> dict[str, str]:
    units = dict(base_dataset_units or {})
    units.update(spec.units)
    for key in spec.units:
        dataset, column = key.split(".", 1)
        if dataset not in datasets:
            raise ValueError(f"unknown dataset in units: {key}")
        column_index(datasets[dataset], column)
    for name, dataset in datasets.items():
        view = spec.datasets.get(name)
        if isinstance(view, DatasetView):
            for column in dataset.columns:
                aggregate = view.aggregates.get(column)
                if aggregate and aggregate.operation == "count":
                    continue
                source = f"{view.source}.{aggregate.column if aggregate else column}"
                if source in units:
                    units.setdefault(f"{name}.{column}", units[source])
    if dataset_units_out is not None:
        dataset_units_out.update(units)
    # calculate_metrics returns dependencies before consumers.
    known_units = dict(base_units or {})
    overridden = set(spec.metrics)
    output = {}
    for name in metrics:
        item = spec.metrics[name]
        if isinstance(item, AggregateMetric):
            unit = units.get(item.source) if item.operation != "count" else None
        else:
            left = output.get(item.source) if item.source in overridden else known_units.get(item.source)
            right = output.get(item.other) if item.other in overridden else known_units.get(item.other)
            if item.operation in ("add", "subtract", "percent", "percent_change"):
                if left and right and left != right:
                    raise ValueError(f"metric {name!r}: incompatible units {left!r} and {right!r}")
                unit = "%" if item.operation.startswith("percent") else left or right
            elif item.operation == "multiply":
                unit = f"{left}·{right}" if left and right else left or right
            else:
                unit = None if left == right else (f"{left or '1'}/{right}" if right else left)
        if unit:
            output[name] = unit
    return output
