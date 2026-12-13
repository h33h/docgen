"""Safe SVG XML sanitization, dimension parsing, and PNG fallback rasterization."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from PIL import Image, ImageColor, ImageDraw

SVG_NS = "http://www.w3.org/2000/svg"
_ALLOWED_METADATA_NS = frozenset(
    {
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
        "http://purl.org/dc/elements/1.1/",
        "http://creativecommons.org/ns#",
    }
)
ASVG_NS = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
ASVG_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
SVG_CONTENT_TYPE = "image/svg+xml"

_FORBIDDEN_DECLARATION = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b|<\?\s*xml-stylesheet\b", re.IGNORECASE)
_FORBIDDEN_TAGS = frozenset(
    {
        "script",
        "foreignobject",
        "iframe",
        "object",
        "embed",
        "applet",
        "handler",
        "listener",
        "animate",
        "animatecolor",
        "animatemotion",
        "animatetransform",
        "set",
    }
)
_URI_ATTRS = frozenset({"href", "src", "action", "formaction", "poster", "background", "base"})
_URL_FUNC = re.compile(r"url\s*\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_CSS_HEX_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?")
_CSS_CHAR_ESCAPE = re.compile(r"\\([^\r\n\f0-9a-fA-F])")
_DANGEROUS_CSS = re.compile(
    r"(?:javascript|vbscript|data)\s*:|expression\s*\(|@import\b|image-set\s*\(",
    re.IGNORECASE,
)
_LENGTH_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(px|pt|pc|in|cm|mm|%)?\s*$")

_UNIT_TO_PX = {
    "": 1.0,
    "px": 1.0,
    "pt": 96.0 / 72.0,
    "pc": 16.0,
    "in": 96.0,
    "cm": 96.0 / 2.54,
    "mm": 96.0 / 25.4,
}


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _namespace(tag: str) -> str:
    if tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return ""


def _check_uri(value: str, context: str) -> None:
    cleaned = re.sub(r"[\x00-\x20]+", "", value)
    if not cleaned:
        return
    if cleaned.startswith("#"):
        return
    raise ValueError(f"unsafe external or active SVG URI in {context}: {value!r}")


def _decode_css(value: str) -> str:
    """Strip CSS comments and decode backslash escapes before security inspection."""
    stripped = _CSS_COMMENT.sub("", value)

    def _hex_sub(match: re.Match[str]) -> str:
        code = int(match.group(1), 16)
        return chr(code) if 1 <= code <= 0x10FFFF else ""

    decoded = _CSS_HEX_ESCAPE.sub(_hex_sub, stripped)
    return _CSS_CHAR_ESCAPE.sub(r"\1", decoded)


def _check_url_functions(value: str, context: str) -> None:
    for candidate in (value, _decode_css(value)):
        for match in _URL_FUNC.finditer(candidate):
            _check_uri(match.group(2), context)


def _parse_length(value: str | None) -> float | None:
    if value is None:
        return None
    match = _LENGTH_RE.fullmatch(value)
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit == "%" or not math.isfinite(amount):
        return None
    return amount * _UNIT_TO_PX[unit]


def _parse_viewbox(value: str | None) -> tuple[float, float, float, float] | None:
    if not value:
        return None
    parts = [p for p in re.split(r"[\s,]+", value.strip()) if p]
    if len(parts) != 4:
        raise ValueError(f"invalid SVG viewBox: {value!r}")
    nums = [float(p) for p in parts]
    if not all(math.isfinite(n) for n in nums) or nums[2] <= 0 or nums[3] <= 0:
        raise ValueError(f"SVG viewBox dimensions must be positive and finite: {value!r}")
    return nums[0], nums[1], nums[2], nums[3]


def _extract_dimensions(root: ET.Element) -> tuple[float, float]:
    vb = _parse_viewbox(root.get("viewBox"))
    w = _parse_length(root.get("width"))
    h = _parse_length(root.get("height"))
    if w is not None and w <= 0:
        raise ValueError("SVG width must be positive")
    if h is not None and h <= 0:
        raise ValueError("SVG height must be positive")
    if w is not None and h is not None:
        return w, h
    if vb is not None:
        _, _, vw, vh = vb
        if w is not None:
            return w, w * (vh / vw)
        if h is not None:
            return h * (vw / vh), h
        return vw, vh
    return w or 300.0, h or 200.0


def sanitize_svg(raw: bytes | str) -> bytes:
    """Validate and sanitize SVG XML, rejecting active content, external URIs, and XXE/DTD."""
    text = raw.decode("utf-8-sig") if isinstance(raw, (bytes, bytearray)) else raw
    if not text or not text.strip():
        raise ValueError("SVG content is empty")
    if _FORBIDDEN_DECLARATION.search(text):
        raise ValueError("SVG DOCTYPE, ENTITY, and xml-stylesheet declarations are not allowed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"invalid SVG XML: {error}") from error

    if _local_name(root.tag).lower() != "svg":
        raise ValueError(f"SVG root element must be <svg>, got <{_local_name(root.tag)}>")
    root_ns = _namespace(root.tag)
    if root_ns and root_ns != SVG_NS:
        raise ValueError(f"unsupported SVG namespace: {root_ns!r}")

    def _walk(elem: ET.Element, *, in_metadata: bool = False) -> None:
        local_tag = _local_name(elem.tag).lower()
        ns = _namespace(elem.tag)
        if local_tag in _FORBIDDEN_TAGS:
            raise ValueError(f"forbidden SVG element <{local_tag}>")
        if ns and ns != SVG_NS:
            if not (in_metadata and ns in _ALLOWED_METADATA_NS):
                raise ValueError(f"unsupported SVG element namespace: {ns!r}")
        if local_tag == "style":
            css_text = "".join(elem.itertext())
            if css_text:
                decoded = _decode_css(css_text)
                if _DANGEROUS_CSS.search(css_text) or _DANGEROUS_CSS.search(decoded):
                    raise ValueError("unsafe CSS directive in SVG <style>")
                _check_url_functions(css_text, "<style>")
        for attr_key, attr_val in elem.attrib.items():
            local_attr = _local_name(attr_key).lower()
            if local_attr.startswith("on"):
                raise ValueError(f"forbidden SVG event handler attribute {local_attr!r}")
            if local_attr in _URI_ATTRS:
                _check_uri(attr_val, f"<{local_tag} {local_attr}>")
            decoded_val = _decode_css(attr_val)
            if local_attr == "style" and (
                _DANGEROUS_CSS.search(attr_val) or _DANGEROUS_CSS.search(decoded_val)
            ):
                raise ValueError(f"unsafe CSS in <{local_tag} style>")
            if "url(" in attr_val.lower() or "url(" in decoded_val.lower() or "url (" in decoded_val.lower():
                _check_url_functions(attr_val, f"<{local_tag} {local_attr}>")
            if re.search(
                r"(?:javascript|vbscript)\s*:",
                re.sub(r"[\x00-\x20]+", "", decoded_val),
                re.IGNORECASE,
            ):
                raise ValueError(f"unsafe script URI in <{local_tag} {local_attr}>")
        child_meta = in_metadata or (local_tag == "metadata" and (not ns or ns == SVG_NS))
        for child in elem:
            _walk(child, in_metadata=child_meta)

    _walk(root)

    _extract_dimensions(root)
    return text.encode("utf-8")


def validate_svg(path: Path) -> bytes:
    """Read and validate an SVG file on disk."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ValueError(f"cannot read SVG {path}: {error}") from error
    return sanitize_svg(raw)


