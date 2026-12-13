"""Escaped HTML preview of the generated slides, using the same profile geometry."""

from base64 import b64encode
from collections.abc import Callable
from html import escape
from pathlib import Path

from PIL import Image

from docgen.chart_preview import CHART_STYLE, chart_details
from docgen.config.loader import LoadedProject
from docgen.config.presentation_layout import Region, chrome_regions, section_titles, slide_regions
from docgen.config.presentation_style import PresentationStyleProfile
from docgen.export import css_string
from docgen.highlight import LINE_NUMBER_COLORS, highlight_lines
from docgen.project.markdown import inline_spans, paragraph_inline_chunks
from docgen.resources import ResourceRegistry

_CSS = """<style>
.dg-slides {color:#212936; max-width:1100px; margin:auto; font:14px/1.4 system-ui}
.dg-slides .dg-page {container-type:inline-size; position:relative; overflow:hidden;
  box-shadow:0 2px 12px #18284022; margin:.4rem 0; border-radius:3px}
.dg-slides .dg-region {box-sizing:border-box; position:absolute; white-space:pre-wrap;
  overflow-wrap:anywhere; line-height:1.12}
.dg-slides .dg-card {border-radius:6px; overflow:hidden}
.dg-slides .dg-code {border-radius:4px; overflow:auto; white-space:pre}
.dg-slides .dg-code pre {margin:0; font:inherit; white-space:pre-wrap; overflow-wrap:anywhere}
.dg-slides .dg-list-item {margin:0}
.dg-slides img {width:100%; height:100%; object-fit:contain; display:block}
.dg-slides table {border-collapse:collapse; width:100%; height:100%; table-layout:fixed; margin:0}
.dg-slides td, .dg-slides th {border:1px solid #0002; overflow-wrap:anywhere; white-space:pre-wrap}
.dg-slides details {margin-bottom:1.2rem; white-space:pre-wrap}
.dg-slides summary {cursor:pointer}
.dg-slides .dg-label {margin-top:1.5rem; color:#52617a; font-variant-numeric:tabular-nums}
.dg-slides code {font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
</style>"""


def _span_html(span, *, text: str | None = None) -> str:
    piece = escape(span.text if text is None else text)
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
    return piece


def _inline_html(text: str, markup: str | None, math: str | None = None) -> str:
    if not markup and not math:
        return escape(text)
    if math:
        parts: list[str] = []
        for kind, value, span in paragraph_inline_chunks(text, markup, math):
            if kind == "math":
                rendered_math = _formula_html(value, math)
                parts.append(f'<span class="dg-math" data-formula="{escape(value, quote=True)}">{rendered_math}</span>')
            elif span is not None:
                parts.append(_span_html(span, text=value))
            else:
                parts.append(escape(value))
        return "".join(parts)
    return "".join(_span_html(span) for span in inline_spans(text, markup))


def _file_data_uri(path: Path) -> str:
    if path.suffix.lower() == ".svg":
        from docgen.config.svg import validate_svg

        return "data:image/svg+xml;base64," + b64encode(validate_svg(path)).decode("ascii")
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
    font = css_string(style.font_name or ("Courier New" if role == "code" else profile.font_name))
    size = 100 * style.font_size_pt / (72 * profile.slide_width_inches)
    return (
        f"font-family:{font},sans-serif;font-size:{size:g}cqw;"
        f"font-weight:{'bold' if style.bold else 'normal'};"
        f"font-style:{'italic' if style.italic else 'normal'};"
        f"line-height:{style.line_spacing:g};text-align:{style.alignment.value};"
        f"color:{color};padding:{100 * profile.text_margin_inches / profile.slide_width_inches:g}cqw"
    )


