"""Escaped HTML preview of the generated slides, using the same profile geometry."""

from base64 import b64encode
from collections.abc import Callable
from html import escape
from pathlib import Path

from PIL import Image

from docgen.chart_preview import CHART_STYLE, chart_details
from docgen.config.loader import LoadedProject
from docgen.config.presentation_layout import Region, chrome_regions, slide_regions
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.export import css_string
from docgen.project.markdown import inline_spans, visible_text
from docgen.resources import ResourceRegistry

_CSS = """<style>
.dg-slides {color:#212936; max-width:1100px; margin:auto; font:14px/1.4 system-ui}
.dg-slides .dg-page {container-type:inline-size; position:relative; overflow:hidden;
  box-shadow:0 2px 12px #18284022; margin:.4rem 0; border-radius:3px}
.dg-slides .dg-region {box-sizing:border-box; position:absolute; white-space:pre-wrap;
  overflow-wrap:anywhere; line-height:1.12}
.dg-slides img {width:100%; height:100%; object-fit:contain; display:block}
.dg-slides table {border-collapse:collapse; width:100%; height:100%; table-layout:fixed; margin:0}
.dg-slides td, .dg-slides th {border:1px solid #0002; overflow-wrap:anywhere; white-space:pre-wrap}
.dg-slides details {margin-bottom:1.2rem; white-space:pre-wrap}
.dg-slides summary {cursor:pointer}
.dg-slides .dg-label {margin-top:1.5rem; color:#52617a; font-variant-numeric:tabular-nums}
.dg-slides code {font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
</style>"""


def _inline_html(text: str, markup: str | None) -> str:
    if not markup:
        return escape(text)
    parts: list[str] = []
    for span in inline_spans(text, markup):
        piece = escape(span.text)
        if span.code:
            piece = f"<code>{piece}</code>"
        if span.strike:
            piece = f"<s>{piece}</s>"
        if span.superscript:
            piece = f"<sup>{piece}</sup>"
        if span.subscript:
            piece = f"<sub>{piece}</sub>"
        if span.emphasis:
            piece = f"<em>{piece}</em>"
        if span.strong:
            piece = f"<strong>{piece}</strong>"
        if span.href:
            piece = f'<a href="{escape(span.href, quote=True)}">{piece}</a>'
        parts.append(piece)
    return "".join(parts)


def _file_data_uri(path: Path) -> str:
    with Image.open(path) as pic:
        mime = pic.get_format_mimetype() or "application/octet-stream"
    return f"data:{mime};base64," + b64encode(path.read_bytes()).decode("ascii")


def _formula_html(expression: str, math_format: str | None) -> str:
    if math_format == "latex":
        try:
            from docgen.config.math import latex_mathml

            return latex_mathml(expression)
        except Exception:
            pass
    return escape(expression)


def _text_style(profile: PresentationStyleProfile, role: str) -> str:
    style = getattr(profile.styles, role)
    color = profile.color(role)
    font = css_string(style.font_name or profile.font_name)
    size = 100 * style.font_size_pt / (72 * profile.slide_width_inches)
    return (
        f"font-family:{font},sans-serif;font-size:{size:g}cqw;"
        f"font-weight:{'bold' if style.bold else 'normal'};"
        f"font-style:{'italic' if style.italic else 'normal'};"
        f"line-height:{style.line_spacing:g};text-align:{style.alignment.value};"
        f"color:{color};padding:{100 * profile.text_margin_inches / profile.slide_width_inches:g}cqw"
    )


