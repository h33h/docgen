"""Checked source metadata and reusable, declarative bibliography formatting."""

from __future__ import annotations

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
    doi: NonEmptyText | None = None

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
    volume: NonEmptyText | PositiveInt | None = None
    edition: NonEmptyText | PositiveInt | None = None
    isbn: NonEmptyText | None = None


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
    issue: NonEmptyText | PositiveInt | None = None
    pages: PageRange
    volume: NonEmptyText | PositiveInt | None = None
    issn: NonEmptyText | None = None

    @model_validator(mode="after")
    def issue_or_volume_required(self):
        if self.issue is None and self.volume is None:
            raise ValueError("article reference requires issue or volume")
        return self


class ConferenceReference(AuthoredSource):
    type: Literal["conference"]
    proceedings: NonEmptyText
    city: NonEmptyText
    pages: PageRange
    volume: NonEmptyText | PositiveInt | None = None
    isbn: NonEmptyText | None = None
    issn: NonEmptyText | None = None


class ChapterReference(AuthoredSource):
    type: Literal["chapter"]
    book_title: NonEmptyText
    city: NonEmptyText
    publisher: NonEmptyText
    pages: PageRange
    volume: NonEmptyText | PositiveInt | None = None
    edition: NonEmptyText | PositiveInt | None = None
    isbn: NonEmptyText | None = None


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
    edition: NonEmptyText | PositiveInt | None = None
    isbn: NonEmptyText | None = None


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
BibliographyPreset = Literal["gost", "apa7", "ieee", "harvard", "vancouver"]

_FIELDS = {
    get_args(model.model_fields["type"].annotation)[0]: set(model.model_fields)
    - set(Source.model_fields)
    - {"type"}
    for model in get_args(Structured)
}

_PRESET_DEFAULTS: dict[BibliographyPreset, dict] = {
    "gost": {
        "order": "appearance",
        "page_label": "с. ",
        "via_label": "цит. по: ",
        "author_separator": ", ",
        "max_authors": 3,
        "et_al_label": " [и др.]",
        "citation_style": "numeric",
        "citation_open": "[",
        "citation_close": "]",
        "citation_separator": "; ",
    },
    "apa7": {
        "order": "alphabetical",
        "page_label": "p. ",
        "via_label": "as cited in ",
        "author_separator": " & ",
        "max_authors": 2,
        "et_al_label": " et al.",
        "citation_style": "author_year",
        "citation_open": "(",
        "citation_close": ")",
        "citation_separator": "; ",
    },
    "ieee": {
        "order": "appearance",
        "page_label": "p. ",
        "via_label": "cited in ",
        "author_separator": ", ",
        "max_authors": 3,
        "et_al_label": " et al.",
        "citation_style": "numeric",
        "sort_citations": True,
        "collapse_ranges": True,
        "citation_open": "[",
        "citation_close": "]",
        "citation_separator": ", ",
    },
    "harvard": {
        "order": "alphabetical",
        "page_label": "p. ",
        "via_label": "cited in ",
        "author_separator": " and ",
        "max_authors": 2,
        "et_al_label": " et al.",
        "citation_style": "author_year",
        "citation_open": "(",
        "citation_close": ")",
        "citation_separator": "; ",
    },
    "vancouver": {
        "order": "appearance",
        "page_label": "p. ",
        "via_label": "cited in ",
        "author_separator": ", ",
        "max_authors": 6,
        "et_al_label": ", et al.",
        "citation_style": "numeric",
        "sort_citations": True,
        "collapse_ranges": True,
        "citation_open": "(",
        "citation_close": ")",
        "citation_separator": ",",
    },
}


def _validate_templates(templates: dict[StructuredKind, NonEmptyText]) -> None:
    for kind, template in templates.items():
        try:
            fields = [part for part in Formatter().parse(template) if part[1] is not None]
        except ValueError as exc:
            raise ValueError(f"invalid {kind} template: {exc}") from exc
        if not fields or any(name not in _FIELDS[kind] or spec or conv for _, name, spec, conv in fields):
            valid = ", ".join(sorted(_FIELDS[kind]))
            raise ValueError(f"invalid {kind} template, use simple fields from {valid}")


