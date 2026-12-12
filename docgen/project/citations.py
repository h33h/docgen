"""Resolve a consistent bibliography before placing numbered citations."""

from __future__ import annotations

import re

from docgen.config.bibliography import BibliographyStyle, Reference
from docgen.config.citations import (
    CITATION_PATTERN,
    citation_items,
    iter_citation_ids,
    iter_citation_text,
)
from docgen.config.document import DocumentConfig


class CitationError(ValueError):
    pass


class CitationRegistry:
    def __init__(self, references: list[Reference], style: BibliographyStyle | None = None):
        self._references = {reference.id: reference for reference in references}
        self._style = style or BibliographyStyle()
        self._numbers: dict[str, int] = {}

    @classmethod
    def from_document(cls, config: DocumentConfig) -> CitationRegistry:
        style = config.bibliography_style
        registry = cls(config.references, style)
        for text in iter_citation_text(config):
            for reference_id in iter_citation_ids(text):
                registry._number(reference_id)

        order = style.language_groups or [[language] for language in style.language_order]
        groups = {language: index for index, group in enumerate(order) for language in group}

        def sort_key(key: str):
            entry = registry._references[key]
            # Python's stable sort retains first use when language and order keys match.
            label = style.format_entry(entry).casefold() if style.order == "alphabetical" else ""
            return groups.get(entry.language, len(groups)), label

        ordered = sorted(registry._numbers, key=sort_key)
        registry._numbers = {key: number for number, key in enumerate(ordered, start=1)}
        return registry

    def _number(self, reference_id: str) -> int:
        if reference_id not in self._references:
            raise CitationError(f"unknown citation: {reference_id}")
        return self._numbers.setdefault(reference_id, len(self._numbers) + 1)

    def replace(self, text: str) -> str:
        def replacement(match: re.Match[str]) -> str:
            prefix = self._style.via_label if match[1].startswith("via:") else ""
            parts = []
            for reference_id, page in citation_items(match[1]):
                locator = f", {self._style.page_label}{page}" if page else ""
                parts.append(f"{self._number(reference_id)}{locator}")
            group = self._style.citation_separator.join(parts)
            return f"{self._style.citation_open}{prefix}{group}{self._style.citation_close}"

        return CITATION_PATTERN.sub(replacement, text)

    def used_entries(self) -> list[tuple[int, Reference]]:
        return [(number, self._references[key]) for key, number in self._numbers.items()]
