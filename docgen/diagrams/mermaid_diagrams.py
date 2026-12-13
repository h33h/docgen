"""Offline Matplotlib renderers for sequence, ER, class, and state diagrams (Mermaid or JSON)."""

from __future__ import annotations

import math
import textwrap

from matplotlib import patches
from matplotlib.colors import to_rgb

from docgen.config.resources import (
    ClassFigure,
    ClassMember,
    ErFigure,
    SequenceActivation,
    SequenceBlock,
    SequenceEvent,
    SequenceFigure,
    SequenceMessage,
    SequenceNote,
    StateFigure,
)

from .base import foreground, palette
from .registry import DiagramRegistry


def _contrast_color(facecolor: str, preferred: str) -> str:
    try:
        r, g, b = to_rgb(facecolor)
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if luminance < 0.45:
            return "#ffffff"
        pr, pg, pb = to_rgb(preferred)
        pref_lum = 0.2126 * pr + 0.7152 * pg + 0.0722 * pb
        return preferred if abs(luminance - pref_lum) >= 0.35 else "#111111"
    except ValueError:
        return preferred


_CARDINALITY_LABELS = {
    "||": "1",
    "|o": "0..1",
    "o|": "0..1",
    "}|": "1..*",
    "|{": "1..*",
    "}o": "0..*",
    "o{": "0..*",
}


def _box_exit_t(w: float, h: float, dx: float, dy: float) -> float:
    tx = (w / 2) / abs(dx) if abs(dx) > 1e-9 else float("inf")
    ty = (h / 2) / abs(dy) if abs(dy) > 1e-9 else float("inf")
    return min(tx, ty, 0.45)


