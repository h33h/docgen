"""Category series showing contributions, trends and cumulative shares."""

from itertools import accumulate

from matplotlib.ticker import PercentFormatter

from docgen.config.resources import AnalysisFigure

from .base import foreground, label, palette
from .registry import DiagramRegistry


def _colors(resource):
    colors = palette(resource) or ["C0", "C1"]
    return [colors[i % len(colors)] for i in range(len(resource.labels))]


def _annotate(axes, x, y, value, options):
    if options.show_values:
        axes.annotate(
            label(value, options),
            (x, y),
            xytext=(0, 5 if value >= 0 else -5),
            textcoords="offset points",
            ha="center",
            va="bottom" if value >= 0 else "top",
        )


@DiagramRegistry.register("area")
def area(resource: AnalysisFigure, axes):
    x = range(len(resource.labels))
    color = _colors(resource)[0]
    axes.fill_between(x, resource.values, 0, color=color, alpha=0.25)
    axes.plot(x, resource.values, color=color)
    axes.scatter(x, resource.values, c=_colors(resource) if resource.colors else color, zorder=3)
    axes.set_xticks(x, resource.labels)
    axes.margins(y=0.15)
    for i, value in enumerate(resource.values):
        _annotate(axes, i, value, value, resource.options)


@DiagramRegistry.register("waterfall")
def waterfall(resource: AnalysisFigure, axes):
    levels = list(accumulate(resource.values, initial=0))
    x = range(len(resource.labels))
    colors = palette(resource) or ["C0", "C1"]
    bars = _colors(resource) if resource.colors else [colors[0 if v >= 0 else -1] for v in resource.values]
    axes.bar(x, resource.values, bottom=levels[:-1], width=0.68, color=bars)
    axes.axhline(0, color=foreground(resource.options), alpha=0.65, linewidth=0.7)
    axes.set_xticks(x, resource.labels)
    axes.margins(y=0.15)
    for i, value in enumerate(resource.values):
        if i:
            axes.plot(
                [i - 0.66, i - 0.34],
                [levels[i]] * 2,
                color=foreground(resource.options),
                alpha=0.55,
                linestyle="--",
                linewidth=0.9,
            )
        _annotate(axes, i, levels[i + 1], value, resource.options)


@DiagramRegistry.register("pareto")
def pareto(resource: AnalysisFigure, axes):
    ordered = sorted(zip(resource.values, resource.labels, _colors(resource)), key=lambda row: -row[0])
    values, labels, colors = zip(*ordered)
    x = range(len(values))
    axes.bar(x, values, color=colors if resource.colors else "C0")
    axes.set_xticks(x, labels)
    axes.margins(y=0.15)
    for i, value in enumerate(values):
        _annotate(axes, i, value, value, resource.options)
    cumulative = list(accumulate(v / values[0] for v in values))
    secondary = axes.twinx()
    secondary.set_ylim(0, 105)
    secondary.yaxis.set_major_formatter(PercentFormatter())
    secondary.plot(
        x,
        [100 * value / cumulative[-1] for value in cumulative],
        color="black" if resource.options.monochrome else "C1",
        marker="o",
    )
