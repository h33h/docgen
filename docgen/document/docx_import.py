"""Import an existing DOCX document into a validated editable docgen project."""

from __future__ import annotations

import json
import re
import shutil
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import BadZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from PIL import Image

from docgen.config.resources import TableResource
from docgen.io import atomic_save
from docgen.project.markdown import inline_spans

from .style_extract import extract_docx_style

_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_MONO_FONTS = frozenset(
    {
        "consolas",
        "courier",
        "courier new",
        "menlo",
        "monaco",
        "dejavu sans mono",
        "liberation mono",
        "fira code",
        "jetbrains mono",
        "source code pro",
    }
)
_PIL_EXTENSIONS = {
    "PNG": ".png",
    "JPEG": ".jpg",
    "GIF": ".gif",
    "BMP": ".bmp",
    "TIFF": ".tiff",
}
_HEADING_RE = re.compile(r"^heading\s*([1-6])$", re.IGNORECASE)
_LIST_BULLET_RE = re.compile(r"^list\s+bullet(?:\s+(\d+))?$", re.IGNORECASE)
_LIST_NUMBER_RE = re.compile(r"^list\s+number(?:\s+(\d+))?$", re.IGNORECASE)


def _json_dump(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _safe_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parts = urlsplit(url)
        if (
            parts.scheme in ("http", "https")
            and parts.hostname
            and parts.username is None
            and parts.password is None
            and "@" not in parts.netloc
        ):
            return url
    except ValueError:
        return None
    return None


def _heading_level(paragraph: Paragraph) -> int | None:
    style = paragraph.style
    if style is not None:
        for candidate in (style.name or "", style.style_id or ""):
            match = _HEADING_RE.fullmatch(candidate.strip())
            if match:
                return int(match[1])
    p_pr = paragraph._p.find(qn("w:pPr"))
    if p_pr is not None:
        outline = p_pr.find(qn("w:outlineLvl"))
        if outline is not None and outline.get(qn("w:val")) is not None:
            try:
                lvl = int(outline.get(qn("w:val")))
                if 0 <= lvl <= 5:
                    return lvl + 1
            except ValueError:
                pass
    return None


def _build_numbering_map(doc) -> dict[tuple[str, int], str]:
    """Map (numId, ilvl) -> 'bullet' | 'numbered' from numbering.xml if present."""
    result: dict[tuple[str, int], str] = {}
    try:
        numbering_part = doc.part.numbering_part
    except Exception:
        return result
    if numbering_part is None:
        return result
    root = numbering_part.element
    abstract_fmts: dict[str, dict[int, str]] = {}
    for abstract in root.findall(qn("w:abstractNum")):
        abs_id = abstract.get(qn("w:abstractNumId"))
        if not abs_id:
            continue
        levels: dict[int, str] = {}
        for lvl in abstract.findall(qn("w:lvl")):
            ilvl_raw = lvl.get(qn("w:ilvl"))
            num_fmt = lvl.find(qn("w:numFmt"))
            if ilvl_raw is None or num_fmt is None:
                continue
            try:
                ilvl = int(ilvl_raw)
            except ValueError:
                continue
            val = (num_fmt.get(qn("w:val")) or "").lower()
            levels[ilvl] = "bullet" if val == "bullet" else "numbered"
        abstract_fmts[abs_id] = levels

    for num in root.findall(qn("w:num")):
        num_id = num.get(qn("w:numId"))
        abs_ref = num.find(qn("w:abstractNumId"))
        if not num_id or abs_ref is None:
            continue
        abs_id = abs_ref.get(qn("w:val"))
        for ilvl, kind in abstract_fmts.get(abs_id or "", {}).items():
            result[(num_id, ilvl)] = kind
    return result


def _list_info(paragraph: Paragraph, num_map: dict[tuple[str, int], str]) -> tuple[str, int] | None:
    style_name = (paragraph.style.name or "").strip() if paragraph.style else ""
    if match := _LIST_BULLET_RE.fullmatch(style_name):
        lvl = min(8, max(0, int(match[1]) - 1)) if match[1] else 0
        return "bullet_list", lvl
    if match := _LIST_NUMBER_RE.fullmatch(style_name):
        lvl = min(8, max(0, int(match[1]) - 1)) if match[1] else 0
        return "numbered_list", lvl
    p_pr = paragraph._p.find(qn("w:pPr"))
    if p_pr is not None:
        num_pr = p_pr.find(qn("w:numPr"))
        if num_pr is not None:
            num_id_el = num_pr.find(qn("w:numId"))
            ilvl_el = num_pr.find(qn("w:ilvl"))
            num_id = num_id_el.get(qn("w:val")) if num_id_el is not None else None
            if num_id and num_id != "0":
                try:
                    ilvl = min(8, max(0, int(ilvl_el.get(qn("w:val")) if ilvl_el is not None else "0")))
                except ValueError:
                    ilvl = 0
                kind = num_map.get((num_id, ilvl), "bullet")
                return ("bullet_list" if kind == "bullet" else "numbered_list"), ilvl
    return None


def _has_page_break(paragraph: Paragraph) -> bool:
    for br in paragraph._p.findall(f".//{qn('w:br')}"):
        if br.get(qn("w:type")) == "page":
            return True
    return False


def _run_text(r_elem) -> str:
    parts: list[str] = []
    for child in r_elem:
        if child.tag == qn("w:t") and child.text:
            parts.append(child.text)
        elif child.tag == qn("w:tab"):
            parts.append(" ")
        elif child.tag == qn("w:br") and child.get(qn("w:type")) != "page":
            parts.append("\n")
    return "".join(parts)


def _format_run(r_elem) -> tuple[str, bool]:
    """Return (markdown_text, has_formatting) for one w:r element."""
    raw = _run_text(r_elem)
    if not raw:
        return "", False
    r_pr = r_elem.find(qn("w:rPr"))
    if r_pr is None:
        return raw, False

    def _flag(tag: str) -> bool:
        el = r_pr.find(qn(tag))
        return el is not None and (el.get(qn("w:val")) or "1").lower() not in ("0", "false", "off")

    bold = _flag("w:b")
    italic = _flag("w:i")
    strike = _flag("w:strike")
    vert = r_pr.find(qn("w:vertAlign"))
    vert_val = (vert.get(qn("w:val")) or "").lower() if vert is not None else ""
    sup = vert_val == "superscript"
    sub = vert_val == "subscript"

    is_code = False
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is not None:
        font = (r_fonts.get(qn("w:ascii")) or r_fonts.get(qn("w:hAnsi")) or "").strip().lower()
        if font in _MONO_FONTS:
            is_code = True

    if not any((bold, italic, strike, sup, sub, is_code)):
        return raw, False

    # Preserve leading/trailing whitespace outside inline markers
    lead = raw[: len(raw) - len(raw.lstrip(" \t"))]
    trail = raw[len(raw.rstrip(" \t")) :]
    core = raw.strip(" \t")
    if not core:
        return raw, False

    if is_code and "`" not in core:
        formatted = f"`{core}`"
    else:
        formatted = core
        if sup and not any(ch.isspace() for ch in formatted) and "^" not in formatted:
            formatted = f"^{formatted}^"
        elif sub and not any(ch.isspace() for ch in formatted) and "~" not in formatted:
            formatted = f"~{formatted}~"
        if strike and "~~" not in formatted:
            formatted = f"~~{formatted}~~"
        if bold and italic:
            formatted = f"***{formatted}***"
        elif bold:
            formatted = f"**{formatted}**"
        elif italic:
            formatted = f"*{formatted}*"
    return f"{lead}{formatted}{trail}", True


def _paragraph_text_and_markup(paragraph: Paragraph, doc) -> tuple[str, str | None]:
    plain = paragraph.text
    pieces: list[str] = []
    formatted_any = False
    for child in paragraph._p:
        if child.tag == qn("w:r"):
            text, fmt = _format_run(child)
            pieces.append(text)
            formatted_any = formatted_any or fmt
        elif child.tag == qn("w:hyperlink"):
            r_id = child.get(f"{{{_R_NS}}}id")
            url = None
            if r_id and r_id in doc.part.rels:
                url = _safe_url(doc.part.rels[r_id].target_ref)
            link_text = "".join(_run_text(r) for r in child.findall(qn("w:r"))).strip()
            if url and link_text and "[" not in link_text and "]" not in link_text:
                pieces.append(f"[{link_text}]({url})")
                formatted_any = True
            else:
                pieces.append(link_text)
    if not formatted_any:
        return plain.strip(), None
    candidate = "".join(pieces).strip()
    if not candidate:
        return "", None
    try:
        inline_spans(candidate, "markdown")
        return candidate, "markdown"
    except ValueError:
        return plain.strip(), None


def _extract_paragraph_images(
    paragraph: Paragraph,
    doc,
    assets_dir: Path,
    seen_hashes: dict[str, str],
    figures: list[dict],
) -> list[str]:
    """Extract embedded images in paragraph into assets/ and return list of figure IDs."""
    fig_ids: list[str] = []
    for blip in paragraph._p.findall(f".//{{{_A_NS}}}blip"):
        r_id = blip.get(f"{{{_R_NS}}}embed")
        if not r_id or r_id not in doc.part.related_parts:
            continue
        part = doc.part.related_parts[r_id]
        blob: bytes = part.blob
        if not blob:
            continue
        digest = sha256(blob).hexdigest()
        if digest in seen_hashes:
            fig_ids.append(seen_hashes[digest])
            continue

        ext: str | None = None
        out_bytes = blob
        content_type = (getattr(part, "content_type", "") or "").lower()
        head = blob.lstrip()[:512]
        if "svg" in content_type or head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
            from docgen.config.svg import sanitize_svg

            try:
                out_bytes = sanitize_svg(blob)
                ext = ".svg"
            except ValueError:
                continue
        else:
            from docx.image.image import Image as DocumentImage

            try:
                with Image.open(BytesIO(blob)) as pic:
                    pic.verify()
                with Image.open(BytesIO(blob)) as pic:
                    pic.load()
                    fmt = (pic.format or "").upper()
                    needs_transcode = fmt not in _PIL_EXTENSIONS
                    if not needs_transcode:
                        try:
                            doc_img = DocumentImage.from_file(BytesIO(blob))
                            if doc_img.horz_dpi <= 0 or doc_img.vert_dpi <= 0:
                                needs_transcode = True
                            _ = doc_img.width, doc_img.height
                        except Exception:
                            needs_transcode = True
                    if not needs_transcode:
                        ext = _PIL_EXTENSIONS[fmt]
                    else:
                        buf = BytesIO()
                        pic.convert("RGBA").save(buf, format="PNG", dpi=(96, 96))
                        out_bytes = buf.getvalue()
                        ext = ".png"
            except Exception:
                continue

        fig_index = len(figures) + 1
        fig_id = f"fig-{fig_index:03d}"
        filename = f"{fig_id}{ext}"
        assets_dir.mkdir(parents=True, exist_ok=True)
        (assets_dir / filename).write_bytes(out_bytes)
        figures.append({"id": fig_id, "type": "image", "path": f"assets/{filename}"})
        seen_hashes[digest] = fig_id
        fig_ids.append(fig_id)
    return fig_ids


def _extract_table(table: Table, table_id: str) -> dict | None:
    tr_elems = table._tbl.findall(qn("w:tr"))
    if not tr_elems:
        return None

    # Parse raw row cells with gridSpan and vMerge annotations
    raw_rows: list[list[tuple[str, int, str | None]]] = []
    max_cols = 0
    for tr in tr_elems:
        row_cells: list[tuple[str, int, str | None]] = []
        col_total = 0
        for tc in tr.findall(qn("w:tc")):
            tc_pr = tc.find(qn("w:tcPr"))
            col_span = 1
            v_merge: str | None = None
            if tc_pr is not None:
                gs = tc_pr.find(qn("w:gridSpan"))
                if gs is not None and gs.get(qn("w:val")):
                    try:
                        col_span = max(1, int(gs.get(qn("w:val"))))
                    except ValueError:
                        col_span = 1
                vm = tc_pr.find(qn("w:vMerge"))
                if vm is not None:
                    v_merge = (vm.get(qn("w:val")) or "continue").lower()
            paras = ["".join(t.text or "" for t in p.findall(f".//{qn('w:t')}")) for p in tc.findall(qn("w:p"))]
            text = "\n".join(p.strip() for p in paras if p.strip())
            row_cells.append((text, col_span, v_merge))
            col_total += col_span
        raw_rows.append(row_cells)
        max_cols = max(max_cols, col_total)

    if max_cols == 0:
        return None

    num_rows = len(raw_rows)
    grid: list[list[str]] = [["" for _ in range(max_cols)] for _ in range(num_rows)]
    # Track active vertical merges by column: col -> [start_row, col_span, row_span]
    active_v: dict[int, list[int]] = {}
    merges: list[dict[str, int]] = []

    def _flush_v(col: int) -> None:
        entry = active_v.pop(col, None)
        if entry is not None:
            sr, cs, rs = entry
            if rs > 1 or cs > 1:
                merges.append({"row": sr, "column": col, "row_span": rs, "column_span": cs})

    for r_idx, row_cells in enumerate(raw_rows):
        col = 0
        seen_cols: set[int] = set()
        for text, col_span, v_merge in row_cells:
            if col >= max_cols:
                break
            eff_span = min(col_span, max_cols - col)
            if v_merge == "continue" and col in active_v and active_v[col][1] == eff_span:
                active_v[col][2] += 1
                for c in range(col, col + eff_span):
                    seen_cols.add(c)
            else:
                for c in range(col, col + eff_span):
                    if c in active_v:
                        _flush_v(c)
                grid[r_idx][col] = text
                if v_merge == "restart":
                    active_v[col] = [r_idx, eff_span, 1]
                elif eff_span > 1:
                    merges.append({"row": r_idx, "column": col, "row_span": 1, "column_span": eff_span})
                for c in range(col, col + eff_span):
                    seen_cols.add(c)
            col += eff_span
        for c in list(active_v):
            if c not in seen_cols:
                _flush_v(c)

    for c in list(active_v):
        _flush_v(c)

    # Clear spanned cells (TableResource requires non-origin merged cells to be empty)
    for m in merges:
        for rr in range(m["row"], m["row"] + m["row_span"]):
            for cc in range(m["column"], m["column"] + m["column_span"]):
                if (rr, cc) != (m["row"], m["column"]):
                    grid[rr][cc] = ""

    use_headers = len(grid) >= 2 and not any(m["row"] == 0 and m["row_span"] > 1 for m in merges)
    candidate: dict = {"id": table_id}
    if use_headers:
        candidate["headers"] = grid[0]
        candidate["rows"] = grid[1:]
    else:
        candidate["rows"] = grid
    if merges:
        candidate["merges"] = merges

    # Validate TableResource; if exotic Word XML created invalid merges, fall back without merges
    try:
        TableResource.model_validate(candidate)
        return candidate
    except ValueError:
        candidate.pop("merges", None)
        TableResource.model_validate(candidate)
        return candidate


def import_docx(source: Path, output_dir: Path) -> Path:
    """Convert an existing DOCX file into an editable validated docgen project directory."""
    from docgen.application import load_targets

    resolved = Path(source).resolve()
    if not resolved.is_file():
        raise ValueError(f"DOCX file not found: {source}")
    raw_output = Path(output_dir)
    if raw_output.is_symlink():
        raise ValueError(f"target directory cannot be a symlink: {output_dir}")
    target_dir = raw_output.resolve(strict=False)
    if target_dir.exists() and (not target_dir.is_dir() or any(target_dir.iterdir())):
        raise ValueError(f"target directory is not empty: {output_dir}")

    try:
        doc = Document(BytesIO(resolved.read_bytes()))
    except (OSError, KeyError, ValueError, RuntimeError, BadZipFile, XMLSyntaxError, AttributeError, TypeError) as error:
        raise ValueError(f"invalid DOCX file {source}: {error}") from error

    style_profile = extract_docx_style(resolved)
    num_map = _build_numbering_map(doc)

    with TemporaryDirectory(prefix="docgen-import-docx-") as staging_str:
        staging = Path(staging_str)
        assets_dir = staging / "assets"
        styles_dir = staging / "styles"
        resources_dir = staging / "resources"
        assets_dir.mkdir(parents=True, exist_ok=True)
        styles_dir.mkdir(parents=True, exist_ok=True)
        resources_dir.mkdir(parents=True, exist_ok=True)

        tables: list[dict] = []
        figures: list[dict] = []
        seen_image_hashes: dict[str, str] = {}
        sections: list[dict] = []

        def _current_blocks() -> list[dict]:
            if not sections:
                sections.append({"type": "content", "content": []})
            return sections[-1]["content"]

        def _append_list_item(blocks: list[dict], kind: str, level: int, text: str, markup: str | None) -> None:
            if (
                blocks
                and blocks[-1].get("type") == kind
                and blocks[-1].get("level", 0) == level
                and blocks[-1].get("markup") == markup
            ):
                blocks[-1]["items"].append(text)
            else:
                item: dict = {"type": kind, "items": [text]}
                if level:
                    item["level"] = level
                if markup:
                    item["markup"] = markup
                blocks.append(item)

        body = doc.element.body
        for child in body:
            if child.tag == qn("w:p"):
                para = Paragraph(child, doc)
                # Extract any embedded images first
                img_ids = _extract_paragraph_images(para, doc, assets_dir, seen_image_hashes, figures)
                page_break = _has_page_break(para)
                level = _heading_level(para)
                text, markup = _paragraph_text_and_markup(para, doc)

                if level == 1 and text:
                    sections.append({"type": "content", "title": para.text.strip(), "level": 1, "content": []})
                elif level is not None and level >= 2 and text:
                    block: dict = {"type": "heading", "level": level, "text": text}
                    if markup:
                        block["markup"] = markup
                    _current_blocks().append(block)
                elif text:
                    linfo = _list_info(para, num_map)
                    if linfo is not None:
                        _append_list_item(_current_blocks(), linfo[0], linfo[1], text, markup)
                    else:
                        block = {"type": "paragraph", "text": text}
                        if markup:
                            block["markup"] = markup
                        _current_blocks().append(block)

                for fig_id in img_ids:
                    _current_blocks().append({"type": "figure", "ref": fig_id})
                if page_break:
                    _current_blocks().append({"type": "page_break"})

            elif child.tag == qn("w:tbl"):
                tbl = Table(child, doc)
                table_id = f"table-{len(tables) + 1:03d}"
                extracted_tbl = _extract_table(tbl, table_id)
                if extracted_tbl is not None:
                    tables.append(extracted_tbl)
                    _current_blocks().append({"type": "table", "ref": table_id})

        if not sections:
            sections.append({"type": "content", "content": []})

        metadata: dict[str, str] = {}
        props = doc.core_properties
        for field in ("title", "author", "subject", "keywords", "comments", "category"):
            val = getattr(props, field, None)
            if isinstance(val, str) and val.strip():
                metadata[field] = val.strip()[:255]

        style_data = style_profile.model_dump(mode="json", by_alias=True, exclude_none=True)
        (styles_dir / "document.json").write_text(_json_dump(style_data), encoding="utf-8")
        (resources_dir / "objects.json").write_text(
            _json_dump({"tables": tables, "figures": figures}), encoding="utf-8"
        )

        doc_config: dict = {
            "kind": "document",
            "output": "document.docx",
            "style_profile": "styles/document.json",
            "resources": "resources/objects.json",
            "sections": sections,
        }
        if metadata:
            doc_config["metadata"] = metadata
        (staging / "document.json").write_text(_json_dump(doc_config), encoding="utf-8")

        # Validate the staged project before copying to target_dir
        load_targets(staging / "document.json")

        target_dir.mkdir(parents=True, exist_ok=True)
        for item in staging.iterdir():
            dest = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                atomic_save(lambda name, src_item=item: shutil.copyfile(src_item, name), dest)

    result_path = target_dir / "document.json"
    load_targets(result_path)
    return result_path
