"""Composition charts with stable normalization for extreme magnitudes."""

from docgen.config.resources import PieFigure

from .base import palette
from .registry import DiagramRegistry


@DiagramRegistry.register("pie")
@DiagramRegistry.register("donut")
def render_pie(resource: PieFigure, axes) -> None:
    def percentage(value: float) -> str:
        if not resource.options.show_percentages or value < resource.options.minimum_label_percent:
            return ""
        return f"{value:.1f}%"

    maximum = max(resource.values)
    axes.pie(
        [value / maximum for value in resource.values],
        labels=resource.labels,
        colors=palette(resource),
        autopct=percentage,
        startangle=resource.options.start_angle,
        pctdistance=0.77 if resource.type == "donut" else 0.6,
        wedgeprops={"width": 0.48} if resource.type == "donut" else None,
    )
    axes.axis("equal")
