"""Measure text against intended boxes. Office still makes final layout decisions."""

import re
from functools import lru_cache
from itertools import combinations
from unicodedata import east_asian_width

from docgen.resources import ResourceRegistry

from .presentation import PresentationConfig
from .presentation_layout import Region, slide_regions
from .presentation_style import PresentationStyleProfile, SlideBox


def _overlap(a: SlideBox, b: SlideBox) -> bool:
    return (
        min(a.x + a.width, b.x + b.width) - max(a.x, b.x) > 1e-9
        and min(a.y + a.height, b.y + b.height) - max(a.y, b.y) > 1e-9
    )


@lru_cache(maxsize=128)
def _font(family, bold, italic):
    from matplotlib.font_manager import FontProperties, findfont
    from PIL import ImageFont

    properties = FontProperties(
        family=[family, "DejaVu Sans"],
        weight="bold" if bold else "normal",
        style="italic" if italic else "normal",
    )
    return ImageFont.truetype(findfont(properties), size=100)


@lru_cache(maxsize=8192)
def _advance(font, char):
    if char == "\t":
        return font.getlength(" ") * 4
    if east_asian_width(char) in {"W", "F"}:
        return 100
    return font.getlength(char)


def _line_count(text, font, width):
    """Word wrap with per-glyph breaks for a token longer than the line."""
    if width <= 0:
        return float("inf")
    count = 0
    for paragraph in text.split("\n"):
        count += 1
        used = pending = 0
        for word in re.findall(r"[ \t]+|[^ \t]+", paragraph):
            length = sum(_advance(font, char) for char in word)
            if word[0] in " \t":
                pending = length
                continue
            if used and used + pending + length > width:
                count += 1
                used = pending = 0
            if length <= width:
                used += pending + length
            else:
                for char in word:
                    glyph = _advance(font, char)
                    if glyph > width:
                        return float("inf")
                    if used + glyph > width:
                        count += 1
                        used = 0
                    used += glyph
            pending = 0
    return count


def _overflow(region: Region, profile: PresentationStyleProfile, resources: ResourceRegistry) -> str | None:
    if region.role in {"figure", "rule"}:
        return None
    width = region.box.width * profile.slide_width_inches * 72
    height = region.box.height * profile.slide_height_inches * 72
    padding = 2 * profile.text_margin_inches * 72

    def extent(content: str | tuple[str, ...], role: str, available: float) -> float:
        style = getattr(profile.styles, role)
        font = _font(style.font_name or profile.font_name, style.bold, style.italic)
        scale = style.font_size_pt / 100
        paragraphs = content.split("\n") if isinstance(content, str) else content
        lines = sum(_line_count(text, font, (available - padding) / scale) for text in paragraphs)
        return (
            lines * sum(font.getmetrics()) * scale * style.line_spacing
            + (len(paragraphs) - 1) * style.space_after_pt
            + padding
        )

    def diagnostic(needed, available):
        if needed == float("inf"):
            return "possible overflow: text wider than available area"
        return f"possible overflow: estimated height {needed:.1f} pt, available {available:.1f} pt"

    if region.role != "table":
        needed = extent(region.content, region.role, width)
        return diagnostic(needed, height) if needed > height else None

    table = resources.table(region.value)
    weights = table.column_widths_cm or [1] * len(table.rows[0])
    maximum = max(weights)
    weights = [value / maximum for value in weights]
    total = sum(weights)
    widths = [width * weight / total for weight in weights]
    rows = [table.headers, *table.rows] if table.headers else table.rows
    row_height = height / len(rows)
    merges = {(merge.row, merge.column): merge for merge in table.merges}
    for r, row in enumerate(rows):
        role = "table_header" if r == 0 and table.headers else "table_cell"
        for c, value in enumerate(row):
            if not value:
                continue
            merge = merges.get((r, c))
            cell_width = sum(widths[c : c + merge.column_span]) if merge else widths[c]
            cell_height = row_height * merge.row_span if merge else row_height
            needed = extent(value, role, cell_width)
            if needed > cell_height:
                return f"row {r + 1}, column {c + 1}: {diagnostic(needed, cell_height)}"
    return None


def layout_warnings(config: PresentationConfig):
    resources = ResourceRegistry(config.resources)
    for index, slide in enumerate(config.slides):
        boxes = list(slide_regions(config, slide, resources))
        for region in boxes:
            issue = _overflow(region, config.style_profile, resources)
            if issue:
                yield f"slides.{index}.{region.name}", issue
        for a, b in combinations(boxes, 2):
            if _overlap(a.box, b.box):
                yield f"slides.{index}.{a.name}", f"slide region overlaps {b.name}"