@DiagramRegistry.register("sequence")
def render_sequence(resource: SequenceFigure, axes) -> None:
    options = resource.options
    edge = foreground(options)
    colors = palette(resource)
    box_fill = "#e8e8e8" if options.monochrome else (colors[0] if colors else "#dcecf5")
    box_text = _contrast_color(box_fill, edge)
    note_fill = "#f3f3f3" if options.monochrome else "#fff8d6"
    note_text = _contrast_color(note_fill, edge)
    act_fill = "#d0d0d0" if options.monochrome else (colors[1] if colors and len(colors) > 1 else "#b8d8eb")
    block_fill = "#f7f7f7" if options.monochrome else "#f4f8fb"
    badge_fill = "#d9d9d9" if options.monochrome else "#dcecf5"
    font_size = options.font_size_pt or 9

    n_participants = len(resource.participants)
    x_positions = {p.id: float(i) * 2.2 for i, p in enumerate(resource.participants)}

    # Flatten visual timeline while recording block frames and activation spans.
    visual_rows: list[tuple[str, object]] = []
    block_frames: list[dict] = []

    def flatten(events: list[SequenceEvent], depth: int = 0) -> None:
        for ev in events:
            if isinstance(ev, SequenceBlock):
                start_row = len(visual_rows)
                visual_rows.append(("block_header", (ev.operator, ev.label, depth)))
                flatten(ev.events, depth + 1)
                dividers: list[tuple[int, str]] = []
                for branch in ev.branches:
                    div_row = len(visual_rows)
                    dividers.append((div_row, branch.label))
                    visual_rows.append(("block_else", (branch.label, depth)))
                    flatten(branch.events, depth + 1)
                end_row = len(visual_rows) - 1
                block_frames.append(
                    {
                        "operator": ev.operator,
                        "label": ev.label,
                        "start": start_row,
                        "end": end_row,
                        "dividers": dividers,
                        "depth": depth,
                    }
                )
            elif isinstance(ev, SequenceActivation):
                visual_rows.append(("activation", ev))
            else:
                visual_rows.append(("item", ev))

    flatten(resource.events)

    # Assign vertical Y coordinates (only non-activation rows consume a full row step).
    row_step = 0.92
    y_cursor = 0.0
    row_ys: list[float] = []
    for kind, _ in visual_rows:
        if kind == "activation":
            row_ys.append(y_cursor)
        elif kind in ("block_header", "block_else"):
            y_cursor += row_step * 0.62
            row_ys.append(y_cursor)
        else:
            y_cursor += row_step
            row_ys.append(y_cursor)

    total_h = y_cursor + row_step * 0.95
    box_w = 1.65
    box_h = 0.62
    top_y = total_h
    bottom_y = 0.0

    def row_y(idx: int) -> float:
        return top_y - row_ys[idx]

    # Collect activation intervals (participant, start_y, end_y, nesting_depth).
    active_stacks: dict[str, list[tuple[float, int]]] = {p.id: [] for p in resource.participants}
    activation_spans: list[tuple[str, float, float, int]] = []
    block_entry_stacks: list[dict[str, list[tuple[float, int]]]] = []
    last_y = top_y - box_h / 2 - 0.1
    for idx, (kind, payload) in enumerate(visual_rows):
        cy = row_y(idx)
        if kind == "block_start":
            block_entry_stacks.append({pid: list(stk) for pid, stk in active_stacks.items()})
        elif kind == "block_else":
            if block_entry_stacks:
                entry = block_entry_stacks[-1]
                for pid, stk in active_stacks.items():
                    base_len = len(entry[pid])
                    while len(stk) > base_len:
                        start_y, lvl = stk.pop()
                        activation_spans.append((pid, start_y, max(cy, bottom_y + box_h / 2), lvl))
                    # Re-open any pre-block activation that the previous branch closed, starting at the else divider.
                    if len(stk) < base_len:
                        for _, lvl in entry[pid][len(stk) :]:
                            stk.append((cy, lvl))
            last_y = cy
        elif kind == "block_end":
            if block_entry_stacks:
                block_entry_stacks.pop()
            last_y = cy
        elif kind == "activation":
            act: SequenceActivation = payload  # type: ignore[assignment]
            if act.active:
                active_stacks[act.participant].append((last_y, len(active_stacks[act.participant])))
            elif active_stacks[act.participant]:
                start_y, lvl = active_stacks[act.participant].pop()
                activation_spans.append((act.participant, start_y, max(cy, bottom_y + box_h / 2), lvl))
        elif kind == "item" and isinstance(payload, SequenceMessage):
            if payload.activate_target:
                active_stacks[payload.to_id].append((cy, len(active_stacks[payload.to_id])))
            if payload.deactivate_source and active_stacks[payload.from_id]:
                start_y, lvl = active_stacks[payload.from_id].pop()
                activation_spans.append((payload.from_id, start_y, cy, lvl))
            last_y = cy
        elif kind == "item":
            last_y = cy
    for pid, stack in active_stacks.items():
        while stack:
            start_y, lvl = stack.pop()
            activation_spans.append((pid, start_y, bottom_y + box_h / 2 + 0.15, lvl))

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
                color=box_text,
                zorder=4,
            )

    min_x = -box_w * 0.75
    max_x = (n_participants - 1) * 2.2 + box_w * 0.75

    # Draw alt/opt/loop frames (outermost first)
    for frame in sorted(block_frames, key=lambda f: f["depth"]):
        inset = frame["depth"] * 0.14
        fx0 = -box_w * 0.52 + inset
        fx1 = (n_participants - 1) * 2.2 + box_w * 0.52 - inset
        fy_top = row_y(frame["start"]) + 0.24
        fy_bot = row_y(frame["end"]) - 0.36
        rect = patches.Rectangle(
            (fx0, fy_bot),
            fx1 - fx0,
            fy_top - fy_bot,
            facecolor=block_fill,
            edgecolor=edge,
            linewidth=1.0,
            alpha=0.45,
            zorder=1.2 + frame["depth"] * 0.05,
        )
        axes.add_patch(rect)
        badge_w = 0.68
        badge_h = 0.30
        badge = patches.Rectangle(
            (fx0, fy_top - badge_h),
            badge_w,
            badge_h,
            facecolor=badge_fill,
            edgecolor=edge,
            linewidth=0.9,
            zorder=2.0 + frame["depth"] * 0.05,
        )
        axes.add_patch(badge)
        axes.text(
            fx0 + badge_w / 2,
            fy_top - badge_h / 2,
            frame["operator"],
            ha="center",
            va="center",
            fontsize=max(7, font_size - 1.5),
            fontweight="bold",
            color=_contrast_color(badge_fill, edge),
            zorder=2.2 + frame["depth"] * 0.05,
        )
        if frame["label"]:
            axes.text(
                fx0 + badge_w + 0.10,
                fy_top - badge_h / 2,
                f"[{frame['label']}]",
                ha="left",
                va="center",
                fontsize=max(7, font_size - 1.5),
                color=edge,
                zorder=2.2 + frame["depth"] * 0.05,
            )
        for div_row, div_label in frame["dividers"]:
            dy = row_y(div_row) + 0.12
            axes.plot([fx0, fx1], [dy, dy], linestyle="--", linewidth=0.9, color=edge, zorder=2.0)
            if div_label:
                axes.text(
                    fx0 + 0.14,
                    dy - 0.08,
                    f"[{div_label}]",
                    ha="left",
                    va="top",
                    fontsize=max(7, font_size - 1.5),
                    style="italic",
                    color=edge,
                    zorder=2.2,
                )

    # Draw activation bars along lifelines
    act_w = 0.15
    for pid, start_y, end_y, lvl in activation_spans:
        cx = x_positions[pid] + lvl * 0.06
        y_hi, y_lo = max(start_y, end_y), min(start_y, end_y)
        height = max(0.24, y_hi - y_lo)
        bar = patches.Rectangle(
            (cx - act_w / 2, y_hi - height),
            act_w,
            height,
            facecolor=act_fill,
            edgecolor=edge,
            linewidth=0.9,
            zorder=2.4 + lvl * 0.05,
        )
        axes.add_patch(bar)

    # Draw messages and notes
    for idx, (kind, payload) in enumerate(visual_rows):
        if kind != "item":
            continue
        y = row_y(idx)
        if isinstance(payload, SequenceMessage):
            sx = x_positions[payload.from_id]
            tx = x_positions[payload.to_id]
            linestyle = "--" if payload.style == "dashed" else "-"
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
                if payload.text:
                    axes.text(
                        sx + loop_w + 0.1,
                        y,
                        textwrap.fill(payload.text, width=22),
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
                if payload.text:
                    axes.text(
                        (sx + tx) / 2,
                        y + 0.12,
                        textwrap.fill(payload.text, width=24),
                        ha="center",
                        va="bottom",
                        fontsize=max(7, font_size - 1),
                        color=edge,
                        bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                        zorder=4,
                    )
        elif isinstance(payload, SequenceNote):
            p_coords = [x_positions[pid] for pid in payload.participants]
            note_h = 0.52
            if payload.position == "over":
                left_x = min(p_coords) - 0.72
                right_x = max(p_coords) + 0.72
            elif payload.position == "left_of":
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
                textwrap.fill(payload.text, width=22),
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=note_text,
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
    header_text = _contrast_color(header_fill, edge)
    body_fill = "white"
    body_text = _contrast_color(body_fill, edge)
    font_size = options.font_size_pt or 9

    n = len(resource.entities)
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)

    header_h = 0.42
    line_h = 0.28
    prepared = []
    for entity in resource.entities:
        attr_lines = []
        for attr in entity.attributes:
            keys = f"[{'/'.join(attr.keys)}] " if attr.keys else ""
            attr_lines.append(f"{keys}{attr.name}: {attr.data_type}")
        max_chars = max([len(entity.name) + 2, *(len(line) for line in attr_lines)], default=10)
        box_w = min(2.75, max(1.65, max_chars * 0.095 + 0.35))
        body_h = max(0.32, len(attr_lines) * line_h + 0.16)
        total_h = header_h + body_h
        prepared.append((entity, attr_lines, box_w, body_h, total_h))

    max_box_w = max((item[2] for item in prepared), default=1.65)
    col_step = max(3.6, max_box_w + 1.4)
    row_heights = [
        max(prepared[r * cols + c][4] for c in range(cols) if r * cols + c < n)
        for r in range(rows)
    ]
    row_gap = 1.15
    row_centers: list[float] = []
    cursor_y = 0.0
    for r in range(rows - 1, -1, -1):
        row_centers.insert(0, cursor_y + row_heights[r] / 2)
        cursor_y += row_heights[r] + row_gap

    boxes: dict[str, tuple[float, float, float, float]] = {}
    patches_by_name: dict[str, patches.Rectangle] = {}

    for idx, (entity, attr_lines, box_w, body_h, total_h) in enumerate(prepared):
        col = idx % cols
        row = idx // cols
        cx = col * col_step
        cy = row_centers[row]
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
            color=header_text,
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
                color=body_text,
                zorder=4,
            )

    extra_x: list[float] = []

    for rel in resource.relations:
        lx, ly, lw, lh = boxes[rel.left]
        rx, ry, rw, rh = boxes[rel.right]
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
            extra_x.append(x_edge + loop_w + 0.25)
            if rel.label:
                tag = f"{rel.label} ({l_text}:{r_text})"
                axes.text(
                    x_edge + loop_w + 0.08,
                    ly,
                    tag,
                    ha="left",
                    va="center",
                    fontsize=max(7, font_size - 1),
                    color=edge,
                    zorder=5,
                )
                extra_x.append(x_edge + loop_w + 0.15 + len(tag) * 0.075)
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

        dx, dy = rx - lx, ry - ly
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        nx, ny = -uy * 0.16, ux * 0.16
        t_left = _box_exit_t(lw, lh, dx, dy)
        t_right = _box_exit_t(rw, rh, dx, dy)
        gap_dist = max(0.0, dist * (1.0 - t_left - t_right))
        pad = min(0.24, gap_dist * 0.22)
        p_left_x = lx + dx * t_left + ux * pad + nx
        p_left_y = ly + dy * t_left + uy * pad + ny
        p_right_x = rx - dx * t_right - ux * pad + nx
        p_right_y = ry - dy * t_right - uy * pad + ny
        axes.text(
            p_left_x,
            p_left_y,
            l_text,
            ha="center",
            va="center",
            fontsize=max(7, font_size - 1.5),
            color=edge,
            bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.8},
            zorder=5,
        )
        axes.text(
            p_right_x,
            p_right_y,
            r_text,
            ha="center",
            va="center",
            fontsize=max(7, font_size - 1.5),
            color=edge,
            bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.8},
            zorder=5,
        )
        if rel.label:
            mid_x = (lx + dx * t_left + rx - dx * t_right) / 2
            mid_y = (ly + dy * t_left + ry - dy * t_right) / 2
            axes.text(
                mid_x,
                mid_y,
                rel.label,
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                zorder=5,
            )

    xs = [cx - w / 2 for cx, _, w, _ in boxes.values()] + [cx + w / 2 for cx, _, w, _ in boxes.values()] + extra_x
    ys = [cy - h / 2 for _, cy, _, h in boxes.values()] + [cy + h / 2 for _, cy, _, h in boxes.values()]
    axes.set_xlim(min(xs) - 0.5, max(xs) + 0.5)
    axes.set_ylim(min(ys) - 0.5, max(ys) + 0.5)
    axes.axis("off")


