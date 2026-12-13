"""Read and populate cached page numbers in DOCX PAGEREF and NUMPAGES fields."""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.shared import Cm, Pt

from docgen.document.fields import begin_field, field_mark
from docgen.document.sections.toc import prepare_for_pdf
from docgen.io import atomic_save

_BM_LINE = re.compile(r"DOCGEN_BM\|([^|\r\n]+)\|([^\r\n|]+?)(?:\|END)?(?:\s|$)")
_NP_LINE = re.compile(r"DOCGEN_NP\|([^\r\n|]+?)(?:\|END)?(?:\s|$)")
_ERROR_PREFIXES = ("error!", "ошибка!", "**")


def _parse_instruction(instruction: str) -> tuple[str | None, str | None]:
    tokens = instruction.strip().split()
    if not tokens:
        return None, None
    kind = tokens[0].upper()
    if kind == "PAGEREF" and len(tokens) >= 2:
        return "PAGEREF", tokens[1]
    if kind == "NUMPAGES":
        return "NUMPAGES", None
    return None, None


def _iter_paragraphs(doc):
    yield from doc.element.body.xpath(".//w:p")
    for part in doc.part.package.parts:
        if isinstance(part, (HeaderPart, FooterPart)):
            yield from part.element.xpath(".//w:p")


def _iter_containers(paragraph):
    yield paragraph
    for hyperlink in paragraph.findall(qn("w:hyperlink")):
        yield hyperlink