def svg_dimensions(svg_bytes: bytes) -> tuple[float, float]:
    """Return intrinsic (width_px, height_px) of a validated SVG."""
    root = ET.fromstring(svg_bytes)
    return _extract_dimensions(root)


def svg_rasterizer() -> str | None:
    """Detect an installed external SVG rasterizer without executing untrusted content."""
    try:
        import cairosvg  # noqa: F401

        return "cairosvg"
    except ImportError:
        pass
    for tool in ("rsvg-convert", "resvg", "inkscape"):
        if shutil.which(tool):
            return tool
    return None


def _parse_color(value: str | None) -> tuple[int, int, int, int] | None:
    if not value:
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in {"none", "transparent"} or cleaned.startswith("url("):
        return None
    try:
        rgb = ImageColor.getrgb(cleaned)
        return (rgb[0], rgb[1], rgb[2], 255) if len(rgb) == 3 else rgb
    except ValueError:
        return None


def _style_dict(elem: ET.Element) -> dict[str, str]:
    styles: dict[str, str] = {}
    raw = elem.get("style")
    if raw:
        for chunk in raw.split(";"):
            if ":" in chunk:
                k, v = chunk.split(":", 1)
                styles[k.strip().lower()] = v.strip()
    for key in ("fill", "stroke", "stroke-width"):
        if key in elem.attrib:
            styles[key] = elem.attrib[key]
    return styles


