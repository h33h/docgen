"""Draw Cartesian, distribution and matrix charts."""

from matplotlib.colors import LinearSegmentedColormap

from docgen.config.resources import (
    BoxPlotFigure,
    GanttFigure,
    HeatmapFigure,
    HistogramFigure,
    LineFigure,
    ScatterFigure,
)

from .base import foreground, label, label_bars, palette
from .registry import DiagramRegistry


@DiagramRegistry.register("line")
def render_line(resource: LineFigure, axes) -> None:
    x = range(len(resource.values))
    (line,) = axes.plot(x, resource.values)
    colors = resource.colors if not resource.options.monochrome else None
    axes.scatter(x, resource.values, color=colors or line.get_color(), zorder=3)
    axes.set_xticks(x, resource.labels)
    if resource.options.show_values:
        for index, value in enumerate(resource.values):
            axes.annotate(
                label(value, resource.options),
                (index, value),
                xytext=(0, 6),
                textcoords="offset points",
                ha="center",
            )


@DiagramRegistry.register("scatter")
def render_scatter(resource: ScatterFigure, axes) -> None:
    axes.scatter(resource.x, resource.y)
    if resource.options.show_values:
        for x, y in zip(resource.x, resource.y):
            axes.annotate(
                label(y, resource.options), (x, y), xytext=(0, 6), textcoords="offset points", ha="center"
            )


@DiagramRegistry.register("histogram")
def render_histogram(resource: HistogramFigure, axes) -> None:
    _, _, bars = axes.hist(resource.values, bins=resource.bins, rwidth=0.94)
    label_bars(axes, bars, resource.options)


@DiagramRegistry.register("boxplot")
def render_boxplot(resource: BoxPlotFigure, axes) -> None:
    boxes = axes.boxplot(
        list(resource.series.values()), patch_artist=True, medianprops={"color": foreground(resource.options)}
    )
    colors = palette(resource) or ["C0"]
    for index, box in enumerate(boxes["boxes"]):
        box.set_facecolor(colors[index % len(colors)])
        box.set_alpha(0.65)
    axes.set_xticks(range(1, len(resource.series) + 1), list(resource.series))
    if resource.options.show_values:
        for index, median in enumerate(boxes["medians"], 1):
            value = median.get_ydata()[0]
            axes.annotate(
                label(value, resource.options),
                (index, value),
                xytext=(0, 5),
                textcoords="offset points",
                ha="center",
            )


@DiagramRegistry.register("heatmap")
def render_heatmap(resource: HeatmapFigure, axes) -> None:
    colors = resource.options.palette
    cmap = "viridis"
    if resource.options.monochrome:
        cmap = "Greys"
    elif colors:
        cmap = LinearSegmentedColormap.from_list("dataset", colors if len(colors) > 1 else ["white", *colors])
    image = axes.imshow(resource.values, cmap=cmap, aspect="auto")
    axes.set_xticks(range(len(resource.columns)), resource.columns)
    axes.set_yticks(range(len(resource.rows)), resource.rows)
    if resource.options.show_values:
        for row_index, row in enumerate(resource.values):
            for column_index, value in enumerate(row):
                r, g, b, _ = image.to_rgba(value)
                color = "black" if 0.299 * r + 0.587 * g + 0.114 * b > 0.5 else "white"
                axes.text(
                    column_index,
                    row_index,
                    label(value, resource.options),
                    ha="center",
                    va="center",
                    color=color,
                )
    axes.figure.colorbar(image, ax=axes)


@DiagramRegistry.register("gantt")
def render_gantt(resource: GanttFigure, axes) -> None:
    positions = range(len(resource.labels))
    bars = axes.barh(positions, resource.durations, left=resource.starts, color=palette(resource))
    axes.set_yticks(positions, resource.labels)
    axes.invert_yaxis()
    label_bars(axes, bars, resource.options, center=True)
