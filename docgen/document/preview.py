"""Escaped HTML preview of document structure. Page layout is left to Word."""

import re
from base64 import b64encode
from collections.abc import Callable
from html import escape
from pathlib import Path

from PIL import Image

from docgen.chart_preview import CHART_STYLE, chart_details
from docgen.config.citations import note_fragments
from docgen.config.document import (
    BibliographySection,
    BlockquoteBlock,
    BulletListBlock,
    CalloutBlock,
    CodeBlock,
    ContentSection,
    DocumentConfig,
    FigureBlock,
    FigureGroupBlock,
    FormBlock,
    FormulaBlock,
    GlossarySection,
    HeadingBlock,
    ListOfFiguresSection,
    ListOfListingsSection,
    ListOfTablesSection,
    NumberedListBlock,
    PageBreakBlock,
    ParagraphBlock,
    TableBlock,
    TocSection,
)
from docgen.config.loader import LoadedProject
from docgen.config.numbering import plan_document
from docgen.export import css_string
from docgen.project.markdown import inline_spans, paragraph_inline_chunks, visible_text
from docgen.resources import ResourceRegistry

from .citations import CitationRegistry
from .code import code_parts
from .preview_styles import stylesheet, text_css
from .tables import table_parts


_REF_OR_PAGEREF = re.compile(r"(\{\{(?:pageref|ref):([\w.-]+)\}\})")
_PAGEREF_ONLY = re.compile(r"(\{\{pageref:([\w.-]+)\}\})")


def _file_data_uri(path: Path) -> str:
    if path.suffix.lower() == ".svg":
        from docgen.config.svg import validate_svg

        return "data:image/svg+xml;base64," + b64encode(validate_svg(path)).decode("ascii")
    with Image.open(path) as pic:
        mime = pic.get_format_mimetype() or "application/octet-stream"
    return f"data:{mime};base64," + b64encode(path.read_bytes()).decode("ascii")


def _band_text_html(value: str) -> str:
    rendered = (
        value.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("{{field:page}}", "1")
        .replace("{{field:page_count}}", "…")
        .replace("{{field:pages}}", "…")
    )
    return escape(rendered).replace("\n", "<br>")


