"""Profile-driven source descriptions in bibliography, citations, sorting and HTML."""

import json

import pytest
from docx import Document

from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


def project(root, references, style, text):
    source = root / "document.json"
    (root / "style.json").write_text(json.dumps(style))
    source.write_text(
        json.dumps(
            {
                "kind": "document",
                "references": references,
                "bibliography_style": "style.json",
                "sections": [
                    {"type": "bibliography", "title": None},
                    {"type": "content", "content": [{"type": "paragraph", "text": text}]},
                ],
            }
        )
    )
    return load_project(source)


ARTICLE = {
    "id": "article",
    "type": "article",
    "title": "Analysis",
    "authors": ["Zimmer", "Baker"],
    "journal": "Science",
    "issue": "5(20)",
    "pages": "20–30",
    "year": 2021,
}
CHAPTER = {
    "id": "chapter",
    "type": "chapter",
    "title": "Chapter",
    "authors": ["Petrov"],
    "book_title": "The handbook",
    "city": "Minsk",
    "publisher": "Press",
    "pages": "15-17",
    "year": 2024,
}
THESIS = {
    "id": "thesis",
    "type": "thesis",
    "title": "Paper",
    "authors": ["Alex"],
    "degree": "PhD",
    "institution": "University",
    "city": "Nice",
    "pages": 135,
    "year": 2008,
}
STANDARD = {
    "id": "standard",
    "type": "standard",
    "designation": "N 23",
    "title": "Research",
    "publisher": "Press",
    "city": "Minsk",
    "pages": 45,
    "year": 2005,
}


def test_new_source_types_have_readable_default_descriptions(tmp_path):
    p = project(
        tmp_path, [ARTICLE, CHAPTER, THESIS, STANDARD], {}, "{{cite:article;chapter;thesis;standard}}"
    )
    doc = Document(DocumentGenerator(p).generate())
    assert [paragraph.text for paragraph in doc.paragraphs] == [
        "1 Zimmer, Baker. Analysis // Science. – 2021. – № 5(20). – С. 20–30.",
        "2 Petrov. Chapter // The handbook. – Minsk : Press, 2024. – С. 15-17.",
        "3 Alex. Paper : PhD / University. – Nice, 2008. – 135 с.",
        "4 N 23. Research. – Minsk : Press, 2005. – 45 с.",
        "[1; 2; 3; 4]",
    ]


def test_external_profile_controls_rendered_sort_order_and_escape(tmp_path):
    p = project(
        tmp_path,
        [ARTICLE, {"id": "raw", "text": "Book."}],
        {
            "templates": {"article": "{title} <{year}>, {authors}. {journal} {issue}, {pages}."},
            "author_separator": " & ",
            "citation_open": "(",
            "citation_close": ")",
            "citation_separator": " / ",
            "page_label": "p. ",
            "order": "alphabetical",
        },
        "Text {{cite:raw;article@25}}.",
    )
    assert (tmp_path / "style.json").resolve() in p.dependencies
    doc = Document(DocumentGenerator(p).generate())
    assert [paragraph.text for paragraph in doc.paragraphs] == [
        "1 Analysis <2021>, Zimmer & Baker. Science 5(20), 20–30.",
        "2 Book.",
        "Text (2 / 1, p. 25).",
    ]
    html = render(p, lambda _: "")
    assert "Analysis &lt;2021&gt;, Zimmer &amp; Baker." in html
    assert "Text (2 / 1, p. 25)." in html


@pytest.mark.parametrize(
    "template",
    [
        "{authors[0]}",
        "{title.__class__}",
        "{title!r}",
        "{title:>230}",
        "{author}",
        "{}",
        "{title",
        "constant",
        "{publisher}",
        "{title:{publisher}}",
    ],
)
def test_expressions_and_mismatched_fields_rejected_even_without_references(tmp_path, template):
    with pytest.raises(ConfigLoadError, match="article"):
        project(tmp_path, [], {"templates": {"article": template}}, "Text.")


@pytest.mark.parametrize(
    "source,key",
    [
        (ARTICLE, "journal"),
        (ARTICLE, "pages"),
        (CHAPTER, "book_title"),
        (THESIS, "institution"),
        (STANDARD, "designation"),
    ],
)
def test_mandatory_fields_on_each_structured_type(tmp_path, source, key):
    with pytest.raises(ConfigLoadError, match=key):
        project(tmp_path, [{k: v for k, v in source.items() if k != key}], {}, "Text.")


@pytest.mark.parametrize("pages", ["0", "25–12", "ABC", "55--58"])
def test_page_ranges_must_be_positive_and_in_order(tmp_path, pages):
    with pytest.raises(ConfigLoadError, match="pages"):
        project(tmp_path, [ARTICLE | {"pages": pages}], {}, "Text.")