def _code_html(profile: PresentationStyleProfile, region: Region) -> tuple[str, str]:
    code_cfg = profile.code
    raw_lines = region.value.replace("\r\n", "\n").replace("\r", "\n").splitlines() or [""]
    highlighted = highlight_lines(
        raw_lines,
        region.language,
        theme=code_cfg.syntax_theme,
        enabled=code_cfg.syntax_highlight,
    )
    pad = len(str(len(raw_lines)))
    num_color = LINE_NUMBER_COLORS.get(code_cfg.syntax_theme)
    line_parts: list[str] = []
    for idx, tokens in enumerate(highlighted, 1):
        chunks: list[str] = []
        if region.line_numbers:
            num_text = escape(f"{idx:>{pad}}  ")
            if num_color:
                chunks.append(f'<span style="color:{num_color};user-select:none">{num_text}</span>')
            else:
                chunks.append(f'<span style="opacity:.6;user-select:none">{num_text}</span>')
        for tok in tokens:
            t_style: list[str] = []
            if tok.color:
                t_style.append(f"color:{tok.color}")
            if tok.bold:
                t_style.append("font-weight:bold")
            if tok.italic:
                t_style.append("font-style:italic")
            text = escape(tok.text)
            chunks.append(f'<span style="{";".join(t_style)}">{text}</span>' if t_style else text)
        line_parts.append("".join(chunks))

    extra_css = [_text_style(profile, "code")]
    if code_cfg.background_color:
        extra_css.append(f"background:{code_cfg.background_color}")
    if code_cfg.border_color and code_cfg.border_width_pt > 0:
        extra_css.append(f"border:{code_cfg.border_width_pt:g}px solid {code_cfg.border_color}")
    body = "\n".join(line_parts)
    return ";".join(extra_css), f"<pre><code>{body}</code></pre>"


def _table(profile: PresentationStyleProfile, table, options=None):
    parts = ["<table>"]
    if table.column_widths_cm:
        total = sum(table.column_widths_cm)
        parts.append("<colgroup>")
        parts.extend(f'<col style="width:{w / total * 100:g}%">' for w in table.column_widths_cm)
        parts.append("</colgroup>")

    eff_markup = options.effective_markup(table) if options is not None else table.markup
    eff_math = options.effective_math(table) if options is not None else table.math
    alignments = options.column_alignments if options is not None else None
    zebra_color = options.zebra_fill_color if options is not None else None
    highlight_rows = set(options.highlight_rows) if options is not None else set()
    highlight_cols = set(options.highlight_columns) if options is not None else set()
    highlight_fill = profile.highlight_fill_color()

    merged = {(m.row, m.column): m for m in table.merges}
    covered = set()

    def row(index, cells, tag, role, header: bool):
        base_css = _text_style(profile, role)
        body_idx = index - int(bool(table.headers))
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
            if header:
                bg = profile.table_header_fill_color
                hl_attr = ""
            elif body_idx in highlight_rows or column in highlight_cols:
                bg = highlight_fill
                hl_attr = ' data-highlighted="true"'
            elif zebra_color and body_idx % 2 == 1:
                bg = zebra_color
                hl_attr = ""
            else:
                bg = profile.table_cell_fill_color
                hl_attr = ""
            align_css = f";text-align:{alignments[column].value}" if alignments is not None else ""
            cell_lines = str(cell).replace("\r\n", "\n").replace("\r", "\n").split("\n")
            rendered = "\n".join(_inline_html(line, eff_markup, eff_math) for line in cell_lines)
            parts.append(f'<{tag}{span}{hl_attr} style="{base_css}{align_css};background:{bg}">{rendered}</{tag}>')
        parts.append("</tr>")

    if table.headers:
        row(0, table.headers, "th", "table_header", True)
    for index, cells in enumerate(table.rows, int(bool(table.headers))):
        row(index, cells, "td", "table_cell", False)
    parts.append("</table>")
    return "".join(parts)