def _table(profile, table):
    parts = ["<table>"]
    if table.column_widths_cm:
        total = sum(table.column_widths_cm)
        parts.append("<colgroup>")
        parts.extend(f'<col style="width:{w / total * 100:g}%">' for w in table.column_widths_cm)
        parts.append("</colgroup>")

    merged = {(m.row, m.column): m for m in table.merges}
    covered = set()

    def row(index, cells, tag, role, color):
        css = _text_style(profile, role)
        parts.append("<tr>")
        for column, cell in enumerate(cells):
            if (index, column) in covered:
                continue
            span = ""
            if (merge := merged.get((index, column))) is not None:
                span = f' rowspan="{merge.row_span}" colspan="{merge.column_span}"'
                covered.update(
                    (r, c)
                    for r in range(index, index + merge.row_span)
                    for c in range(column, column + merge.column_span)
                )
            plain = visible_text(cell, table.markup, table.math)
            parts.append(f'<{tag}{span} style="{css};background:{color}">{escape(plain)}</{tag}>')
        parts.append("</tr>")

    if table.headers:
        row(0, table.headers, "th", "table_header", profile.table_header_fill_color)
    for index, cells in enumerate(table.rows, int(bool(table.headers))):
        row(index, cells, "td", "table_cell", profile.table_cell_fill_color)
    parts.append("</table>")
    return "".join(parts)


def _region(profile, region: Region, resources, image, logo_uri: str | None = None):
    box = region.box
    css = (
        f"left:{100 * box.x:g}%;top:{100 * box.y:g}%;width:{100 * box.width:g}%;height:{100 * box.height:g}%;"
    )
    extra_attr = ""
    if region.role == "logo" and logo_uri is not None:
        content = f'<img src="{escape(logo_uri)}" alt="logo">'
    elif region.role == "figure":
        data = escape(image(region.value))
        content = f'<img src="{data}" alt="{escape(region.value)}">'
    elif region.role == "table":
        content = _table(profile, resources.table(region.value))
    elif region.role == "rule":
        css += f"background:{region.value}"
        content = ""
    elif region.role == "formula":
        css += _text_style(profile, "formula")
        css += ";display:grid;align-content:center"
        extra_attr = f' data-formula="{escape(region.value, quote=True)}"'
        content = _formula_html(region.value, region.math)
    else:
        css += _text_style(profile, region.role)
        if region.anchor != "top":
            anchor = "center" if region.anchor == "middle" else "end"
            css += f";display:grid;align-content:{anchor}"
        if region.markup:
            if isinstance(region.content, str):
                paragraphs = region.content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
                content = "\n".join(_inline_html(line, region.markup) for line in paragraphs)
            else:
                rendered = []
                for item in region.content:
                    lines = item.replace("\r\n", "\n").replace("\r", "\n").split("\n")
                    rendered.append(
                        escape(region.bullet_prefix)
                        + "\n".join(_inline_html(line, region.markup) for line in lines)
                    )
                content = "\n".join(rendered)
        else:
            content = escape(region.value)
    return f'<div class="dg-region"{extra_attr} style="{css}">{content}</div>'


def render(loaded: LoadedProject, image: Callable[[str], str]) -> str:
    config = loaded.config
    profile = config.style_profile
    resources = ResourceRegistry(config.resources)
    ratio = f"{profile.slide_width_inches:g} / {profile.slide_height_inches:g}"
    logo_uri = _file_data_uri(profile.logo.path) if profile.logo.path is not None else None
    total = len(config.slides)
    parts = [_CSS, CHART_STYLE, '<div class="dg-slides">']
    for index, slide in enumerate(config.slides, 1):
        timing = f" · {slide.duration_seconds} s" if slide.duration_seconds else ""
        parts.append(f'<div class="dg-label">{index} / {total}{timing}</div>')
        parts.append(
            f'<div class="dg-page" style="aspect-ratio:{ratio};background:{profile.background_color}">'
        )
        regions = list(slide_regions(config, slide, resources))
        chrome = list(chrome_regions(profile, index, total))
        for region in (*regions, *chrome):
            parts.append(_region(profile, region, resources, image, logo_uri))
        parts.append("</div>")
        for ref in dict.fromkeys(r.value for r in regions if r.role == "figure"):
            parts.append(chart_details(resources.figure(ref)))
        if slide.notes:
            parts.append(f"<details><summary>Speaker notes</summary>{escape(slide.notes)}</details>")
    parts.append("</div>")
    return "".join(parts)
