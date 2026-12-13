"""Offline Matplotlib renderers for sequence and ER diagrams (parsed from Mermaid or JSON)."""

from __future__ import annotations

import math
import textwrap

from matplotlib import patches

from docgen.config.resources import ErFigure, SequenceFigure, SequenceMessage

from .base import foreground, palette
from .registry import DiagramRegistry

_CARDINALITY_LABELS = {
    "||": "1",
    "|o": "0..1",
    "o|": "0..1",
    "}|": "1..*",
    "|{": "1..*",
    "}o": "0..*",
    "o{": "0..*",
}


@DiagramRegistry.register("sequence")
def render_sequence(resource: SequenceFigure, axes) -> None:
    options = resource.options
    edge = foreground(options)
    colors = palette(resource)
    box_fill = "#e8e8e8" if options.monochrome else (colors[0] if colors else "#dcecf5")
    note_fill = "#f3f3f3" if options.monochrome else "#fff8d6"
    font_size = options.font_size_pt or 9

    n_participants = len(resource.participants)
    n_events = len(resource.events)
    x_positions = {p.id: float(i) * 2.2 for i, p in enumerate(resource.participants)}
    box_w = 1.65
    box_h = 0.62
    row_step = 0.95
    top_y = float(n_events + 1) * row_step
    bottom_y = 0.0

    # Participant boxes (top & bottom) and vertical lifelines
    for participant in resource.participants:
        cx = x_positions[participant.id]
        axes.plot(
            [cx, cx],
            [bottom_y + box_h / 2, top_y - box_h / 2],
            linestyle="--",
            linewidth=1.0,
            color=edge,
            alpha=0.65,
            zorder=1,
        )
        for cy in (top_y, bottom_y):
            if participant.kind == "actor":
                patch = patches.FancyBboxPatch(
                    (cx - box_w / 2, cy - box_h / 2),
                    box_w,
                    box_h,
                    boxstyle="round,pad=0.04,rounding_size=0.18",
                    facecolor=box_fill,
                    edgecolor=edge,
                    linewidth=1.2,
                    zorder=3,
                )
            else:
                patch = patches.Rectangle(
                    (cx - box_w / 2, cy - box_h / 2),
                    box_w,
                    box_h,
                    facecolor=box_fill,
                    edgecolor=edge,
                    linewidth=1.2,
                    zorder=3,
                )
            axes.add_patch(patch)
            axes.text(
                cx,
                cy,
                textwrap.fill(participant.label, width=16),
                ha="center",
                va="center",
                fontsize=font_size,
                fontweight="bold",
                color=edge,
                zorder=4,
            )

    min_x = -box_w * 0.75
    max_x = (n_participants - 1) * 2.2 + box_w * 0.75

    # Messages and notes in vertical chronological order
    for idx, event in enumerate(resource.events, start=1):
        y = top_y - idx * row_step
        if isinstance(event, SequenceMessage):
            sx = x_positions[event.from_id]
            tx = x_positions[event.to_id]
            linestyle = "--" if event.style == "dashed" else "-"
            if sx == tx:
                loop_w = 0.65
                loop_h = 0.36
                axes.plot(
                    [sx, sx + loop_w, sx + loop_w],
                    [y + loop_h / 2, y + loop_h / 2, y - loop_h / 2],
                    linestyle=linestyle,
                    linewidth=1.3,
                    color=edge,
                    zorder=3,
                )
                arrow = patches.FancyArrowPatch(
                    (sx + loop_w, y - loop_h / 2),
                    (sx, y - loop_h / 2),
                    arrowstyle="-|>",
                    mutation_scale=12,
                    linestyle=linestyle,
                    linewidth=1.3,
                    color=edge,
                    zorder=3,
                )
                axes.add_patch(arrow)
                max_x = max(max_x, sx + loop_w + 1.2)
                if event.text:
                    axes.text(
                        sx + loop_w + 0.1,
                        y,
                        textwrap.fill(event.text, width=22),
                        ha="left",
                        va="center",
                        fontsize=max(7, font_size - 1),
                        color=edge,
                        zorder=4,
                    )
            else:
                arrow = patches.FancyArrowPatch(
                    (sx, y),
                    (tx, y),
                    arrowstyle="-|>",
                    mutation_scale=13,
                    linestyle=linestyle,
                    linewidth=1.3,
                    color=edge,
                    zorder=3,
                )
                axes.add_patch(arrow)
                if event.text:
                    axes.text(
                        (sx + tx) / 2,
                        y + 0.12,
                        event.text,
                        ha="center",
                        va="bottom",
                        fontsize=max(7, font_size - 1),
                        color=edge,
                        bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                        zorder=4,
                    )
        else:
            p_coords = [x_positions[pid] for pid in event.participants]
            note_h = 0.52
            if event.position == "over":
                left_x = min(p_coords) - 0.72
                right_x = max(p_coords) + 0.72
            elif event.position == "left_of":
                right_x = p_coords[0] - 0.12
                left_x = right_x - 1.55
            else:
                left_x = p_coords[0] + 0.12
                right_x = left_x + 1.55
            min_x = min(min_x, left_x - 0.15)
            max_x = max(max_x, right_x + 0.15)
            note_box = patches.FancyBboxPatch(
                (left_x, y - note_h / 2),
                right_x - left_x,
                note_h,
                boxstyle="round,pad=0.02,rounding_size=0.06",
                facecolor=note_fill,
                edgecolor=edge,
                linewidth=1.0,
                zorder=3,
            )
            axes.add_patch(note_box)
            axes.text(
                (left_x + right_x) / 2,
                y,
                textwrap.fill(event.text, width=22),
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=edge,
                zorder=4,
            )

    axes.set_xlim(min_x, max_x)
    axes.set_ylim(bottom_y - box_h, top_y + box_h)
    axes.axis("off")


