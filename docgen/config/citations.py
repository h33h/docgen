"""Shared traversal and syntax for inline references and grouped citations."""

import re
from collections.abc import Iterator

from docgen.project.markdown import inline_spans

from .document import (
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
    NumberedListBlock,
    ParagraphBlock,
    TableBlock,
)

CITATION_PATTERN = re.compile(r"\{\{cite:([^{}]*)\}\}")
FOOTNOTE_PATTERN = re.compile(r"\{\{footnote:([\w.-]+)\}\}")
_ITEM = re.compile(r"([\w.-]+)(?:@([1-9]\d*(?:[–-][1-9]\d*)?))?")


def note_fragments(text: str, notes: dict[str, str]) -> Iterator[tuple[bool, str]]:
    """Interleave notes with surrounding prose, preserving first use of citations."""
    for index, value in enumerate(FOOTNOTE_PATTERN.split(text)):
        if index % 2:
            if value not in notes:
                raise ValueError(f"unknown footnote: {value}")
            yield True, notes[value]
        else:
            if "{{footnote:" in value:
                raise ValueError(f"invalid footnote in {text!r}")
            yield False, value


def _inline_text(
    text: str, markup: str | None, math: str | None, footnotes: dict[str, str]
) -> Iterator[str]:
    from docgen.project.markdown import paragraph_inline_chunks

    if not math:
        for span in inline_spans(text, markup):
            for _, value in note_fragments(span.text, footnotes):
                yield value
        return
    for kind, value, _ in paragraph_inline_chunks(text, markup, math):
        if kind == "text":
            for _, fragment in note_fragments(value, footnotes):
                yield fragment


def iter_citation_text(config: DocumentConfig) -> Iterator[str]:
    for text in _citation_text(config):
        if "{{footnote:" in text:
            raise ValueError("footnotes are only supported in paragraphs, lists, table cells, and formula explanations")
        yield text


def _block_citation_text(block, config: DocumentConfig, tables: dict, figure_captions: dict) -> Iterator[str]:
    if isinstance(block, ParagraphBlock):
        yield from _inline_text(block.text, block.markup, block.math, config.footnotes)
    elif isinstance(block, BlockquoteBlock):
        yield from _inline_text(block.text, block.markup, block.math, config.footnotes)
        if block.attribution:
            yield from _inline_text(block.attribution, block.markup, block.math, config.footnotes)
    elif isinstance(block, CalloutBlock):
        if block.title:
            for span in inline_spans(block.title, block.markup):
                yield span.text
        if block.text is not None:
            yield from _inline_text(block.text, block.markup, block.math, config.footnotes)
        elif block.content:
            for child in block.content:
                yield from _block_citation_text(child, config, tables, figure_captions)
    elif isinstance(block, (BulletListBlock, NumberedListBlock)):
        for item in block.items:
            yield from _inline_text(item, block.markup, None, config.footnotes)
    elif isinstance(block, HeadingBlock):
        for span in inline_spans(block.text, block.markup):
            yield span.text
    elif isinstance(block, FormBlock):
        for row in block.rows:
            for cell in row:
                if cell.text:
                    yield from _inline_text(
                        cell.text, block.effective_markup(cell), block.effective_math(cell), config.footnotes
                    )
    elif isinstance(block, FormulaBlock):
        for explanation in block.explanations:
            yield from _inline_text(
                explanation, block.explanations_markup, block.explanations_math, config.footnotes
            )
    elif isinstance(block, CodeBlock):
        if block.caption:
            yield block.caption
    elif isinstance(block, FigureBlock):
        caption = block.caption if block.caption is not None else figure_captions.get(block.ref)
        if caption:
            yield caption
        if block.note:
            yield from _inline_text(block.note, None, None, config.footnotes)
    elif isinstance(block, FigureGroupBlock):
        for sub in block.subfigures:
            sub_caption = sub.caption if sub.caption is not None else figure_captions.get(sub.ref)
            if sub_caption:
                yield sub_caption
        if block.caption:
            yield block.caption
        if block.note:
            yield from _inline_text(block.note, None, None, config.footnotes)
    elif isinstance(block, TableBlock):
        table = tables[block.ref]
        caption = block.caption if block.caption is not None else table.caption
        if caption:
            yield caption
        markup = block.effective_markup(table)
        math = block.effective_math(table)
        rows = ([table.headers] if table.headers is not None else []) + table.rows
        for row in rows:
            for cell in row:
                yield from _inline_text(cell, markup, math, config.footnotes)
        if block.note:
            yield from _inline_text(block.note, markup, math, config.footnotes)


