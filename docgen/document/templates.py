"""Populate DOCX content slots while retaining static elements and native sections."""

import re
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.parts.hdrftr import FooterPart, HeaderPart
from lxml.etree import XMLSyntaxError

from docgen.config.document import DocumentConfig
from docgen.project.variables import TOKEN, expand_text

_SLOT = re.compile(r"\{\{content(?::([\w.-]+))?\}\}")


def _fill_fields(paragraph, variables: dict, metrics: dict) -> None:
    """Replace from right to left so a token split by Word retains its first run style."""
    pieces = paragraph.xpath("./w:r/w:t | ./w:hyperlink/w:r/w:t")
    starts = []
    offset = 0
    for piece in pieces:
        starts.append(offset)
        offset += len(piece.text or "")
    text = "".join(piece.text or "" for piece in pieces)
    if _SLOT.search(text) or "{{content:" in text:
        raise ValueError("content slot must occupy its own body paragraph")
    for match in reversed(list(TOKEN.finditer(text))):
        value = expand_text(match[0], variables, metrics)
        first = bisect_right(starts, match.start()) - 1
        last = bisect_right(starts, match.end() - 1) - 1
        for index in range(first, last + 1):
            piece = pieces[index]
            before = piece.text[: match.start() - starts[first]] if index == first else ""
            after = piece.text[match.end() - starts[last] :] if index == last else ""
            piece.text = before + (value if index == first else "") + after
            piece.set(qn("xml:space"), "preserve")


@dataclass
class TemplateFragment:
    """Native XML following one slot, inserted after its last generated section."""

    elements: list[BaseOxmlElement]
    section_break: BaseOxmlElement | None = None
    next_page: BaseOxmlElement | None = None

    def append_to(self, doc):
        body = doc._element.body
        if self.section_break is not None:
            active = body.sectPr
            body.replace(active, self.next_page)
            self.section_break.getparent().replace(self.section_break, active)
        for element in self.elements:
            body.insert_element_before(element, "w:sectPr")

    def advance_section(self, doc):
        if self.section_break is not None:
            body = doc._element.body
            body.replace(body.sectPr, self.next_page)


def _last_sections(config, names):
    """Resolve consecutive sections in their configured order, keeping numbering stable."""
    if not names:
        raise ValueError("expected a standalone {{content}} or named content paragraph")
    if None in names:
        if len(names) != 1 or any(section.template_slot for section in config.sections):
            raise ValueError("cannot mix or repeat {{content}} with named content slots")
        return [len(config.sections) - 1]
    if len(set(names)) != len(names):
        raise ValueError("duplicate named content slot")
    last = {}
    available = set(names)
    for index, section in enumerate(config.sections):
        keys = (section.template_slot,) if section.template_slot else (section.id, section.role, section.type)
        name = next((key for key in keys if key in available), None)
        if name is None:
            raise ValueError(f"no content slot for section {index}: {next(k for k in keys if k)}")
        if name in last and last[name] != index - 1:
            raise ValueError(f"sections for content slot {name} must be consecutive")
        last[name] = index
    unknown = available - last.keys()
    if unknown:
        raise ValueError(f"unused content slots: {', '.join(sorted(unknown))}")
    if list(last) != names:
        raise ValueError("content slots must follow project section order")
    return list(last.values())


def _extract(doc, config):
    body = doc._element.body
    names = []
    markers = set()
    for paragraph in doc.paragraphs:
        if match := _SLOT.fullmatch(paragraph.text.strip()):
            if paragraph._p.xpath(".//w:drawing | .//w:object | .//w:fldChar"):
                raise ValueError("content paragraph must contain only a marker")
            names.append(match[1])
            markers.add(paragraph._p)
    ends = iter(_last_sections(config, names))
    after = {}
    current = None
    for element in list(body):
        if element.tag == qn("w:sectPr"):
            continue
        if element in markers:
            current = after[next(ends)] = TemplateFragment([])
            if element.xpath("./w:pPr/w:sectPr"):
                element.clear_content()
            else:
                body.remove(element)
                continue
        if current is not None:
            body.remove(element)
            current.elements.append(element)
            if current.section_break is None:
                current.section_break = element.find("./" + qn("w:pPr") + "/" + qn("w:sectPr"))

    # python-docx appends into the final section. Stage each preceding layout as
    # the active last section, then restore its successor when a slot is filled.
    for fragment in reversed(after.values()):
        if fragment.section_break is not None:
            fragment.next_page = body.get_or_add_sectPr()
            body.replace(fragment.next_page, deepcopy(fragment.section_break))
    return after


def prepare_template(config: DocumentConfig, metrics: dict):
    """Return a Word document and native elements grouped by generated section index."""
    if config.base_template is None:
        return Document(), {}
    try:
        # Passing bytes avoids python-docx treating a directory as an unpacked package.
        doc = Document(BytesIO(config.base_template.read_bytes()))
        fragments = _extract(doc, config)
        for part in doc.part.package.parts:
            if part is doc.part or isinstance(part, (HeaderPart, FooterPart)):
                for paragraph in part.element.xpath(".//w:p"):
                    _fill_fields(paragraph, config.variables, metrics)
        for fragment in fragments.values():
            for element in fragment.elements:
                for paragraph in element.iter(qn("w:p")):
                    _fill_fields(paragraph, config.variables, metrics)
        return doc, fragments
    except (OSError, KeyError, ValueError, BadZipFile, XMLSyntaxError) as error:
        raise ValueError(f"invalid base_template {config.base_template}: {error}") from error


def validate_template(config: DocumentConfig, metrics: dict) -> None:
    prepare_template(config, metrics)


def inspect_template(path: Path) -> dict:
    """List paragraph/table styles and ordered content markers in a DOCX template."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"template file not found: {path}")
    try:
        doc = Document(BytesIO(resolved.read_bytes()))
        paragraph_styles = [style.name for style in doc.styles if style.type == WD_STYLE_TYPE.PARAGRAPH]
        table_styles = [style.name for style in doc.styles if style.type == WD_STYLE_TYPE.TABLE]
        markers = []
        for index, paragraph in enumerate(doc.paragraphs):
            text = paragraph.text
            for match in _SLOT.finditer(text):
                markers.append(
                    {
                        "marker": match.group(0),
                        "slot": match.group(1),
                        "paragraph_index": index,
                        "standalone": bool(_SLOT.fullmatch(text.strip())),
                    }
                )
        return {
            "kind": "docx",
            "path": str(resolved),
            "paragraph_styles": paragraph_styles,
            "table_styles": table_styles,
            "content_markers": markers,
        }
    except (OSError, KeyError, ValueError, BadZipFile, XMLSyntaxError, AttributeError, TypeError) as error:
        raise ValueError(f"invalid DOCX template {path}: {error}") from error
