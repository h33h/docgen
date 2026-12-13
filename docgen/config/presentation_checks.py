"""Measure text against intended boxes. Office still makes final layout decisions."""

import re
from functools import lru_cache
from itertools import combinations
from unicodedata import east_asian_width

from docgen.project.markdown import inline_spans
from docgen.resources import ResourceRegistry

from .presentation import PresentationConfig
from .presentation_layout import Region, chrome_regions, section_titles, slide_regions
from .presentation_style import PresentationStyleProfile, SlideBox

_INDENT_INCHES_PER_LEVEL = 0.35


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


def _span_line_count(spans: list[tuple[str, object]], width: float) -> float:
    """Measure line count across mixed-style inline runs without counting Markdown syntax."""
    if width <= 0:
        return float("inf")
    count = 1
    used = pending = 0.0
    for text, font in spans:
        parts = text.split("\n")
        for part_index, part in enumerate(parts):
            if part_index > 0:
                count += 1
                used = pending = 0.0
            for word in re.findall(r"[ \t]+|[^ \t]+", part):
                length = sum(_advance(font, char) for char in word)
                if word[0] in " \t":
                    pending += length
                    continue
                if used and used + pending + length > width:
                    count += 1
                    used = pending = 0.0
                if length <= width:
                    used += pending + length
                else:
                    for char in word:
                        glyph = _advance(font, char)
                        if glyph > width:
                            return float("inf")
                        if used + glyph > width:
                            count += 1
                            used = 0.0
                        used += glyph
                pending = 0.0
    return count


def _overflow(region: Region, profile: PresentationStyleProfile, resources: ResourceRegistry) -> str | None:
    if region.role in {"figure", "rule", "logo", "card", "progress_bar", "progress_track"}:
        return None
    width = region.box.width * profile.slide_width_inches * 72
    height = region.box.height * profile.slide_height_inches * 72
    padding = 2 * profile.text_margin_inches * 72

    def extent(
        content: str | tuple[str, ...],
        role: str,
        available: float,
        *,
        markup: str | None = None,
        bullet_prefix: str = "",
        prefixes: tuple[str, ...] = (),
        levels: tuple[int, ...] = (),
    ) -> float:
        style = getattr(profile.styles, role)
        family = style.font_name or ("Courier New" if role == "code" else profile.font_name)
        base_font = _font(family, style.bold, style.italic)
        scale = style.font_size_pt / 100
        paragraphs = (
            content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            if isinstance(content, str)
            else tuple(item.replace("\r\n", "\n").replace("\r", "\n") for item in content)
        )
        if not paragraphs:
            return padding
        if not markup:
            lines = 0.0
            for idx, text in enumerate(paragraphs):
                prefix = prefixes[idx] if idx < len(prefixes) else bullet_prefix
                lvl = levels[idx] if idx < len(levels) else 0
                indent_pt = lvl * _INDENT_INCHES_PER_LEVEL * 72
                eff_width = available - padding - indent_pt
                lines += _line_count(f"{prefix}{text}" if prefix else text, base_font, eff_width / scale)
            line_height = sum(base_font.getmetrics())
        else:
            lines = 0.0
            line_height = sum(base_font.getmetrics())
            for idx, text in enumerate(paragraphs):
                prefix = prefixes[idx] if idx < len(prefixes) else bullet_prefix
                lvl = levels[idx] if idx < len(levels) else 0
                indent_pt = lvl * _INDENT_INCHES_PER_LEVEL * 72
                eff_width = available - padding - indent_pt
                runs: list[tuple[str, object]] = []
                if prefix:
                    runs.append((prefix, base_font))
                for line_idx, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
                    if line_idx > 0:
                        runs.append(("\n", base_font))
                    for span in inline_spans(line, markup):
                        span_family = "Courier New" if span.code else family
                        span_font = _font(
                            span_family,
                            style.bold or span.strong,
                            style.italic or span.emphasis,
                        )
                        line_height = max(line_height, sum(span_font.getmetrics()))
                        runs.append((span.text, span_font))
                lines += _span_line_count(runs, eff_width / scale)
        return (
            lines * line_height * scale * style.line_spacing
            + max(0, len(paragraphs) - 1) * style.space_after_pt
            + padding
        )

    def diagnostic(needed, available):
        if needed == float("inf"):
            return "possible overflow: text wider than available area"
        return f"possible overflow: estimated height {needed:.1f} pt, available {available:.1f} pt"

    if region.role == "code":
        raw_lines = region.value.replace("\r\n", "\n").replace("\r", "\n").splitlines() or [""]
        if region.line_numbers:
            pad = len(str(len(raw_lines)))
            formatted = tuple(f"{n:>{pad}}  {line}" for n, line in enumerate(raw_lines, 1))
        else:
            formatted = tuple(raw_lines)
        needed = extent(formatted, "code", width)
        return diagnostic(needed, height) if needed > height else None

    if region.role == "formula" and region.math == "latex":
        from xml.etree import ElementTree
        from .math import latex_xml

        try:
            plain = "".join(ElementTree.fromstring(latex_xml(region.value)).itertext())
        except Exception:
            return None
        needed = extent(plain, region.role, width)
        return diagnostic(needed, height) if needed > height else None

    if region.role != "table":
        prefixes = region.item_prefixes(profile.bullet) if isinstance(region.content, tuple) else ()
        needed = extent(
            region.content,
            region.role,
            width,
            markup=region.markup,
            bullet_prefix=region.bullet_prefix,
            prefixes=prefixes,
            levels=region.list_levels,
        )
        return diagnostic(needed, height) if needed > height else None

    table = resources.table(region.value)
    from docgen.project.markdown import visible_text

    eff_markup = region.table_options.effective_markup(table) if region.table_options else table.markup
    eff_math = region.table_options.effective_math(table) if region.table_options else table.math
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
            cell_text = visible_text(value, eff_markup, eff_math) if eff_math else value
            needed = extent(cell_text, role, cell_width, markup=None if eff_math else eff_markup)
            if needed > cell_height:
                return f"row {r + 1}, column {c + 1}: {diagnostic(needed, cell_height)}"
    return None


def layout_warnings(config: PresentationConfig):
    resources = ResourceRegistry(config.resources)
    total = len(config.slides)
    sec_titles = section_titles(config.slides)
    for index, slide in enumerate(config.slides):
        slide_profile = config.style_profile.for_variant(slide.variant)
        boxes = list(slide_regions(config, slide, resources))
        chrome = list(chrome_regions(slide_profile, index + 1, total, section_title=sec_titles[index]))
        all_regions = [*boxes, *chrome]
        for region in all_regions:
            issue = _overflow(region, slide_profile, resources)
            if issue:
                yield f"slides.{index}.{region.name}", issue
        check_regions = [r for r in all_regions if r.role != "card"]
        for a, b in combinations(check_regions, 2):
            if {a.role, b.role} == {"progress_bar", "progress_track"}:
                continue
            if _overlap(a.box, b.box):
                yield f"slides.{index}.{a.name}", f"slide region overlaps {b.name}"
