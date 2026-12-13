"""Escaped HTML preview of document structure. Page layout is left to Word."""

from collections.abc import Callable
from html import escape

from docgen.chart_preview import CHART_STYLE, chart_details
from docgen.config.citations import note_fragments
from docgen.config.document import (
    BibliographySection,
    BulletListBlock,
    CodeBlock,
    ContentSection,
    DocumentConfig,
    FigureBlock,
    FigureGroupBlock,
    FormBlock,
    FormulaBlock,
    GlossarySection,
    HeadingBlock,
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


class _Preview:
    def __init__(self, config: DocumentConfig, image: Callable[[str], str]):
        self.config = config
        self.profile = config.style_profile
        self.image = image
        self.plan = plan_document(config)
        self.citations = CitationRegistry.from_document(config)
        self.resources = ResourceRegistry(config.resources)
        self.headings: list[tuple[int, str, str]] = []
        self.notes: list[str] = []

    def text(self, value: str) -> str:
        return escape(self.citations.replace(self.plan.resolve(value)))

    def _span_html(self, content: str, span) -> str:
        if span is None:
            return content
        if span.code:
            content = f"<code>{content}</code>"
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
                self._span_html(self._notes(span.text), span) for span in inline_spans(value, markup)
            )
        fragments = []
        for kind, chunk, span in paragraph_inline_chunks(value, markup, math):
            if kind == "field":
                fragments.append(self._span_html("…", span))
            elif kind == "math":
                fragments.append(self._span_html(f"<i>{escape(chunk)}</i>", span))
            else:
                fragments.append(self._span_html(self._notes(chunk), span))
        return "".join(fragments)

    def _notes(self, value: str) -> str:
        parts = []
        for is_note, text in note_fragments(value, self.config.footnotes):
            if is_note:
                n = len(self.notes) + 1
                self.notes.append(f'<li id="footnote-{n}">{self.text(text)}</li>')
                parts.append(f'<sup><a href="#footnote-{n}">{n}</a></sup>')
            else:
                parts.append(self.text(text))
        return "".join(parts)

    def heading(self, node, value: str, level: int, listed: bool) -> str:
        markup = node.markup if isinstance(node, HeadingBlock) else None
        text = self.inline(value, markup)
        prefix = self.plan.heading_prefix(node) if isinstance(node, (ContentSection, HeadingBlock)) else ""
        is_appendix = isinstance(node, ContentSection) and node.role == "appendix"
        if prefix and not is_appendix:
            text = f"{escape(prefix)} {text}"
        anchor = ""
        if listed:
            key = f"doc-heading-{len(self.headings)}"
            label = self.text(visible_text(value, markup))
            include_prefix = prefix and (not is_appendix or self.plan.settings.appendix_in_toc)
            self.headings.append((level, key, f"{escape(prefix)} {label}" if include_prefix else label))
            anchor = f' id="{key}"'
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
        rows = []
        for index, row in enumerate(block.rows):
            cells = []
            for cell in row:
                text = self.text(cell.text)
                if cell.bold:
                    text = f"<strong>{text}</strong>"
                if cell.italic:
                    text = f"<em>{text}</em>"
                style = [text_css(cell)]
                if cell.signature_line:
                    style.append("border-bottom:1px solid")
                if cell.vertical_alignment:
                    valign = "middle" if cell.vertical_alignment == "center" else cell.vertical_alignment
                    style.append(f"vertical-align:{valign}")
                if block.padding_cm is not None:
                    style.append(f"padding:{block.padding_cm:g}cm")
                span = f' colspan="{cell.column_span}"' if cell.column_span > 1 else ""
                cells.append(f'<td{span} style="{";".join(style)}">{text}</td>')
            height = block.row_heights_cm[index] if block.row_heights_cm else None
            tag = f'<tr style="height:{height:g}cm">' if height else "<tr>"
            rows.append(tag + "".join(cells) + "</tr>")
        return table + "".join(rows) + "</table>"

    def table(self, node: TableBlock) -> str:
        resource = self.resources.table(node.ref)
        markup = node.effective_markup(resource)
        math = node.effective_math(resource)
        result = []
        for part in table_parts(node, resource, self.plan):
            if part.continued:
                result.append("<hr>")
            result.append(f'<table class="resource"><caption>{self.text(part.caption)}</caption>')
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
                is_col_num = r == part.column_number_row
                tag = "th" if is_header else "td"
                result.append("<tr>")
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
        result = []
        lang_attr = f' data-language="{escape(node.language, quote=True)}"' if node.language else ""
        for part in code_parts(node, self.plan):
            if part.continued:
                result.append("<hr>")
            if part.caption:
                result.append(f'<p class="listing-caption">{self.text(part.caption)}</p>')
            body = escape("\n".join(part.lines))
            result.append(f'<pre class="code-block"{lang_attr}><code>{body}</code></pre>')
        return "".join(result)

    def block(self, node) -> str:
        if isinstance(node, ParagraphBlock):
            text = self.inline(node.text, node.markup, node.math)
            css = text_css(node)
            style = f' style="{css}"' if css else ""
            return f"<p{style}>{text}</p>"
        if isinstance(node, HeadingBlock):
            return self.heading(node, node.text, node.level, node.include_in_toc)
        if isinstance(node, (BulletListBlock, NumberedListBlock)):
            lists = self.profile.lists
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
                    return f'<ol class="letter-list" start="{node.start}"{level_attr}{indent}>{items}</ol>'
                items = "".join(f"<li>{self.inline(item, node.markup)}</li>" for item in node.items)
                return f'<ol start="{node.start}"{level_attr}{indent}>{items}</ol>'
            items = "".join(f"<li>{self.inline(item, node.markup)}</li>" for item in node.items)
            return f"<ul{level_attr}{indent}>{items}</ul>"
        if isinstance(node, FigureBlock):
            resource = self.resources.figure(node.ref)
            caption = self.text(self.plan.caption(node, resource.caption))
            width = node.width_inches or resource.width_inches or self.profile.figures.width_inches
            note = f'<p class="block-note">{self.inline(node.note)}</p>' if node.note else ""
            return (
                f'<figure><img src="{escape(self.image(node.ref))}" alt="{caption}" style="width:{width:g}in">'
                f"<figcaption>{caption}</figcaption></figure>{note}{chart_details(resource)}"
            )
        if isinstance(node, FigureGroupBlock):
            columns = min(node.columns, len(node.subfigures))
            items = []
            details = []
            for idx, sub in enumerate(node.subfigures):
                resource = self.resources.figure(sub.ref)
                sub_caption = self.text(self.plan.subfigure_caption(node, idx, resource.caption))
                items.append(
                    f'<figure class="subfigure"><img src="{escape(self.image(sub.ref))}" alt="{sub_caption}">'
                    f"<figcaption>{sub_caption}</figcaption></figure>"
                )
                details.append(chart_details(resource))
            caption = self.text(self.plan.caption(node))
            note = f'<p class="block-note">{self.inline(node.note)}</p>' if node.note else ""
            cap_html = f"<figcaption>{caption}</figcaption>" if caption else ""
            return (
                f'<figure class="figure-group">'
                f'<div class="subfigure-grid" style="grid-template-columns:repeat({columns},1fr)">'
                f'{"".join(items)}</div>{cap_html}</figure>{note}{"".join(details)}'
            )
        if isinstance(node, TableBlock):
            return self.table(node)
        if isinstance(node, FormBlock):
            return self.form(node)
        if isinstance(node, FormulaBlock):
            number = self.plan.number(node)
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
            return f'<p class="formula">{escape(node.expression)}{punct}{suffix}</p>{notes}'
        if isinstance(node, CodeBlock):
            return self.code(node)
        if isinstance(node, PageBreakBlock):
            return "<hr>"
        from docgen.components import preview_text

        return f"<p>{escape(preview_text('block', node) or '')}</p>"

    def render(self) -> str:
        parts: list[str | TocSection] = [
            stylesheet(self.profile),
            CHART_STYLE,
            '<article class="docgen-doc">',
        ]
        for index, section in enumerate(self.config.sections):
            if index and (section.page_break_before or section.page is not None):
                parts.append("<hr>")
            if section.title:
                if isinstance(section, ContentSection):
                    parts.append(self.heading(section, section.title, section.level, section.include_in_toc))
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
                parts.append(f'<p class="appendix-label">{self.text(section.appendix_status)}</p>')
            if isinstance(section, TocSection):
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
        if self.notes:
            parts.append('<hr><ol class="footnotes">' + "".join(self.notes) + "</ol>")
        parts.append("</article>")
        return "\n".join(self.toc(item) if isinstance(item, TocSection) else item for item in parts)


def render(loaded: LoadedProject, image: Callable[[str], str]) -> str:
    if not isinstance(loaded.config, DocumentConfig):
        raise TypeError("document preview requires DocumentConfig")
    return _Preview(loaded.config, image).render()
