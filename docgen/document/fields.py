"""Word fields, bookmarks and dynamic counts shared by contents and text blocks."""

from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def field_mark(kind: str):
    element = OxmlElement("w:fldChar")
    element.set(qn("w:fldCharType"), kind)
    return element


def begin_field(run, code: str):
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = code
    run._r.extend((field_mark("begin"), instruction, field_mark("separate")))
    return instruction


def enable_updates(doc) -> None:
    settings = doc.settings._element
    update = settings.find(qn("w:updateFields"))
    if update is None:
        update = OxmlElement("w:updateFields")
        settings.append(update)
    update.set(qn("w:val"), "true")


def bookmark(paragraph, number: int) -> str:
    name = f"_DocgenHeading{number}"
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(number))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(number))
    paragraph._p.get_or_add_pPr().addnext(start)
    paragraph._p.append(end)
    return name


def add_count_field(paragraph, field: str, context) -> None:
    enable_updates(context.doc)
    instruction = begin_field(paragraph.add_run(), " NUMPAGES ")
    if field == "page_count":
        context.page_references.append(instruction)
    paragraph.add_run()._r.append(field_mark("end"))
