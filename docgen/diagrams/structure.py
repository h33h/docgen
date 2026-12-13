"""Render node graphs with subgraphs, shapes, and edges clipped to actual node geometry."""

from __future__ import annotations

import textwrap

from matplotlib import patches

from docgen.config.resources import StructureFigure

from .base import foreground, palette
from .layout import apply_layout
from .registry import DiagramRegistry
from .validation import adjust_overlaps


def _node_extents(node: dict) -> tuple[float, float]:
    shape = node["shape"]
    if shape == "circle":
        r = node.get("size") or 0.10
        return 2 * r, 2 * r
    if shape == "diamond":
        return node.get("width") or 0.24, node.get("height") or 0.19
    if shape == "cylinder":
        return node.get("width") or node.get("size") or 0.19, node.get("height") or node.get("size") or 0.14
    if shape == "stadium":
        return node.get("width") or node.get("size") or 0.21, node.get("height") or node.get("size") or 0.10
    return node.get("width") or node.get("size") or 0.18, node.get("height") or node.get("size") or 0.10


def _draw_shape(axes, node: dict, color: str, edge: str):
    x, y = node["x"], node["y"]
    w, h = _node_extents(node)
    style = {"facecolor": color, "edgecolor": edge, "alpha": 0.85, "zorder": 2}
    kind = node["shape"]
    if kind == "circle":
        patch = patches.Circle((x, y), w / 2, **style)
        axes.add_patch(patch)
        return patch
    if kind == "diamond":
        patch = patches.Polygon([(x - w / 2, y), (x, y - h / 2), (x + w / 2, y), (x, y + h / 2)], **style)
        axes.add_patch(patch)
        return patch
    if kind == "stadium":
        patch = patches.FancyBboxPatch(
            (x - w / 2, y - h / 2),
            w,
            h,
            boxstyle=f"round,pad=0,rounding_size={h * 0.48}",
            **style,
        )
        axes.add_patch(patch)
        return patch
    if kind == "cylinder":
        cap_h = h * 0.26
        body_h = h - cap_h
        bottom = patches.Ellipse((x, y - body_h / 2), w, cap_h, facecolor=color, edgecolor=edge, alpha=0.85, zorder=2)
        body = patches.Rectangle((x - w / 2, y - body_h / 2), w, body_h, facecolor=color, edgecolor="none", alpha=0.85, zorder=2)
        axes.add_patch(bottom)
        axes.add_patch(body)
        axes.plot([x - w / 2, x - w / 2], [y - body_h / 2, y + body_h / 2], color=edge, linewidth=1.0, zorder=2.5)
        axes.plot([x + w / 2, x + w / 2], [y - body_h / 2, y + body_h / 2], color=edge, linewidth=1.0, zorder=2.5)
        top = patches.Ellipse((x, y + body_h / 2), w, cap_h, facecolor=color, edgecolor=edge, alpha=0.95, zorder=2.6)
        axes.add_patch(top)
        return body
    patch = patches.Rectangle((x - w / 2, y - h / 2), w, h, **style)
    axes.add_patch(patch)
    return patch


def _subgraph_bounds(group_id: str, groups_by_id: dict, children_by_parent: dict, by_id: dict, depth: int):
    group = groups_by_id[group_id]
    xs: list[float] = []
    ys: list[float] = []
    for nid in group.nodes:
        node = by_id[nid]
        w, h = _node_extents(node)
        xs.extend([node["x"] - w / 2, node["x"] + w / 2])
        ys.extend([node["y"] - h / 2, node["y"] + h / 2])
    for child_id in children_by_parent.get(group_id, ()):
        child_box = _subgraph_bounds(child_id, groups_by_id, children_by_parent, by_id, depth + 1)
        if child_box is not None:
            cx0, cy0, cx1, cy1 = child_box
            xs.extend([cx0, cx1])
            ys.extend([cy0, cy1])
    if not xs or not ys:
        return None
    pad = 0.055 + 0.02 * max(0, 2 - depth)
    header_pad = 0.075
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad + header_pad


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
    edge_color = foreground(options)

    extra_x: list[float] = []
    extra_y: list[float] = []
    if resource.subgraphs:
        groups_by_id = {g.id: g for g in resource.subgraphs}
        children_by_parent: dict[str | None, list[str]] = {}
        for g in resource.subgraphs:
            children_by_parent.setdefault(g.parent, []).append(g.id)

        def depth_of(gid: str) -> int:
            d = 0
            cur = groups_by_id[gid].parent
            while cur is not None:
                d += 1
                cur = groups_by_id[cur].parent
            return d

        ordered_groups = sorted(resource.subgraphs, key=lambda g: depth_of(g.id))
        sg_fill = "#f3f4f6" if options.monochrome else "#eef5fa"
        for group in ordered_groups:
            d = depth_of(group.id)
            bbox = _subgraph_bounds(group.id, groups_by_id, children_by_parent, by_id, d)
            if bbox is None:
                continue
            x0, y0, x1, y1 = bbox
            extra_x.extend([x0, x1])
            extra_y.extend([y0, y1])
            rect = patches.FancyBboxPatch(
                (x0, y0),
                x1 - x0,
                y1 - y0,
                boxstyle="round,pad=0.01,rounding_size=0.03",
                facecolor=sg_fill,
                edgecolor=edge_color,
                linestyle="--",
                linewidth=1.0,
                alpha=0.55,
                zorder=0.2 + d * 0.1,
            )
            axes.add_patch(rect)
            axes.text(
                (x0 + x1) / 2,
                y1 - 0.032,
                group.label,
                ha="center",
                va="top",
                fontsize=max(7, (options.font_size_pt or 9) - 0.5),
                fontweight="bold",
                color=edge_color,
                zorder=0.8 + d * 0.1,
            )

    for index, node in enumerate(nodes):
        explicit = resource.nodes[index].model_fields_set
        color = node["color"]
        if colors and (options.monochrome or "color" not in explicit):
            color = colors[index % len(colors)]
        shapes[node["id"]] = _draw_shape(axes, node, color, edge_color)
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
    min_x = min([bounds.x0, *extra_x])
    max_x = max([bounds.x1, *extra_x])
    min_y = min([bounds.y0, *extra_y])
    max_y = max([bounds.y1, *extra_y])
    # Keep manual coordinates relative to the unit square. Fit automatic layouts
    # to their actual extent, including branches and subgraphs that extend beyond it.
    if options.layout == "manual":
        axes.set_xlim(min(0, min_x) - margin, max(1, max_x) + margin)
        axes.set_ylim(min(0, min_y) - margin, max(1, max_y) + margin)
    else:
        axes.set_xlim(min_x - margin, max_x + margin)
        axes.set_ylim(min_y - margin, max_y + margin)
    axes.set_aspect("equal")
    axes.axis("off")

    for edge in connections:
        source, target = edge["from"], edge["to"]
        start, end = by_id[source], by_id[target]
        edge_style = edge.get("style", "solid")
        linestyle = "--" if edge_style == "dashed" else "-"
        linewidth = 2.6 if edge_style == "thick" else 1.4
        arrow = patches.FancyArrowPatch(
            (start["x"], start["y"]),
            (end["x"], end["y"]),
            patchA=shapes[source],
            patchB=shapes[target],
            arrowstyle="-|>",
            mutation_scale=15 if edge_style == "thick" else 14,
            linestyle=linestyle,
            linewidth=linewidth,
            color=edge_color,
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
