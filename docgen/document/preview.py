"""Escaped HTML preview of document structure. Page layout is left to Word."""

from collections.abc import Callable
from html import escape

from docgen.chart_preview import CHART_STYLE, chart_details
from docgen.config.citations import note_fragments
from docgen.config.document import (
    BibliographySection,
    BulletListBlock,
    ContentSection,
    DocumentConfig,
    FigureBlock,
    FormBlock,
    FormulaBlock,
    HeadingBlock,
    NumberedListBlock,
    PageBreakBlock,
    ParagraphBlock,
    TableBlock,
    TocSection,
)
from docgen.config.loader import LoadedProject
from docgen.config.numbering import plan_document
from docgen.project.markdown import inline_spans, paragraph_inline_chunks, visible_text
from docgen.resources import ResourceRegistry

from .citations import CitationRegistry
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

    def inline(self, value: str, markup=None) -> str:
        return "".join(self._span_html(self._notes(span.text), span) for span in inline_spans(value, markup))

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
        number = self.plan.number(node)
        if number:
            if node.role == "appendix":
                number = f"{self.plan.settings.appendix_label} {number}"
            text = f"{escape(number)} {text}"
        anchor = ""
        if listed:
            key = f"doc-heading-{len(self.headings)}"
            label = self.text(visible_text(value, markup))
            self.headings.append((level, key, f"{escape(number)} {label}" if number else label))
            anchor = f' id="{key}"'
        align = (
            node.title_alignment
            if isinstance(node, ContentSection)
            else (node.alignment if isinstance(node, HeadingBlock) else None)
        )
        style = f' style="text-align:{align.value}"' if align else ""
        return f"<h{level}{anchor}{style}>{text}</h{level}>"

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
                tag = "th" if r == 0 and resource.headers else "td"
                result.append("<tr>")
                for c, value in enumerate(row):
                    attrs = attributes.get((r, c), "")
                    if attrs is None:
                        continue
                    if node.column_alignments:
                        attrs += f' style="text-align:{node.column_alignments[c].value}"'
                    result.append(f"<{tag}{attrs}>{escape(value)}</{tag}>")
                result.append("</tr>")
            result.append("</table>")
        return "".join(result)

    def block(self, node) -> str:
        if isinstance(node, ParagraphBlock):
            fragments = []
            for kind, value, span in paragraph_inline_chunks(node.text, node.markup, node.math):
                if kind == "field":
                    fragments.append(self._span_html("…", span))
                elif kind == "math":
                    fragments.append(self._span_html(f"<i>{escape(value)}</i>", span))
                else:
                    fragments.append(self._span_html(self._notes(value), span))
            text = "".join(fragments)
            css = text_css(node)
            style = f' style="{css}"' if css else ""
            return f"<p{style}>{text}</p>"
        if isinstance(node, HeadingBlock):
            return self.heading(node, node.text, node.level, node.include_in_toc)
        if isinstance(node, (BulletListBlock, NumberedListBlock)):
            items = "".join(f"<li>{self.inline(item, node.markup)}</li>" for item in node.items)
            indent = (
                f' style="margin-left:{node.level * self.profile.lists.level_indent_cm:g}cm"'
                if node.level
                else ""
            )
            if isinstance(node, NumberedListBlock):
                return f'<ol start="{node.start}"{indent}>{items}</ol>'
            return f"<ul{indent}>{items}</ul>"
        if isinstance(node, FigureBlock):
            resource = self.resources.figure(node.ref)
            caption = self.text(self.plan.caption(node, resource.caption))
            width = node.width_inches or resource.width_inches or self.profile.figures.width_inches
            return (
                f'<figure><img src="{escape(self.image(node.ref))}" alt="{caption}" style="width:{width:g}in">'
                f"<figcaption>{caption}</figcaption></figure>{chart_details(resource)}"
            )
        if isinstance(node, TableBlock):
            return self.table(node)
        if isinstance(node, FormBlock):
            return self.form(node)
        if isinstance(node, FormulaBlock):
            number = self.plan.number(node)
            suffix = f"<span>({escape(number)})</span>" if number else ""
            notes = "".join(f"<p>{self.text(note)}</p>" for note in node.explanations)
            return f'<p class="formula">{escape(node.expression)}{suffix}</p>{notes}'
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
                        self.heading(section, section.title, 1, isinstance(section, BibliographySection))
                    )
            if isinstance(section, TocSection):
                parts.append(section)
            elif isinstance(section, BibliographySection):
                for number, item in self.citations.used_entries():
                    prefix = section.prefix.format(number=number)
                    entry = self.config.bibliography_style.format_entry(item)
                    parts.append(f'<p class="bibliography">{escape(prefix + entry)}</p>')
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
