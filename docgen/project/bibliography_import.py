"""Pure-Python importers for BibTeX (.bib), RIS (.ris), and CSL-JSON (.csl.json) files."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from docgen.config.bibliography import Reference

_REFERENCES = TypeAdapter(list[Reference])
_SAFE_ID = re.compile(r"[^\w.-]+")
_YEAR = re.compile(r"\b([1-9]\d{3})\b")
_INT = re.compile(r"\b([1-9]\d*)\b")
_DATE_YMD = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")


def is_external_bibliography_path(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".bib") or name.endswith(".ris") or name.endswith(".csl.json")


def _clean_id(raw: str, index: int) -> str:
    cleaned = _SAFE_ID.sub("-", raw.strip()).strip("-")
    return cleaned or f"ref-{index}"


_COMBINING_ACCENTS = {
    '"': "\u0308",
    "'": "\u0301",
    "`": "\u0300",
    "^": "\u0302",
    "~": "\u0303",
    "=": "\u0304",
    ".": "\u0307",
    "u": "\u0306",
    "v": "\u030c",
    "H": "\u030b",
    "c": "\u0327",
    "r": "\u030a",
}
_TEX_SYMBOL_ACCENT = re.compile(
    r"\\(?:([\"'`^~=.])(?:\{([A-Za-z])\}|\s+([A-Za-z])|([A-Za-z]))|([uvHcr])(?:\{([A-Za-z])\}|\s+([A-Za-z])))"
)
_TEX_SPECIAL = {
    r"\ss": "ß",
    r"\ae": "æ",
    r"\AE": "Æ",
    r"\oe": "œ",
    r"\OE": "Œ",
    r"\aa": "å",
    r"\AA": "Å",
    r"\o": "ø",
    r"\O": "Ø",
    r"\l": "ł",
    r"\L": "Ł",
}
_TEX_SPECIAL_RE = re.compile(r"\\(?:ss|AE|ae|OE|oe|AA|aa|O|o|L|l)(?![A-Za-z])")


def _decode_tex_accents(text: str) -> str:
    def accent(match: re.Match[str]) -> str:
        cmd = match[1] or match[5]
        letter = match[2] or match[3] or match[4] or match[6] or match[7]
        return unicodedata.normalize("NFC", letter + _COMBINING_ACCENTS[cmd])

    text = _TEX_SYMBOL_ACCENT.sub(accent, text)
    text = _TEX_SPECIAL_RE.sub(lambda m: _TEX_SPECIAL[m[0]], text)
    return text


def _clean_tex(value: str) -> str:
    text = _decode_tex_accents(value)
    text = text.replace("---", "—").replace("--", "–")
    text = (
        text.replace(r"\&", "&")
        .replace(r"\%", "%")
        .replace(r"\_", "_")
        .replace("~", "\u00a0")
    )
    # Strip protective braces around words/letters while keeping inner text.
    result = "".join(ch for ch in text if ch not in "{}")
    # Preserve \u00a0 (non-breaking space) while collapsing ASCII whitespace.
    return re.sub(r"[ \t\r\n]+", " ", result).strip()


def _parse_year(value: Any) -> int | None:
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str):
        match = _YEAR.search(value)
        if match:
            return int(match[1])
    return None


def _parse_positive_int(value: Any) -> int | None:
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if re.fullmatch(r"[1-9]\d*", cleaned):
            return int(cleaned)
        match = _INT.search(cleaned)
        if match and not re.search(r"[–-]\s*\d+", cleaned):
            return int(match[1])
    return None


def _parse_page_range(value: Any) -> str | None:
    if not value:
        return None
    text = str(value).strip().replace("---", "–").replace("--", "–").replace("—", "–")
    text = re.sub(r"\s*[–-]\s*", "–", text)
    match = re.fullmatch(r"([1-9]\d*)(?:–([1-9]\d*))?", text)
    if not match:
        return None
    if match[2] and int(match[2]) < int(match[1]):
        return None
    return text


def _parse_date(value: Any) -> str | None:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict) and isinstance(value.get("date-parts"), list) and value["date-parts"]:
        parts = value["date-parts"][0]
        if isinstance(parts, list) and len(parts) >= 3:
            try:
                return date(int(parts[0]), int(parts[1]), int(parts[2])).isoformat()
            except (TypeError, ValueError):
                return None
    if isinstance(value, str):
        match = _DATE_YMD.search(value.strip())
        if match:
            try:
                return date(int(match[1]), int(match[2]), int(match[3])).isoformat()
            except ValueError:
                return None
    return None


def _valid_url(value: Any) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        if re.fullmatch(r"https?://[^\s/]+(?:/\S*)?", cleaned):
            return cleaned
    return None


def _fallback_text(
    *,
    authors: list[str] | None,
    title: str | None,
    container: str | None,
    publisher: str | None,
    city: str | None,
    year: int | None,
    pages: str | None,
    url: str | None,
    fallback_id: str,
) -> str:
    pieces: list[str] = []
    if authors:
        pieces.append(", ".join(authors).rstrip(".") + ".")
    if title:
        pieces.append(title.rstrip(".") + ".")
    if container:
        pieces.append(f"// {container.rstrip('.')}.")
    place_pub = " : ".join(filter(None, (city, publisher)))
    if place_pub and year:
        pieces.append(f"– {place_pub}, {year}.")
    elif place_pub:
        pieces.append(f"– {place_pub}.")
    elif year:
        pieces.append(f"– {year}.")
    if pages:
        pieces.append(f"– {pages}.")
    if url:
        pieces.append(f"– URL: {url}.")
    return " ".join(pieces) or fallback_id


def _build_reference(candidate: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        model = TypeAdapter(Reference).validate_python(candidate)
        return model.model_dump(mode="json", exclude_none=True)
    except ValidationError:
        model = TypeAdapter(Reference).validate_python(fallback)
        return model.model_dump(mode="json", exclude_none=True)


_BIBTEX_AND = re.compile(r"\s+and\s+", re.IGNORECASE)


def _split_bibtex_authors(raw: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "{":
            depth += 1
            buf.append(ch)
            i += 1
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
            i += 1
        elif depth == 0 and ch.isspace() and (match := _BIBTEX_AND.match(raw, i)):
            piece = _clean_tex("".join(buf))
            if piece:
                parts.append(piece)
            buf.clear()
            i = match.end()
        else:
            buf.append(ch)
            i += 1
    piece = _clean_tex("".join(buf))
    if piece:
        parts.append(piece)
    return parts


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    macros: dict[str, str] = {
        "jan": "1",
        "feb": "2",
        "mar": "3",
        "apr": "4",
        "may": "5",
        "jun": "6",
        "jul": "7",
        "aug": "8",
        "sep": "9",
        "oct": "10",
        "nov": "11",
        "dec": "12",
    }
    length = len(text)
    pos = 0

    def skip_ws_comments() -> None:
        nonlocal pos
        while pos < length:
            if text[pos].isspace():
                pos += 1
            elif text[pos] == "%":
                newline = text.find("\n", pos)
                pos = length if newline == -1 else newline + 1
            else:
                break

    def read_balanced(open_ch: str, close_ch: str) -> str:
        nonlocal pos
        if pos >= length or text[pos] != open_ch:
            raise ValueError(f"expected {open_ch!r} in BibTeX")
        pos += 1
        depth = 1
        start = pos
        while pos < length and depth > 0:
            if text[pos] == open_ch:
                depth += 1
            elif text[pos] == close_ch:
                depth -= 1
            pos += 1
        if depth != 0:
            raise ValueError("unclosed delimiter in BibTeX entry")
        return text[start : pos - 1]

    def read_quoted() -> str:
        nonlocal pos
        pos += 1  # skip opening '"'
        depth = 0
        start = pos
        while pos < length:
            ch = text[pos]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif ch == '"' and depth == 0:
                backslashes = 0
                j = pos - 1
                while j >= start and text[j] == "\\":
                    backslashes += 1
                    j -= 1
                if backslashes % 2 == 0:
                    value = text[start:pos]
                    pos += 1
                    return value
            pos += 1
        raise ValueError("unclosed quoted value in BibTeX entry")

    def read_value() -> str:
        nonlocal pos
        pieces: list[str] = []
        while True:
            skip_ws_comments()
            if pos >= length:
                raise ValueError("unexpected end of BibTeX field value")
            ch = text[pos]
            if ch == "{":
                pieces.append(read_balanced("{", "}"))
            elif ch == '"':
                pieces.append(read_quoted())
            else:
                match = re.match(r"[\w.-]+", text[pos:])
                if not match:
                    raise ValueError(f"invalid BibTeX field value near {text[pos:pos + 20]!r}")
                token = match[0]
                pos += len(token)
                pieces.append(macros.get(token.lower(), token))
            skip_ws_comments()
            if pos < length and text[pos] == "#":
                pos += 1
                continue
            break
        return "".join(pieces)

    entries: list[dict[str, Any]] = []
    index = 0
    while pos < length:
        skip_ws_comments()
        if pos >= length:
            break
        if text[pos] != "@":
            pos += 1
            continue
        pos += 1
        type_match = re.match(r"[A-Za-z]+", text[pos:])
        if not type_match:
            raise ValueError("invalid BibTeX entry type")
        entry_type = type_match[0].lower()
        pos += len(entry_type)
        skip_ws_comments()
        if pos >= length or text[pos] not in "{(":
            raise ValueError(f"expected '{{' or '(' after @{entry_type}")
        close_ch = "}" if text[pos] == "{" else ")"
        pos += 1
        skip_ws_comments()

        if entry_type in {"comment", "preamble"}:
            depth = 1
            open_ch = "{" if close_ch == "}" else "("
            while pos < length and depth > 0:
                if text[pos] == open_ch:
                    depth += 1
                elif text[pos] == close_ch:
                    depth -= 1
                pos += 1
            if depth != 0:
                raise ValueError(f"unclosed @{entry_type} in BibTeX")
            continue

        if entry_type == "string":
            name_match = re.match(r"[\w.-]+", text[pos:])
            if not name_match:
                raise ValueError("invalid @string macro name in BibTeX")
            macro_name = name_match[0].lower()
            pos += len(macro_name)
            skip_ws_comments()
            if pos >= length or text[pos] != "=":
                raise ValueError("expected '=' in @string definition")
            pos += 1
            macros[macro_name] = read_value()
            skip_ws_comments()
            if pos >= length or text[pos] != close_ch:
                raise ValueError("unclosed @string definition in BibTeX")
            pos += 1
            continue

        key_match = re.match(r"[^,\s{}()]+", text[pos:])
        if not key_match:
            raise ValueError(f"missing citation key in @{entry_type}")
        key = key_match[0]
        pos += len(key)
        skip_ws_comments()
        if pos < length and text[pos] == ",":
            pos += 1

        fields: dict[str, str] = {}
        while True:
            skip_ws_comments()
            if pos >= length:
                raise ValueError(f"unclosed BibTeX entry {key!r}")
            if text[pos] == close_ch:
                pos += 1
                break
            field_match = re.match(r"[\w-]+", text[pos:])
            if not field_match:
                raise ValueError(f"invalid BibTeX field name in {key!r}")
            field_name = field_match[0].lower()
            pos += len(field_name)
            skip_ws_comments()
            if pos >= length or text[pos] != "=":
                raise ValueError(f"expected '=' after field {field_name!r} in {key!r}")
            pos += 1
            fields[field_name] = read_value()
            skip_ws_comments()
            if pos < length and text[pos] == ",":
                pos += 1

        index += 1
        ref_id = _clean_id(key, index)
        authors = _split_bibtex_authors(fields["author"]) if "author" in fields else None
        title = _clean_tex(fields["title"]) if "title" in fields else None
        year = _parse_year(fields.get("year") or fields.get("date"))
        city = _clean_tex(fields["address"]) if "address" in fields else (
            _clean_tex(fields["location"]) if "location" in fields else None
        )
        publisher = _clean_tex(fields["publisher"]) if "publisher" in fields else None
        journal_raw = fields.get("journal") or fields.get("journaltitle")
        journal = _clean_tex(journal_raw) if journal_raw else None
        booktitle = _clean_tex(fields["booktitle"]) if "booktitle" in fields else None
        lang_raw = fields.get("langid") or fields.get("language")
        language = _clean_tex(lang_raw) if lang_raw else None
        url = _valid_url(fields.get("url"))
        accessed = _parse_date(fields.get("urldate") or fields.get("accessed"))
        doi_raw = fields.get("doi")
        doi = re.sub(r"\s+", " ", doi_raw.strip().strip("{}")).strip() if doi_raw else None
        doi = doi or None
        volume = _clean_tex(fields["volume"]) if fields.get("volume") else None
        edition = _clean_tex(fields["edition"]) if fields.get("edition") else None
        isbn = _clean_tex(fields["isbn"]) if fields.get("isbn") else None
        issn = _clean_tex(fields["issn"]) if fields.get("issn") else None

        common: dict[str, Any] = {"id": ref_id}
        if language:
            common["language"] = language
        repo_url = _valid_url(fields.get("repository_url"))
        if repo_url:
            common["repository_url"] = repo_url
        structured_extra = {"doi": doi} if doi else {}

        candidate: dict[str, Any] | None = None
        if entry_type == "book":
            candidate = {
                **common,
                **structured_extra,
                "type": "book",
                "authors": authors,
                "title": title,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_positive_int(fields.get("pages") or fields.get("pagetotal")),
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": isbn} if isbn else {}),
            }
        elif entry_type == "article":
            issue = _clean_tex(fields.get("number", "")) or None
            candidate = {
                **common,
                **structured_extra,
                "type": "article",
                "authors": authors,
                "title": title,
                "journal": journal,
                **({"issue": issue} if issue else {}),
                "pages": _parse_page_range(fields.get("pages")),
                "year": year,
                **({"volume": volume} if volume else {}),
                **({"issn": issn} if issn else {}),
            }
        elif entry_type in {"inproceedings", "conference"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "conference",
                "authors": authors,
                "title": title,
                "proceedings": booktitle,
                "city": city,
                "year": year,
                "pages": _parse_page_range(fields.get("pages")),
                **({"volume": volume} if volume else {}),
                **({"isbn": isbn} if isbn else {}),
                **({"issn": issn} if issn else {}),
            }
        elif entry_type in {"incollection", "inbook"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "chapter",
                "authors": authors,
                "title": title,
                "book_title": booktitle,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_page_range(fields.get("pages")),
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": isbn} if isbn else {}),
            }
        elif entry_type in {"phdthesis", "mastersthesis", "thesis"}:
            default_degree = "PhD thesis" if entry_type == "phdthesis" else "Master's thesis"
            candidate = {
                **common,
                **structured_extra,
                "type": "thesis",
                "authors": authors,
                "title": title,
                "degree": _clean_tex(fields.get("type", "")) or default_degree,
                "institution": _clean_tex(fields.get("school") or fields.get("institution", "")) or None,
                "city": city,
                "year": year,
                "pages": _parse_positive_int(fields.get("pages") or fields.get("pagetotal")),
            }
        elif entry_type == "patent":
            candidate = {
                **common,
                **structured_extra,
                "type": "patent",
                "authors": authors,
                "title": title,
                "number": _clean_tex(fields.get("number", "")) or None,
                "country": _clean_tex(fields.get("nationality") or fields.get("location") or fields.get("address", "")) or None,
                "year": year,
                "ipc": _clean_tex(fields.get("ipc", "")) or None,
            }
        elif entry_type in {"online", "electronic", "misc"} and url and accessed:
            site = _clean_tex(fields.get("organization") or fields.get("howpublished") or fields.get("site", "")) or None
            candidate = {
                **common,
                **structured_extra,
                "type": "web",
                "title": title,
                "url": url,
                "accessed": accessed,
                **({"authors": authors} if authors else {}),
                **({"year": year} if year is not None else {}),
                **({"site": site} if site else {}),
            }

        fallback = {
            **common,
            "text": _fallback_text(
                authors=authors,
                title=title,
                container=journal or booktitle,
                publisher=publisher,
                city=city,
                year=year,
                pages=_parse_page_range(fields.get("pages")) or (_clean_tex(fields["pages"]) if fields.get("pages") else None),
                url=url,
                fallback_id=ref_id,
            ),
        }
        entries.append(_build_reference(candidate or fallback, fallback))

    if not entries:
        raise ValueError("no BibTeX entries found")
    return _validate_imported(entries)


def parse_ris(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    last_tag: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue
        match = re.match(r"^([A-Z0-9]{2})  - ?(.*)$", line)
        if match:
            tag, value = match[1], match[2].strip()
            if tag == "TY":
                if current is not None:
                    raise ValueError("nested RIS record without ER")
                current = {"TY": [value]}
                last_tag = "TY"
            elif tag == "ER":
                if current is None:
                    raise ValueError("unexpected ER tag in RIS")
                records.append(current)
                current = None
                last_tag = None
            else:
                if current is None:
                    raise ValueError(f"RIS tag {tag!r} outside TY/ER record")
                current.setdefault(tag, []).append(value)
                last_tag = tag
        elif current is not None and last_tag is not None:
            current[last_tag][-1] = f"{current[last_tag][-1]} {line.strip()}".strip()
        else:
            raise ValueError(f"invalid RIS line: {line!r}")

    if current is not None:
        raise ValueError("unterminated RIS record (missing ER)")
    if not records:
        raise ValueError("no RIS records found")

    def _first(rec: dict[str, list[str]], *tags: str) -> str | None:
        for tag in tags:
            for item in rec.get(tag, ()):
                if item and item.strip():
                    return item.strip()
        return None

    entries: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, record in enumerate(records, start=1):
        ris_type = (_first(record, "TY") or "").upper()
        authors = [a for tag in ("AU", "A1") for a in record.get(tag, []) if a] or None
        title = _first(record, "TI", "T1")
        container = _first(record, "JO", "JF", "T2", "BT")
        city = _first(record, "CY")
        publisher = _first(record, "PB")
        year = _parse_year(_first(record, "PY", "Y1"))
        volume = _first(record, "VL")
        issue = _first(record, "IS")
        edition = _first(record, "ET")
        doi = _first(record, "DO")
        sn = _first(record, "SN")
        sp = _first(record, "SP")
        ep = _first(record, "EP")
        page_raw = f"{sp}–{ep}" if sp and ep else sp
        url = _valid_url(_first(record, "UR"))
        accessed = _parse_date(_first(record, "Y2", "DA"))
        language = _first(record, "LA")

        explicit_id = _first(record, "ID", "AN")
        if explicit_id:
            ref_id = _clean_id(explicit_id, index)
        else:
            author_token = (
                next((tok for tok in re.split(r"[\s,]+", authors[0]) if tok), "ref")
                if authors
                else "ref"
            )
            base_id = _clean_id(f"{author_token}-{year or index}", index)
            ref_id = base_id
            suffix = 2
            while ref_id in seen_ids:
                ref_id = f"{base_id}-{suffix}"
                suffix += 1
        seen_ids.add(ref_id)

        common: dict[str, Any] = {"id": ref_id}
        if language:
            common["language"] = language
        structured_extra = {"doi": doi} if doi else {}

        candidate: dict[str, Any] | None = None
        if ris_type in {"BOOK", "EBOOK"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "book",
                "authors": authors,
                "title": title,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_positive_int(sp),
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": sn} if sn else {}),
            }
        elif ris_type in {"JOUR", "EJOUR"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "article",
                "authors": authors,
                "title": title,
                "journal": container,
                **({"issue": issue} if issue else {}),
                "pages": _parse_page_range(page_raw),
                "year": year,
                **({"volume": volume} if volume else {}),
                **({"issn": sn} if sn else {}),
            }
        elif ris_type in {"CONF", "CPAPER"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "conference",
                "authors": authors,
                "title": title,
                "proceedings": container,
                "city": city,
                "year": year,
                "pages": _parse_page_range(page_raw),
                **({"volume": volume} if volume else {}),
                **({"isbn": sn} if sn else {}),
            }
        elif ris_type == "CHAP":
            candidate = {
                **common,
                **structured_extra,
                "type": "chapter",
                "authors": authors,
                "title": title,
                "book_title": container,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_page_range(page_raw),
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": sn} if sn else {}),
            }
        elif ris_type == "THES":
            candidate = {
                **common,
                **structured_extra,
                "type": "thesis",
                "authors": authors,
                "title": title,
                "degree": _first(record, "M3") or "Thesis",
                "institution": publisher,
                "city": city,
                "year": year,
                "pages": _parse_positive_int(sp),
            }
        elif ris_type == "PAT":
            candidate = {
                **common,
                **structured_extra,
                "type": "patent",
                "authors": authors,
                "title": title,
                "number": _first(record, "SN", "M1"),
                "country": city,
                "year": year,
                "ipc": _first(record, "M3"),
            }
        elif ris_type in {"ELEC", "WEB"} and url and accessed:
            candidate = {
                **common,
                **structured_extra,
                "type": "web",
                "title": title,
                "url": url,
                "accessed": accessed,
                **({"authors": authors} if authors else {}),
                **({"year": year} if year is not None else {}),
                **({"site": container or publisher} if (container or publisher) else {}),
            }

        fallback = {
            **common,
            "text": _fallback_text(
                authors=authors,
                title=title,
                container=container,
                publisher=publisher,
                city=city,
                year=year,
                pages=_parse_page_range(page_raw) or page_raw,
                url=url,
                fallback_id=ref_id,
            ),
        }
        entries.append(_build_reference(candidate or fallback, fallback))
    return _validate_imported(entries)


def _csl_authors(raw: Any) -> list[str] | None:
    if not isinstance(raw, list):
        return None
    result: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            if item.get("literal"):
                result.append(str(item["literal"]).strip())
            else:
                family = str(item.get("family") or "").strip()
                given = str(item.get("given") or "").strip()
                name = f"{family}, {given}" if family and given else (family or given)
                if name:
                    result.append(name)
        elif isinstance(item, str) and item.strip():
            result.append(item.strip())
    return result or None


def _csl_year(raw: Any) -> int | None:
    if isinstance(raw, dict):
        if isinstance(raw.get("date-parts"), list) and raw["date-parts"]:
            first = raw["date-parts"][0]
            if isinstance(first, list) and first:
                try:
                    year = int(first[0])
                    if year > 0:
                        return year
                except (TypeError, ValueError):
                    pass
        if isinstance(raw.get("raw"), str):
            return _parse_year(raw["raw"])
    return _parse_year(raw)


def parse_csl_json(text: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid CSL-JSON: {error}") from error
    items = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or not items:
        raise ValueError("CSL-JSON must contain a non-empty list of references")

    entries: list[dict[str, Any]] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"CSL-JSON item {index} must be an object")
        csl_type = str(item.get("type") or "").lower()
        ref_id = _clean_id(str(item.get("id") or f"ref-{index}"), index)
        authors = _csl_authors(item.get("author"))
        title = str(item["title"]).strip() if isinstance(item.get("title"), str) and item["title"].strip() else None
        container = (
            str(item["container-title"]).strip()
            if isinstance(item.get("container-title"), str) and item["container-title"].strip()
            else None
        )
        city = (
            str(item["publisher-place"]).strip()
            if isinstance(item.get("publisher-place"), str) and item["publisher-place"].strip()
            else None
        )
        publisher = (
            str(item["publisher"]).strip()
            if isinstance(item.get("publisher"), str) and item["publisher"].strip()
            else None
        )
        year = _csl_year(item.get("issued"))
        volume = str(item.get("volume") or "").strip() or None
        issue = str(item.get("issue") or "").strip() or None
        edition = str(item.get("edition") or "").strip() or None
        doi = str(item.get("DOI") or item.get("doi") or "").strip() or None
        isbn = str(item.get("ISBN") or item.get("isbn") or "").strip() or None
        issn = str(item.get("ISSN") or item.get("issn") or "").strip() or None
        pages_raw = item.get("page") or item.get("number-of-pages")
        total_pages = _parse_positive_int(item.get("number-of-pages")) or _parse_positive_int(item.get("page"))
        url = _valid_url(item.get("URL") or item.get("url"))
        accessed = _parse_date(item.get("accessed"))
        language = (
            str(item["language"]).strip()
            if isinstance(item.get("language"), str) and item["language"].strip()
            else None
        )

        common: dict[str, Any] = {"id": ref_id}
        if language:
            common["language"] = language
        structured_extra = {"doi": doi} if doi else {}

        candidate: dict[str, Any] | None = None
        if csl_type == "book":
            candidate = {
                **common,
                **structured_extra,
                "type": "book",
                "authors": authors,
                "title": title,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": total_pages,
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": isbn} if isbn else {}),
            }
        elif csl_type in {"article-journal", "article"}:
            candidate = {
                **common,
                **structured_extra,
                "type": "article",
                "authors": authors,
                "title": title,
                "journal": container,
                **({"issue": issue} if issue else {}),
                "pages": _parse_page_range(pages_raw),
                "year": year,
                **({"volume": volume} if volume else {}),
                **({"issn": issn} if issn else {}),
            }
        elif csl_type == "paper-conference":
            candidate = {
                **common,
                **structured_extra,
                "type": "conference",
                "authors": authors,
                "title": title,
                "proceedings": container,
                "city": city,
                "year": year,
                "pages": _parse_page_range(pages_raw),
                **({"volume": volume} if volume else {}),
                **({"isbn": isbn} if isbn else {}),
                **({"issn": issn} if issn else {}),
            }
        elif csl_type == "chapter":
            candidate = {
                **common,
                **structured_extra,
                "type": "chapter",
                "authors": authors,
                "title": title,
                "book_title": container,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_page_range(pages_raw),
                **({"volume": volume} if volume else {}),
                **({"edition": edition} if edition else {}),
                **({"isbn": isbn} if isbn else {}),
            }
        elif csl_type == "thesis":
            candidate = {
                **common,
                **structured_extra,
                "type": "thesis",
                "authors": authors,
                "title": title,
                "degree": str(item.get("genre") or "Thesis").strip(),
                "institution": publisher,
                "city": city,
                "year": year,
                "pages": total_pages,
            }
        elif csl_type == "patent":
            candidate = {
                **common,
                **structured_extra,
                "type": "patent",
                "authors": authors,
                "title": title,
                "number": str(item.get("number") or "").strip() or None,
                "country": str(item.get("jurisdiction") or city or "").strip() or None,
                "year": year,
            }
        elif csl_type in {"legislation", "bill", "statute"}:
            adopted = _parse_date(item.get("issued")) or (str(year) if year else None)
            candidate = {
                **common,
                **structured_extra,
                "type": "law",
                "title": title,
                "kind": str(item.get("genre") or "Law").strip(),
                "number": str(item.get("number") or "").strip() or None,
                "adopted": adopted,
                "source": container or publisher,
                **({"url": url} if url else {}),
                **({"accessed": accessed} if url and accessed else {}),
            }
        elif csl_type == "standard":
            candidate = {
                **common,
                **structured_extra,
                "type": "standard",
                "designation": str(item.get("number") or "").strip() or None,
                "title": title,
                "city": city,
                "publisher": publisher,
                "year": year,
                "pages": _parse_positive_int(pages_raw),
                **({"edition": edition} if edition else {}),
                **({"isbn": isbn} if isbn else {}),
            }
        elif csl_type in {"webpage", "post-weblog", "post"} and url and accessed:
            candidate = {
                **common,
                **structured_extra,
                "type": "web",
                "title": title,
                "url": url,
                "accessed": accessed,
                **({"authors": authors} if authors else {}),
                **({"year": year} if year is not None else {}),
                **({"site": container or publisher} if (container or publisher) else {}),
            }

        fallback = {
            **common,
            "text": _fallback_text(
                authors=authors,
                title=title,
                container=container,
                publisher=publisher,
                city=city,
                year=year,
                pages=_parse_page_range(pages_raw) or (str(pages_raw) if pages_raw else None),
                url=url,
                fallback_id=ref_id,
            ),
        }
        entries.append(_build_reference(candidate or fallback, fallback))
    return _validate_imported(entries)


def _validate_imported(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [entry["id"] for entry in entries]
    if len(ids) != len(set(ids)):
        seen: set[str] = set()
        for key in ids:
            if key in seen:
                raise ValueError(f"duplicate imported reference id: {key}")
            seen.add(key)
    validated = _REFERENCES.validate_python(entries)
    return [item.model_dump(mode="json", exclude_none=True) for item in validated]


def load_references_file(path: Path, *, fmt: str | None = None) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ValueError(f"references file not found: {path}")
    text = path.read_text(encoding="utf-8-sig")
    name = path.name.lower()
    detected = fmt
    if detected is None:
        if name.endswith(".bib"):
            detected = "bib"
        elif name.endswith(".ris"):
            detected = "ris"
        elif name.endswith(".csl.json") or name.endswith(".json"):
            detected = "csl"
        else:
            raise ValueError(f"unsupported bibliography format: {path.suffix or path.name}")
    if detected == "bib":
        return parse_bibtex(text)
    if detected == "ris":
        return parse_ris(text)
    if detected == "csl":
        return parse_csl_json(text)
    raise ValueError(f"unsupported bibliography format: {detected}")