def _sentence(value: object) -> str:
    text = str(value)
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _join_label(label: str, value: object) -> str:
    return f"{label.rstrip()} {value}"


def _join_suffix(value: object, suffix: str) -> str:
    return f"{value} {suffix.lstrip()}"


def _join_et_al(shown: str, et_al: str) -> str:
    if not et_al:
        return shown
    if et_al[0].isspace() or et_al[0] in ",;":
        return f"{shown}{et_al}"
    return f"{shown} {et_al}"


def _format_doi_url(doi: str) -> str:
    cleaned = doi.strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return f"https://doi.org/{cleaned}"


class BibliographyLocaleStyle(StrictModel):
    page_label: str | None = None
    pages_prefix: str | None = None
    pages_suffix: str | None = None
    accessed_label: str | None = None
    volume_label: str | None = None
    issue_label: str | None = None
    patent_label: str | None = None
    ipc_label: str | None = None
    author_separator: str | None = None
    max_authors: PositiveInt | None = None
    et_al_label: str | None = None
    date_format: str | None = None
    templates: dict[StructuredKind, NonEmptyText] = Field(default_factory=dict)

    @model_validator(mode="after")
    def templates_use_known_fields(self):
        _validate_templates(self.templates)
        return self


class BibliographyStyle(StrictModel):
    preset: BibliographyPreset | None = None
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
    templates: dict[StructuredKind, NonEmptyText] = Field(default_factory=dict)
    locale_overrides: dict[NonEmptyText, BibliographyLocaleStyle] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def apply_preset_defaults(cls, data):
        if isinstance(data, dict) and data.get("preset") in _PRESET_DEFAULTS:
            preset = data["preset"]
            return {**_PRESET_DEFAULTS[preset], **data}
        return data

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
        _validate_templates(self.templates)
        return self

    def locale_for(self, entry: Reference) -> BibliographyLocaleStyle | None:
        if not self.locale_overrides or not entry.language:
            return None
        lang = entry.language.strip()
        if lang in self.locale_overrides:
            return self.locale_overrides[lang]
        lowered = lang.casefold()
        for key, value in self.locale_overrides.items():
            if key.casefold() == lowered:
                return value
        primary = lowered.split("-", 1)[0].split("_", 1)[0]
        for key, value in self.locale_overrides.items():
            if key.casefold() == primary:
                return value
        return None

    def page_label_for(self, entry: Reference) -> str:
        loc = self.locale_for(entry)
        label = loc.page_label if (loc and loc.page_label is not None) else self.page_label
        if label and not label[-1].isspace() and label[-1] in ".:":
            return label + " "
        return label

    def format_authors(self, authors: list[str], *, locale: BibliographyLocaleStyle | None = None) -> str:
        sep = locale.author_separator if (locale and locale.author_separator is not None) else self.author_separator
        max_a = locale.max_authors if (locale and locale.max_authors is not None) else self.max_authors
        et_al = locale.et_al_label if (locale and locale.et_al_label is not None) else self.et_al_label
        if max_a is not None and len(authors) > max_a:
            shown = sep.join(authors[:max_a])
            return _join_et_al(shown, et_al)
        return sep.join(authors)

    def format_entry(self, entry: Reference, *, year_suffix: str = "") -> str:
        text = self._format_source(entry, year_suffix=year_suffix)
        if entry.repository_url and entry.repository_url not in text:
            return f"{text} – URL: {entry.repository_url}"
        return text

    def _format_source(self, entry: Reference, *, year_suffix: str = "") -> str:
        if isinstance(entry, ReferenceConfig):
            return entry.text
        locale = self.locale_for(entry)
        date_fmt = (locale.date_format if locale and locale.date_format else None) or (
            "%Y-%m-%d" if self.preset in {"apa7", "ieee", "harvard", "vancouver"} else "%d.%m.%Y"
        )
        fields = entry.model_dump(include=_FIELDS[entry.type])
        for opt in ("doi", "volume", "issue", "edition", "isbn", "issn"):
            if opt in fields and fields[opt] is None:
                fields[opt] = ""
        if isinstance(entry, AuthoredSource):
            fields["authors"] = self.format_authors(entry.authors, locale=locale)
        if isinstance(entry, WebReference):
            fields["accessed"] = entry.accessed.strftime(date_fmt)
            fields["authors"] = self.format_authors(entry.authors, locale=locale) if entry.authors else ""
            fields["year"] = entry.year if entry.year is not None else ""
            fields["site"] = entry.site or ""
        if isinstance(entry, LawReference):
            fields["adopted"] = (
                entry.adopted.strftime(date_fmt) if isinstance(entry.adopted, date) else entry.adopted
            )
            fields["url"] = entry.url or ""
            fields["accessed"] = entry.accessed.strftime(date_fmt) if entry.accessed else ""
        if isinstance(entry, PatentReference):
            fields["ipc"] = entry.ipc or ""
        if year_suffix and fields.get("year") not in (None, ""):
            fields["year"] = f"{fields['year']}{year_suffix}"

        if locale and entry.type in locale.templates:
            return locale.templates[entry.type].format_map(fields)
        if entry.type in self.templates:
            return self.templates[entry.type].format_map(fields)

        # Strip trailing periods on titles/containers before applying preset punctuation,
        # while preserving author initials and "et al." periods for APA7/IEEE/Harvard.
        for key in ("title", "site", "source", "journal", "proceedings", "book_title", "designation"):
            if isinstance(fields.get(key), str):
                fields[key] = fields[key].rstrip(".")

        preset = self.preset or "gost"
        if preset == "apa7":
            return self._format_apa7(entry, fields, locale)
        if preset == "ieee":
            return self._format_ieee(entry, fields, locale)
        if preset == "harvard":
            return self._format_harvard(entry, fields, locale)
        if preset == "vancouver":
            return self._format_vancouver(entry, fields, locale)
        return self._format_gost(entry, fields, locale)

    @staticmethod
    def _format_gost(entry: Reference, fields: dict, locale: BibliographyLocaleStyle | None) -> str:
        pages_prefix = (locale.pages_prefix if locale and locale.pages_prefix is not None else None) or "С. "
        pages_suffix = (locale.pages_suffix if locale and locale.pages_suffix is not None else None) or " с."
        accessed_label = (locale.accessed_label if locale and locale.accessed_label is not None else None) or "дата обращения: "
        volume_label = (locale.volume_label if locale and locale.volume_label is not None else None) or "Т. "
        issue_label = (locale.issue_label if locale and locale.issue_label is not None else None) or "№ "
        patent_label = (locale.patent_label if locale and locale.patent_label is not None else None) or "пат. "
        ipc_label = (locale.ipc_label if locale and locale.ipc_label is not None else None) or "МПК "

        extras: list[str] = []
        if getattr(entry, "isbn", None):
            extras.append(f"– ISBN {entry.isbn}.")
        if getattr(entry, "issn", None):
            extras.append(f"– ISSN {entry.issn}.")
        if entry.doi:
            extras.append(f"– DOI: {entry.doi}.")
        suffix = (" " + " ".join(extras)) if extras else ""

        if isinstance(entry, BookReference):
            mid_parts = []
            if entry.edition:
                mid_parts.append(f"– {_sentence(entry.edition)}")
            if entry.volume:
                mid_parts.append(f"– {_sentence(_join_label(volume_label, entry.volume))}")
            mid = (" " + " ".join(mid_parts)) if mid_parts else ""
            return (
                f"{_sentence(fields['authors'])} {fields['title']}.{mid} – {fields['city']} : "
                f"{fields['publisher']}, {fields['year']}. – {_join_suffix(fields['pages'], pages_suffix)}{suffix}"
            )
        if isinstance(entry, ArticleReference):
            parts_vi = []
            if entry.volume is not None:
                parts_vi.append(_join_label(volume_label, entry.volume))
            if entry.issue is not None:
                parts_vi.append(_join_label(issue_label, fields["issue"]))
            vol_issue = ", ".join(parts_vi)
            return (
                f"{_sentence(fields['authors'])} {fields['title']} // {fields['journal']}. – {fields['year']}. "
                f"– {vol_issue}. – {_join_label(pages_prefix, fields['pages'])}.{suffix}"
            )
        if isinstance(entry, ConferenceReference):
            vol = f" – {_sentence(_join_label(volume_label, entry.volume))}" if entry.volume else ""
            return (
                f"{_sentence(fields['authors'])} {fields['title']} // {fields['proceedings']}. – "
                f"{fields['city']}, {fields['year']}.{vol} – {_join_label(pages_prefix, fields['pages'])}.{suffix}"
            )
        if isinstance(entry, ChapterReference):
            mid_parts = []
            if entry.edition:
                mid_parts.append(f"– {_sentence(entry.edition)}")
            if entry.volume:
                mid_parts.append(f"– {_sentence(_join_label(volume_label, entry.volume))}")
            mid = (" " + " ".join(mid_parts)) if mid_parts else ""
            return (
                f"{_sentence(fields['authors'])} {fields['title']} // {fields['book_title']}.{mid} – "
                f"{fields['city']} : {fields['publisher']}, {fields['year']}. – "
                f"{_join_label(pages_prefix, fields['pages'])}.{suffix}"
            )
        if isinstance(entry, ThesisReference):
            return (
                f"{_sentence(fields['authors'])} {fields['title']} : {fields['degree']} / {fields['institution']}. "
                f"– {fields['city']}, {fields['year']}. – {_join_suffix(fields['pages'], pages_suffix)}{suffix}"
            )
        if isinstance(entry, StandardReference):
            ed = f" – {_sentence(entry.edition)}" if entry.edition else ""
            return (
                f"{fields['designation']}. {fields['title']}.{ed} – {fields['city']} : "
                f"{fields['publisher']}, {fields['year']}. – {_join_suffix(fields['pages'], pages_suffix)}{suffix}"
            )
        if isinstance(entry, WebReference):
            parts = []
            if entry.authors:
                parts.append(_sentence(fields["authors"]))
            title_part = fields["title"]
            if entry.site:
                title_part = f"{title_part} // {fields['site']}"
            parts.append(f"{title_part}.")
            head = " ".join(parts)
            year_part = f" – {fields['year']}." if fields["year"] != "" else ""
            return f"{head}{year_part} – URL: {fields['url']} ({_join_label(accessed_label, fields['accessed'])}).{suffix}"
        if isinstance(entry, LawReference):
            number = entry.number.strip()
            number_label = number if number.startswith("№") else _join_label(issue_label, number)
            base = f"{fields['title']} : {fields['kind']} от {fields['adopted']} {number_label} // {fields['source']}."
            if entry.url:
                if entry.accessed:
                    return f"{base} – URL: {fields['url']} ({_join_label(accessed_label, fields['accessed'])}).{suffix}"
                return f"{base} – URL: {fields['url']}.{suffix}"
            return f"{base}{suffix}"
        if isinstance(entry, PatentReference):
            if entry.ipc:
                ipc = fields["ipc"].strip()
                ipc_prefix = ipc_label.strip()
                ipc_text = ipc if ipc.upper().startswith(ipc_prefix.upper()) else _join_label(ipc_label, ipc)
                return (
                    f"{fields['title']} : {_join_label(patent_label, fields['number'])} {fields['country']} : "
                    f"{ipc_text} / {_sentence(fields['authors'])} – {fields['year']}.{suffix}"
                )
            return f"{fields['title']} : {_join_label(patent_label, fields['number'])} {fields['country']} / {_sentence(fields['authors'])} – {fields['year']}.{suffix}"
        return str(entry.title)

    @staticmethod
    def _format_apa7(entry: Reference, fields: dict, locale: BibliographyLocaleStyle | None) -> str:
        doi_part = f" {_format_doi_url(entry.doi)}" if entry.doi else ""
        pages_prefix = (locale.pages_prefix if locale and locale.pages_prefix is not None else None) or "pp. "
        vol_label = (locale.volume_label if locale and locale.volume_label is not None else None) or "Vol. "
        accessed_label = (locale.accessed_label if locale and locale.accessed_label is not None else None) or "Retrieved "
        if isinstance(entry, BookReference):
            meta = ", ".join(
                filter(
                    None,
                    (
                        str(entry.edition) if entry.edition else "",
                        _join_label(vol_label, entry.volume) if entry.volume else "",
                    ),
                )
            )
            meta_str = f" ({meta})" if meta else ""
            return f"{fields['authors']} ({fields['year']}). {fields['title']}{meta_str}. {_sentence(fields['publisher'])}{doi_part}"
        if isinstance(entry, ArticleReference):
            if entry.volume is not None and entry.issue is not None:
                vol_issue = f"{entry.volume}({fields['issue']})"
            elif entry.volume is not None:
                vol_issue = str(entry.volume)
            else:
                vol_issue = f"({fields['issue']})"
            return f"{fields['authors']} ({fields['year']}). {fields['title']}. {fields['journal']}, {vol_issue}, {fields['pages']}.{doi_part}"
        if isinstance(entry, ConferenceReference):
            return f"{fields['authors']} ({fields['year']}). {fields['title']}. In {fields['proceedings']} ({_join_label(pages_prefix, fields['pages'])}). {_sentence(fields['city'])}{doi_part}"
        if isinstance(entry, ChapterReference):
            return f"{fields['authors']} ({fields['year']}). {fields['title']}. In {fields['book_title']} ({_join_label(pages_prefix, fields['pages'])}). {_sentence(fields['publisher'])}{doi_part}"
        if isinstance(entry, ThesisReference):
            return f"{fields['authors']} ({fields['year']}). {fields['title']} [{fields['degree']}, {fields['institution']}].{doi_part}"
        if isinstance(entry, StandardReference):
            return f"{fields['designation']} ({fields['year']}). {fields['title']}. {_sentence(fields['publisher'])}{doi_part}"
        if isinstance(entry, WebReference):
            who = f"{fields['authors']} " if entry.authors else ""
            yr = f"({fields['year']}). " if fields["year"] != "" else ""
            site = f" {fields['site']}." if entry.site else ""
            return f"{who}{yr}{fields['title']}.{site} {_join_label(accessed_label, fields['accessed'])}, from {fields['url']}{doi_part}"
        if isinstance(entry, LawReference):
            return f"{fields['title']}, {fields['kind']} {fields['number']} ({fields['adopted']}). {fields['source']}.{doi_part}"
        if isinstance(entry, PatentReference):
            return f"{fields['authors']} ({fields['year']}). {fields['title']} ({fields['country']} Patent No. {fields['number']}).{doi_part}"
        return str(entry.title)

    @staticmethod
    def _format_ieee(entry: Reference, fields: dict, locale: BibliographyLocaleStyle | None) -> str:
        doi_part = f" doi: {entry.doi}." if entry.doi else ""
        pages_prefix = (locale.pages_prefix if locale and locale.pages_prefix is not None else None) or "pp. "
        vol_label = (locale.volume_label if locale and locale.volume_label is not None else None) or "vol. "
        issue_label = (locale.issue_label if locale and locale.issue_label is not None else None) or "no. "
        accessed_label = (locale.accessed_label if locale and locale.accessed_label is not None else None) or "accessed "
        if isinstance(entry, BookReference):
            ed = f", {entry.edition}" if entry.edition else ""
            vol = f", {_join_label(vol_label, entry.volume)}" if entry.volume else ""
            return f"{fields['authors']}, {fields['title']}{ed}{vol}. {fields['city']}: {fields['publisher']}, {fields['year']}.{doi_part}"
        if isinstance(entry, ArticleReference):
            parts_vi = []
            if entry.volume is not None:
                parts_vi.append(_join_label(vol_label, entry.volume))
            if entry.issue is not None:
                parts_vi.append(_join_label(issue_label, fields["issue"]))
            vol_issue = ", ".join(parts_vi)
            return f'{fields["authors"]}, "{fields["title"]}," {fields["journal"]}, {vol_issue}, {_join_label(pages_prefix, fields["pages"])}, {fields["year"]}.{doi_part}'
        if isinstance(entry, ConferenceReference):
            return f'{fields["authors"]}, "{fields["title"]}," in {fields["proceedings"]}, {fields["city"]}, {fields["year"]}, {_join_label(pages_prefix, fields["pages"])}.{doi_part}'
        if isinstance(entry, ChapterReference):
            return f'{fields["authors"]}, "{fields["title"]}," in {fields["book_title"]}. {fields["city"]}: {fields["publisher"]}, {fields["year"]}, {_join_label(pages_prefix, fields["pages"])}.{doi_part}'
        if isinstance(entry, ThesisReference):
            return f'{fields["authors"]}, "{fields["title"]}," {fields["degree"]}, {fields["institution"]}, {fields["city"]}, {fields["year"]}.{doi_part}'
        if isinstance(entry, StandardReference):
            return f"{fields['title']}, {fields['designation']}, {fields['publisher']}, {fields['city']}, {fields['year']}.{doi_part}"
        if isinstance(entry, WebReference):
            who = f"{fields['authors']}, " if entry.authors else ""
            site = f" {fields['site']}," if entry.site else ""
            yr = f" {fields['year']}." if fields["year"] != "" else ""
            return f'{who}"{fields["title"]}," {site}{yr} [Online]. Available: {fields["url"]} ({_join_label(accessed_label, fields["accessed"])}).{doi_part}'.replace("  ", " ")
        if isinstance(entry, LawReference):
            return f"{fields['title']}, {fields['kind']} {fields['number']}, {fields['adopted']}, {fields['source']}.{doi_part}"
        if isinstance(entry, PatentReference):
            return f'{fields["authors"]}, "{fields["title"]}," {fields["country"]} Patent {fields["number"]}, {fields["year"]}.{doi_part}'
        return str(entry.title)

    @staticmethod
    def _format_harvard(entry: Reference, fields: dict, locale: BibliographyLocaleStyle | None) -> str:
        doi_part = f" doi:{entry.doi}." if entry.doi else ""
        pages_prefix = (locale.pages_prefix if locale and locale.pages_prefix is not None else None) or "pp. "
        accessed_label = (locale.accessed_label if locale and locale.accessed_label is not None else None) or "Accessed: "
        if isinstance(entry, BookReference):
            ed = f" {_sentence(entry.edition)}" if entry.edition else ""
            return f"{fields['authors']} ({fields['year']}) {fields['title']}.{ed} {fields['city']}: {_sentence(fields['publisher'])}{doi_part}"
        if isinstance(entry, ArticleReference):
            if entry.volume is not None and entry.issue is not None:
                vol_issue = f"{entry.volume}({fields['issue']})"
            elif entry.volume is not None:
                vol_issue = str(entry.volume)
            else:
                vol_issue = f"({fields['issue']})"
            return f"{fields['authors']} ({fields['year']}) '{fields['title']}', {fields['journal']}, {vol_issue}, {_join_label(pages_prefix, fields['pages'])}.{doi_part}"
        if isinstance(entry, ConferenceReference):
            return f"{fields['authors']} ({fields['year']}) '{fields['title']}', in {fields['proceedings']}. {fields['city']}, {_join_label(pages_prefix, fields['pages'])}.{doi_part}"
        if isinstance(entry, ChapterReference):
            return f"{fields['authors']} ({fields['year']}) '{fields['title']}', in {fields['book_title']}. {fields['city']}: {fields['publisher']}, {_join_label(pages_prefix, fields['pages'])}.{doi_part}"
        if isinstance(entry, ThesisReference):
            return f"{fields['authors']} ({fields['year']}) {fields['title']}. {fields['degree']}. {fields['institution']}, {fields['city']}.{doi_part}"
        if isinstance(entry, StandardReference):
            return f"{fields['designation']} ({fields['year']}) {fields['title']}. {fields['city']}: {_sentence(fields['publisher'])}{doi_part}"
        if isinstance(entry, WebReference):
            who = f"{fields['authors']} " if entry.authors else ""
            yr = f"({fields['year']}) " if fields["year"] != "" else ""
            return f"{who}{yr}{fields['title']}. Available at: {fields['url']} ({_join_label(accessed_label, fields['accessed'])}).{doi_part}"
        if isinstance(entry, LawReference):
            return f"{fields['title']} ({fields['adopted']}) {fields['kind']} {fields['number']}. {fields['source']}.{doi_part}"
        if isinstance(entry, PatentReference):
            return f"{fields['authors']} ({fields['year']}) {fields['title']}. {fields['country']} Patent {fields['number']}.{doi_part}"
        return str(entry.title)

    @staticmethod
    def _format_vancouver(entry: Reference, fields: dict, locale: BibliographyLocaleStyle | None) -> str:
        doi_part = f" doi:{entry.doi}." if entry.doi else ""
        pages_prefix = (locale.pages_prefix if locale and locale.pages_prefix is not None else None) or "p. "
        pages_suffix = (locale.pages_suffix if locale and locale.pages_suffix is not None else None) or " p."
        accessed_label = (locale.accessed_label if locale and locale.accessed_label is not None else None) or "cited "
        if isinstance(entry, BookReference):
            ed = f" {_sentence(entry.edition)}" if entry.edition else ""
            return f"{_sentence(fields['authors'])} {fields['title']}.{ed} {fields['city']}: {fields['publisher']}; {fields['year']}. {_join_suffix(fields['pages'], pages_suffix)}{doi_part}"
        if isinstance(entry, ArticleReference):
            if entry.volume is not None and entry.issue is not None:
                vol_issue = f"{entry.volume}({fields['issue']})"
            elif entry.volume is not None:
                vol_issue = str(entry.volume)
            else:
                vol_issue = f"({fields['issue']})"
            return f"{_sentence(fields['authors'])} {fields['title']}. {fields['journal']}. {fields['year']};{vol_issue}:{fields['pages']}.{doi_part}"
        if isinstance(entry, ConferenceReference):
            return f"{_sentence(fields['authors'])} {fields['title']}. In: {fields['proceedings']}; {fields['year']}; {fields['city']}. {_join_label(pages_prefix, fields['pages'])}.{doi_part}"
        if isinstance(entry, ChapterReference):
            return f"{_sentence(fields['authors'])} {fields['title']}. In: {fields['book_title']}. {fields['city']}: {fields['publisher']}; {fields['year']}. {_join_label(pages_prefix, fields['pages'])}.{doi_part}"
        if isinstance(entry, ThesisReference):
            return f"{_sentence(fields['authors'])} {fields['title']} [{fields['degree']}]. {fields['city']}: {fields['institution']}; {fields['year']}.{doi_part}"
        if isinstance(entry, StandardReference):
            return f"{fields['designation']}. {fields['title']}. {fields['city']}: {fields['publisher']}; {fields['year']}.{doi_part}"
        if isinstance(entry, WebReference):
            who = f"{_sentence(fields['authors'])} " if entry.authors else ""
            site = f" {fields['site']};" if entry.site else ""
            yr = f" {fields['year']}" if fields["year"] != "" else ""
            return f"{who}{fields['title']} [Internet].{site}{yr} [{_join_label(accessed_label, fields['accessed'])}]. Available from: {fields['url']}{doi_part}"
        if isinstance(entry, LawReference):
            return f"{fields['title']}, {fields['kind']} {fields['number']} ({fields['adopted']}). {fields['source']}.{doi_part}"
        if isinstance(entry, PatentReference):
            return f"{_sentence(fields['authors'])} {fields['title']}. {fields['country']} patent {fields['number']}. {fields['year']}.{doi_part}"
        return str(entry.title)
