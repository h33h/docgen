"""Extract a validated DocumentStyleProfile from an existing DOCX template."""

from __future__ import annotations

import json
import re
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from lxml.etree import XMLSyntaxError

from docgen.config.document_style import STYLE_NAME_PRESETS, DocumentStyleProfile
from docgen.config.style_common import PROFILE_DIR

_HEX6 = re.compile(r"^[0-9A-Fa-f]{6}$")
_PAGE_SIZES_CM = {"A3": (29.7, 42.0), "A4": (21.0, 29.7), "LETTER": (21.59, 27.94)}
_ALIGN_MAP = {
    WD_ALIGN_PARAGRAPH.LEFT: "left",
    WD_ALIGN_PARAGRAPH.CENTER: "center",
    WD_ALIGN_PARAGRAPH.RIGHT: "right",
    WD_ALIGN_PARAGRAPH.JUSTIFY: "justify",
}
_STYLE_CANDIDATES = {
    "body": ("Normal",),
    "heading_1": ("Heading 1",),
    "heading_2": ("Heading 2",),
    "heading_3": ("Heading 3",),
    "heading_4": ("Heading 4",),
    "heading_5": ("Heading 5",),
    "heading_6": ("Heading 6",),
    "list": ("Docgen List", STYLE_NAME_PRESETS["ru"]["list"], "List Paragraph"),
    "table_cell": ("Docgen Table Cell", STYLE_NAME_PRESETS["ru"]["table_cell"]),
    "table_header": ("Docgen Table Header", STYLE_NAME_PRESETS["ru"]["table_header"]),
    "table_caption": ("Docgen Table Caption", STYLE_NAME_PRESETS["ru"]["table_caption"]),
    "figure": ("Docgen Figure", STYLE_NAME_PRESETS["ru"]["figure"]),
    "figure_caption": ("Docgen Figure Caption", STYLE_NAME_PRESETS["ru"]["figure_caption"], "Caption"),
    "listing_caption": ("Docgen Listing Caption", STYLE_NAME_PRESETS["ru"]["listing_caption"]),
    "code": ("Docgen Code Block", STYLE_NAME_PRESETS["ru"]["code"]),
    "form": ("Docgen Form", STYLE_NAME_PRESETS["ru"]["form"]),
    "formula": ("Docgen Formula", STYLE_NAME_PRESETS["ru"]["formula"]),
    "formula_explanation": ("Docgen Formula Explanation", STYLE_NAME_PRESETS["ru"]["formula_explanation"]),
    "toc_entry": ("Docgen Contents", STYLE_NAME_PRESETS["ru"]["toc_entry"], "TOC 1"),
    "appendix_label": ("Docgen Appendix Label", STYLE_NAME_PRESETS["ru"]["appendix_label"]),
    "bibliography": ("Docgen Bibliography", STYLE_NAME_PRESETS["ru"]["bibliography"], "Bibliography"),
    "glossary": ("Docgen Glossary", STYLE_NAME_PRESETS["ru"]["glossary"]),
    "note": ("Docgen Note", STYLE_NAME_PRESETS["ru"]["note"]),
    "footnote": ("Docgen Footnote", STYLE_NAME_PRESETS["ru"]["footnote"], "Footnote Text"),
    "page_number": ("Docgen Page Number", STYLE_NAME_PRESETS["ru"]["page_number"]),
    "header": ("Docgen Header", STYLE_NAME_PRESETS["ru"]["header"], "Header"),
    "footer": ("Docgen Footer", STYLE_NAME_PRESETS["ru"]["footer"], "Footer"),
    "blockquote": ("Docgen Blockquote", STYLE_NAME_PRESETS["ru"]["blockquote"], "Quote", "Intense Quote"),
    "blockquote_attribution": ("Docgen Blockquote Attribution", STYLE_NAME_PRESETS["ru"]["blockquote_attribution"]),
    "callout": ("Docgen Callout", STYLE_NAME_PRESETS["ru"]["callout"]),
    "callout_title": ("Docgen Callout Title", STYLE_NAME_PRESETS["ru"]["callout_title"]),
}