def _pillow_fallback(svg_bytes: bytes, output_path: Path, dpi: int) -> Path:
    root = ET.fromstring(svg_bytes)
    w_px, h_px = _extract_dimensions(root)
    vb = _parse_viewbox(root.get("viewBox"))
    vx, vy, vw, vh = vb if vb is not None else (0.0, 0.0, w_px, h_px)

    scale_factor = max(1.0, dpi / 96.0)
    px_w = max(1, min(4096, round(w_px * scale_factor)))
    px_h = max(1, min(4096, round(h_px * scale_factor)))
    sx = px_w / vw
    sy = px_h / vh

    def tx(x: float) -> float:
        return (x - vx) * sx

    def ty(y: float) -> float:
        return (y - vy) * sy

    image = Image.new("RGBA", (px_w, px_h), (255, 255, 255, 0))
    draw = ImageDraw.Draw(image)
    for elem in root.iter():
        tag = _local_name(elem.tag).lower()
        st = _style_dict(elem)
        fill = _parse_color(st.get("fill", "#000000" if tag in {"rect", "circle", "ellipse", "polygon"} else None))
        stroke = _parse_color(st.get("stroke"))
        sw = max(1, round((_parse_length(st.get("stroke-width")) or 1.0) * min(sx, sy))) if stroke else 0
        try:
            def _num(attr: str, default: float = 0.0) -> float:
                raw_val = elem.get(attr)
                if raw_val is None:
                    return default
                parsed = _parse_length(raw_val)
                if parsed is None:
                    raise ValueError(raw_val)
                return parsed

            if tag == "rect":
                x = _num("x")
                y = _num("y")
                w = _num("width")
                h = _num("height")
                if w > 0 and h > 0:
                    draw.rectangle([tx(x), ty(y), tx(x + w), ty(y + h)], fill=fill, outline=stroke, width=sw)
            elif tag == "circle":
                cx = _num("cx")
                cy = _num("cy")
                r = _num("r")
                if r > 0:
                    draw.ellipse([tx(cx - r), ty(cy - r), tx(cx + r), ty(cy + r)], fill=fill, outline=stroke, width=sw)
            elif tag == "ellipse":
                cx = _num("cx")
                cy = _num("cy")
                rx = _num("rx")
                ry = _num("ry")
                if rx > 0 and ry > 0:
                    draw.ellipse(
                        [tx(cx - rx), ty(cy - ry), tx(cx + rx), ty(cy + ry)],
                        fill=fill,
                        outline=stroke,
                        width=sw,
                    )
            elif tag == "line":
                x1, y1 = _num("x1"), _num("y1")
                x2, y2 = _num("x2"), _num("y2")
                if stroke:
                    draw.line([tx(x1), ty(y1), tx(x2), ty(y2)], fill=stroke, width=max(1, sw))
            elif tag in {"polygon", "polyline"}:
                coords = [float(v) for v in re.split(r"[\s,]+", (elem.get("points") or "").strip()) if v]
                pts = [(tx(coords[i]), ty(coords[i + 1])) for i in range(0, len(coords) - 1, 2)]
                if len(pts) >= 2:
                    if tag == "polygon":
                        draw.polygon(pts, fill=fill, outline=stroke)
                    elif stroke:
                        draw.line(pts, fill=stroke, width=max(1, sw))
        except ValueError:
            continue
    image.save(output_path, format="PNG", dpi=(dpi, dpi))
    return output_path


def rasterize_svg_to_png(
    svg_bytes: bytes,
    output_path: Path,
    *,
    dpi: int = 150,
    strict: bool = False,
) -> Path:
    """Rasterize sanitized SVG bytes to a PNG fallback for Office / Tk."""
    clean = sanitize_svg(svg_bytes)
    backend = svg_rasterizer()
    if backend == "cairosvg":
        import cairosvg

        cairosvg.svg2png(bytestring=clean, write_to=str(output_path), dpi=dpi)
        return output_path
    if backend in {"rsvg-convert", "resvg", "inkscape"}:
        with TemporaryDirectory(prefix="docgen-svg-") as tmp:
            src = Path(tmp) / "input.svg"
            src.write_bytes(clean)
            if backend == "rsvg-convert":
                cmd = [backend, "-d", str(dpi), "-p", str(dpi), "-f", "png", "-o", str(output_path), str(src)]
            elif backend == "resvg":
                cmd = [backend, "--dpi", str(dpi), str(src), str(output_path)]
            else:
                cmd = [backend, str(src), f"--export-dpi={dpi}", f"--export-filename={output_path}"]
            try:
                subprocess.run(cmd, check=True, timeout=30, capture_output=True)
            except (OSError, subprocess.SubprocessError) as error:
                if strict:
                    raise ValueError(f"SVG rasterizer {backend!r} failed: {error}") from error
            else:
                if output_path.is_file() and output_path.stat().st_size > 0:
                    return output_path
    if strict:
        raise ValueError(
            "SVG rasterizer required for external .svg fallback: install cairosvg or rsvg-convert/resvg/inkscape"
        )
    return _pillow_fallback(clean, output_path, dpi)
