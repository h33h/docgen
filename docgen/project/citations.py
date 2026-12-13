"""Resolve a consistent bibliography before placing numbered or author-year citations."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date

from docgen.config.bibliography import (
    AuthoredSource,
    BibliographyStyle,
    LawReference,
    Reference,
    StandardReference,
    WebReference,
)
from docgen.config.citations import (
    CITATION_PATTERN,
    citation_items,
    iter_citation_ids,
    iter_citation_text,
)
from docgen.config.document import DocumentConfig

_INITIAL = re.compile(r"^(?:[A-Za-zА-Яа-яЁё]\.)+(?:[A-Za-zА-Яа-яЁё]\.?)?$|^[A-Za-zА-Яа-яЁё]\.?$")
_YEAR = re.compile(r"\b((?:1[5-9]|20)\d{2})\b")


class CitationError(ValueError):
    pass


def _surname(author: str) -> str:
    cleaned = author.strip()
    if "," in cleaned:
        return cleaned.split(",", 1)[0].strip()
    tokens = cleaned.split()
    if len(tokens) <= 1:
        return cleaned
    if all(_INITIAL.fullmatch(token) for token in tokens[1:]):
        return tokens[0].rstrip(",")
    if _INITIAL.fullmatch(tokens[0]):
        return tokens[-1].rstrip(",")
    if len(tokens) >= 2:
        return tokens[-1].rstrip(",")
    return cleaned


def _author_year_parts(entry: Reference, style: BibliographyStyle) -> tuple[str, str | None]:
    authors: list[str] | None = None
    year: str | None = None
    if isinstance(entry, AuthoredSource):
        authors = entry.authors
        year = str(entry.year)
    elif isinstance(entry, WebReference):
        authors = entry.authors
        year = str(entry.year if entry.year is not None else entry.accessed.year)
        if not authors:
            return (entry.site or entry.title).rstrip("."), year
    elif isinstance(entry, StandardReference):
        return entry.designation, str(entry.year)
    elif isinstance(entry, LawReference):
        if isinstance(entry.adopted, date):
            year = str(entry.adopted.year)
        else:
            match = _YEAR.search(entry.adopted)
            year = match[1] if match else None
        return f"{entry.kind} {entry.number}".strip(), year
    else:
        return entry.id, None

    surnames = [_surname(name) for name in authors]
    limit = style.max_authors if style.max_authors is not None else 2
    if len(surnames) == 1:
        author_label = surnames[0]
    elif len(surnames) <= limit:
        author_label = style.author_separator.join(surnames)
    else:
        author_label = f"{surnames[0]}{style.et_al_label}"
    return author_label, year


def _disambiguation_suffix(index: int) -> str:
    letters = []
    n = index
    while True:
        letters.append(chr(ord("a") + (n % 26)))
        n = n // 26 - 1
        if n < 0:
            break
    return "".join(reversed(letters))


class CitationRegistry:
    def __init__(self, references: list[Reference], style: BibliographyStyle | None = None):
        self._references = {reference.id: reference for reference in references}
        self._style = style or BibliographyStyle()
        self._numbers: dict[str, int] = {}
        self._labels: dict[str, str] = {}
        self._year_suffixes: dict[str, str] = {}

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
        if style.citation_style == "author_year":
            registry._build_author_year_labels()
        return registry

    def _build_author_year_labels(self) -> None:
        raw = {
            key: _author_year_parts(self._references[key], self._style)
            for key in self._numbers
        }
        totals = Counter(pair for pair in raw.values() if pair[1] is not None)
        seen: Counter[tuple[str, str | None]] = Counter()
        self._labels = {}
        self._year_suffixes = {}
        for key, (author, year) in raw.items():
            if year is None:
                self._labels[key] = author
            elif totals[(author, year)] > 1:
                suffix = _disambiguation_suffix(seen[(author, year)])
                seen[(author, year)] += 1
                self._labels[key] = f"{author}, {year}{suffix}"
                self._year_suffixes[key] = suffix
            else:
                self._labels[key] = f"{author}, {year}"

    def _number(self, reference_id: str) -> int:
        if reference_id not in self._references:
            raise CitationError(f"unknown citation: {reference_id}")
        return self._numbers.setdefault(reference_id, len(self._numbers) + 1)

    def _author_year_label(self, reference_id: str) -> str:
        self._number(reference_id)
        if reference_id not in self._labels:
            self._build_author_year_labels()
        return self._labels[reference_id]

    def _format_numeric_group(self, items: list[tuple[int, str | None]]) -> list[str]:
        if self._style.sort_citations:
            items = sorted(items, key=lambda pair: (pair[0], pair[1] is not None, pair[1] or ""))
        if not self._style.collapse_ranges:
            return [
                f"{num}, {self._style.page_label}{page}" if page else str(num)
                for num, page in items
            ]
        # Deduplicate identical entries (e.g. a;b;b;c) before collapsing consecutive ranges.
        deduped = list(dict.fromkeys(items))
        parts: list[str] = []
        run: list[int] = []

        def flush() -> None:
            if not run:
                return
            if len(run) >= 3:
                parts.append(f"{run[0]}\u2013{run[-1]}")
            else:
                parts.extend(str(value) for value in run)
            run.clear()

        for num, page in deduped:
            if page is not None:
                flush()
                parts.append(f"{num}, {self._style.page_label}{page}")
            elif not run or num == run[-1] + 1:
                run.append(num)
            elif num == run[-1]:
                continue
            else:
                flush()
                run.append(num)
        flush()
        return parts

    def replace(self, text: str) -> str:
        def replacement(match: re.Match[str]) -> str:
            prefix = self._style.via_label if match[1].startswith("via:") else ""
            raw_items = list(citation_items(match[1]))
            if self._style.citation_style == "author_year":
                resolved = [
                    (self._number(ref_id), self._author_year_label(ref_id), page)
                    for ref_id, page in raw_items
                ]
                if self._style.sort_citations:
                    resolved.sort(key=lambda item: (item[0], item[2] is not None, item[2] or ""))
                parts = [
                    f"{label}, {self._style.page_label}{page}" if page else label
                    for _, label, page in resolved
                ]
            else:
                numbered = [(self._number(ref_id), page) for ref_id, page in raw_items]
                parts = self._format_numeric_group(numbered)
            group = self._style.citation_separator.join(parts)
            return f"{self._style.citation_open}{prefix}{group}{self._style.citation_close}"

        return CITATION_PATTERN.sub(replacement, text)

    def format_entry(self, entry: Reference) -> str:
        return self._style.format_entry(entry, year_suffix=self._year_suffixes.get(entry.id, ""))

    def used_entries(self) -> list[tuple[int, Reference]]:
        return [(number, self._references[key]) for key, number in self._numbers.items()]
