"""Tests for Bibliography 2.0: structured sources, citation styles, range collapse, and imports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document

from docgen.cli import main
from docgen.config.loader import ConfigLoadError, load_project
from docgen.document import DocumentGenerator
from docgen.document.preview import render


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
    html = render(loaded, lambda _: "")
    return loaded, doc, html


def test_structured_conference_law_patent_and_extended_web_references(tmp_path):
    refs = [
        {
            "id": "conf",
            "type": "conference",
            "authors": ["Иванов И. И.", "Петров П. П."],
            "title": "Методы анализа данных",
            "proceedings": "Труды конференции ИТ-2025",
            "city": "Минск",
            "year": 2025,
            "pages": "10–18",
        },
        {
            "id": "law1",
            "type": "law",
            "title": "Об информации, информационных технологиях и о защите информации",
            "kind": "Федеральный закон",
            "number": "149-ФЗ",
            "adopted": "2006-07-27",
            "source": "Собрание законодательства РФ. – 2006. – № 31",
            "url": "https://example.org/law/149",
            "accessed": "2026-01-15",
        },
        {
            "id": "pat1",
            "type": "patent",
            "authors": ["Сидоров С. С."],
            "title": "Способ сжатия изображений",
            "number": "2754321",
            "country": "РФ",
            "year": 2024,
            "ipc": "G06T 9/00",
        },
        {
            "id": "pat2",
            "type": "patent",
            "authors": ["Кузнецов К. К."],
            "title": "Устройство фильтрации",
            "number": "2700001",
            "country": "РФ",
            "year": 2023,
        },
        {
            "id": "web_ext",
            "type": "web",
            "authors": ["Смирнов А. А."],
            "title": "Архитектура микросервисов",
            "site": "Habr",
            "year": 2025,
            "url": "https://habr.com/ru/articles/1",
            "accessed": "2026-02-01",
        },
        {
            "id": "web_plain",
            "type": "web",
            "title": "Python Docs",
            "url": "https://docs.python.org",
            "accessed": "2026-02-01",
        },
    ]
    _, doc, html = _build_doc(
        tmp_path,
        refs,
        "Ссылки {{cite:conf;law1;pat1;pat2;web_ext;web_plain}}.",
    )
    texts = [p.text for p in doc.paragraphs]
    assert texts[0] == "Ссылки [1; 2; 3; 4; 5; 6]."
    assert "Иванов И. И., Петров П. П. Методы анализа данных // Труды конференции ИТ-2025. – Минск, 2025. – С. 10–18." in texts[1]
    assert "Федеральный закон" in texts[2] and "27.07.2006" in texts[2] and "149-ФЗ" in texts[2]
    assert "https://example.org/law/149" in texts[2] and "15.01.2026" in texts[2]
    assert "пат. 2754321 РФ" in texts[3] and "G06T 9/00" in texts[3] and "Сидоров С. С." in texts[3]
    assert "пат. 2700001 РФ" in texts[4] and "МПК" not in texts[4]
    assert "Смирнов А. А." in texts[5] and "Habr" in texts[5] and "2025" in texts[5]
    assert texts[6] == "6 Python Docs. – URL: https://docs.python.org (дата обращения: 01.02.2026)."
    assert "Труды конференции ИТ-2025" in html


@pytest.mark.parametrize(
    "bad_ref,match",
    [
        (
            {
                "id": "c",
                "type": "conference",
                "authors": ["A"],
                "title": "T",
                "proceedings": "P",
                "city": "M",
                "year": 2025,
                "pages": "20-10",
            },
            "pages",
        ),
        (
            {
                "id": "l",
                "type": "law",
                "title": "T",
                "kind": "Law",
                "number": "1",
                "adopted": "2025-01-01",
                "source": "Gazette",
                "accessed": "2026-01-01",
            },
            "url",
        ),
        (
            {
                "id": "p",
                "type": "patent",
                "authors": ["A"],
                "title": "T",
                "number": "1",
                "country": "RU",
                "year": 2025,
                "unknown": 1,
            },
            "unknown",
        ),
        (
            {
                "id": "w",
                "type": "web",
                "title": "T",
                "authors": [],
                "url": "https://example.org",
                "accessed": "2026-01-01",
            },
            "authors",
        ),
    ],
)
def test_new_structured_reference_validation_errors(tmp_path, bad_ref, match):
    with pytest.raises(ConfigLoadError, match=match):
        _build_doc(tmp_path, [bad_ref], "See {{cite:" + bad_ref["id"] + "}}.")


def test_custom_templates_work_for_new_structured_types(tmp_path):
    refs = [
        {
            "id": "c",
            "type": "conference",
            "authors": ["Ivanov"],
            "title": "Paper",
            "proceedings": "ICML",
            "city": "Vienna",
            "year": 2024,
            "pages": "1-5",
        },
        {
            "id": "l",
            "type": "law",
            "title": "Data Act",
            "kind": "Act",
            "number": "42",
            "adopted": "2024-05-10",
            "source": "Official Journal",
        },
        {
            "id": "p",
            "type": "patent",
            "authors": ["Doe"],
            "title": "Widget",
            "number": "US999",
            "country": "US",
            "year": 2025,
            "ipc": "G06F",
        },
    ]
    style = {
        "templates": {
            "conference": "{authors} ({year}) {title}, {proceedings}, {city}, {pages}",
            "law": "{kind} {number}: {title} ({adopted}) — {source}",
            "patent": "{country} {number} ({ipc}): {title} by {authors}, {year}",
        }
    }
    _, doc, _ = _build_doc(tmp_path, refs, "{{cite:c;l;p}}", style=style)
    assert doc.paragraphs[1].text == "1 Ivanov (2024) Paper, ICML, Vienna, 1-5"
    assert doc.paragraphs[2].text == "2 Act 42: Data Act (10.05.2024) — Official Journal"
    assert doc.paragraphs[3].text == "3 US US999 (G06F): Widget by Doe, 2025"


def test_max_authors_and_et_al_label(tmp_path):
    refs = [
        {
            "id": "three",
            "type": "book",
            "authors": ["А. А. Первый", "Б. Б. Второй", "В. В. Третий"],
            "title": "Три автора",
            "city": "М.",
            "publisher": "Наука",
            "year": 2024,
            "pages": 100,
        },
        {
            "id": "four",
            "type": "book",
            "authors": ["А. А. Первый", "Б. Б. Второй", "В. В. Третий", "Г. Г. Четвёртый"],
            "title": "Четыре автора",
            "city": "М.",
            "publisher": "Наука",
            "year": 2025,
            "pages": 200,
        },
        {
            "id": "web4",
            "type": "web",
            "authors": ["A", "B", "C", "D"],
            "title": "Web",
            "url": "https://example.org",
            "accessed": "2026-01-01",
        },
    ]
    _, doc, _ = _build_doc(
        tmp_path,
        refs,
        "{{cite:three;four;web4}}",
        style={"max_authors": 3},
    )
    assert "В. В. Третий." in doc.paragraphs[1].text
    assert "[и др.]" not in doc.paragraphs[1].text
    assert "А. А. Первый, Б. Б. Второй, В. В. Третий [и др.]." in doc.paragraphs[2].text
    assert "Четвёртый" not in doc.paragraphs[2].text
    assert "A, B, C [и др.]." in doc.paragraphs[3].text

    _, doc_en, _ = _build_doc(
        tmp_path,
        refs,
        "{{cite:four}}",
        style={"max_authors": 1, "et_al_label": " et al."},
    )
    assert doc_en.paragraphs[1].text.startswith("1 А. А. Первый et al. Четыре автора.")


def test_sort_citations_and_collapse_ranges_preserve_page_locators(tmp_path):
    refs = [{"id": f"r{i}", "text": f"Source {i}."} for i in range(1, 8)]
    text = (
        "Order {{cite:r1}} {{cite:r2}} {{cite:r3}} {{cite:r4}} {{cite:r5}} {{cite:r6}} {{cite:r7}}. "
        "Range {{cite:r3;r1;r2}}. "
        "Mixed {{cite:r4@45;r1;r3;r2}}. "
        "Pair {{cite:r2;r1}}. "
        "Double {{cite:r7;r5;r6;r2;r3;r1}}. "
        "Via {{cite:via:r3;r1;r2}}."
    )
    _, doc, html = _build_doc(
        tmp_path,
        refs,
        text,
        style={"sort_citations": True, "collapse_ranges": True},
    )
    body = doc.paragraphs[0].text
    assert "Range [1–3]." in body
    assert "Mixed [1–3; 4, с. 45]." in body
    assert "Pair [1; 2]." in body
    assert "Double [1–3; 5–7]." in body
    assert "Via [цит. по: 1–3]." in body
    assert "Range [1–3]." in html


def test_collapse_ranges_without_sort_only_collapses_adjacent_runs(tmp_path):
    refs = [{"id": f"r{i}", "text": f"Source {i}."} for i in range(1, 4)]
    text = "Init {{cite:r1}} {{cite:r2}} {{cite:r3}}. Unsorted {{cite:r3;r1;r2}}. Ordered {{cite:r1;r2;r3}}."
    _, doc, _ = _build_doc(
        tmp_path,
        refs,
        text,
        style={"sort_citations": False, "collapse_ranges": True},
    )
    body = doc.paragraphs[0].text
    assert "Unsorted [3; 1; 2]." in body
    assert "Ordered [1–3]." in body


def test_author_year_citation_style_with_disambiguation_and_locators(tmp_path):
    refs = [
        {
            "id": "ivanov1",
            "type": "book",
            "authors": ["Иванов И. И."],
            "title": "Первая книга",
            "city": "М.",
            "publisher": "Наука",
            "year": 2024,
            "pages": 100,
        },
        {
            "id": "ivanov2",
            "type": "article",
            "authors": ["Иванов И. И."],
            "title": "Вторая статья",
            "journal": "Журнал",
            "issue": 2,
            "pages": "1–10",
            "year": 2024,
        },
        {
            "id": "pair",
            "type": "article",
            "authors": ["Smith, John", "Doe, Jane"],
            "title": "Joint Study",
            "journal": "Nature",
            "issue": 1,
            "pages": "5–12",
            "year": 2023,
        },
        {
            "id": "many",
            "type": "conference",
            "authors": ["Петров П. П.", "Сидоров С. С.", "Козлов К. К."],
            "title": "Доклад",
            "proceedings": "Конф.",
            "city": "Минск",
            "year": 2025,
            "pages": "10–15",
        },
    ]
    _, doc, html = _build_doc(
        tmp_path,
        refs,
        "См. {{cite:ivanov1@45;ivanov2}} и {{cite:pair;many}}.",
        style={"citation_style": "author_year", "citation_open": "(", "citation_close": ")"},
    )
    assert doc.paragraphs[0].text == "См. (Иванов, 2024a, с. 45; Иванов, 2024b) и (Smith, Doe, 2023; Петров [и др.], 2025)."
    assert "(Иванов, 2024a, с. 45; Иванов, 2024b)" in html


def test_import_bibtex_ris_and_csl_directly_and_track_dependencies(tmp_path):
    bib = tmp_path / "refs.bib"
    bib.write_text(
        """
