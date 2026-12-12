"""Render node graphs with edges clipped to the actual node geometry."""

import textwrap

from matplotlib import patches

from docgen.config.resources import StructureFigure

from .base import foreground, palette
from .layout import apply_layout
from .registry import DiagramRegistry
from .validation import adjust_overlaps


def _shape(node, color, edge):
    x, y = node["x"], node["y"]
    style = {"facecolor": color, "edgecolor": edge, "alpha": 0.8, "zorder": 2}
    if node["shape"] == "circle":
        return patches.Circle((x, y), node.get("size") or 0.10, **style)
    if node["shape"] == "diamond":
        w, h = (node.get("width") or 0.24) / 2, (node.get("height") or 0.19) / 2
        return patches.Polygon([(x - w, y), (x, y - h), (x + w, y), (x, y + h)], **style)
    width = node.get("width") or node.get("size") or 0.18
    height = node.get("height") or node.get("size") or 0.10
    return patches.Rectangle((x - width / 2, y - height / 2), width, height, **style)


@DiagramRegistry.register("structure")
def render_structure(resource: StructureFigure, axes) -> None:
    options = resource.options
    nodes = [node.model_dump() for node in resource.nodes]
    connections = [connection.model_dump(by_alias=True) for connection in resource.connections]
    nodes = apply_layout(nodes, connections, options)
    if options.adjust_overlaps:
        nodes = adjust_overlaps(nodes, options.overlap_iterations, options.minimum_padding)
    by_id = {node["id"]: node for node in nodes}
    shapes = {}
    colors = palette(resource)
    for index, node in enumerate(nodes):
        explicit = resource.nodes[index].model_fields_set
        color = node["color"]
        if colors and (options.monochrome or "color" not in explicit):
            color = colors[index % len(colors)]
        shape = _shape(node, color, foreground(options))
        shapes[node["id"]] = shape
        axes.add_patch(shape)
        size = node["font_size"] if "font_size" in explicit else options.font_size_pt or node["font_size"]
        axes.text(
            node["x"],
            node["y"],
            textwrap.fill(node["label"], width=16),
            ha="center",
            va="center",
            fontsize=size,
            zorder=3,
        )

    margin = options.bounds_margin
    bounds = axes.dataLim
    # Keep manual coordinates relative to the unit square. Fit automatic layouts
    # to their actual extent, including branches that extend beyond that square.
    if options.layout == "manual":
        axes.set_xlim(min(0, bounds.x0) - margin, max(1, bounds.x1) + margin)
        axes.set_ylim(min(0, bounds.y0) - margin, max(1, bounds.y1) + margin)
    else:
        axes.set_xlim(bounds.x0 - margin, bounds.x1 + margin)
        axes.set_ylim(bounds.y0 - margin, bounds.y1 + margin)
    axes.set_aspect("equal")
    axes.axis("off")

    for edge in connections:
        source, target = edge["from"], edge["to"]
        start, end = by_id[source], by_id[target]
        arrow = patches.FancyArrowPatch(
            (start["x"], start["y"]),
            (end["x"], end["y"]),
            patchA=shapes[source],
            patchB=shapes[target],
            arrowstyle="-|>",
            mutation_scale=14,
            linewidth=1.4,
            color=foreground(options),
            zorder=1,
        )
        axes.add_patch(arrow)
        if edge.get("label"):
            axes.text(
                (start["x"] + end["x"]) / 2,
                (start["y"] + end["y"]) / 2,
                edge["label"],
                ha="center",
                va="center",
                fontsize=options.font_size_pt or 8,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1},
                zorder=3,
            )