def _format_member(member: ClassMember) -> str:
    vis = f"{member.visibility} " if member.visibility else ""
    if member.kind == "method":
        params = member.parameters or ""
        ret = f": {member.member_type}" if member.member_type else ""
        return f"{vis}{member.name}({params}){ret}"
    mtype = f": {member.member_type}" if member.member_type else ""
    return f"{vis}{member.name}{mtype}"


def _draw_diamond(axes, x: float, y: float, ux: float, uy: float, *, filled: bool, edge: str) -> None:
    size = 0.14
    half_w = 0.08
    px, py = -uy * half_w, ux * half_w
    pts = [
        (x, y),
        (x + ux * size + px, y + uy * size + py),
        (x + ux * 2 * size, y + uy * 2 * size),
        (x + ux * size - px, y + uy * size - py),
    ]
    axes.add_patch(
        patches.Polygon(
            pts,
            closed=True,
            facecolor=edge if filled else "white",
            edgecolor=edge,
            linewidth=1.2,
            zorder=4,
        )
    )


def _draw_hollow_triangle(axes, x: float, y: float, ux: float, uy: float, *, edge: str) -> None:
    length = 0.22
    half_w = 0.11
    px, py = -uy * half_w, ux * half_w
    pts = [
        (x, y),
        (x - ux * length + px, y - uy * length + py),
        (x - ux * length - px, y - uy * length - py),
    ]
    axes.add_patch(
        patches.Polygon(pts, closed=True, facecolor="white", edgecolor=edge, linewidth=1.2, zorder=4)
    )


