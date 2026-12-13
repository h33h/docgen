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
    authors: Annotated[list[NonEmptyText], Field(min_length=1)] | None = None
    year: PositiveInt | None = None
    site: NonEmptyText | None = None


class ArticleReference(AuthoredSource):
    type: Literal["article"]
    journal: NonEmptyText
    issue: NonEmptyText | PositiveInt
    pages: PageRange


class ConferenceReference(AuthoredSource):
    type: Literal["conference"]
    proceedings: NonEmptyText
    city: NonEmptyText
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


class LawReference(StructuredSource):
    type: Literal["law"]
    kind: NonEmptyText
    number: NonEmptyText
    adopted: date | NonEmptyText = Field(union_mode="left_to_right")
    source: NonEmptyText
    url: str | None = Field(default=None, pattern=r"^https?://[^\s/]+(?:/\S*)?$")
    accessed: date | None = None

    @model_validator(mode="after")
    def accessed_requires_url(self):
        if self.accessed is not None and self.url is None:
            raise ValueError("law accessed date requires url")
        return self


class PatentReference(AuthoredSource):
    type: Literal["patent"]
    number: NonEmptyText
    country: NonEmptyText
    ipc: NonEmptyText | None = None


Structured = (
    BookReference
    | WebReference
    | ArticleReference
    | ConferenceReference
    | ChapterReference
    | ThesisReference
    | StandardReference
    | LawReference
    | PatentReference
)
Reference = ReferenceConfig | Annotated[Structured, Field(discriminator="type")]
StructuredKind = Literal[
    "book",
    "web",
    "article",
    "conference",
    "chapter",
    "thesis",
    "standard",
    "law",
    "patent",
]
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
    "conference": "{authors}. {title} // {proceedings}. – {city}, {year}. – С. {pages}.",
    "chapter": "{authors}. {title} // {book_title}. – {city} : {publisher}, {year}. – С. {pages}.",
    "thesis": "{authors}. {title} : {degree} / {institution}. – {city}, {year}. – {pages} с.",
    "standard": "{designation}. {title}. – {city} : {publisher}, {year}. – {pages} с.",
    "law": "{title} : {kind} от {adopted} {number_label} // {source}.",
    "patent": "{title} : пат. {number} {country} / {authors}. – {year}.",
}


class BibliographyStyle(StrictModel):
    order: Literal["appearance", "alphabetical"] = "appearance"
    language_order: list[NonEmptyText] = Field(default_factory=list)
    language_groups: list[Annotated[list[NonEmptyText], Field(min_length=1)]] = Field(default_factory=list)
    page_label: str = "с. "
    via_label: str = "цит. по: "
    author_separator: str = ", "
    max_authors: PositiveInt | None = None
    et_al_label: str = " [и др.]"
    citation_style: Literal["numeric", "author_year"] = "numeric"
    sort_citations: bool = False
    collapse_ranges: bool = False
    citation_open: str = "["
    citation_close: str = "]"
    citation_separator: str = "; "
    templates: dict[StructuredKind, NonEmptyText] = Field(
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

    def format_authors(self, authors: list[str]) -> str:
        if self.max_authors is not None and len(authors) > self.max_authors:
            shown = self.author_separator.join(authors[: self.max_authors])
            return f"{shown}{self.et_al_label}"
        return self.author_separator.join(authors)

    def format_entry(self, entry: Reference, *, year_suffix: str = "") -> str:
        text = self._format_source(entry, year_suffix=year_suffix)
        if entry.repository_url and entry.repository_url not in text:
            return f"{text} – URL: {entry.repository_url}"
        return text

    def _format_source(self, entry: Reference, *, year_suffix: str = "") -> str:
        if isinstance(entry, ReferenceConfig):
            return entry.text
        fields = entry.model_dump(include=_FIELDS[entry.type])
        if isinstance(entry, AuthoredSource):
            fields["authors"] = self.format_authors(entry.authors)
        if isinstance(entry, WebReference):
            fields["accessed"] = entry.accessed.strftime("%d.%m.%Y")
            fields["authors"] = self.format_authors(entry.authors) if entry.authors else ""
            fields["year"] = entry.year if entry.year is not None else ""
            fields["site"] = entry.site or ""
        if isinstance(entry, LawReference):
            fields["adopted"] = (
                entry.adopted.strftime("%d.%m.%Y") if isinstance(entry.adopted, date) else entry.adopted
            )
            fields["url"] = entry.url or ""
            fields["accessed"] = entry.accessed.strftime("%d.%m.%Y") if entry.accessed else ""
        if isinstance(entry, PatentReference):
            fields["ipc"] = entry.ipc or ""
        if year_suffix and fields.get("year") not in (None, ""):
            fields["year"] = f"{fields['year']}{year_suffix}"
        if entry.type in self.templates:
            return self.templates[entry.type].format_map(fields)
        # Default labels supply their own end punctuation.
        for key in ("authors", "title", "site", "source", "journal", "proceedings", "book_title", "designation"):
            if isinstance(fields.get(key), str):
                fields[key] = fields[key].rstrip(".")
        if isinstance(entry, WebReference):
            parts = []
            if entry.authors:
                parts.append(f"{fields['authors']}.")
            title_part = fields["title"]
            if entry.site:
                title_part = f"{title_part} // {fields['site']}"
            parts.append(f"{title_part}.")
            head = " ".join(parts)
            year_part = f" – {fields['year']}." if fields["year"] != "" else ""
            return f"{head}{year_part} – URL: {fields['url']} (дата обращения: {fields['accessed']})."
        if isinstance(entry, LawReference):
            number = entry.number.strip()
            number_label = number if number.startswith("№") else f"№ {number}"
            base = _DEFAULTS["law"].format_map({**fields, "number_label": number_label})
            if entry.url:
                if entry.accessed:
                    return f"{base} – URL: {fields['url']} (дата обращения: {fields['accessed']})."
                return f"{base} – URL: {fields['url']}."
            return base
        if isinstance(entry, PatentReference):
            if entry.ipc:
                ipc = fields["ipc"].strip()
                ipc_label = ipc if ipc.upper().startswith("МПК") else f"МПК {ipc}"
                return (
                    f"{fields['title']} : пат. {fields['number']} {fields['country']} : "
                    f"{ipc_label} / {fields['authors']}. – {fields['year']}."
                )
            return _DEFAULTS["patent"].format_map(fields)
        return _DEFAULTS[entry.type].format_map(fields)