@article{smith2024,
  author = {Smith, John and Doe, Jane},
  title = {Fast {ML} Pipelines},
  journal = {Journal of AI},
  number = {4},
  pages = {10--25},
  year = {2024},
  language = {en}
}
@inproceedings{ivanov2025,
  author = {Иванов, И. И.},
  title = {Оптимизация систем},
  booktitle = {Труды ИТ-2025},
  address = {Минск},
  year = {2025},
  pages = {30--38},
  language = {ru}
}
@misc{plain2023,
  author = {Brown, Alex},
  title = {Technical Note},
  year = {2023}
}
""",
        encoding="utf-8",
    )
    loaded, doc, _ = _build_doc(tmp_path, "refs.bib", "See {{cite:smith2024;ivanov2025;plain2023}}.")
    assert bib.resolve() in loaded.dependencies
    assert doc.paragraphs[0].text == "See [1; 2; 3]."
    assert "Journal of AI" in doc.paragraphs[1].text and "10–25" in doc.paragraphs[1].text
    assert "Труды ИТ-2025" in doc.paragraphs[2].text and "Минск" in doc.paragraphs[2].text
    assert "Technical Note" in doc.paragraphs[3].text

    ris = tmp_path / "refs.ris"
    ris.write_text(
        """TY  - BOOK
