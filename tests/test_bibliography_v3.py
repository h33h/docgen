"""TDD tests for International & Bilingual Bibliography 3.0 (v1.4.0 Feature 8)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document
from pydantic import ValidationError

from docgen.config.bibliography import BibliographyStyle
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render as render_html
from docgen.project.bibliography_import import parse_bibtex, parse_csl_json, parse_ris


def _build_doc(tmp_path: Path, references, text: str, style: dict | None = None):
    source = tmp_path / "document.json"
    payload = {
        "kind": "document",
        "references": references,
        "sections": [
            {"type": "content", "content": [{"type": "paragraph", "text": text}]},
            {"type": "bibliography", "title": None},
        ],
    }
    if style is not None:
        payload["bibliography_style"] = style
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    loaded = load_project(source)
    doc = Document(DocumentGenerator(loaded).generate())
    html = render_html(loaded, lambda _: "")
    return loaded, doc, html


def test_structured_metadata_fields_doi_volume_edition_isbn_issn_and_importers(tmp_path):
    bib = """
@article{art1,
  author = {Smith, John and Doe, Jane},
  title = {Neural Compilation},
  journal = {ACM Computing Surveys},
  volume = {56},
  number = {4},
  pages = {1--32},
  year = {2024},
  doi = {10.1145/1234567},
  issn = {0360-0300},
  language = {en}
}
@book{bk1,
  author = {Knuth, Donald E.},
  title = {The Art of Computer Programming},
  volume = {1},
  edition = {3rd ed.},
  address = {Boston},
  publisher = {Addison-Wesley},
  year = {1997},
  pages = {650},
  isbn = {978-0-201-89683-1},
  doi = {10.5555/260999},
  language = {en}
}
"""
    bib_entries = parse_bibtex(bib)
    assert bib_entries[0]["volume"] == "56"
    assert bib_entries[0]["issue"] == "4"
    assert bib_entries[0]["doi"] == "10.1145/1234567"
    assert bib_entries[0]["issn"] == "0360-0300"
    assert bib_entries[1]["volume"] == "1"
    assert bib_entries[1]["edition"] == "3rd ed."
    assert bib_entries[1]["isbn"] == "978-0-201-89683-1"
    assert bib_entries[1]["doi"] == "10.5555/260999"

    ris = """TY  - JOUR
ID  - ris_art
AU  - Ivanov, I. I.
TI  - Quantum Routing
JO  - Journal of Networks
VL  - 12
IS  - 2
SP  - 45
EP  - 60
PY  - 2025
DO  - 10.1000/qnet.2025
SN  - 1234-5678
ER  -

