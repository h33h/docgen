"""Checked source metadata and reusable, declarative bibliography formatting."""

import re
from datetime import date
from string import Formatter
from typing import Annotated, Literal, get_args

from pydantic import AfterValidator, Field, PositiveInt, model_validator

from .common import StrictModel

NonEmptyText = Annotated[str, Field(pattern=r"\S")]


def _page_range(value: str) -> str:
    match = re.fullmatch(r"([1-9]\d*)(?:[–-]([1-9]\d*))?", value)
    if not match or (match[2] and int(match[2]) < int(match[1])):
        raise ValueError("pages must be a positive number or an increasing page range")
    return value


PageRange = Annotated[str, AfterValidator(_page_range)]


class Source(StrictModel):
    id: str
    language: str | None = None
    repository_url: str | None = Field(default=None, pattern=r"^https?://[^\s/]+(?:/\S*)?$")


class ReferenceConfig(Source):
    text: str


class StructuredSource(Source):
    title: NonEmptyText

    @property
    def text(self) -> str:
        return BibliographyStyle().format_entry(self)


class AuthoredSource(StructuredSource):
    authors: list[NonEmptyText] = Field(min_length=1)
    year: PositiveInt


class BookReference(AuthoredSource):
    type: Literal["book"]
    city: NonEmptyText
    publisher: NonEmptyText
    pages: PositiveInt


class WebReference(StructuredSource):
    type: Literal["web"]
    url: str = Field(pattern=r"^https?://[^\s/]+(?:/\S*)?$")
    accessed: date


class ArticleReference(AuthoredSource):
    type: Literal["article"]
    journal: NonEmptyText
    issue: NonEmptyText | PositiveInt
    pages: PageRange


class ChapterReference(AuthoredSource):
    type: Literal["chapter"]
    book_title: NonEmptyText
    city: NonEmptyText
    publisher: NonEmptyText
    pages: PageRange


class ThesisReference(AuthoredSource):
    type: Literal["thesis"]
    degree: NonEmptyText
    institution: NonEmptyText
    city: NonEmptyText
    pages: PositiveInt


class StandardReference(StructuredSource):
    type: Literal["standard"]
    designation: NonEmptyText
    city: NonEmptyText
    publisher: NonEmptyText
    year: PositiveInt
    pages: PositiveInt


Structured = (
    BookReference | WebReference | ArticleReference | ChapterReference | ThesisReference | StandardReference
)
Reference = ReferenceConfig | Annotated[Structured, Field(discriminator="type")]
_FIELDS = {
    get_args(model.model_fields["type"].annotation)[0]: set(model.model_fields)
    - set(Source.model_fields)
    - {"type"}
    for model in get_args(Structured)
}
_DEFAULTS = {
    "book": "{authors}. {title}. – {city} : {publisher}, {year}. – {pages} с.",
    "web": "{title}. – URL: {url} (дата обращения: {accessed}).",
    "article": "{authors}. {title} // {journal}. – {year}. – № {issue}. – С. {pages}.",
    "chapter": "{authors}. {title} // {book_title}. – {city} : {publisher}, {year}. – С. {pages}.",
    "thesis": "{authors}. {title} : {degree} / {institution}. – {city}, {year}. – {pages} с.",
    "standard": "{designation}. {title}. – {city} : {publisher}, {year}. – {pages} с.",
}


class BibliographyStyle(StrictModel):
    order: Literal["appearance", "alphabetical"] = "appearance"
    language_order: list[NonEmptyText] = Field(default_factory=list)
    language_groups: list[Annotated[list[NonEmptyText], Field(min_length=1)]] = Field(default_factory=list)
    page_label: str = "с. "
    via_label: str = "цит. по: "
    author_separator: str = ", "
    citation_open: str = "["
    citation_close: str = "]"
    citation_separator: str = "; "
    templates: dict[Literal["book", "web", "article", "chapter", "thesis", "standard"], NonEmptyText] = Field(
        default_factory=dict,
    )

    @model_validator(mode="after")
    def languages_are_unique(self):
        if self.language_groups and self.language_order:
            raise ValueError("choose language_order or language_groups")
        languages = self.language_order or [lang for group in self.language_groups for lang in group]
        if len(set(languages)) != len(languages):
            raise ValueError("language_order or language_groups contains duplicates")
        return self

    @model_validator(mode="after")
    def templates_use_known_fields(self):
        for kind, template in self.templates.items():
            try:
                fields = [part for part in Formatter().parse(template) if part[1] is not None]
            except ValueError as exc:
                raise ValueError(f"invalid {kind} template: {exc}") from exc
            if not fields or any(name not in _FIELDS[kind] or spec or conv for _, name, spec, conv in fields):
                valid = ", ".join(sorted(_FIELDS[kind]))
                raise ValueError(f"invalid {kind} template, use simple fields from {valid}")
        return self

    def format_entry(self, entry: Reference) -> str:
        text = self._format_source(entry)
        if entry.repository_url and entry.repository_url not in text:
            return f"{text} – URL: {entry.repository_url}"
        return text

    def _format_source(self, entry: Reference) -> str:
        if isinstance(entry, ReferenceConfig):
            return entry.text
        fields = entry.model_dump(include=_FIELDS[entry.type])
        if isinstance(entry, AuthoredSource):
            fields["authors"] = self.author_separator.join(entry.authors)
        if isinstance(entry, WebReference):
            fields["accessed"] = entry.accessed.strftime("%d.%m.%Y")
        if entry.type in self.templates:
            return self.templates[entry.type].format_map(fields)
        # Default labels supply their own end punctuation.
        for key in ("authors", "title"):
            if key in fields:
                fields[key] = fields[key].rstrip(".")
        return _DEFAULTS[entry.type].format_map(fields)
