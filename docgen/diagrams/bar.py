"""Comparison charts using numeric positions so repeated labels stay visible."""

import numpy as np

from docgen.config.resources import BarFigure, HorizontalBarFigure, MultiSeriesFigure

from .base import label_bars, palette
from .registry import DiagramRegistry


@DiagramRegistry.register("bar")
@DiagramRegistry.register("horizontal_bar")
def render_bar(resource: BarFigure | HorizontalBarFigure, axes) -> None:
    positions = range(len(resource.labels))
    if resource.type == "bar":
        bars = axes.bar(positions, resource.values, color=palette(resource))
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
            bars = axes.bar(positions + offset, values, width=width, color=color, label=name)
        label_bars(axes, bars, resource.options, center=stacked)
    axes.set_xticks(positions, resource.labels)
    if resource.options.legend != "off":
        axes.legend(loc=resource.options.legend)
