"""Comparison and combo charts using numeric positions so repeated labels stay visible."""

import numpy as np

from docgen.config.resources import BarFigure, ComboFigure, HorizontalBarFigure, MultiSeriesFigure

from .base import foreground, label, label_bars, palette
from .registry import DiagramRegistry


@DiagramRegistry.register("bar")
@DiagramRegistry.register("horizontal_bar")
def render_bar(resource: BarFigure | HorizontalBarFigure, axes) -> None:
    positions = range(len(resource.labels))
    if resource.type == "bar":
        kwargs = {}
        if resource.options.error_bars is not None:
            kwargs.update(yerr=resource.options.error_bars, capsize=4, ecolor=foreground(resource.options))
        bars = axes.bar(positions, resource.values, color=palette(resource), **kwargs)
        axes.set_xticks(positions, resource.labels)
    else:
        bars = axes.barh(positions, resource.values, color=palette(resource))
        axes.set_yticks(positions, resource.labels)
    label_bars(axes, bars, resource.options)


@DiagramRegistry.register("grouped_bar")
@DiagramRegistry.register("stacked_bar")
def render_multi_bar(resource: MultiSeriesFigure, axes) -> None:
    positions = np.arange(len(resource.labels))
    positive = np.zeros(len(positions))
    negative = np.zeros(len(positions))
    colors = palette(resource)
    count = len(resource.series)
    width = 0.8 / count
    stacked = resource.type == "stacked_bar"
    errors = resource.options.error_bars if isinstance(resource.options.error_bars, dict) else {}
    for index, (name, values) in enumerate(resource.series.items()):
        color = colors[index % len(colors)] if colors else None
        if stacked:
            heights = np.array(values)
            bottom = np.where(heights >= 0, positive, negative)
            bars = axes.bar(positions, heights, bottom=bottom, color=color, label=name)
            positive += np.maximum(heights, 0)
            negative += np.minimum(heights, 0)
        else:
            offset = (index - (count - 1) / 2) * width
            kwargs = {}
            if name in errors:
                kwargs.update(yerr=errors[name], capsize=3, ecolor=foreground(resource.options))
            bars = axes.bar(positions + offset, values, width=width, color=color, label=name, **kwargs)
        label_bars(axes, bars, resource.options, center=stacked)
    axes.set_xticks(positions, resource.labels)
    if resource.options.legend != "off":
        axes.legend(loc=resource.options.legend)


@DiagramRegistry.register("combo")
def render_combo(resource: ComboFigure, axes) -> None:
    positions = np.arange(len(resource.labels))
    bar_map = resource.bar_series()
    line_map = resource.line_series()
    colors = palette(resource)
    bar_count = len(bar_map)
    width = 0.72 / bar_count
    markers = ("o", "s", "^", "D", "v")
    linestyles = ("-", "--", "-.", ":")

    for index, (name, values) in enumerate(bar_map.items()):
        color = colors[index % len(colors)] if colors else None
        offset = (index - (bar_count - 1) / 2) * width
        bars = axes.bar(positions + offset, values, width=width, color=color, label=name, zorder=2)
        label_bars(axes, bars, resource.options)

    options = resource.options
    use_secondary = bool(
        options.secondary_axis or options.secondary_ylabel is not None or options.secondary_ylim is not None
    )
    line_ax = axes.twinx() if use_secondary else axes
    if use_secondary:
        line_ax.spines["top"].set_visible(False)
        line_ax.spines["right"].set_visible(True)
        if options.secondary_ylabel:
            line_ax.set_ylabel(options.secondary_ylabel)
        if options.secondary_ylim:
            line_ax.set_ylim(*options.secondary_ylim)

    mono_lines = ("#111111", "#3a3a3a", "#555555", "#222222")
    for l_idx, (name, values) in enumerate(line_map.items()):
        color_idx = bar_count + l_idx
        color = (
            mono_lines[l_idx % len(mono_lines)]
            if options.monochrome
            else (colors[color_idx % len(colors)] if colors else f"C{color_idx}")
        )
        linestyle = linestyles[l_idx % len(linestyles)] if options.monochrome else "-"
        (line_artist,) = line_ax.plot(
            positions,
            values,
            color=color,
            marker=markers[l_idx % len(markers)],
            linestyle=linestyle,
            linewidth=2.0,
            label=name,
            zorder=4,
        )
        if options.show_values:
            for x_pos, val in enumerate(values):
                line_ax.annotate(
                    label(val, options),
                    (x_pos, val),
                    xytext=(0, 6),
                    textcoords="offset points",
                    ha="center",
                    color=line_artist.get_color(),
                )

    axes.set_xticks(positions, resource.labels)
    if options.legend != "off":
        h1, l1 = axes.get_legend_handles_labels()
        if use_secondary:
            h2, l2 = line_ax.get_legend_handles_labels()
            line_ax.legend(h1 + h2, l1 + l2, loc=options.legend)
        else:
            axes.legend(h1, l1, loc=options.legend)