@DiagramRegistry.register("class")
def render_class(resource: ClassFigure, axes) -> None:
    options = resource.options
    edge = foreground(options)
    colors = palette(resource)
    header_fill = "#d9d9d9" if options.monochrome else (colors[0] if colors else "#dcecf5")
    header_text = _contrast_color(header_fill, edge)
    body_fill = "white"
    body_text = _contrast_color(body_fill, edge)
    font_size = options.font_size_pt or 9

    n = len(resource.classes)
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)
    line_h = 0.27

    prepared = []
    for cls in resource.classes:
        field_lines = [_format_member(m) for m in cls.fields]
        method_lines = [_format_member(m) for m in cls.methods]
        header_h = 0.56 if cls.stereotype else 0.42
        fields_h = max(0.24, len(field_lines) * line_h + 0.12)
        methods_h = max(0.24, len(method_lines) * line_h + 0.12)
        total_h = header_h + fields_h + methods_h
        max_chars = max(
            [len(cls.name) + 2, len(cls.stereotype or "") + 4, *(len(s) for s in (*field_lines, *method_lines))],
            default=10,
        )
        box_w = min(3.1, max(1.75, max_chars * 0.095 + 0.35))
        prepared.append((cls, field_lines, method_lines, box_w, header_h, fields_h, methods_h, total_h))

    max_w = max((p[3] for p in prepared), default=1.75)
    col_step = max(3.9, max_w + 1.45)
    row_heights = [
        max(prepared[r * cols + c][7] for c in range(cols) if r * cols + c < n)
        for r in range(rows)
    ]
    row_gap = 1.25
    row_centers: list[float] = []
    cursor_y = 0.0
    for r in range(rows - 1, -1, -1):
        row_centers.insert(0, cursor_y + row_heights[r] / 2)
        cursor_y += row_heights[r] + row_gap

    boxes: dict[str, tuple[float, float, float, float]] = {}
    patches_by_name: dict[str, patches.Rectangle] = {}

    for idx, (cls, field_lines, method_lines, box_w, header_h, fields_h, methods_h, total_h) in enumerate(prepared):
        col = idx % cols
        row = idx // cols
        cx = col * col_step
        cy = row_centers[row]
        x0 = cx - box_w / 2
        y0 = cy - total_h / 2

        outer = patches.Rectangle(
            (x0, y0), box_w, total_h, facecolor=body_fill, edgecolor=edge, linewidth=1.3, zorder=2
        )
        header = patches.Rectangle(
            (x0, y0 + methods_h + fields_h),
            box_w,
            header_h,
            facecolor=header_fill,
            edgecolor=edge,
            linewidth=1.3,
            zorder=3,
        )
        axes.add_patch(outer)
        axes.add_patch(header)
        axes.plot(
            [x0, x0 + box_w],
            [y0 + methods_h, y0 + methods_h],
            color=edge,
            linewidth=1.0,
            zorder=3,
        )
        patches_by_name[cls.name] = outer
        boxes[cls.name] = (cx, cy, box_w, total_h)

        if cls.stereotype:
            axes.text(
                cx,
                y0 + methods_h + fields_h + header_h * 0.72,
                f"«{cls.stereotype}»",
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1.5),
                style="italic",
                color=header_text,
                zorder=4,
            )
            name_y = y0 + methods_h + fields_h + header_h * 0.30
        else:
            name_y = y0 + methods_h + fields_h + header_h / 2
        axes.text(
            cx,
            name_y,
            cls.name,
            ha="center",
            va="center",
            fontsize=font_size,
            fontweight="bold",
            color=header_text,
            zorder=4,
        )
        for i, text in enumerate(field_lines):
            ly = y0 + methods_h + fields_h - 0.10 - (i + 0.5) * line_h
            axes.text(
                x0 + 0.10,
                ly,
                text,
                ha="left",
                va="center",
                fontsize=max(7, font_size - 1.5),
                color=body_text,
                zorder=4,
            )
        for i, text in enumerate(method_lines):
            ly = y0 + methods_h - 0.10 - (i + 0.5) * line_h
            axes.text(
                x0 + 0.10,
                ly,
                text,
                ha="left",
                va="center",
                fontsize=max(7, font_size - 1.5),
                color=body_text,
                zorder=4,
            )

    extra_xs: list[float] = []
    extra_ys: list[float] = []
    for rel in resource.relations:
        sx, sy, sw, sh = boxes[rel.source]
        tx, ty, tw, th = boxes[rel.target]
        dashed = rel.kind in {"dependency", "realization"}
        linestyle = "--" if dashed else "-"
        arrowstyle = "->" if rel.kind in {"association", "dependency"} else "-"

        if rel.source == rel.target:
            loop_w = 0.55
            p1 = (sx + sw / 2, sy + sh * 0.22)
            p2 = (sx + sw / 2 + loop_w, sy + sh * 0.22)
            p3 = (sx + sw / 2 + loop_w, sy - sh * 0.22)
            p4 = (sx + sw / 2, sy - sh * 0.22)
            axes.plot([p1[0], p2[0], p3[0]], [p1[1], p2[1], p3[1]], linestyle=linestyle, linewidth=1.3, color=edge, zorder=1.5)
            conn = patches.FancyArrowPatch(
                p3, p4, arrowstyle=arrowstyle, mutation_scale=13, linestyle=linestyle, linewidth=1.3, color=edge, zorder=1.5
            )
            axes.add_patch(conn)
            if rel.kind in {"inheritance", "realization"}:
                _draw_hollow_triangle(axes, p4[0], p4[1], -1.0, 0.0, edge=edge)
            elif rel.kind in {"composition", "aggregation"}:
                _draw_diamond(axes, p1[0], p1[1], 1.0, 0.0, filled=rel.kind == "composition", edge=edge)
            extra_xs.append(p2[0] + 0.4)
            extra_ys.extend([p1[1], p4[1]])
            if rel.source_cardinality:
                axes.text(p1[0] + 0.14, p1[1] + 0.12, rel.source_cardinality, ha="left", va="bottom", fontsize=max(6.5, font_size - 2), color=edge, zorder=5)
            if rel.target_cardinality:
                axes.text(p4[0] + 0.14, p4[1] - 0.12, rel.target_cardinality, ha="left", va="top", fontsize=max(6.5, font_size - 2), color=edge, zorder=5)
            if rel.label:
                axes.text(
                    p2[0] + 0.08,
                    sy,
                    rel.label,
                    ha="left",
                    va="center",
                    fontsize=max(7, font_size - 1),
                    color=edge,
                    bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                    zorder=5,
                )
            continue

        dx, dy = tx - sx, ty - sy
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        t_s = _box_exit_t(sw, sh, dx, dy)
        t_t = _box_exit_t(tw, th, dx, dy)
        start_pt = (sx + dx * t_s, sy + dy * t_s)
        end_pt = (tx - dx * t_t, ty - dy * t_t)

        conn = patches.FancyArrowPatch(
            start_pt,
            end_pt,
            arrowstyle=arrowstyle,
            mutation_scale=13,
            linestyle=linestyle,
            linewidth=1.3,
            color=edge,
            zorder=1.5,
        )
        axes.add_patch(conn)
        if rel.kind in {"inheritance", "realization"}:
            _draw_hollow_triangle(axes, end_pt[0], end_pt[1], ux, uy, edge=edge)
        elif rel.kind in {"composition", "aggregation"}:
            _draw_diamond(axes, start_pt[0], start_pt[1], ux, uy, filled=rel.kind == "composition", edge=edge)

        nx, ny = -uy * 0.16, ux * 0.16
        if rel.source_cardinality:
            axes.text(
                start_pt[0] + ux * 0.22 + nx,
                start_pt[1] + uy * 0.22 + ny,
                rel.source_cardinality,
                ha="center",
                va="center",
                fontsize=max(6.5, font_size - 2),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.6},
                zorder=5,
            )
        if rel.target_cardinality:
            axes.text(
                end_pt[0] - ux * 0.22 + nx,
                end_pt[1] - uy * 0.22 + ny,
                rel.target_cardinality,
                ha="center",
                va="center",
                fontsize=max(6.5, font_size - 2),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 0.6},
                zorder=5,
            )

        if rel.label:
            axes.text(
                (start_pt[0] + end_pt[0]) / 2,
                (start_pt[1] + end_pt[1]) / 2,
                rel.label,
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.2},
                zorder=5,
            )

    xs = [cx - w / 2 for cx, _, w, _ in boxes.values()] + [cx + w / 2 for cx, _, w, _ in boxes.values()] + extra_xs
    ys = [cy - h / 2 for _, cy, _, h in boxes.values()] + [cy + h / 2 for _, cy, _, h in boxes.values()] + extra_ys
    axes.set_xlim(min(xs) - 0.55, max(xs) + 0.55)
    axes.set_ylim(min(ys) - 0.55, max(ys) + 0.55)
    axes.axis("off")