@DiagramRegistry.register("er")
def render_er(resource: ErFigure, axes) -> None:
    options = resource.options
    edge = foreground(options)
    colors = palette(resource)
    header_fill = "#d9d9d9" if options.monochrome else (colors[0] if colors else "#dcecf5")
    body_fill = "white"
    font_size = options.font_size_pt or 9

    n = len(resource.entities)
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)
    col_step = 3.4
    row_step = 2.6

    boxes: dict[str, tuple[float, float, float, float]] = {}
    patches_by_name: dict[str, patches.Rectangle] = {}

    for idx, entity in enumerate(resource.entities):
        col = idx % cols
        row = idx // cols
        cx = col * col_step
        cy = (rows - 1 - row) * row_step

        attr_lines = []
        for attr in entity.attributes:
            keys = f"[{'/'.join(attr.keys)}] " if attr.keys else ""
            attr_lines.append(f"{keys}{attr.name}: {attr.data_type}")
        max_chars = max([len(entity.name) + 2, *(len(line) for line in attr_lines)], default=10)
        box_w = min(2.75, max(1.65, max_chars * 0.095 + 0.35))
        header_h = 0.42
        line_h = 0.28
        body_h = max(0.32, len(attr_lines) * line_h + 0.16)
        total_h = header_h + body_h
        x0 = cx - box_w / 2
        y0 = cy - total_h / 2

        outer = patches.Rectangle(
            (x0, y0), box_w, total_h, facecolor=body_fill, edgecolor=edge, linewidth=1.3, zorder=2
        )
        header = patches.Rectangle(
            (x0, y0 + body_h), box_w, header_h, facecolor=header_fill, edgecolor=edge, linewidth=1.3, zorder=3
        )
        axes.add_patch(outer)
        axes.add_patch(header)
        patches_by_name[entity.name] = outer
        boxes[entity.name] = (cx, cy, box_w, total_h)

        axes.text(
            cx,
            y0 + body_h + header_h / 2,
            entity.name,
            ha="center",
            va="center",
            fontsize=font_size,
            fontweight="bold",
            color=edge,
            zorder=4,
        )
        for line_idx, line in enumerate(attr_lines):
            ly = y0 + body_h - 0.14 - (line_idx + 0.5) * line_h
            axes.text(
                x0 + 0.10,
                ly,
                line,
                ha="left",
                va="center",
                fontsize=max(7, font_size - 1.5),
                color=edge,
                zorder=4,
            )

    for rel in resource.relations:
        lx, ly, lw, lh = boxes[rel.left]
        rx, ry, _, _ = boxes[rel.right]
        linestyle = "--" if rel.style == "dashed" else "-"
        l_text = _CARDINALITY_LABELS[rel.left_cardinality]
        r_text = _CARDINALITY_LABELS[rel.right_cardinality]
        if rel.left == rel.right:
            x_edge = lx + lw / 2
            loop_w = 0.45
            loop_h = lh * 0.35
            axes.plot(
                [x_edge, x_edge + loop_w, x_edge + loop_w, x_edge],
                [ly + loop_h, ly + loop_h, ly - loop_h, ly - loop_h],
                linestyle=linestyle,
                linewidth=1.3,
                color=edge,
                zorder=1,
            )
            if rel.label:
                axes.text(
                    x_edge + loop_w + 0.08,
                    ly,
                    f"{rel.label} ({l_text}:{r_text})",
                    ha="left",
                    va="center",
                    fontsize=max(7, font_size - 1),
                    color=edge,
                    zorder=5,
                )
            continue
        connector = patches.FancyArrowPatch(
            (lx, ly),
            (rx, ry),
            patchA=patches_by_name[rel.left],
            patchB=patches_by_name[rel.right],
            arrowstyle="-",
            linestyle=linestyle,
            linewidth=1.3,
            color=edge,
            zorder=1,
        )
        axes.add_patch(connector)

        # Cardinality labels near endpoints
        dx, dy = rx - lx, ry - ly
        dist = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dist * 0.14, dx / dist * 0.14
        axes.text(
            lx + dx * 0.24 + nx,
            ly + dy * 0.24 + ny,
            l_text,
            ha="center",
            va="center",
            fontsize=max(7, font_size - 1.5),
            color=edge,
            bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.8},
            zorder=5,
        )
        axes.text(
            lx + dx * 0.76 + nx,
            ly + dy * 0.76 + ny,
            r_text,
            ha="center",
            va="center",
            fontsize=max(7, font_size - 1.5),
            color=edge,
            bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.8},
            zorder=5,
        )
        if rel.label:
            axes.text(
                (lx + rx) / 2,
                (ly + ry) / 2,
                rel.label,
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                zorder=5,
            )

    xs = [cx - w / 2 for cx, _, w, _ in boxes.values()] + [cx + w / 2 for cx, _, w, _ in boxes.values()]
    ys = [cy - h / 2 for _, cy, _, h in boxes.values()] + [cy + h / 2 for _, cy, _, h in boxes.values()]
    axes.set_xlim(min(xs) - 0.5, max(xs) + 0.5)
    axes.set_ylim(min(ys) - 0.5, max(ys) + 0.5)
    axes.axis("off")