class _Preview:
    def __init__(self, config: DocumentConfig, image: Callable[[str], str]):
        self.config = config
        self.profile = config.style_profile
        self.image = image
        self.plan = plan_document(config)
        self.citations = CitationRegistry.from_document(config)
        self.resources = ResourceRegistry(config.resources)
        self.headings: list[tuple[int, str, str]] = []
        self.figures_list: list[tuple[str, str]] = []
        self.tables_list: list[tuple[str, str]] = []
        self.listings_list: list[tuple[str, str]] = []
        self.notes: list[str] = []

    def _target_anchor(self, node, *, implicit_ref: str | None = None) -> str | None:
        node_id = getattr(node, "id", None)
        if node_id and node_id in self.plan.html_anchors:
            return self.plan.html_anchors[node_id]
        if (
            not node_id
            and implicit_ref
            and implicit_ref not in self.plan.explicit_ids
            and implicit_ref in self.plan.html_anchors
        ):
            return self.plan.html_anchors[implicit_ref]
        return None

    def text(self, value: str, *, inside_link: bool = False) -> str:
        link_refs = self.config.numbering.link_references and not inside_link
        pattern = _REF_OR_PAGEREF if link_refs else _PAGEREF_ONLY
        if "{{pageref:" not in value and (not link_refs or "{{ref:" not in value):
            return escape(self.citations.replace(self.plan.resolve(value)))
        parts: list[str] = []
        pos = 0
        for match in pattern.finditer(value):
            if match.start() > pos:
                parts.append(escape(self.citations.replace(self.plan.resolve(value[pos : match.start()]))))
            token, key = match[1], match[2]
            if token.startswith("{{pageref:"):
                anchor = self.plan.html_anchor(key)
                parts.append("…" if inside_link else f'<a class="doc-pageref" href="#{anchor}">…</a>')
            else:
                label = escape(self.plan.resolve(token))
                if key in self.plan.html_anchors:
                    anchor = self.plan.html_anchors[key]
                    parts.append(f'<a class="doc-ref" href="#{anchor}">{label}</a>')
                else:
                    parts.append(label)
            pos = match.end()
        if pos < len(value):
            parts.append(escape(self.citations.replace(self.plan.resolve(value[pos:]))))
        return "".join(parts)

    def _span_html(self, content: str, span) -> str:
        if span is None:
            return content
        if span.code:
            content = f"<code>{content}</code>"
        if getattr(span, "strike", False):
            content = f"<s>{content}</s>"
        if getattr(span, "superscript", False):
            content = f"<sup>{content}</sup>"
        if getattr(span, "subscript", False):
            content = f"<sub>{content}</sub>"
        if span.strong:
            content = f"<strong>{content}</strong>"
        if span.emphasis:
            content = f"<em>{content}</em>"
        if span.href:
            content = f'<a href="{escape(span.href)}" rel="noreferrer">{content}</a>'
        return content

    def inline(self, value: str, markup=None, math=None) -> str:
        if not math and "{{field:" not in value:
            return "".join(
                self._span_html(self._notes(span.text, inside_link=bool(span.href)), span)
                for span in inline_spans(value, markup)
            )
        fragments = []
        for kind, chunk, span in paragraph_inline_chunks(value, markup, math):
            if kind == "field":
                fragments.append(self._span_html("…", span))
            elif kind == "math":
                fragments.append(self._span_html(f"<i>{escape(chunk)}</i>", span))
            else:
                fragments.append(self._span_html(self._notes(chunk, inside_link=bool(span and span.href)), span))
        return "".join(fragments)

    def _notes(self, value: str, *, inside_link: bool = False) -> str:
        parts = []
        for is_note, text in note_fragments(value, self.config.footnotes):
            if is_note:
                n = len(self.notes) + 1
                self.notes.append(f'<li id="footnote-{n}">{self.text(text)}</li>')
                parts.append(f'<sup><a href="#footnote-{n}">{n}</a></sup>')
            else:
                parts.append(self.text(text, inside_link=inside_link))
        return "".join(parts)

    def heading(self, node, value: str, level: int, listed: bool) -> str:
        markup = node.markup if isinstance(node, HeadingBlock) else None
        text = self.inline(value, markup)
        prefix = self.plan.heading_prefix(node) if isinstance(node, (ContentSection, HeadingBlock)) else ""
        is_appendix = isinstance(node, ContentSection) and node.role == "appendix"
        if prefix and not is_appendix:
            text = f"{escape(prefix)} {text}"
        target_key = self._target_anchor(node)
        anchor = ""
        if listed:
            key = target_key or f"doc-heading-{len(self.headings)}"
            label = self.text(visible_text(value, markup), inside_link=True)
            include_prefix = prefix and (not is_appendix or self.plan.settings.appendix_in_toc)
            self.headings.append((level, key, f"{escape(prefix)} {label}" if include_prefix else label))
            anchor = f' id="{key}"'
        elif target_key:
            anchor = f' id="{target_key}"'
        align = (
            node.title_alignment
            if isinstance(node, ContentSection)
            else (node.alignment if isinstance(node, HeadingBlock) else None)
        )
        style = f' style="text-align:{align.value}"' if align else ""
        leading = []
        if is_appendix and prefix:
            leading.append(f'<p class="appendix-label">{escape(prefix)}</p>')
        if isinstance(node, ContentSection) and node.appendix_status:
            leading.append(f'<p class="appendix-label">{self.text(node.appendix_status)}</p>')
        return f'{"".join(leading)}<h{level}{anchor}{style}>{text}</h{level}>'

    def toc(self, node: TocSection) -> str:
        links = "".join(
            f'<a href="#{key}" style="margin-left:{level - node.min_level}em">{label}</a>'
            for level, key, label in self.headings
            if node.min_level <= level <= node.max_level
        )
        return f"<nav>{links}</nav>"

    def object_list(self, node) -> str:
        if isinstance(node, ListOfFiguresSection):
            cls, items = "list-of-figures", self.figures_list
        elif isinstance(node, ListOfTablesSection):
            cls, items = "list-of-tables", self.tables_list
        else:
            cls, items = "list-of-listings", self.listings_list
        links = "".join(f'<a href="#{key}">{label}</a>' for key, label in items)
        return f'<nav class="{cls}">{links}</nav>'

    def form(self, block: FormBlock) -> str:
        table = '<table class="data">' if block.borders == "grid" else "<table>"
        if block.width_cm or block.alignment:
            margin = {"right": "0 0 0 auto", "center": "0 auto"}.get(block.alignment, "0")
            width = f"{block.width_cm:g}cm" if block.width_cm else "100%"
            table = table[:-1] + f' style="width:{width};max-width:100%;margin:{margin}">'
        if block.widths:
            maximum = max(block.widths)
            weights = [value / maximum for value in block.widths]
            total = sum(weights)
            columns = "".join(f'<col style="width:{w / total * 100:g}%">' for w in weights)
            table += f"<colgroup>{columns}</colgroup>"
        figure_ids = {f.id for f in self.config.resources.figures}
        rows = []
        for index, row in enumerate(block.rows):
            cells = []
            for cell in row:
                markup = block.effective_markup(cell)
                math = block.effective_math(cell)
                parts_html = []
                if cell.image is not None:
                    src = (
                        self.image(cell.image)
                        if cell.image in figure_ids
                        else (_file_data_uri(Path(cell.image)) if Path(cell.image).is_file() else "")
                    )
                    dim = []
                    if cell.image_width_cm is not None:
                        dim.append(f"width:{cell.image_width_cm:g}cm")
                    if cell.image_height_cm is not None:
                        dim.append(f"height:{cell.image_height_cm:g}cm")
                    img_style = f' style="{";".join(dim)}"' if dim else ""
                    if src:
                        parts_html.append(f'<img src="{escape(src)}" alt=""{img_style}>')
                if cell.text:
                    text = self.inline(cell.text, markup, math)
                    if cell.bold:
                        text = f"<strong>{text}</strong>"
                    if cell.italic:
                        text = f"<em>{text}</em>"
                    parts_html.append(text)
                content = "<br>".join(parts_html)
                style = [text_css(cell)]
                if cell.signature_line:
                    style.append("border-bottom:1px solid")
                if cell.vertical_alignment:
                    valign = "middle" if cell.vertical_alignment == "center" else cell.vertical_alignment
                    style.append(f"vertical-align:{valign}")
                if block.padding_cm is not None:
                    style.append(f"padding:{block.padding_cm:g}cm")
                attrs = ""
                if cell.row_span > 1:
                    attrs += f' rowspan="{cell.row_span}"'
                if cell.column_span > 1:
                    attrs += f' colspan="{cell.column_span}"'
                cells.append(f'<td{attrs} style="{";".join(style)}">{content}</td>')
            height = block.row_heights_cm[index] if block.row_heights_cm else None
            tag = f'<tr style="height:{height:g}cm">' if height else "<tr>"
            rows.append(tag + "".join(cells) + "</tr>")
        return table + "".join(rows) + "</table>"

    def table(self, node: TableBlock) -> str:
        resource = self.resources.table(node.ref)
        markup = node.effective_markup(resource)
        math = node.effective_math(resource)
        result = []
        target_anchor = self._target_anchor(node, implicit_ref=node.ref)
        for part in table_parts(node, resource, self.plan):
            if part.continued:
                result.append("<hr>")
            id_attr = ""
            if not part.continued:
                caption_html = self.text(part.caption)
                key = target_anchor or (f"doc-table-{len(self.tables_list)}" if part.caption else None)
                if part.caption and key:
                    self.tables_list.append((key, self.text(part.caption, inside_link=True)))
                if key:
                    id_attr = f' id="{key}"'
            else:
                caption_html = self.text(part.caption)
            result.append(f'<table class="resource"{id_attr}><caption>{caption_html}</caption>')
            attributes = {}
            for merge in part.merges:
                for r in range(merge.row, merge.row + merge.row_span):
                    for c in range(merge.column, merge.column + merge.column_span):
                        attributes[r, c] = None
                attributes[merge.row, merge.column] = (
                    f' rowspan="{merge.row_span}"' if merge.row_span > 1 else ""
                ) + (f' colspan="{merge.column_span}"' if merge.column_span > 1 else "")
            for r, row in enumerate(part.rows):
                is_header = r < part.header_rows
                is_last_header = part.header_rows > 0 and r == part.header_rows - 1
                is_col_num = r == part.column_number_row
                is_zebra = (not is_header) and ((r - part.header_rows) % 2 == 1)
                tag = "th" if is_header else "td"
                row_classes = []
                if is_last_header:
                    row_classes.append("table-header-last")
                if is_zebra:
                    row_classes.append("zebra")
                tr_attr = f' class="{" ".join(row_classes)}"' if row_classes else ""
                result.append(f"<tr{tr_attr}>")
                for c, value in enumerate(row):
                    attrs = attributes.get((r, c), "")
                    if attrs is None:
                        continue
                    if is_col_num:
                        attrs += ' class="col-number" style="text-align:center"'
                    elif node.column_alignments:
                        attrs += f' style="text-align:{node.column_alignments[c].value}"'
                    rendered = escape(value) if is_col_num else (self.inline(value, markup, math) if value else "")
                    result.append(f"<{tag}{attrs}>{rendered}</{tag}>")
                result.append("</tr>")
            result.append("</table>")
        if node.note:
            result.append(f'<p class="block-note">{self.inline(node.note, markup, math)}</p>')
        return "".join(result)

    def code(self, node: CodeBlock) -> str:
        from docgen.highlight import LINE_NUMBER_COLORS, highlight_lines

        code_style = self.profile.code
        raw_all = node.lines()
        highlighted_all = (
            highlight_lines(
                raw_all,
                node.language,
                theme=code_style.syntax_theme,
                enabled=code_style.syntax_highlight,
            )
            if code_style.syntax_highlight and node.language and raw_all
            else None
        )
        has_styling = bool(
            highlighted_all
            and any(tok.color or tok.bold or tok.italic for row in highlighted_all for tok in row)
        )
        line_num_color = LINE_NUMBER_COLORS[code_style.syntax_theme]

        result = []
        lang_attr = f' data-language="{escape(node.language, quote=True)}"' if node.language else ""
        target_anchor = self._target_anchor(node)
        for part in code_parts(node, self.plan):
            if part.continued:
                result.append("<hr>")
            cap_id_used = False
            if part.caption:
                caption_html = self.text(part.caption)
                id_attr = ""
                if not part.continued:
                    key = target_anchor or f"doc-listing-{len(self.listings_list)}"
                    self.listings_list.append((key, self.text(part.caption, inside_link=True)))
                    id_attr = f' id="{key}"'
                    cap_id_used = True
                result.append(f'<p class="listing-caption"{id_attr}>{caption_html}</p>')
            pre_id = f' id="{target_anchor}"' if (not part.continued and target_anchor and not cap_id_used) else ""
            if has_styling and highlighted_all is not None and part.lines:
                start_idx = part.start_line - 1
                part_tokens = highlighted_all[start_idx : start_idx + len(part.lines)]
                rendered_lines = []
                for offset, tokens in enumerate(part_tokens):
                    chunks = []
                    if node.line_numbers:
                        num_str = escape(f"{part.start_line + offset:>{part.line_number_width}}  ")
                        if line_num_color:
                            chunks.append(f'<span style="color:{line_num_color}">{num_str}</span>')
                        else:
                            chunks.append(num_str)
                    for tok in tokens:
                        escaped = escape(tok.text)
                        styles = []
                        if tok.color:
                            styles.append(f"color:{tok.color}")
                        if tok.bold:
                            styles.append("font-weight:bold")
                        if tok.italic:
                            styles.append("font-style:italic")
                        if styles:
                            chunks.append(f'<span style="{";".join(styles)}">{escaped}</span>')
                        else:
                            chunks.append(escaped)
                    rendered_lines.append("".join(chunks))
                body = "\n".join(rendered_lines)
            else:
                body = escape("\n".join(part.lines))
            result.append(f'<pre class="code-block"{pre_id}{lang_attr}><code>{body}</code></pre>')
        return "".join(result)

    def block(self, node) -> str:
        if isinstance(node, ParagraphBlock):
            text = self.inline(node.text, node.markup, node.math)
            css = text_css(node)
            style = f' style="{css}"' if css else ""
            anchor = self._target_anchor(node)
            id_attr = f' id="{anchor}"' if anchor else ""
            return f"<p{id_attr}{style}>{text}</p>"
        if isinstance(node, BlockquoteBlock):
            anchor = self._target_anchor(node)
            id_attr = f' id="{anchor}"' if anchor else ""
            body = f"<p>{self.inline(node.text, node.markup, node.math)}</p>"
            attr = f"<footer>{self.inline(node.attribution, node.markup, node.math)}</footer>" if node.attribution else ""
            return f'<blockquote class="doc-blockquote"{id_attr}>{body}{attr}</blockquote>'
        if isinstance(node, CalloutBlock):
            anchor = self._target_anchor(node)
            id_attr = f' id="{anchor}"' if anchor else ""
            title = node.resolved_title()
            head = f'<p class="callout-title">{self.inline(title, node.markup)}</p>' if title else ""
            if node.text is not None:
                body = f"<p>{self.inline(node.text, node.markup, node.math)}</p>"
            else:
                body = "".join(self.block(child) for child in node.content or ())
            return f'<aside class="callout callout-{node.variant}"{id_attr}>{head}{body}</aside>'
        if isinstance(node, HeadingBlock):
            return self.heading(node, node.text, node.level, node.include_in_toc)
        if isinstance(node, (BulletListBlock, NumberedListBlock)):
            lists = self.profile.lists
            key = self._target_anchor(node)
            id_attr = f' id="{key}"' if key else ""
            indent = (
                f' style="margin-left:{node.level * lists.level_indent_cm:g}cm"'
                if node.level
                else ""
            )
            level_attr = f' data-level="{node.level}"' if node.level in lists.levels else ""
            if isinstance(node, NumberedListBlock):
                fmt = node.format if node.format is not None else lists.level_number_format(node.level)
                if fmt == "letter":
                    alphabet = lists.level_letter_alphabet(node.level)
                    suffix = lists.level_letter_suffix(node.level)
                    items = "".join(
                        f'<li data-marker="{escape(marker, quote=True)}" '
                        f'style="list-style-type:{escape(css_string(marker + " "), quote=True)}">'
                        f"{self.inline(item, node.markup)}</li>"
                        for offset, item in enumerate(node.items)
                        for marker in (f"{alphabet[node.start - 1 + offset]}{suffix}",)
                    )
                    return f'<ol class="letter-list"{id_attr} start="{node.start}"{level_attr}{indent}>{items}</ol>'
                items = "".join(f"<li>{self.inline(item, node.markup)}</li>" for item in node.items)
                return f'<ol{id_attr} start="{node.start}"{level_attr}{indent}>{items}</ol>'
            items = "".join(f"<li>{self.inline(item, node.markup)}</li>" for item in node.items)
            return f"<ul{id_attr}{level_attr}{indent}>{items}</ul>"
        if isinstance(node, FigureBlock):
            resource = self.resources.figure(node.ref)
            raw_caption = self.plan.caption(node, resource.caption)
            caption = self.text(raw_caption)
            alt_caption = self.text(raw_caption, inside_link=True)
            key = self._target_anchor(node, implicit_ref=node.ref) or (
                f"doc-figure-{len(self.figures_list)}" if raw_caption else None
            )
            if raw_caption and key:
                self.figures_list.append((key, alt_caption))
            id_attr = f' id="{key}"' if key else ""
            width = node.width_inches or resource.width_inches or self.profile.figures.width_inches
            note = f'<p class="block-note">{self.inline(node.note)}</p>' if node.note else ""
            return (
                f'<figure{id_attr}><img src="{escape(self.image(node.ref))}" alt="{alt_caption}" style="width:{width:g}in">'
                f"<figcaption>{caption}</figcaption></figure>{note}{chart_details(resource)}"
            )
        if isinstance(node, FigureGroupBlock):
            columns = min(node.columns, len(node.subfigures))
            items = []
            details = []
            for idx, sub in enumerate(node.subfigures):
                resource = self.resources.figure(sub.ref)
                sub_raw = self.plan.subfigure_caption(node, idx, resource.caption)
                sub_caption = self.text(sub_raw)
                sub_alt = self.text(sub_raw, inside_link=True)
                sub_key = self._target_anchor(sub, implicit_ref=sub.ref)
                sub_id = f' id="{sub_key}"' if sub_key else ""
                items.append(
                    f'<figure class="subfigure"{sub_id}><img src="{escape(self.image(sub.ref))}" alt="{sub_alt}">'
                    f"<figcaption>{sub_caption}</figcaption></figure>"
                )
                details.append(chart_details(resource))
            raw_caption = self.plan.caption(node)
            caption = self.text(raw_caption)
            key = self._target_anchor(node) or (
                f"doc-figure-{len(self.figures_list)}" if raw_caption else None
            )
            if raw_caption and key:
                self.figures_list.append((key, self.text(raw_caption, inside_link=True)))
            id_attr = f' id="{key}"' if key else ""
            note = f'<p class="block-note">{self.inline(node.note)}</p>' if node.note else ""
            cap_html = f"<figcaption>{caption}</figcaption>" if caption else ""
            return (
                f'<figure class="figure-group"{id_attr}>'
                f'<div class="subfigure-grid" style="grid-template-columns:repeat({columns},1fr)">'
                f'{"".join(items)}</div>{cap_html}</figure>{note}{"".join(details)}'
            )
        if isinstance(node, TableBlock):
            return self.table(node)
        if isinstance(node, FormBlock):
            html = self.form(node)
            anchor = self._target_anchor(node)
            return html.replace("<table", f'<table id="{anchor}"', 1) if anchor else html
        if isinstance(node, FormulaBlock):
            number = self.plan.number(node)
            anchor = self._target_anchor(node)
            id_attr = f' id="{anchor}"' if anchor else ""
            punct = escape(node.punctuation) if node.punctuation else ""
            suffix = f"<span>({escape(number)})</span>" if number else ""
            rendered_notes = [
                self.inline(note, node.explanations_markup, node.explanations_math) for note in node.explanations
            ]
            prefix_label = node.explanations_prefix.rstrip() if node.explanations_prefix else ""
            if rendered_notes and prefix_label:
                rows = [
                    (
                        f'<span class="formula-prefix">{escape(prefix_label)}</span>'
                        if index == 0
                        else "<span></span>"
                    )
                    + f'<p class="formula-explanation">{content}</p>'
                    for index, content in enumerate(rendered_notes)
                ]
                notes = f'<div class="formula-explanations">{"".join(rows)}</div>'
            else:
                notes = "".join(f'<p class="formula-explanation">{content}</p>' for content in rendered_notes)
            return f'<p class="formula"{id_attr}>{escape(node.expression)}{punct}{suffix}</p>{notes}'
        if isinstance(node, CodeBlock):
            return self.code(node)
        if isinstance(node, PageBreakBlock):
            key = self._target_anchor(node)
            id_attr = f' id="{key}"' if key else ""
            return f"<hr{id_attr}>"
        from docgen.components import preview_text

        return f"<p>{escape(preview_text('block', node) or '')}</p>"

    def _band_html(self, band, kind: str, *, zones=None) -> str:
        active = zones if zones is not None else band
        if not active.is_active:
            return ""
        tag = "header" if kind == "header" else "footer"
        cls = f"doc-{kind}"
        inline_styles = []
        if band.border_color:
            width_pt = band.border_width_pt or 0.5
            side = "border-bottom" if kind == "header" else "border-top"
            inline_styles.append(f"{side}:{width_pt:g}pt solid {band.border_color}")
        if active.style is not None:
            extra_css = text_css(active.style)
            if extra_css:
                inline_styles.append(extra_css)
        style_attr = f' style="{";".join(inline_styles)}"' if inline_styles else ""

        def zone_html(name: str) -> str:
            pieces = []
            if active.logo is not None and active.logo.position == name and active.logo.path.is_file():
                dim_css = []
                if active.logo.width_cm is not None:
                    dim_css.append(f"width:{active.logo.width_cm:g}cm")
                if active.logo.height_cm is not None:
                    dim_css.append(f"height:{active.logo.height_cm:g}cm")
                style = f' style="{";".join(dim_css)}"' if dim_css else ""
                pieces.append(f'<img class="doc-band-logo" src="{_file_data_uri(active.logo.path)}" alt=""{style}>')
            text = getattr(active, name)
            if text:
                pieces.append(f"<span>{_band_text_html(text)}</span>")
            return f'<div class="doc-band-{name}">{"".join(pieces)}</div>'

        inner = "".join(zone_html(name) for name in ("left", "center", "right"))
        return f'<{tag} class="{cls}"{style_attr}>{inner}</{tag}>'

    def render(self) -> str:
        parts: list[str | TocSection] = [
            stylesheet(self.profile),
            CHART_STYLE,
            '<article class="docgen-doc">',
        ]
        first_page = self.config.sections[0].page if self.config.sections else None
        active_header = first_page.resolve_header(self.profile) if first_page else self.profile.header
        if active_header.has_first:
            parts.append(self._band_html(active_header, "header", zones=active_header.first))
        elif active_header.has_primary_or_even:
            parts.append(self._band_html(active_header, "header"))
        for index, section in enumerate(self.config.sections):
            if index and (section.page_break_before or section.page is not None):
                parts.append("<hr>")
            if index and section.page is not None and section.page.header is not None:
                sec_header = section.page.resolve_header(self.profile, first_section=False)
                if sec_header.has_primary_or_even:
                    parts.append(self._band_html(sec_header, "header"))
                elif sec_header.has_first:
                    parts.append(self._band_html(sec_header, "header", zones=sec_header.first))
            if section.title:
                if isinstance(section, ContentSection):
                    parts.append(self.heading(section, section.title, section.level, section.include_in_toc))
                elif isinstance(section, (ListOfFiguresSection, ListOfTablesSection, ListOfListingsSection)):
                    parts.append(self.heading(section, section.title, 1, section.include_in_toc))
                else:
                    parts.append(
                        self.heading(
                            section,
                            section.title,
                            1,
                            isinstance(section, (BibliographySection, GlossarySection)),
                        )
                    )
            elif isinstance(section, ContentSection) and section.appendix_status:
                anchor = self._target_anchor(section)
                id_attr = f' id="{anchor}"' if anchor else ""
                parts.append(f'<p class="appendix-label"{id_attr}>{self.text(section.appendix_status)}</p>')
            elif not section.title and (anchor := self._target_anchor(section)):
                parts.append(f'<span id="{anchor}"></span>')
            if isinstance(section, (TocSection, ListOfFiguresSection, ListOfTablesSection, ListOfListingsSection)):
                parts.append(section)
            elif isinstance(section, BibliographySection):
                for number, item in self.citations.used_entries():
                    prefix = section.prefix.format(number=number)
                    entry = self.citations.format_entry(item)
                    parts.append(f'<p class="bibliography">{escape(prefix + entry)}</p>')
            elif isinstance(section, GlossarySection):
                entries = section.ordered_entries()
                if section.layout == "table":
                    rows = "".join(
                        f"<tr><td>{self.text(entry.term)}</td><td>{self.inline(entry.definition)}</td></tr>"
                        for entry in entries
                    )
                    parts.append(f'<table class="resource glossary-table"><tbody>{rows}</tbody></table>')
                else:
                    items = "".join(
                        f"<dt>{self.text(entry.term)}</dt><dd>{self.inline(entry.definition)}</dd>"
                        for entry in entries
                    )
                    parts.append(f'<dl class="glossary">{items}</dl>')
            elif isinstance(section, ContentSection):
                parts.extend(self.block(node) for node in section.content or [])
            else:
                from docgen.components import preview_text

                parts.append(f"<p>{escape(preview_text('section', section) or '')}</p>")
            if section.page is not None and section.page.footer is not None and index < len(self.config.sections) - 1:
                sec_footer = section.page.resolve_footer(self.profile, first_section=(index == 0))
                if sec_footer.has_primary_or_even:
                    parts.append(self._band_html(sec_footer, "footer"))
                elif sec_footer.has_first:
                    parts.append(self._band_html(sec_footer, "footer", zones=sec_footer.first))
        if self.notes:
            parts.append('<hr><ol class="footnotes">' + "".join(self.notes) + "</ol>")
        last_page = next((s.page for s in reversed(self.config.sections) if s.page is not None), None)
        last_is_first = bool(self.config.sections) and len(self.config.sections) == 1
        active_footer = (
            last_page.resolve_footer(self.profile, first_section=last_is_first)
            if last_page
            else self.profile.footer
        )
        if active_footer.has_primary_or_even:
            parts.append(self._band_html(active_footer, "footer"))
        elif active_footer.has_first:
            parts.append(self._band_html(active_footer, "footer", zones=active_footer.first))
        parts.append("</article>")
        def finalize(item) -> str:
            if isinstance(item, TocSection):
                return self.toc(item)
            if isinstance(item, (ListOfFiguresSection, ListOfTablesSection, ListOfListingsSection)):
                return self.object_list(item)
            return item

        return "\n".join(finalize(item) for item in parts)


def render(loaded: LoadedProject, image: Callable[[str], str]) -> str:
    if not isinstance(loaded.config, DocumentConfig):
        raise TypeError("document preview requires DocumentConfig")
    return _Preview(loaded.config, image).render()