def _region(profile: PresentationStyleProfile, region: Region, resources, image, logo_uri: str | None = None):
    box = region.box
    css = (
        f"left:{100 * box.x:g}%;top:{100 * box.y:g}%;width:{100 * box.width:g}%;height:{100 * box.height:g}%;"
    )
    classes = ["dg-region"]
    extra_attr = ""
    if region.role == "card":
        classes.append("dg-card")
        if profile.card_fill_color:
            css += f"background:{profile.card_fill_color};"
        if profile.card_border_color and profile.card_border_width_pt > 0:
            css += f"border:{profile.card_border_width_pt:g}px solid {profile.card_border_color};"
        if profile.card_accent_bar:
            css += f"border-top:4px solid {profile.accent_color};"
        content = ""
    elif region.role == "logo" and logo_uri is not None:
        content = f'<img src="{escape(logo_uri)}" alt="logo">'
    elif region.role == "figure":
        data = escape(image(region.value))
        content = f'<img src="{data}" alt="{escape(region.value)}">'
    elif region.role == "table":
        content = _table(profile, resources.table(region.value), options=region.table_options)
    elif region.role in {"rule", "progress_bar", "progress_track"}:
        css += f"background:{region.value}"
        if region.role != "rule":
            extra_attr = f' data-chrome="{region.role}"'
        content = ""
    elif region.role == "code":
        classes.append("dg-code")
        code_css, content = _code_html(profile, region)
        css += code_css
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
        if isinstance(region.content, tuple):
            prefixes = region.item_prefixes(profile.bullet)
            levels = region.list_levels or tuple(0 for _ in region.content)
            if any(lvl > 0 for lvl in levels):
                indent_cqw = 100 * 0.35 / profile.slide_width_inches
                gap_cqw = 100 * getattr(profile.styles, region.role).space_after_pt / (72 * profile.slide_width_inches)
                rendered = []
                for item, lvl, prefix in zip(region.content, levels, prefixes):
                    lines = item.replace("\r\n", "\n").replace("\r", "\n").split("\n")
                    inner = escape(prefix) + "\n".join(_inline_html(line, region.markup) for line in lines)
                    item_style = f"padding-left:{lvl * indent_cqw:g}cqw;margin-bottom:{gap_cqw:g}cqw"
                    rendered.append(f'<div class="dg-list-item" style="{item_style}">{inner}</div>')
                content = "".join(rendered)
            else:
                rendered = []
                for item, prefix in zip(region.content, prefixes):
                    lines = item.replace("\r\n", "\n").replace("\r", "\n").split("\n")
                    rendered.append(
                        escape(prefix) + "\n".join(_inline_html(line, region.markup) for line in lines)
                    )
                content = "\n".join(rendered)
        elif region.markup:
            paragraphs = region.content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            content = "\n".join(_inline_html(line, region.markup) for line in paragraphs)
        else:
            content = escape(region.value)
    return f'<div class="{" ".join(classes)}"{extra_attr} style="{css}">{content}</div>'


def render(loaded: LoadedProject, image: Callable[[str], str]) -> str:
    config = loaded.config
    profile = config.style_profile
    resources = ResourceRegistry(config.resources)
    ratio = f"{profile.slide_width_inches:g} / {profile.slide_height_inches:g}"
    logo_uri = _file_data_uri(profile.logo.path) if profile.logo.path is not None else None
    total = len(config.slides)
    sec_titles = section_titles(config.slides)
    parts = [_CSS, CHART_STYLE, '<div class="dg-slides">']
    for index, slide in enumerate(config.slides, 1):
        slide_profile = profile.for_variant(slide.variant)
        timing = f" · {slide.duration_seconds} s" if slide.duration_seconds else ""
        parts.append(f'<div class="dg-label">{index} / {total}{timing}</div>')
        parts.append(
            f'<div class="dg-page" style="aspect-ratio:{ratio};background:{slide_profile.background_color}">'
        )
        regions = list(slide_regions(config, slide, resources))
        chrome = list(chrome_regions(slide_profile, index, total, section_title=sec_titles[index - 1]))
        for region in (*regions, *chrome):
            parts.append(_region(slide_profile, region, resources, image, logo_uri))
        parts.append("</div>")
        for ref in dict.fromkeys(r.value for r in regions if r.role == "figure"):
            parts.append(chart_details(resources.figure(ref)))
        if slide.notes:
            parts.append(f"<details><summary>Speaker notes</summary>{escape(slide.notes)}</details>")
    parts.append("</div>")
    return "".join(parts)
