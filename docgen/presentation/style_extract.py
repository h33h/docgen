"""Extract a validated PresentationStyleProfile from an existing PPTX template."""

from __future__ import annotations

import json
import re
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from pptx.enum.text import PP_ALIGN
from pptx.exc import PythonPptxError

from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.config.style_common import PROFILE_DIR

_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
_HEX6 = re.compile(r"^[0-9A-Fa-f]{6}$")
_ALIGN_MAP = {
    PP_ALIGN.LEFT: "left",
    PP_ALIGN.CENTER: "center",
    PP_ALIGN.RIGHT: "right",
    PP_ALIGN.JUSTIFY: "justify",
}
_PH_SLOT_BASE = {
    PH.TITLE: "title",
    PH.CENTER_TITLE: "title",
    PH.VERTICAL_TITLE: "title",
    PH.SUBTITLE: "subtitle",
    PH.BODY: "body",
    PH.VERTICAL_BODY: "body",
    PH.OBJECT: "content",
    PH.VERTICAL_OBJECT: "content",
    PH.PICTURE: "picture",
    PH.BITMAP: "picture",
    PH.CHART: "chart",
    PH.TABLE: "table",
    PH.MEDIA_CLIP: "media",
    PH.ORG_CHART: "diagram",
}


def _hex(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = str(value).strip().lstrip("#")
    if _HEX6.fullmatch(cleaned):
        return f"#{cleaned.upper()}"
    return None


def _slug(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w-]+", "_", name.strip().lower()).strip("_")
    return cleaned or fallback


def _parse_theme(master) -> tuple[dict[str, str], str | None, str | None]:
    """Read theme clrScheme and fontScheme from the slide master's theme part."""
    colors: dict[str, str] = {}
    major_font: str | None = None
    minor_font: str | None = None
    try:
        from lxml import etree

        theme_part = None
        for rel in master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                theme_part = rel.target_part
                break
        if theme_part is None:
            return colors, major_font, minor_font
        root = etree.fromstring(theme_part.blob)
        clr_scheme = root.find(f".//{{{_A_NS}}}clrScheme")
        if clr_scheme is not None:
            for child in clr_scheme:
                tag = child.tag.split("}")[-1]
                srgb = child.find(f"{{{_A_NS}}}srgbClr")
                if srgb is not None and srgb.get("val"):
                    found = _hex(srgb.get("val"))
                    if found:
                        colors[tag] = found
                    continue
                sys_clr = child.find(f"{{{_A_NS}}}sysClr")
                if sys_clr is not None and sys_clr.get("lastClr"):
                    found = _hex(sys_clr.get("lastClr"))
                    if found:
                        colors[tag] = found
        # Standard PowerPoint color map aliases
        for alias, target in (("tx1", "dk1"), ("bg1", "lt1"), ("tx2", "dk2"), ("bg2", "lt2")):
            if target in colors and alias not in colors:
                colors[alias] = colors[target]

        font_scheme = root.find(f".//{{{_A_NS}}}fontScheme")
        if font_scheme is not None:
            maj = font_scheme.find(f"{{{_A_NS}}}majorFont/{{{_A_NS}}}latin")
            if maj is not None:
                tf = (maj.get("typeface") or "").strip()
                if tf and not tf.startswith("+"):
                    major_font = tf
            minf = font_scheme.find(f"{{{_A_NS}}}minorFont/{{{_A_NS}}}latin")
            if minf is not None:
                tf = (minf.get("typeface") or "").strip()
                if tf and not tf.startswith("+"):
                    minor_font = tf
    except Exception:
        pass
    return colors, major_font, minor_font


def _xml_color(element, scheme_colors: dict[str, str]) -> str | None:
    if element is None:
        return None
    srgb = element.find(f".//{{{_A_NS}}}srgbClr")
    if srgb is not None:
        return _hex(srgb.get("val"))
    scheme = element.find(f".//{{{_A_NS}}}schemeClr")
    if scheme is not None:
        key = scheme.get("val")
        if key and key in scheme_colors:
            return scheme_colors[key]
    return None


def _master_background(master, scheme_colors: dict[str, str]) -> str | None:
    try:
        bg = master.background
        fill = bg.fill
        if fill.type == MSO_FILL.SOLID:
            fore = fill.fore_color
            if getattr(fore, "rgb", None) is not None:
                found = _hex(str(fore.rgb))
                if found:
                    return found
        bg_el = master._element.find(f"{{{_P_NS}}}cSld/{{{_P_NS}}}bg")
        if bg_el is not None:
            return _xml_color(bg_el, scheme_colors)
    except Exception:
        pass
    return scheme_colors.get("bg1") or scheme_colors.get("lt1")


def _extract_txstyle(master, tag_name: str, scheme_colors: dict[str, str], default_font: str) -> dict:
    """Extract font_name, font_size_pt, bold, italic, color, alignment from p:txStyles."""
    out: dict = {}
    tx = master._element.find(f"{{{_P_NS}}}txStyles/{{{_P_NS}}}{tag_name}/{{{_A_NS}}}lvl1pPr")
    if tx is None:
        return out
    algn = tx.get("algn")
    algn_map = {"l": "left", "ctr": "center", "r": "right", "just": "justify"}
    if algn in algn_map:
        out["alignment"] = algn_map[algn]
    def_rpr = tx.find(f"{{{_A_NS}}}defRPr")
    if def_rpr is not None:
        sz = def_rpr.get("sz")
        if sz:
            try:
                pt = int(sz) / 100.0
                if 1.0 <= pt <= 4000.0:
                    out["font_size_pt"] = round(pt, 2)
            except ValueError:
                pass
        if def_rpr.get("b") is not None:
            out["bold"] = def_rpr.get("b") in ("1", "true")
        if def_rpr.get("i") is not None:
            out["italic"] = def_rpr.get("i") in ("1", "true")
        latin = def_rpr.find(f"{{{_A_NS}}}latin")
        if latin is not None:
            tf = (latin.get("typeface") or "").strip()
            if tf and not tf.startswith("+"):
                out["font_name"] = tf
        solid = def_rpr.find(f"{{{_A_NS}}}solidFill")
        color = _xml_color(solid, scheme_colors)
        if color:
            out["color"] = color
    if "font_name" not in out and default_font:
        out["font_name"] = default_font
    return out


def _extract_placeholder_font(shape) -> dict:
    out: dict = {}
    if not getattr(shape, "has_text_frame", False):
        return out
    try:
        para = shape.text_frame.paragraphs[0]
        if para.alignment in _ALIGN_MAP:
            out["alignment"] = _ALIGN_MAP[para.alignment]
        font = para.font
        if font.name and not font.name.startswith("+"):
            out["font_name"] = font.name
        if font.size is not None and 1.0 <= font.size.pt <= 4000.0:
            out["font_size_pt"] = round(float(font.size.pt), 2)
        if font.bold is not None:
            out["bold"] = bool(font.bold)
        if font.italic is not None:
            out["italic"] = bool(font.italic)
        if font.color is not None and getattr(font.color, "rgb", None) is not None:
            col = _hex(str(font.color.rgb))
            if col:
                out["color"] = col
    except Exception:
        pass
    return out


def _clamp_box(
    shape,
    slide_w: int,
    slide_h: int,
    width_in: float,
    height_in: float,
    margin_in: float,
) -> dict[str, float] | None:
    if None in (shape.left, shape.top, shape.width, shape.height) or slide_w <= 0 or slide_h <= 0:
        return None
    left = max(0, int(shape.left))
    top = max(0, int(shape.top))
    right = min(int(slide_w), int(shape.left) + int(shape.width))
    bottom = min(int(slide_h), int(shape.top) + int(shape.height))
    if right <= left or bottom <= top:
        return None
    x = min(1.0, max(0.0, round(left / slide_w, 4)))
    y = min(1.0, max(0.0, round(top / slide_h, 4)))
    w = min(round((right - left) / slide_w, 4), round(1.0 - x, 4))
    h = min(round((bottom - top) / slide_h, 4), round(1.0 - y, 4))
    if w <= 0 or h <= 0:
        return None
    min_dim = min(w * width_in, h * height_in)
    if min_dim <= 2 * margin_in + 1e-4:
        return None
    # Verify exact SlideBox contract
    SlideBox(x=x, y=y, width=w, height=h)
    return {"x": x, "y": y, "width": w, "height": h}


def extract_pptx_style(path: Path) -> PresentationStyleProfile:
    """Inspect a PPTX template's masters and layouts and return a validated PresentationStyleProfile."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"template file not found: {path}")
    try:
        prs = Presentation(BytesIO(resolved.read_bytes()))
    except (
        PythonPptxError,
        BadZipFile,
        KeyError,
        ValueError,
        RuntimeError,
        OSError,
        SyntaxError,
        TypeError,
        AttributeError,
    ) as error:
        raise ValueError(f"invalid PPTX template {path}: {error}") from error

    defaults = json.loads((PROFILE_DIR / "presentation.json").read_text(encoding="utf-8"))
    width_in = min(56.0, max(1.0, round(float(prs.slide_width.inches), 4))) if prs.slide_width else defaults["slide_width_inches"]
    height_in = min(56.0, max(1.0, round(float(prs.slide_height.inches), 4))) if prs.slide_height else defaults["slide_height_inches"]
    slide_w = int(prs.slide_width) if prs.slide_width else round(width_in * 914400)
    slide_h = int(prs.slide_height) if prs.slide_height else round(height_in * 914400)
    margin_in = float(defaults["text_margin_inches"])
    default_layout = defaults["layout"]
    min_dim = min(
        min(box["width"] * width_in, box["height"] * height_in)
        for box in default_layout.values()
        if isinstance(box, dict) and {"x", "y", "width", "height"} <= set(box)
    )
    content_box = default_layout["content"]
    col_dims = (
        (content_box["width"] - default_layout["column_gap"]) / 2 * width_in,
        (content_box["height"] - default_layout["column_title_height"] - default_layout["column_title_gap"]) * height_in,
        default_layout["column_title_height"] * height_in,
    )
    min_dim = min(min_dim, *col_dims)
    if 2 * margin_in >= min_dim:
        margin_in = max(0.0, round(min_dim / 2.0 - 0.005, 4))

    scheme_colors: dict[str, str] = {}
    major_font: str | None = None
    minor_font: str | None = None
    bg_color = defaults["background_color"]
    title_style_raw: dict = {}
    body_style_raw: dict = {}

    if prs.slide_masters:
        master = prs.slide_masters[0]
        scheme_colors, major_font, minor_font = _parse_theme(master)
        bg = _master_background(master, scheme_colors)
        if bg:
            bg_color = bg
        title_style_raw = _extract_txstyle(master, "titleStyle", scheme_colors, major_font or "")
        body_style_raw = _extract_txstyle(master, "bodyStyle", scheme_colors, minor_font or "")

    # Also inspect layout placeholders for explicit title/body font overrides
    for master in prs.slide_masters:
        for layout in master.slide_layouts:
            for shape in layout.iter_cloneable_placeholders():
                ph_type = shape.placeholder_format.type
                extracted = _extract_placeholder_font(shape)
                if not extracted:
                    continue
                if ph_type in (PH.TITLE, PH.CENTER_TITLE) and not title_style_raw.get("color"):
                    title_style_raw = {**title_style_raw, **extracted}
                elif ph_type in (PH.BODY, PH.OBJECT) and not body_style_raw.get("color"):
                    body_style_raw = {**body_style_raw, **extracted}

    base_font = (
        body_style_raw.get("font_name")
        or minor_font
        or title_style_raw.get("font_name")
        or major_font
        or defaults["font_name"]
    )
    text_color = body_style_raw.get("color") or scheme_colors.get("tx1") or defaults["text_color"]
    title_color = title_style_raw.get("color") or scheme_colors.get("dk2") or scheme_colors.get("tx1") or defaults["title_color"]
    accent_color = scheme_colors.get("accent1") or defaults["accent_color"]
    table_header_fill = scheme_colors.get("lt2") or defaults["table_header_fill_color"]

    styles = {role: dict(val) for role, val in defaults["styles"].items()}
    if title_style_raw:
        title_patch = {k: v for k, v in title_style_raw.items() if k != "color"}
        styles["title"] = {**styles["title"], **title_patch}
        if major_font:
            styles["cover_title"] = {**styles["cover_title"], "font_name": major_font}
    if body_style_raw:
        body_patch = {k: v for k, v in body_style_raw.items() if k != "color"}
        styles["body"] = {**styles["body"], **body_patch}
        if "font_size_pt" in body_patch:
            styles["bullets"] = {**styles["bullets"], "font_size_pt": body_patch["font_size_pt"]}

    # Extract named layout.compositions from layouts' placeholders
    compositions: dict[str, dict[str, dict[str, float]]] = {}
    used_comp_names: set[str] = set()
    layout_idx = 0
    for master in prs.slide_masters:
        for layout in master.slide_layouts:
            layout_idx += 1
            slots: dict[str, dict[str, float]] = {}
            slot_counts: dict[str, int] = {}
            for shape in layout.iter_cloneable_placeholders():
                ph_type = shape.placeholder_format.type
                if ph_type in (PH.SLIDE_NUMBER, PH.FOOTER, PH.DATE, PH.HEADER):
                    continue
                box = _clamp_box(
                    shape,
                    slide_w,
                    slide_h,
                    width_in,
                    height_in,
                    margin_in,
                )
                if box is None:
                    continue
                base_slot = _PH_SLOT_BASE.get(ph_type) or _slug(shape.name or "", f"slot_{shape.placeholder_format.idx}")
                count = slot_counts.get(base_slot, 0) + 1
                slot_counts[base_slot] = count
                slot_name = base_slot if count == 1 else f"{base_slot}_{count}"
                while slot_name in slots:
                    count += 1
                    slot_name = f"{base_slot}_{count}"
                slots[slot_name] = box
            if not slots:
                continue
            raw_name = (layout.name or "").strip() or f"layout-{layout_idx}"
            comp_name = raw_name
            suffix = 2
            while comp_name in used_comp_names:
                comp_name = f"{raw_name}-{suffix}"
                suffix += 1
            used_comp_names.add(comp_name)
            compositions[comp_name] = slots

    layout_data = {**defaults["layout"], "compositions": compositions}
    data = {
        **defaults,
        "kind": "presentation_style",
        "slide_width_inches": width_in,
        "slide_height_inches": height_in,
        "text_margin_inches": margin_in,
        "font_name": base_font,
        "background_color": bg_color,
        "text_color": text_color,
        "title_color": title_color,
        "accent_color": accent_color,
        "table_header_fill_color": table_header_fill,
        "styles": styles,
        "layout": layout_data,
    }
    return PresentationStyleProfile.model_validate(data)
