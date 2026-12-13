"""Editable Word footnotes stored in a genuine related OOXML part."""

from __future__ import annotations

from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import CONTENT_TYPE as CT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.oxml import serialize_part_xml
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from .formatter import STYLE_NAMES

_MARKER = "Docgen Footnote Reference"


def _note(root, number: int):
    note = OxmlElement("w:footnote")
    note.set(qn("w:id"), str(number))
    root.append(note)
    p = OxmlElement("w:p")
    note.append(p)
    return note, p


def _initial_notes():
    root = OxmlElement("w:footnotes")
    for number, name in ((-1, "separator"), (0, "continuationSeparator")):
        note, p = _note(root, number)
        note.set(qn("w:type"), name)
        p.add_r().append(OxmlElement(f"w:{name}"))
    return root


class Footnotes:
    """Load the template's footnotes lazily and preserve all existing IDs and links."""

    def __init__(self, doc, *, footnote_style: str = STYLE_NAMES["footnote"], marker_style: str = _MARKER):
        self.doc = doc
        self.footnote_style = footnote_style
        self.marker_style = marker_style
        self.part = None

    def _open(self):
        try:
            self.part = self.doc.part.part_related_by(RT.FOOTNOTES)
            self.root = parse_xml(self.part.blob)
        except KeyError:
            self.root = _initial_notes()
            self.part = Part(PackURI("/word/footnotes.xml"), CT.WML_FOOTNOTES, package=self.doc.part.package)
            self.doc.part.relate_to(self.part, RT.FOOTNOTES)
        ids = (int(note.get(qn("w:id"))) for note in self.root.findall(qn("w:footnote")))
        self.next_id = max(0, max(ids, default=0)) + 1
        if self.marker_style not in self.doc.styles:
            style = self.doc.styles.add_style(self.marker_style, WD_STYLE_TYPE.CHARACTER)
            style.font.superscript = True

    def insert(self, paragraph: Paragraph, text: str):
        if self.part is None:
            self._open()
        reference = OxmlElement("w:footnoteReference")
        reference.set(qn("w:id"), str(self.next_id))
        paragraph.add_run(style=self.marker_style)._r.append(reference)
        _, p = _note(self.root, self.next_id)
        self.next_id += 1
        target = Paragraph(p, self.doc)
        target.style = self.footnote_style
        target.add_run(style=self.marker_style)._r.append(OxmlElement("w:footnoteRef"))
        target.add_run(" " + text)

    def finish(self):
        if self.part is not None:
            # python-docx loads this unsupported part as a generic, read-only Part.
            self.part._blob = serialize_part_xml(self.root)