ID  - knuth1997
AU  - Knuth, Donald E.
TI  - The Art of Computer Programming
CY  - Boston
PB  - Addison-Wesley
PY  - 1997
SP  - 650
ER  -

TY  - JOUR
ID  - shannon1948
AU  - Shannon, Claude E.
TI  - A Mathematical Theory of Communication
JO  - Bell System Technical Journal
IS  - 3
SP  - 379
EP  - 423
PY  - 1948
ER  -
""",
        encoding="utf-8",
    )
    loaded_ris, doc_ris, _ = _build_doc(tmp_path, "refs.ris", "Classics {{cite:knuth1997;shannon1948}}.")
    assert ris.resolve() in loaded_ris.dependencies
    assert "Addison-Wesley" in doc_ris.paragraphs[1].text
    assert "Bell System Technical Journal" in doc_ris.paragraphs[2].text and "379–423" in doc_ris.paragraphs[2].text

    csl = tmp_path / "refs.csl.json"
    csl.write_text(
        json.dumps(
            [
                {
                    "id": "csl_art",
                    "type": "article-journal",
                    "title": "Declarative Docs",
                    "author": [{"family": "Petrov", "given": "P."}],
                    "container-title": "Software Journal",
                    "issue": "2",
                    "page": "12-20",
                    "issued": {"date-parts": [[2025]]},
                },
                {
                    "id": "csl_web",
                    "type": "webpage",
                    "title": "Spec",
                    "URL": "https://example.org/spec",
                    "accessed": {"date-parts": [[2026, 3, 5]]},
                    "container-title": "Example Org",
                    "issued": {"date-parts": [[2025]]},
                },
            ]
        ),
        encoding="utf-8",
    )
    loaded_csl, doc_csl, _ = _build_doc(tmp_path, "refs.csl.json", "CSL {{cite:csl_art;csl_web}}.")
    assert csl.resolve() in loaded_csl.dependencies
    assert "Software Journal" in doc_csl.paragraphs[1].text
    assert "Example Org" in doc_csl.paragraphs[2].text and "05.03.2026" in doc_csl.paragraphs[2].text


def test_external_bibliography_respects_project_root_boundaries(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    outside = tmp_path / "outside.bib"
    outside.write_text("@book{a, author={X}, title={Y}, publisher={P}, address={C}, year={2024}, pages={10}}", encoding="utf-8")
    link = project_dir / "escape.bib"
    link.symlink_to(outside)

    with pytest.raises(ConfigLoadError):
        _build_doc(project_dir, "../outside.bib", "{{cite:a}}")
    with pytest.raises(ConfigLoadError):
        _build_doc(project_dir, "escape.bib", "{{cite:a}}")


def test_cli_import_references_converts_bib_ris_csl_to_editable_json(tmp_path, capsys):
    bib = tmp_path / "library.bib"
    bib.write_text(
        "@book{b1, author={Иванов И. И.}, title={Алгоритмы}, address={Минск}, publisher={БГУ}, year={2025}, pages={240}}\n",
        encoding="utf-8",
    )
    out = tmp_path / "refs.json"
    assert main(["import", "references", str(bib), "-o", str(out)]) == 0
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["id"] == "b1" and data[0]["type"] == "book" and data[0]["pages"] == 240

    # Resulting JSON works directly in a document project.
    _, doc, _ = _build_doc(tmp_path, "refs.json", "Книга {{cite:b1}}.")
    assert "Алгоритмы" in doc.paragraphs[1].text

    # Stdout mode when -o is omitted.
    capsys.readouterr()
    assert main(["import", "references", str(bib)]) == 0
    stdout_data = json.loads(capsys.readouterr().out)
    assert stdout_data[0]["id"] == "b1"

    # Missing file fails with exit code 1.
    assert main(["import", "references", str(tmp_path / "missing.bib"), "-o", str(out)]) == 1
    # Directory target fails with exit code 1.
    assert main(["import", "references", str(bib), "-o", str(tmp_path)]) == 1


def test_author_year_handles_non_authored_sources_and_sorting(tmp_path):
    refs = [
        {
            "id": "std",
            "type": "standard",
            "designation": "ГОСТ 7.32-2017",
            "title": "Отчёт о НИР",
            "city": "М.",
            "publisher": "Стандартинформ",
            "year": 2017,
            "pages": 32,
        },
        {
            "id": "law",
            "type": "law",
            "title": "О науке",
            "kind": "Закон",
            "number": "12-З",
            "adopted": "27.05.2022",
            "source": "Портал",
        },
        {
            "id": "web",
            "type": "web",
            "title": "Portal",
            "site": "Docs",
            "url": "https://example.org",
            "accessed": "2026-01-10",
        },
        {"id": "raw", "text": "Plain reference."},
    ]
    _, doc, _ = _build_doc(
        tmp_path,
        refs,
        "{{cite:std}} {{cite:law}} {{cite:web}} {{cite:raw}} | {{cite:raw;std}}",
        style={"citation_style": "author_year", "sort_citations": True},
    )
    assert doc.paragraphs[0].text == "[ГОСТ 7.32-2017, 2017] [Закон 12-З, 2022] [Docs, 2026] [raw] | [ГОСТ 7.32-2017, 2017; raw]"


def test_import_parsers_reject_malformed_inputs_and_duplicates(tmp_path):
    from docgen.project.bibliography_import import load_references_file

    bad_bib = tmp_path / "bad.bib"
    bad_bib.write_text("@book{a, title={Unclosed", encoding="utf-8")
    with pytest.raises(ValueError, match="unclosed"):
        load_references_file(bad_bib)

    dup_bib = tmp_path / "dup.bib"
    dup_bib.write_text("@misc{same, title={A}}\n@misc{same, title={B}}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_references_file(dup_bib)

    bad_ris = tmp_path / "bad.ris"
    bad_ris.write_text("TY  - BOOK\nTI  - Missing ER\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ER"):
        load_references_file(bad_ris)

    bad_csl = tmp_path / "bad.csl.json"
    bad_csl.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty"):
        load_references_file(bad_csl)