def _is_valid_cached_value(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return False
    lowered = cleaned.casefold()
    return not any(lowered.startswith(prefix) for prefix in _ERROR_PREFIXES)


def referenced_fields(docx_path: Path) -> tuple[list[str], bool]:
    """Return ordered unique PAGEREF bookmark names and whether NUMPAGES is present."""
    doc = Document(BytesIO(Path(docx_path).read_bytes()))
    bookmarks: list[str] = []
    seen: set[str] = set()
    has_numpages = False

    for paragraph in _iter_paragraphs(doc):
        for container in _iter_containers(paragraph):
            stack: list[dict] = []
            for child in list(container):
                if child.tag != qn("w:r"):
                    continue
                for elem in child:
                    if elem.tag == qn("w:fldChar"):
                        ftype = elem.get(qn("w:fldCharType"))
                        if ftype == "begin":
                            stack.append({"instr": [], "separated": False})
                        elif ftype == "separate" and stack:
                            stack[-1]["separated"] = True
                        elif ftype == "end" and stack:
                            frame = stack.pop()
                            kind, target = _parse_instruction("".join(frame["instr"]))
                            if kind == "PAGEREF" and target and target not in seen:
                                seen.add(target)
                                bookmarks.append(target)
                            elif kind == "NUMPAGES":
                                has_numpages = True
                    elif elem.tag == qn("w:instrText") and stack and not stack[-1]["separated"]:
                        if elem.text:
                            stack[-1]["instr"].append(elem.text)
    return bookmarks, has_numpages


def build_probe_docx(
    source: Path,
    destination: Path,
    bookmarks: list[str],
    *,
    include_numpages: bool = False,
) -> None:
    """Create a temporary DOCX copy with trailing PAGEREF/NUMPAGES sentinel lines."""
    prepare_for_pdf(source, destination)
    doc = Document(destination)
    doc.add_page_break()

    def _probe_paragraph():
        para = doc.add_paragraph()
        para.paragraph_format.first_line_indent = Cm(0)
        para.paragraph_format.space_before = Pt(0)
        para.paragraph_format.space_after = Pt(0)
        return para

    for bm in bookmarks:
        para = _probe_paragraph()
        head = para.add_run(f"DOCGEN_BM|{bm}|")
        head.font.size = Pt(8)
        field_run = para.add_run()
        field_run.font.size = Pt(8)
        begin_field(field_run, f" PAGEREF {bm} ")
        end_run = para.add_run()
        end_run.font.size = Pt(8)
        end_run._r.append(field_mark("end"))
        tail = para.add_run("|END")
        tail.font.size = Pt(8)

    if include_numpages:
        para = _probe_paragraph()
        head = para.add_run("DOCGEN_NP|")
        head.font.size = Pt(8)
        field_run = para.add_run()
        field_run.font.size = Pt(8)
        begin_field(field_run, " NUMPAGES ")
        end_run = para.add_run()
        end_run.font.size = Pt(8)
        end_run._r.append(field_mark("end"))
        tail = para.add_run("|END")
        tail.font.size = Pt(8)

    doc.save(destination)


def parse_field_markers(text: str, *, probe_pages: int = 0) -> tuple[dict[str, str], str | None]:
    """Parse DOCGEN_BM / DOCGEN_NP lines from Word stdout or LibreOffice probe PDF text."""
    bookmarks: dict[str, str] = {}
    for match in _BM_LINE.finditer(text):
        name = match.group(1).strip()
        value = match.group(2).strip()
        if name and _is_valid_cached_value(value):
            bookmarks[name] = value
            if name.startswith("DG_"):
                bookmarks.setdefault(name[2:], value)

    numpages: str | None = None
    for match in _NP_LINE.finditer(text):
        value = match.group(1).strip()
        if _is_valid_cached_value(value):
            if probe_pages > 0 and value.isdigit():
                numpages = str(max(1, int(value) - probe_pages))
            else:
                numpages = value
    return bookmarks, numpages


def apply_cached_fields(
    docx_path: Path,
    bookmark_pages: dict[str, str],
    *,
    numpages: str | None = None,
    clear_update_flag: bool = True,
) -> int:
    """Write cached page numbers into PAGEREF/NUMPAGES fields without altering styles or live fields."""
    if not bookmark_pages and numpages is None:
        return 0
    path = Path(docx_path)
    doc = Document(BytesIO(path.read_bytes()))
    updated = 0
    unresolved = 0

    for paragraph in _iter_paragraphs(doc):
        for container in _iter_containers(paragraph):
            stack: list[dict] = []
            for child in list(container):
                if child.tag != qn("w:r"):
                    continue
                has_fld_char = False
                for elem in list(child):
                    if elem.tag == qn("w:fldChar"):
                        has_fld_char = True
                        ftype = elem.get(qn("w:fldCharType"))
                        if ftype == "begin":
                            r_pr = child.find(qn("w:rPr"))
                            stack.append(
                                {
                                    "instr": [],
                                    "sep_run": None,
                                    "result_runs": [],
                                    "rPr": deepcopy(r_pr) if r_pr is not None else None,
                                }
                            )
                        elif ftype == "separate" and stack:
                            stack[-1]["sep_run"] = child
                        elif ftype == "end" and stack:
                            frame = stack.pop()
                            kind, target = _parse_instruction("".join(frame["instr"]))
                            value = None
                            if kind == "PAGEREF" and target is not None:
                                value = bookmark_pages.get(target)
                                if value is None:
                                    unresolved += 1
                            elif kind == "NUMPAGES":
                                value = numpages
                                if value is None:
                                    unresolved += 1
                            if value is not None and frame["sep_run"] is not None:
                                for stale in frame["result_runs"]:
                                    parent = stale.getparent()
                                    if parent is not None:
                                        parent.remove(stale)
                                run_el = OxmlElement("w:r")
                                if frame["rPr"] is not None:
                                    run_el.append(deepcopy(frame["rPr"]))
                                text_el = OxmlElement("w:t")
                                text_el.text = str(value)
                                run_el.append(text_el)
                                child.addprevious(run_el)
                                updated += 1
                    elif elem.tag == qn("w:instrText") and stack and stack[-1]["sep_run"] is None:
                        if elem.text:
                            stack[-1]["instr"].append(elem.text)
                if not has_fld_char and stack and stack[-1]["sep_run"] is not None:
                    stack[-1]["result_runs"].append(child)

    if updated > 0:
        if clear_update_flag and unresolved == 0:
            for node in doc.settings._element.xpath("./w:updateFields"):
                node.getparent().remove(node)
        atomic_save(doc.save, path)
    return updated