def _citation_text(config: DocumentConfig) -> Iterator[str]:
    """Visit each text location in the same order used to build the document."""
    tables = {item.id: item for item in config.resources.tables}
    figure_captions = {item.id: item.caption for item in config.resources.figures}
    for section in config.sections:
        if section.title:
            yield section.title
        if isinstance(section, ContentSection) and section.appendix_status:
            yield section.appendix_status
        if isinstance(section, GlossarySection):
            for entry in section.ordered_entries():
                yield entry.term
                yield from _inline_text(entry.definition, None, None, config.footnotes)
            continue
        if not isinstance(section, ContentSection) or section.content is None:
            continue
        for block in section.content:
            yield from _block_citation_text(block, config, tables, figure_captions)


def parse_citation_group(group: str) -> tuple[bool, str | None, list[tuple[str, str | None]]]:
    """Parse a citation payload into (is_via, modifier, [(ref_id, pages), ...])."""
    modifier: str | None = None
    body = group
    if "|" in group:
        if group.count("|") > 1:
            raise ValueError(f"invalid citation modifier: {group}")
        body, modifier = group.split("|", 1)
        if modifier != "narrative":
            raise ValueError(f"unsupported citation modifier: {modifier!r}")
    via = body.startswith("via:")
    if via and modifier == "narrative":
        raise ValueError(f"narrative citation cannot use via: {group}")
    items: list[tuple[str, str | None]] = []
    for value in body.removeprefix("via:").split(";"):
        item = _ITEM.fullmatch(value.strip())
        if not item:
            raise ValueError(f"invalid citation: {group}")
        pages = item[2]
        if pages is not None and ("-" in pages or "–" in pages):
            start, end = re.split(r"[–-]", pages, maxsplit=1)
            if int(start) > int(end):
                raise ValueError(f"invalid citation page range: {group}")
        items.append((item[1], pages))
    return via, modifier, items


def citation_items(group: str) -> Iterator[tuple[str, str | None]]:
    _, _, items = parse_citation_group(group)
    yield from items


def iter_citation_ids(text: str) -> Iterator[str]:
    if "{{cite:" in CITATION_PATTERN.sub("", text):
        raise ValueError(f"invalid citation in {text!r}")
    for match in CITATION_PATTERN.finditer(text):
        for reference_id, _ in citation_items(match[1]):
            yield reference_id


def used_footnote_ids(config: DocumentConfig) -> set[str]:
    """Return every footnote key actually referenced anywhere in the document."""
    used: set[str] = set()
    tables = {item.id: item for item in config.resources.tables}

    def collect(text: str) -> None:
        used.update(FOOTNOTE_PATTERN.findall(text))

    def collect_block(block) -> None:
        if isinstance(block, ParagraphBlock):
            collect(block.text)
        elif isinstance(block, BlockquoteBlock):
            collect(block.text)
            if block.attribution:
                collect(block.attribution)
        elif isinstance(block, CalloutBlock):
            if block.text is not None:
                collect(block.text)
            elif block.content:
                for child in block.content:
                    collect_block(child)
        elif isinstance(block, (BulletListBlock, NumberedListBlock)):
            for item in block.items:
                collect(item)
        elif isinstance(block, FormulaBlock):
            for explanation in block.explanations:
                collect(explanation)
        elif isinstance(block, FormBlock):
            for row in block.rows:
                for cell in row:
                    if cell.text:
                        collect(cell.text)
        elif isinstance(block, TableBlock):
            table = tables[block.ref]
            rows = ([table.headers] if table.headers is not None else []) + table.rows
            for row in rows:
                for cell in row:
                    collect(cell)
            if block.note:
                collect(block.note)
        elif isinstance(block, (FigureBlock, FigureGroupBlock)) and block.note:
            collect(block.note)

    for section in config.sections:
        if isinstance(section, GlossarySection):
            for entry in section.ordered_entries():
                collect(entry.definition)
            continue
        if not isinstance(section, ContentSection) or section.content is None:
            continue
        for block in section.content:
            collect_block(block)
    return used