TY  - BOOK
ID  - ris_book
AU  - Petrov, P. P.
TI  - Compilers
ET  - 2nd ed.
VL  - 2
CY  - Moscow
PB  - Nauka
PY  - 2023
SP  - 400
SN  - 978-5-02-000001-1
ER  -
"""
    ris_entries = parse_ris(ris)
    assert ris_entries[0]["volume"] == "12"
    assert ris_entries[0]["issue"] == "2"
    assert ris_entries[0]["doi"] == "10.1000/qnet.2025"
    assert ris_entries[0]["issn"] == "1234-5678"
    assert ris_entries[1]["edition"] == "2nd ed."
    assert ris_entries[1]["volume"] == "2"
    assert ris_entries[1]["isbn"] == "978-5-02-000001-1"

    csl = json.dumps(
        [
            {
                "id": "csl_art",
                "type": "article-journal",
                "title": "Modern Types",
                "author": [{"family": "Brown", "given": "A."}],
                "container-title": "JFP",
                "volume": "34",
                "issue": "1",
                "page": "10-25",
                "issued": {"date-parts": [[2024]]},
                "DOI": "10.1017/S095679682400001X",
                "ISSN": "0956-7968",
            },
            {
                "id": "csl_book",
                "type": "book",
                "title": "Systems",
                "author": [{"family": "Lee", "given": "B."}],
                "edition": "4th",
                "publisher-place": "London",
                "publisher": "MIT Press",
                "issued": {"date-parts": [[2022]]},
                "number-of-pages": "320",
                "ISBN": "978-0-262-00001-0",
            },
        ]
    )
    csl_entries = parse_csl_json(csl)
    assert csl_entries[0]["volume"] == "34"
    assert csl_entries[0]["issue"] == "1"
    assert csl_entries[0]["doi"] == "10.1017/S095679682400001X"
    assert csl_entries[0]["issn"] == "0956-7968"
    assert csl_entries[1]["edition"] == "4th"
    assert csl_entries[1]["isbn"] == "978-0-262-00001-0"

    # Build a DOCX using GOST default with these fields and check they appear cleanly.
    _, doc, _ = _build_doc(tmp_path, bib_entries, "See {{cite:art1;bk1}}.")
    assert "Т. 56" in doc.paragraphs[1].text and "10.1145/1234567" in doc.paragraphs[1].text
    assert "3rd ed." in doc.paragraphs[2].text and "978-0-201-89683-1" in doc.paragraphs[2].text


@pytest.mark.parametrize(
    "preset,expected_cite,expected_bib_snippet",
    [
        ("gost", "[1]", "№ 4"),
        ("apa7", "(Smith & Doe, 2024)", "https://doi.org/10.1145/1234567"),
        ("ieee", "[1]", "vol. 56, no. 4"),
        ("harvard", "(Smith and Doe, 2024)", "56(4), pp. 1–32"),
        ("vancouver", "(1)", "2024;56(4):1–32"),
    ],
)
def test_bibliography_presets_and_user_overrides(tmp_path, preset, expected_cite, expected_bib_snippet):
    refs = [
        {
            "id": "s1",
            "type": "article",
            "authors": ["Smith, John", "Doe, Jane"],
            "title": "Neural Compilation",
            "journal": "ACM Computing Surveys",
            "volume": 56,
            "issue": 4,
            "pages": "1–32",
            "year": 2024,
            "doi": "10.1145/1234567",
        }
    ]
    _, doc, _ = _build_doc(tmp_path, refs, "See {{cite:s1}}.", style={"preset": preset})
    assert expected_cite in doc.paragraphs[0].text
    assert expected_bib_snippet in doc.paragraphs[1].text


def test_explicit_fields_override_preset(tmp_path):
    refs = [
        {
            "id": "s1",
            "type": "book",
            "authors": ["Smith, J.", "Doe, J."],
            "title": "Testing",
            "city": "NY",
            "publisher": "Press",
            "year": 2024,
            "pages": 120,
        }
    ]
    # apa7 defaults to citation_open="(", citation_close=")", author_separator=" & ",
    # but user explicitly overrides to "[" / "]" and custom template.
    _, doc, _ = _build_doc(
        tmp_path,
        refs,
        "Ref {{cite:s1}}.",
        style={
            "preset": "apa7",
            "citation_open": "[",
            "citation_close": "]",
            "author_separator": ", ",
            "templates": {"book": "{authors} :: {title} ({year})"},
        },
    )
    assert doc.paragraphs[0].text == "Ref [Smith, Doe, 2024]."
    assert doc.paragraphs[1].text == "1 Smith, J., Doe, J. :: Testing (2024)"


def test_bilingual_locale_overrides_in_single_document(tmp_path):
    refs = [
        {
            "id": "ru_art",
            "type": "article",
            "language": "ru",
            "authors": ["Иванов И. И.", "Петров П. П.", "Сидоров С. С.", "Козлов К. К."],
            "title": "Анализ данных",
            "journal": "Вестник",
            "volume": 5,
            "issue": 2,
            "pages": "10–20",
            "year": 2024,
        },
        {
            "id": "ru_book",
            "type": "book",
            "language": "ru",
            "authors": ["Смирнов А. А."],
            "title": "Алгоритмы",
            "city": "Минск",
            "publisher": "БГУ",
            "year": 2023,
            "pages": 250,
        },
        {
            "id": "ru_web",
            "type": "web",
            "language": "ru",
            "title": "Документация",
            "url": "https://example.ru/docs",
            "accessed": "2026-01-10",
        },
        {
            "id": "en_art",
            "type": "article",
            "language": "en",
            "authors": ["Smith, J.", "Doe, J.", "Lee, K.", "Brown, M."],
            "title": "Data Analysis",
            "journal": "Journal of AI",
            "volume": 12,
            "issue": 3,
            "pages": "40–55",
            "year": 2025,
        },
        {
            "id": "en_book",
            "type": "book",
            "language": "en",
            "authors": ["Knuth, D."],
            "title": "Algorithms",
            "city": "Boston",
            "publisher": "Addison-Wesley",
            "year": 2020,
            "pages": 600,
        },
        {
            "id": "en_web",
            "type": "web",
            "language": "en",
            "title": "Python Spec",
            "url": "https://example.org/spec",
            "accessed": "2026-02-15",
        },
    ]
    style = {
        "max_authors": 3,
        "language_order": ["ru", "en"],
        "locale_overrides": {
            "ru": {
                "page_label": "с. ",
                "pages_prefix": "С. ",
                "pages_suffix": " с.",
                "accessed_label": "дата обращения: ",
                "volume_label": "Т. ",
                "issue_label": "№ ",
                "et_al_label": " [и др.]",
            },
            "en": {
                "page_label": "p. ",
                "pages_prefix": "P. ",
                "pages_suffix": " p.",
                "accessed_label": "accessed: ",
                "volume_label": "Vol. ",
                "issue_label": "No. ",
                "et_al_label": " [et al.]",
                "date_format": "%Y-%m-%d",
            },
        },
    }
    _, doc, _ = _build_doc(
        tmp_path,
        refs,
        "Ссылки {{cite:ru_art@12;en_art@44}} и {{cite:ru_book;ru_web;en_book;en_web}}.",
        style=style,
    )
    # Inline page locators use per-language page_label!
    assert "[1, с. 12; 4, p. 44]" in doc.paragraphs[0].text

    bib = [p.text for p in doc.paragraphs[1:]]
    # Russian entries use Russian conventions.
    assert "[и др.]" in bib[0] and "С. 10–20" in bib[0] and "Т. 5" in bib[0]
    assert "250 с." in bib[1]
    assert "дата обращения: 10.01.2026" in bib[2]
    # English entries use English conventions in the same document!
    assert "[et al.]" in bib[3] and "P. 40–55" in bib[3] and "Vol. 12" in bib[3] and "No. 3" in bib[3]
    assert "600 p." in bib[4]
    assert "accessed: 2026-02-15" in bib[5]


def test_narrative_citations_author_year_and_numeric_and_validation(tmp_path):
    refs = [
        {
            "id": "ivanov2024a",
            "type": "book",
            "language": "ru",
            "authors": ["Иванов И. И."],
            "title": "Книга 1",
            "city": "М.",
            "publisher": "Наука",
            "year": 2024,
            "pages": 100,
        },
        {
            "id": "ivanov2024b",
            "type": "book",
            "language": "ru",
            "authors": ["Иванов И. И."],
            "title": "Книга 2",
            "city": "М.",
            "publisher": "Наука",
            "year": 2024,
            "pages": 120,
        },
        {
            "id": "smith2024",
            "type": "article",
            "language": "en",
            "authors": ["Smith, John", "Doe, Jane"],
            "title": "Study",
            "journal": "Nature",
            "issue": 1,
            "pages": "1–5",
            "year": 2024,
        },
    ]
    _, doc_ay, html_ay = _build_doc(
        tmp_path,
        refs,
        "Как показал {{cite:ivanov2024a|narrative}}, а позже {{cite:ivanov2024b@15|narrative}} и {{cite:smith2024|narrative}}, см. также {{cite:smith2024}}.",
        style={
            "preset": "apa7",
            "locale_overrides": {"ru": {"page_label": "с. "}, "en": {"page_label": "p. "}},
        },
    )
    body = doc_ay.paragraphs[0].text
    assert body == (
        "Как показал Иванов (2024a), а позже Иванов (2024b, с. 15) и Smith & Doe (2024), см. также (Smith & Doe, 2024)."
    )
    assert "Иванов (2024a)" in html_ay

    # Narrative in numeric mode gives Author [N].
    _, doc_num, _ = _build_doc(
        tmp_path,
        refs,
        "Как показал {{cite:ivanov2024a|narrative}}.",
        style={"preset": "gost"},
    )
    assert doc_num.paragraphs[0].text == "Как показал Иванов [1]."

    # Invalid citation modifiers rejected before rendering.
    for bad in ("{{cite:ivanov2024a|unknown}}", "{{cite:ivanov2024a|}}", "{{cite:via:ivanov2024a|narrative}}"):
        with pytest.raises(ConfigLoadError):
            _build_doc(tmp_path, refs, f"Bad {bad}.", style={"preset": "apa7"})


def test_bibliography_style_v3_forbids_extra_and_invalid_presets():
    with pytest.raises(ValidationError):
        BibliographyStyle.model_validate({"preset": "chicago"})
    with pytest.raises(ValidationError, match="extra_forbidden"):
        BibliographyStyle.model_validate({"locale_overrides": {"en": {"bogus": "x"}}})
