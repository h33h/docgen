"""Word TOCs have cached entries, with independent page references for PDF copies."""

import json

from docx import Document

from docgen.config.loader import load_project
from docgen.document import DocumentGenerator


def test_toc_caches_included_levels_with_unique_bookmarks_and_pdf_copy(tmp_path):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "kind": "document", "numbering": {"headings": True},
        "sections": [
            {"type": "toc", "title": "TOC", "max_level": 2},
            {"type": "content", "title": "First", "content": [
                {"type": "heading", "level": 2, "text": "Used"},
                {"type": "heading", "level": 3, "text": "Too deep"},
                {"type": "heading", "level": 2, "text": "Unlisted", "include_in_toc": False},
            ]},
            {"type": "toc", "min_level": 2, "max_level": 2},
            {"type": "bibliography", "title": "Sources"},
        ],
    }), encoding="utf-8")
    target = DocumentGenerator(load_project(source)).generate()
    doc = Document(target)
    assert "Update this field" not in doc._element.xml
    entries = [p for p in doc.paragraphs if p.style.name == "Docgen Contents"]
    assert [p.text.strip() for p in entries] == ["1 First", "1.1 Used", "Sources", "1.1 Used"]
    assert len(doc._element.xpath('.//w:instrText[starts-with(text(),"TOC ")]')) == 2
    names = doc._element.xpath(".//w:bookmarkStart/@w:name")
    assert len(names) == len(set(names)) == 3
    for p in entries:
        assert p._p.xpath("./w:pPr/w:tabs/w:tab/@w:leader") == ["dot"]
        refs = p._p.xpath('.//w:instrText[contains(text(),"PAGEREF")]/text()')
        assert len(refs) == 1 and refs[0].strip().split()[1] in names
    from docgen.document.sections.toc import prepare_for_pdf
    pdf_input = tmp_path / "copy.docx"
    before = target.read_bytes()
    prepare_for_pdf(target, pdf_input)
    assert target.read_bytes() == before
    copy = Document(pdf_input)
    assert len(copy._element.xpath(".//w:instrText")) == 4
    assert len(copy._element.xpath('.//w:fldChar[@w:fldCharType="end"]')) == 4
    assert all("PAGEREF " in value for value in copy._element.xpath(".//w:instrText/text()"))
