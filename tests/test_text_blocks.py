from pathlib import Path

from docx import Document
from pydantic import TypeAdapter
from docx.oxml.ns import qn
import pytest

from docgen.config.document import ContentBlock, DocumentConfig
from docgen.document.blocks import BlockRendererRegistry, RenderContext
from docgen.document.citations import CitationRegistry
from docgen.document.formatter import DocumentFormatter


def context():
    config = DocumentConfig.model_validate(
        {
            "kind": "document",
            "references": [{"id": "src", "text": "Source"}],
            "sections": [
                {"type": "content", "content": [{"type": "paragraph", "text": "x"}]}
            ],
        }
    )
    doc = Document()
    DocumentFormatter(config.style_profile).apply(doc)
    return RenderContext(doc, config, CitationRegistry(config.references), Path.cwd(), None)


def test_text_blocks_render_in_order():
    ctx = context()
    raw_blocks = [
        {"type": "heading", "text": "Heading", "level": 2},
        {"type": "paragraph", "text": "Claim {{cite:src}}", "bold": True},
        {"type": "bullet_list", "items": ["One", "Two"]},
        {"type": "numbered_list", "items": ["First"], "start": 3},
        {"type": "page_break"},
    ]
    blocks = TypeAdapter(list[ContentBlock]).validate_python(raw_blocks)
    for block in blocks:
        BlockRendererRegistry.render(block, ctx)
    assert [paragraph.text for paragraph in ctx.doc.paragraphs[:5]] == [
        "Heading",
        "Claim [1]",
        "One",
        "Two",
        "First",
    ]
    assert ctx.doc.paragraphs[0].style.name == "Heading 2"
    assert ctx.doc.paragraphs[1].runs[0].bold is True
    assert ctx.doc.paragraphs[2].style.name == "Docgen List"
    assert "w:type=\"page\"" in ctx.doc.paragraphs[-1]._element.xml


def test_numbered_list_uses_requested_start():
    ctx = context()
    block = TypeAdapter(ContentBlock).validate_python(
        {"type": "numbered_list", "items": ["Three", "Four"], "start": 3}
    )
    BlockRendererRegistry.render(block, ctx)
    numbering_xml = ctx.doc.part.numbering_part.element.xml
    assert 'w:startOverride w:val="3"' in numbering_xml
    first_num_id = ctx.doc.paragraphs[0]._p.pPr.numPr.numId.val
    second_num_id = ctx.doc.paragraphs[1]._p.pPr.numPr.numId.val
    assert first_num_id == second_num_id


def test_non_toc_heading_is_visual_but_not_heading_style():
    ctx = context()
    block = TypeAdapter(ContentBlock).validate_python(
        {"type": "heading", "text": "Cover", "level": 1, "include_in_toc": False}
    )
    BlockRendererRegistry.render(block, ctx)
    assert ctx.doc.paragraphs[0].style.name == "Docgen Unlisted Heading 1"
    assert ctx.doc.paragraphs[0].style.font.bold is True


@pytest.mark.parametrize("kind,number_format", [("bullet_list", "bullet"), ("numbered_list", "decimal")])
@pytest.mark.parametrize("level,left_indent", list(enumerate([720, 1440, 2160, 2880, 3600, 4320, 5040, 5760, 6480])))
def test_each_list_level_has_a_real_numbering_definition(kind, number_format, level, left_indent):
    ctx = context()
    block = TypeAdapter(ContentBlock).validate_python(
        {"type": kind, "level": level, "items": ["First", "Second"]}
    )
    BlockRendererRegistry.render(block, ctx)
    properties = ctx.doc.paragraphs[0]._p.xpath("./w:pPr/w:numPr")
    assert len(properties) == 1
    assert properties[0].ilvl.val == level
    num_id = properties[0].numId.val
    assert ctx.doc.paragraphs[1]._p.pPr.numPr.numId.val == num_id
    numbering = ctx.doc.part.numbering_part.element
    abstract_id = numbering.xpath(f'./w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')[0]
    levels = numbering.xpath(
        f'./w:abstractNum[@w:abstractNumId="{abstract_id}"]/w:lvl[@w:ilvl="{level}"]'
    )
    assert len(levels) == 1
    assert levels[0].find(qn("w:numFmt")).get(qn("w:val")) == number_format
    assert levels[0].find(qn("w:pPr")).find(qn("w:ind")).get(qn("w:left")) == str(left_indent)


def test_separate_numbered_lists_keep_independent_starts_at_deep_level():
    ctx = context()
    for start in (3, 7):
        block = TypeAdapter(ContentBlock).validate_python(
            {"type": "numbered_list", "level": 4, "start": start, "items": ["Item"]}
        )
        BlockRendererRegistry.render(block, ctx)
    numbering = ctx.doc.part.numbering_part.element
    num_ids = [paragraph._p.pPr.numPr.numId.val for paragraph in ctx.doc.paragraphs]
    assert num_ids[0] != num_ids[1]
    for num_id, expected_start in zip(num_ids, ("3", "7")):
        assert numbering.xpath(
            f'./w:num[@w:numId="{num_id}"]/w:lvlOverride[@w:ilvl="4"]/w:startOverride/@w:val'
        ) == [expected_start]
