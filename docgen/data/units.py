"""Carry explicitly declared units through views and metric calculations."""

from docgen.config.data import AggregateMetric, DataConfig, Dataset, DatasetView

from .calculations import column_index


def metric_units(spec: DataConfig, datasets: dict[str, Dataset], metrics: dict) -> dict[str, str]:
    units = dict(spec.units)
    for key in units:
        dataset, column = key.split(".", 1)
        if dataset not in datasets:
            raise ValueError(f"unknown dataset in units: {key}")
        column_index(datasets[dataset], column)
    for name, dataset in datasets.items():
        view = spec.datasets[name]
        if isinstance(view, DatasetView):
            for column in dataset.columns:
                aggregate = view.aggregates.get(column)
                if aggregate and aggregate.operation == "count":
                    continue
                source = f"{view.source}.{aggregate.column if aggregate else column}"
                if source in units:
                    units.setdefault(f"{name}.{column}", units[source])
    # calculate_metrics returns dependencies before consumers.
    output = {}
    for name in metrics:
        item = spec.metrics[name]
        if isinstance(item, AggregateMetric):
            unit = units.get(item.source) if item.operation != "count" else None
        else:
            left, right = output.get(item.source), output.get(item.other)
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