def _hex(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = str(value).strip().lstrip("#")
    if _HEX6.fullmatch(cleaned):
        return f"#{cleaned.upper()}"
    return None


def _nearest_page_size(width_cm: float, height_cm: float) -> str:
    pair = (min(width_cm, height_cm), max(width_cm, height_cm))
    return min(
        _PAGE_SIZES_CM,
        key=lambda name: abs(_PAGE_SIZES_CM[name][0] - pair[0]) + abs(_PAGE_SIZES_CM[name][1] - pair[1]),
    )


def _find_style(doc, names: tuple[str, ...]):
    by_name = {}
    by_id = {}
    for style in doc.styles:
        if style.type != WD_STYLE_TYPE.PARAGRAPH:
            continue
        if style.name:
            by_name[style.name.casefold()] = style
        if style.style_id:
            by_id[style.style_id.casefold()] = style
    for candidate in names:
        key = candidate.casefold()
        if key in by_name:
            return by_name[key]
        compact = key.replace(" ", "")
        if compact in by_id:
            return by_id[compact]
    return None


def _doc_default_font(doc) -> tuple[str | None, float | None, str | None]:
    rpr = doc.styles.element.find(f".//{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}")
    if rpr is None:
        return None, None, None
    font_name = None
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is not None:
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            val = rfonts.get(qn(attr))
            if val:
                font_name = val
                break
    size_pt = None
    sz = rpr.find(qn("w:sz"))
    if sz is not None and sz.get(qn("w:val")):
        try:
            hp = int(sz.get(qn("w:val")))
            if hp > 0:
                size_pt = round(hp / 2.0, 2)
        except ValueError:
            pass
    color = None
    col = rpr.find(qn("w:color"))
    if col is not None:
        color = _hex(col.get(qn("w:val")))
    return font_name, size_pt, color


def _extract_font_name(style) -> str | None:
    if style.font.name:
        return style.font.name
    rpr = style.element.find(qn("w:rPr"))
    if rpr is not None:
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is not None:
            for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                val = rfonts.get(qn(attr))
                if val:
                    return val
    return None


def _extract_text_style(style, base_font_pt: float) -> dict:
    out: dict = {}
    font_name = _extract_font_name(style)
    if font_name:
        out["font_name"] = font_name
    size_pt = None
    if style.font.size is not None and style.font.size.pt > 0:
        size_pt = round(float(style.font.size.pt), 2)
        out["font_size_pt"] = size_pt
    if style.font.color is not None and style.font.color.rgb is not None:
        color = _hex(str(style.font.color.rgb))
        if color:
            out["color"] = color
    if style.font.bold is not None:
        out["bold"] = bool(style.font.bold)
    if style.font.italic is not None:
        out["italic"] = bool(style.font.italic)
    if style.font.all_caps is not None:
        out["all_caps"] = bool(style.font.all_caps)

    pf = style.paragraph_format
    if pf.alignment in _ALIGN_MAP:
        out["alignment"] = _ALIGN_MAP[pf.alignment]
    if pf.line_spacing is not None:
        if hasattr(pf.line_spacing, "pt"):
            if pf.line_spacing.pt > 0:
                if pf.line_spacing_rule == WD_LINE_SPACING.EXACTLY:
                    out["line_spacing_pt"] = round(float(pf.line_spacing.pt), 2)
                    out["line_spacing_rule"] = "exact"
                elif pf.line_spacing_rule == WD_LINE_SPACING.AT_LEAST:
                    out["line_spacing_pt"] = round(float(pf.line_spacing.pt), 2)
                    out["line_spacing_rule"] = "at_least"
                else:
                    ref_pt = size_pt or base_font_pt or 11.0
                    ratio = round(float(pf.line_spacing.pt) / max(ref_pt, 1.0), 3)
                    if ratio > 0:
                        out["line_spacing"] = ratio
        elif isinstance(pf.line_spacing, (int, float)) and not isinstance(pf.line_spacing, bool):
            val = round(float(pf.line_spacing), 3)
            if val > 0:
                out["line_spacing"] = val
    if pf.first_line_indent is not None:
        out["first_line_indent_cm"] = round(float(pf.first_line_indent.cm), 3)
    if pf.space_before is not None and pf.space_before.pt >= 0:
        out["space_before_pt"] = round(float(pf.space_before.pt), 2)
    if pf.space_after is not None and pf.space_after.pt >= 0:
        out["space_after_pt"] = round(float(pf.space_after.pt), 2)
    for attr in ("keep_with_next", "keep_together", "widow_control", "page_break_before"):
        val = getattr(pf, attr)
        if val is not None:
            out[attr] = bool(val)
    p_pr = style.element.find(qn("w:pPr"))
    if p_pr is not None:
        suppress = p_pr.find(qn("w:suppressAutoHyphens"))
        if suppress is not None:
            raw_val = suppress.get(qn("w:val"))
            out["suppress_hyphenation"] = raw_val not in ("0", "false", "off")
    return out


def _extract_tables(doc) -> dict:
    if not doc.tables:
        return {}
    table = doc.tables[0]
    tbl_pr = table._tbl.tblPr
    result: dict = {}
    if tbl_pr is not None:
        borders = tbl_pr.find(qn("w:tblBorders"))
        if borders is not None:
            active: dict[str, tuple[str | None, float | None]] = {}
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                el = borders.find(qn(f"w:{side}"))
                if el is None:
                    continue
                val = (el.get(qn("w:val")) or "").lower()
                if val and val not in ("none", "nil"):
                    col = _hex(el.get(qn("w:color")))
                    sz_raw = el.get(qn("w:sz"))
                    width_pt = None
                    if sz_raw:
                        try:
                            pt = int(sz_raw) / 8.0
                            if pt > 0:
                                width_pt = round(pt, 2)
                        except ValueError:
                            pass
                    active[side] = (col, width_pt)
            if not active:
                result["borders"] = "none"
            elif set(active) <= {"top", "bottom", "insideH"} and {"top", "bottom"} <= set(active):
                result["borders"] = "booktabs"
            else:
                result["borders"] = "grid"
            for col, width_pt in active.values():
                if col and "border_color" not in result:
                    result["border_color"] = col
                if width_pt and "border_width_pt" not in result:
                    result["border_width_pt"] = width_pt

        cell_mar = tbl_pr.find(qn("w:tblCellMar"))
        if cell_mar is not None:
            for side in ("left", "top", "right", "bottom"):
                el = cell_mar.find(qn(f"w:{side}"))
                if el is not None and el.get(qn("w:w")):
                    try:
                        dxa = int(el.get(qn("w:w")))
                        if dxa >= 0:
                            result["cell_padding_cm"] = round(dxa / 1440.0 * 2.54, 3)
                            break
                    except ValueError:
                        pass

    def _row_fill(row) -> str | None:
        for cell in row.cells:
            tc_pr = cell._tc.find(qn("w:tcPr"))
            if tc_pr is None:
                continue
            shd = tc_pr.find(qn("w:shd"))
            if shd is not None:
                col = _hex(shd.get(qn("w:fill")))
                if col and col != "#FFFFFF":
                    return col
        return None

    if table.rows:
        hdr = _row_fill(table.rows[0])
        if hdr:
            result["header_fill_color"] = hdr
    if len(table.rows) >= 3:
        r1 = _row_fill(table.rows[1])
        r2 = _row_fill(table.rows[2])
        if r2 and r2 != r1:
            result["zebra_fill_color"] = r2
        elif r1 and not r2:
            result["zebra_fill_color"] = r1
    return result


def _field_token(instr: str) -> str | None:
    upper = instr.strip().upper().split()
    if not upper:
        return None
    if upper[0] == "PAGE":
        return "{{field:page}}"
    if upper[0] in ("NUMPAGES", "SECTIONPAGES"):
        return "{{field:page_count}}"
    return None


_VALID_HEADER_FIELD = re.compile(r"\{\{field:(page|page_count|pages)\}\}")
_ANY_HEADER_FIELD = re.compile(r"\{\{field:")


def _sanitize_band_text(text: str) -> str:
    """Keep supported header/footer fields and neutralize unrecognized literal {{field:...}}."""
    if "{{field:" not in text:
        return text
    placeholders: list[str] = []

    def _keep(match: re.Match[str]) -> str:
        idx = len(placeholders)
        placeholders.append(match[0])
        return f"\x00DOCGEN_FIELD_{idx}\x00"

    protected = _VALID_HEADER_FIELD.sub(_keep, text)
    protected = _ANY_HEADER_FIELD.sub("{ {field:", protected)
    for idx, token in enumerate(placeholders):
        protected = protected.replace(f"\x00DOCGEN_FIELD_{idx}\x00", token)
    return protected


def _paragraph_band_text(paragraph) -> str:
    pieces: list[str] = []
    # Stack frames: [phase ("instr"|"result"), instr_parts, skip_result]
    field_stack: list[list] = []
    for elem in paragraph._p.iter():
        tag = elem.tag
        if tag == qn("w:fldSimple"):
            token = _field_token(elem.get(qn("w:instr")) or "")
            if token:
                pieces.append(token)
        elif tag == qn("w:fldChar"):
            ftype = elem.get(qn("w:fldCharType"))
            if ftype == "begin":
                field_stack.append(["instr", [], False])
            elif ftype == "separate":
                if field_stack:
                    top = field_stack[-1]
                    token = _field_token("".join(top[1])) if len(field_stack) == 1 else None
                    if token:
                        pieces.append(token)
                        top[2] = True
                    top[0] = "result"
            elif ftype == "end":
                if field_stack:
                    top = field_stack.pop()
                    if top[0] == "instr" and not field_stack:
                        token = _field_token("".join(top[1]))
                        if token:
                            pieces.append(token)
        elif tag == qn("w:instrText"):
            if field_stack and field_stack[-1][0] == "instr" and elem.text:
                field_stack[-1][1].append(elem.text)
        elif tag == qn("w:t"):
            if elem.text and not any(frame[0] == "instr" or frame[2] for frame in field_stack):
                # Skip cached field display text inside fldSimple
                parent = elem.getparent()
                if parent is not None and parent.getparent() is not None and parent.getparent().tag == qn("w:fldSimple"):
                    continue
                pieces.append(elem.text)
        elif tag == qn("w:tab"):
            if not any(frame[0] == "instr" or frame[2] for frame in field_stack):
                pieces.append("\t")
    return _sanitize_band_text("".join(pieces))


def _extract_band(container, kind: str) -> tuple[dict, bool]:
    """Return (band_zones_and_border, is_page_number_only)."""
    if container is None or not container.paragraphs:
        return {}, False
    para = next((p for p in container.paragraphs if _paragraph_band_text(p).strip()), None)
    if para is None:
        return {}, False
    raw = _paragraph_band_text(para)
    parts = raw.split("\t")
    zones: dict[str, str] = {}
    if len(parts) == 1:
        text = parts[0].strip()
        if text:
            align = _ALIGN_MAP.get(para.alignment, "left")
            zone = "center" if align == "center" else ("right" if align == "right" else "left")
            zones[zone] = text
    elif len(parts) == 2:
        if parts[0].strip():
            zones["left"] = parts[0].strip()
        if parts[1].strip():
            zones["right"] = parts[1].strip()
    else:
        if parts[0].strip():
            zones["left"] = parts[0].strip()
        if parts[1].strip():
            zones["center"] = parts[1].strip()
        right = " ".join(p.strip() for p in parts[2:] if p.strip())
        if right:
            zones["right"] = right

    border_color = None
    border_width_pt = None
    p_pr = para._p.find(qn("w:pPr"))
    if p_pr is not None:
        p_bdr = p_pr.find(qn("w:pBdr"))
        if p_bdr is not None:
            side_tag = qn("w:bottom") if kind == "header" else qn("w:top")
            side = p_bdr.find(side_tag)
            if side is not None and (side.get(qn("w:val")) or "").lower() not in ("", "none", "nil"):
                border_color = _hex(side.get(qn("w:color")))
                sz_raw = side.get(qn("w:sz"))
                if sz_raw:
                    try:
                        pt = int(sz_raw) / 8.0
                        if pt > 0:
                            border_width_pt = round(pt, 2)
                    except ValueError:
                        pass

    is_pn_only = (
        len(zones) == 1
        and next(iter(zones.values())) == "{{field:page}}"
        and border_color is None
    )
    if border_color:
        zones["border_color"] = border_color
    if border_width_pt:
        zones["border_width_pt"] = border_width_pt
    return zones, is_pn_only


def extract_docx_style(path: Path) -> DocumentStyleProfile:
    """Inspect a DOCX template and return a validated DocumentStyleProfile."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"template file not found: {path}")
    try:
        doc = Document(BytesIO(resolved.read_bytes()))
    except (OSError, KeyError, ValueError, RuntimeError, BadZipFile, XMLSyntaxError, AttributeError, TypeError) as error:
        raise ValueError(f"invalid DOCX template {path}: {error}") from error

    defaults = json.loads((PROFILE_DIR / "document.json").read_text(encoding="utf-8"))

    # Page layout from first section
    page = dict(defaults["page"])
    if doc.sections:
        sec = doc.sections[0]
        w_cm = float(sec.page_width.cm) if sec.page_width else 21.0
        h_cm = float(sec.page_height.cm) if sec.page_height else 29.7
        orientation = (
            "landscape"
            if sec.orientation == WD_ORIENT.LANDSCAPE or w_cm > h_cm + 0.05
            else "portrait"
        )
        size = _nearest_page_size(w_cm, h_cm)
        target_w, target_h = _PAGE_SIZES_CM[size]
        if orientation == "landscape":
            target_w, target_h = target_h, target_w

        def _clamp_pair(a: float, b: float, limit: float, fallback: float = 2.0) -> tuple[float, float]:
            a = max(0.2, round(a, 2)) if a and a > 0 else fallback
            b = max(0.2, round(b, 2)) if b and b > 0 else fallback
            if a + b >= limit - 0.5:
                scale = (limit - 1.0) / (a + b)
                a = max(0.2, round(a * scale, 2))
                b = max(0.2, round(b * scale, 2))
            return a, b

        left_cm, right_cm = _clamp_pair(
            float(sec.left_margin.cm) if sec.left_margin else 2.0,
            float(sec.right_margin.cm) if sec.right_margin else 2.0,
            target_w,
        )
        top_cm, bottom_cm = _clamp_pair(
            float(sec.top_margin.cm) if sec.top_margin else 2.0,
            float(sec.bottom_margin.cm) if sec.bottom_margin else 2.0,
            target_h,
        )
        page = {
            "size": size,
            "orientation": orientation,
            "margins": {
                "left_cm": left_cm,
                "right_cm": right_cm,
                "top_cm": top_cm,
                "bottom_cm": bottom_cm,
            },
            "header_distance_cm": round(max(0.0, float(sec.header_distance.cm)), 2)
            if sec.header_distance is not None
            else defaults["page"]["header_distance_cm"],
            "footer_distance_cm": round(max(0.0, float(sec.footer_distance.cm)), 2)
            if sec.footer_distance is not None
            else defaults["page"]["footer_distance_cm"],
        }

    # Text styles
    def_font, def_size, def_color = _doc_default_font(doc)
    styles = {role: dict(val) for role, val in defaults["styles"].items()}
    normal_style = _find_style(doc, _STYLE_CANDIDATES["body"])
    body_extracted = _extract_text_style(normal_style, def_size or 11.0) if normal_style else {}
    if def_font and "font_name" not in body_extracted:
        body_extracted["font_name"] = def_font
    if def_size and "font_size_pt" not in body_extracted:
        body_extracted["font_size_pt"] = def_size
    if def_color and "color" not in body_extracted:
        body_extracted["color"] = def_color
    def _merge_extracted(base_style: dict, extracted_style: dict) -> dict:
        merged = dict(base_style)
        if "line_spacing_pt" in extracted_style:
            merged.pop("line_spacing", None)
        elif "line_spacing" in extracted_style:
            merged.pop("line_spacing_pt", None)
            merged.pop("line_spacing_rule", None)
        merged.update(extracted_style)
        return merged

    styles["body"] = _merge_extracted(styles["body"], body_extracted)
    body_pt = styles["body"].get("font_size_pt") or 11.0

    for role, candidates in _STYLE_CANDIDATES.items():
        if role == "body":
            continue
        found = _find_style(doc, candidates)
        if found is not None:
            extracted = _extract_text_style(found, body_pt)
            if extracted:
                styles[role] = _merge_extracted(styles[role], extracted)

    # Tables
    tables = {**defaults["tables"], **_extract_tables(doc)}

    # Headers, footers, page numbers
    page_number = dict(defaults["page_number"])
    header = dict(defaults["header"])
    footer = dict(defaults["footer"])
    if doc.sections:
        sec = doc.sections[0]
        diff_first = bool(sec.different_first_page_header_footer)
        odd_even = bool(doc.settings.odd_and_even_pages_header_footer)

        hdr_data, hdr_pn_only = _extract_band(sec.header, "header")
        ftr_data, ftr_pn_only = _extract_band(sec.footer, "footer")

        pg_num_type = sec._sectPr.find(qn("w:pgNumType"))
        if pg_num_type is not None and pg_num_type.get(qn("w:start")):
            try:
                start_val = int(pg_num_type.get(qn("w:start")))
                if start_val >= 1:
                    page_number["start"] = start_val
            except ValueError:
                pass

        if hdr_pn_only and page_number["position"] == "off":
            page_number["position"] = "header"
            page_number["show_on_first_page"] = not diff_first
            if diff_first:
                first_hdr, _ = _extract_band(sec.first_page_header, "header")
                first_zones = {k: v for k, v in first_hdr.items() if k in ("left", "center", "right")}
                if first_zones:
                    header["first"] = first_zones
                    header["show_on_first_page"] = True
        elif hdr_data:
            header.update(hdr_data)
            header["show_on_first_page"] = not diff_first
            if diff_first:
                first_hdr, _ = _extract_band(sec.first_page_header, "header")
                first_zones = {k: v for k, v in first_hdr.items() if k in ("left", "center", "right")}
                if first_zones:
                    header["first"] = first_zones
                    header["show_on_first_page"] = True
            if odd_even:
                header["different_odd_even"] = True
                even_hdr, _ = _extract_band(sec.even_page_header, "header")
                even_zones = {k: v for k, v in even_hdr.items() if k in ("left", "center", "right")}
                if even_zones:
                    header["even"] = even_zones

        elif diff_first:
            first_hdr, _ = _extract_band(sec.first_page_header, "header")
            first_zones = {k: v for k, v in first_hdr.items() if k in ("left", "center", "right")}
            if first_zones:
                header["first"] = first_zones
                header["show_on_first_page"] = True

        if ftr_pn_only and page_number["position"] == "off":
            page_number["position"] = "footer"
            page_number["show_on_first_page"] = not diff_first
            if diff_first:
                first_ftr, _ = _extract_band(sec.first_page_footer, "footer")
                first_zones = {k: v for k, v in first_ftr.items() if k in ("left", "center", "right")}
                if first_zones:
                    footer["first"] = first_zones
                    footer["show_on_first_page"] = True
        elif ftr_data:
            footer.update(ftr_data)
            footer["show_on_first_page"] = not diff_first
            if diff_first:
                first_ftr, _ = _extract_band(sec.first_page_footer, "footer")
                first_zones = {k: v for k, v in first_ftr.items() if k in ("left", "center", "right")}
                if first_zones:
                    footer["first"] = first_zones
                    footer["show_on_first_page"] = True
            if odd_even:
                footer["different_odd_even"] = True
                even_ftr, _ = _extract_band(sec.even_page_footer, "footer")
                even_zones = {k: v for k, v in even_ftr.items() if k in ("left", "center", "right")}
                if even_zones:
                    footer["even"] = even_zones

        elif diff_first:
            first_ftr, _ = _extract_band(sec.first_page_footer, "footer")
            first_zones = {k: v for k, v in first_ftr.items() if k in ("left", "center", "right")}
            if first_zones:
                footer["first"] = first_zones
                footer["show_on_first_page"] = True

    ru_preset_names = {name.casefold() for name in STYLE_NAME_PRESETS["ru"].values()}
    en_preset_names = {name.casefold() for name in STYLE_NAME_PRESETS["en"].values()}
    present_names = {style.name.casefold() for style in doc.styles if style.name}
    ru_hits = len(present_names & ru_preset_names)
    en_hits = len(present_names & en_preset_names)
    style_locale = "ru" if ru_hits > 0 and ru_hits > en_hits else "en"

    data = {
        **defaults,
        "kind": "document_style",
        "style_locale": style_locale,
        "page": page,
        "page_number": page_number,
        "header": header,
        "footer": footer,
        "styles": styles,
        "tables": tables,
    }
    return DocumentStyleProfile.model_validate(data)