@DiagramRegistry.register("state")
def render_state(resource: StateFigure, axes) -> None:
    options = resource.options
    edge = foreground(options)
    colors = palette(resource)
    state_fill = "#e8e8e8" if options.monochrome else (colors[0] if colors else "#dcecf5")
    state_text = _contrast_color(state_fill, edge)
    comp_fill = "#f5f5f5" if options.monochrome else "#eef5fa"
    font_size = options.font_size_pt or 9

    by_id = {s.id: s for s in resource.states}
    children_map: dict[str | None, list[str]] = {}
    for s in resource.states:
        children_map.setdefault(s.parent, []).append(s.id)

    sizes: dict[str, tuple[float, float]] = {}
    positions: dict[str, tuple[float, float]] = {}

    def compute_layout(parent_id: str | None) -> tuple[float, float]:
        child_ids = children_map.get(parent_id, [])
        if not child_ids:
            return 1.6, 0.85

        # Assign horizontal topological levels within this scope using transitions between siblings.
        sibling_set = set(child_ids)
        adj: dict[str, list[str]] = {cid: [] for cid in child_ids}
        indeg: dict[str, int] = {cid: 0 for cid in child_ids}
        for tr in resource.transitions:
            if tr.source in sibling_set and tr.target in sibling_set and tr.source != tr.target:
                adj[tr.source].append(tr.target)
                indeg[tr.target] += 1

        # Compute sizes of children first (recursing into composites).
        child_sizes: dict[str, tuple[float, float]] = {}
        for cid in child_ids:
            node = by_id[cid]
            if node.kind == "composite":
                cw, ch = compute_layout(cid)
                child_sizes[cid] = (cw + 0.55, ch + 0.72)
            elif node.kind in ("start", "end"):
                child_sizes[cid] = (0.34, 0.34)
            else:
                text = node.label or node.id
                w = min(2.4, max(1.25, len(text) * 0.10 + 0.45))
                child_sizes[cid] = (w, 0.62)

        level: dict[str, int] = {}
        queue = [cid for cid in child_ids if indeg[cid] == 0]
        if not queue:
            queue = [child_ids[0]]
        for cid in queue:
            level[cid] = 0
        qi = 0
        while qi < len(queue):
            u = queue[qi]
            qi += 1
            for v in adj[u]:
                if v not in level:
                    level[v] = level[u] + 1
                    queue.append(v)
        for cid in child_ids:
            level.setdefault(cid, max(level.values(), default=0) + 1 if level else 0)

        levels: dict[int, list[str]] = {}
        for cid in child_ids:
            levels.setdefault(level[cid], []).append(cid)

        col_gap = 0.85
        row_gap = 0.65
        local_pos: dict[str, tuple[float, float]] = {}
        x_cursor = 0.0
        max_h = 0.0
        for lvl in sorted(levels):
            members = levels[lvl]
            col_w = max(child_sizes[m][0] for m in members)
            col_h = sum(child_sizes[m][1] for m in members) + row_gap * max(0, len(members) - 1)
            max_h = max(max_h, col_h)
            y_cursor = col_h / 2
            for m in members:
                mw, mh = child_sizes[m]
                local_pos[m] = (x_cursor + col_w / 2, y_cursor - mh / 2)
                y_cursor -= mh + row_gap
            x_cursor += col_w + col_gap
        total_w = max(1.6, x_cursor - col_gap)
        total_h = max(0.85, max_h)

        # Store relative centers (shifted around origin 0, 0 for this scope).
        cx_shift = total_w / 2
        for cid, (lx, ly) in local_pos.items():
            positions[cid] = (lx - cx_shift, ly)
            sizes[cid] = child_sizes[cid]
        return total_w, total_h

    compute_layout(None)

    # Convert relative child coordinates inside composite states to global coordinates.
    # Shift only direct children before recursing so nested composites are shifted once per ancestor.
    def finalize_composites(parent_id: str | None) -> None:
        for cid in children_map.get(parent_id, ()):
            if by_id[cid].kind == "composite":
                px, py = positions[cid]
                for child_id in children_map.get(cid, ()):
                    cx, cy = positions[child_id]
                    positions[child_id] = (cx + px, cy + py - 0.14)
                finalize_composites(cid)

    finalize_composites(None)

    # Draw composite boxes first (outermost -> innermost), then simple/pseudostates.
    def depth_of(sid: str) -> int:
        d = 0
        cur = by_id[sid].parent
        while cur is not None:
            d += 1
            cur = by_id[cur].parent
        return d

    patches_by_id: dict[str, patches.Patch] = {}
    for node in sorted(resource.states, key=lambda s: (s.kind != "composite", depth_of(s.id))):
        cx, cy = positions[node.id]
        w, h = sizes[node.id]
        if node.kind == "composite":
            d = depth_of(node.id)
            rect = patches.FancyBboxPatch(
                (cx - w / 2, cy - h / 2),
                w,
                h,
                boxstyle="round,pad=0.02,rounding_size=0.14",
                facecolor=comp_fill,
                edgecolor=edge,
                linewidth=1.3,
                alpha=0.75,
                zorder=0.8 + d * 0.1,
            )
            axes.add_patch(rect)
            header_y = cy + h / 2 - 0.30
            axes.plot([cx - w / 2, cx + w / 2], [header_y, header_y], color=edge, linewidth=1.0, zorder=1.0 + d * 0.1)
            axes.text(
                cx,
                cy + h / 2 - 0.15,
                node.label or node.id,
                ha="center",
                va="center",
                fontsize=font_size,
                fontweight="bold",
                color=edge,
                zorder=1.2 + d * 0.1,
            )
            patches_by_id[node.id] = rect
        elif node.kind == "start":
            dot = patches.Circle((cx, cy), w * 0.42, facecolor=edge, edgecolor=edge, zorder=3)
            axes.add_patch(dot)
            patches_by_id[node.id] = dot
        elif node.kind == "end":
            outer = patches.Circle((cx, cy), w * 0.48, facecolor="white", edgecolor=edge, linewidth=1.4, zorder=3)
            inner = patches.Circle((cx, cy), w * 0.27, facecolor=edge, edgecolor=edge, zorder=3.2)
            axes.add_patch(outer)
            axes.add_patch(inner)
            patches_by_id[node.id] = outer
        else:
            box = patches.FancyBboxPatch(
                (cx - w / 2, cy - h / 2),
                w,
                h,
                boxstyle="round,pad=0.02,rounding_size=0.16",
                facecolor=state_fill,
                edgecolor=edge,
                linewidth=1.2,
                zorder=3,
            )
            axes.add_patch(box)
            axes.text(
                cx,
                cy,
                textwrap.fill(node.label or node.id, width=18),
                ha="center",
                va="center",
                fontsize=font_size,
                fontweight="bold",
                color=state_text,
                zorder=4,
            )
            patches_by_id[node.id] = box

    # Draw transitions (curve reciprocal pairs cleanly)
    pair_counts = {(tr.source, tr.target) for tr in resource.transitions}
    for tr in resource.transitions:
        sx, sy = positions[tr.source]
        tx, ty = positions[tr.target]
        if tr.source == tr.target:
            _, sh = sizes[tr.source]
            loop_y = sy + sh / 2
            arc = patches.FancyArrowPatch(
                (sx - 0.18, loop_y),
                (sx + 0.18, loop_y),
                connectionstyle="arc3,rad=-1.4",
                arrowstyle="-|>",
                mutation_scale=12,
                linewidth=1.2,
                color=edge,
                zorder=3.5,
            )
            axes.add_patch(arc)
            if tr.label:
                axes.text(
                    sx,
                    loop_y + 0.36,
                    tr.label,
                    ha="center",
                    va="bottom",
                    fontsize=max(7, font_size - 1),
                    color=edge,
                    zorder=5,
                )
            continue
        reciprocal = (tr.target, tr.source) in pair_counts
        rad = 0.18 if reciprocal else 0.0
        arrow = patches.FancyArrowPatch(
            (sx, sy),
            (tx, ty),
            patchA=patches_by_id[tr.source],
            patchB=patches_by_id[tr.target],
            connectionstyle=f"arc3,rad={rad}",
            arrowstyle="-|>",
            mutation_scale=13,
            linewidth=1.3,
            color=edge,
            zorder=2.5,
        )
        axes.add_patch(arrow)
        if tr.label:
            mx, my = (sx + tx) / 2, (sy + ty) / 2
            if reciprocal:
                dx, dy = tx - sx, ty - sy
                dist = math.hypot(dx, dy) or 1.0
                mx += (-dy / dist) * 0.22
                my += (dx / dist) * 0.22
            axes.text(
                mx,
                my,
                tr.label,
                ha="center",
                va="center",
                fontsize=max(7, font_size - 1),
                color=edge,
                bbox={"facecolor": axes.get_facecolor(), "edgecolor": "none", "pad": 1.1},
                zorder=5,
            )

    xs = [positions[s.id][0] - sizes[s.id][0] / 2 for s in resource.states] + [
        positions[s.id][0] + sizes[s.id][0] / 2 for s in resource.states
    ]
    ys = [positions[s.id][1] - sizes[s.id][1] / 2 for s in resource.states] + [
        positions[s.id][1] + sizes[s.id][1] / 2 for s in resource.states
    ]
    axes.set_xlim(min(xs) - 0.5, max(xs) + 0.5)
    axes.set_ylim(min(ys) - 0.5, max(ys) + 0.6)
    axes.set_aspect("equal")
    axes.axis("off")
