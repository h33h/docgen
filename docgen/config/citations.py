"""Shared traversal and syntax for inline references and grouped citations."""

import re
from collections.abc import Iterator

from docgen.project.markdown import inline_spans

from .document import (
    BulletListBlock,
    ContentSection,
    DocumentConfig,
    FigureBlock,
    FormBlock,
    FormulaBlock,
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


def iter_citation_text(config: DocumentConfig) -> Iterator[str]:
    for text in _citation_text(config):
        if "{{footnote:" in text:
            raise ValueError("footnotes are only supported in paragraphs and lists")
        yield text


def _citation_text(config: DocumentConfig) -> Iterator[str]:
    """Visit each text location in the same order used to build the document."""
    captions = {("table", item.id): item.caption for item in config.resources.tables} | {
        ("figure", item.id): item.caption for item in config.resources.figures
    }
    for section in config.sections:
        if section.title:
            yield section.title
        if not isinstance(section, ContentSection) or section.content is None:
            continue
        for block in section.content:
            if isinstance(block, (ParagraphBlock, BulletListBlock, NumberedListBlock)):
                texts = [block.text] if isinstance(block, ParagraphBlock) else block.items
                for text in texts:
                    for span in inline_spans(text, block.markup):
                        for _, value in note_fragments(span.text, config.footnotes):
                            yield value
            elif isinstance(block, HeadingBlock):
                for span in inline_spans(block.text, block.markup):
                    yield span.text
            elif isinstance(block, FormBlock):
                for row in block.rows:
                    for cell in row:
                        yield cell.text
            elif isinstance(block, FormulaBlock):
                yield from block.explanations
            elif isinstance(block, (FigureBlock, TableBlock)):
                caption = (
                    block.caption if block.caption is not None else captions.get((block.type, block.ref))
                )
                if caption:
                    yield caption


def citation_items(group: str) -> Iterator[tuple[str, str | None]]:
    for value in group.removeprefix("via:").split(";"):
        item = _ITEM.fullmatch(value.strip())
        if not item:
            raise ValueError(f"invalid citation: {group}")
        pages = item[2]
        if pages is not None and ("-" in pages or "–" in pages):
            start, end = re.split(r"[–-]", pages, maxsplit=1)
            if int(start) > int(end):
                raise ValueError(f"invalid citation page range: {group}")
        yield item[1], pages


def iter_citation_ids(text: str) -> Iterator[str]:
    if "{{cite:" in CITATION_PATTERN.sub("", text):
        raise ValueError(f"invalid citation in {text!r}")
    for match in CITATION_PATTERN.finditer(text):
        for reference_id, _ in citation_items(match[1]):
            yield reference_id
