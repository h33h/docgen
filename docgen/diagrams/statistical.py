"""Draw Cartesian, polar, distribution and matrix charts."""

import math

import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from docgen.config.resources import (
    BoxPlotFigure,
    GanttFigure,
    HeatmapFigure,
    HistogramFigure,
    LineFigure,
    MultiScatterFigure,
    MultiSeriesFigure,
    RadarFigure,
    ScatterFigure,
)

from .base import foreground, label, label_bars, palette
from .registry import DiagramRegistry


@DiagramRegistry.register("line")
def render_line(resource: LineFigure, axes) -> None:
    x = list(range(len(resource.values)))
    (line,) = axes.plot(x, resource.values)
    colors = resource.colors if not resource.options.monochrome else None
    axes.scatter(x, resource.values, color=colors or line.get_color(), zorder=3)
    if resource.options.error_bars is not None:
        axes.errorbar(
            x,
            resource.values,
            yerr=resource.options.error_bars,
            fmt="none",
            ecolor=foreground(resource.options),
            capsize=4,
            zorder=2.5,
        )
    has_band_label = False
    if isinstance(resource.options.bands, list):
        for band in resource.options.bands:
            band_color = "#888888" if resource.options.monochrome else (band.color or line.get_color())
            axes.fill_between(
                x,
                band.lower,
                band.upper,
                color=band_color,
                alpha=band.alpha,
                label=band.label,
                zorder=1.5,
            )
            if band.label:
                has_band_label = True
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
    if has_band_label:
        axes.legend(loc="best")


@DiagramRegistry.register("multi_line")
def render_multi_line(resource: MultiSeriesFigure, axes) -> None:
    x = list(range(len(resource.labels)))
    colors = palette(resource)
    markers = ("o", "s", "^", "D", "v", "P")
    linestyles = ("-", "--", "-.", ":")
    errors = resource.options.error_bars if isinstance(resource.options.error_bars, dict) else {}
    series_colors: dict[str, str] = {}
    for index, (name, values) in enumerate(resource.series.items()):
        color = colors[index % len(colors)] if colors else None
        linestyle = linestyles[index % len(linestyles)] if resource.options.monochrome else "-"
        marker = markers[index % len(markers)]
        (line,) = axes.plot(x, values, color=color, marker=marker, linestyle=linestyle, label=name, zorder=3)
        series_colors[name] = line.get_color()
        if name in errors:
            axes.errorbar(
                x,
                values,
                yerr=errors[name],
                fmt="none",
                ecolor=line.get_color(),
                capsize=3,
                zorder=2.5,
            )
        if resource.options.show_values:
            for pos, value in enumerate(values):
                axes.annotate(
                    label(value, resource.options),
                    (pos, value),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                )
    raw_bands = resource.options.bands
    band_items = (
        list(raw_bands.items())
        if isinstance(raw_bands, dict)
        else [(band.series, band) for band in raw_bands]
    )
    for series_key, band in band_items:
        fallback_color = series_colors.get(series_key) if series_key else None
        band_color = "#888888" if resource.options.monochrome else (band.color or fallback_color or "C0")
        axes.fill_between(
            x,
            band.lower,
            band.upper,
            color=band_color,
            alpha=band.alpha,
            label=band.label,
            zorder=1.5,
        )
    axes.set_xticks(x, resource.labels)
    if resource.options.legend != "off":
        axes.legend(loc=resource.options.legend)


@DiagramRegistry.register("scatter")
def render_scatter(resource: ScatterFigure, axes) -> None:
    axes.scatter(resource.x, resource.y)
    if resource.options.show_values:
        for x, y in zip(resource.x, resource.y):
            axes.annotate(
                label(y, resource.options), (x, y), xytext=(0, 6), textcoords="offset points", ha="center"
            )


@DiagramRegistry.register("multi_scatter")
def render_multi_scatter(resource: MultiScatterFigure, axes) -> None:
    colors = palette(resource)
    markers = ("o", "s", "^", "D", "v", "P")
    for index, (name, series) in enumerate(resource.series.items()):
        color = colors[index % len(colors)] if colors else None
        marker = markers[index % len(markers)]
        pts = axes.scatter(series.x, series.y, color=color, marker=marker, label=name, zorder=3)
        resolved_color = pts.get_facecolor()[0] if len(pts.get_facecolor()) else color
        if resource.trendline:
            xs = np.array(series.x, dtype=float)
            ys = np.array(series.y, dtype=float)
            x_mean = float(np.mean(xs))
            y_mean = float(np.mean(ys))
            dx = xs - x_mean
            dy = ys - y_mean
            scale = float(np.max(np.abs(dx))) or 1.0
            dx_scaled = dx / scale
            denom = float(np.dot(dx_scaled, dx_scaled))
            slope_scaled = float(np.dot(dx_scaled, dy)) / denom if denom > 0 else 0.0
            x_line = np.linspace(float(xs.min()), float(xs.max()), 50)
            y_line = y_mean + slope_scaled * ((x_line - x_mean) / scale)
            if resource.options.yscale == "log":
                mask = y_line > 0
                x_line = x_line[mask]
                y_line = y_line[mask]
            if len(x_line) >= 2:
                axes.plot(
                    x_line,
                    y_line,
                    color=resolved_color,
                    linestyle="--",
                    linewidth=1.5,
                    alpha=0.85,
                    zorder=2.5,
                )
        if resource.options.show_values:
            for x_val, y_val in zip(series.x, series.y):
                axes.annotate(
                    label(y_val, resource.options),
                    (x_val, y_val),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                )
    if resource.options.legend != "off":
        axes.legend(loc=resource.options.legend)


@DiagramRegistry.register("radar")
def render_radar(resource: RadarFigure, axes) -> None:
    labels = resource.labels
    count = len(labels)
    angles = np.linspace(0, 2 * math.pi, count, endpoint=False).tolist()
    closed_angles = [*angles, angles[0]]
    axes.set_theta_offset(math.pi / 2)
    axes.set_theta_direction(-1)
    axes.set_thetagrids(np.degrees(angles), labels)

    series_map = resource.resolved_series()
    colors = palette(resource)
    linestyles = ("-", "--", "-.", ":")
    for index, (name, values) in enumerate(series_map.items()):
        color = colors[index % len(colors)] if colors else None
        linestyle = linestyles[index % len(linestyles)] if resource.options.monochrome else "-"
        closed_vals = [*values, values[0]]
        (line,) = axes.plot(
            closed_angles,
            closed_vals,
            color=color,
            linestyle=linestyle,
            linewidth=2.0,
            marker="o",
            label=name,
            zorder=3,
        )
        axes.fill(
            closed_angles,
            closed_vals,
            color=line.get_color(),
            alpha=resource.options.fill_alpha,
            zorder=2,
        )
        if resource.options.show_values:
            for angle, val in zip(angles, values):
                axes.annotate(
                    label(val, resource.options),
                    (angle, val),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                    fontsize=max(7, (resource.options.font_size_pt or 10) - 2),
                )
    if len(series_map) > 1 and resource.options.legend != "off":
        axes.legend(loc=resource.options.legend, bbox_to_anchor=(1.15, 1.05))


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
