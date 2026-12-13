"""Checked equation inputs. Conversion uses local parsers, never a TeX executable."""

from functools import lru_cache
import re
from typing import Literal
from xml.etree import ElementTree

MathFormat = Literal["unicode", "latex"]
_MATH_NAMESPACE = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_MATHML_NAMESPACE = "http://www.w3.org/1998/Math/MathML"
_SAFE_MATHML_TAGS = frozenset(
    {
        "math",
        "mrow",
        "mi",
        "mn",
        "mo",
        "mtext",
        "ms",
        "mspace",
        "msup",
        "msub",
        "msubsup",
        "mfrac",
        "msqrt",
        "mroot",
        "mover",
        "munder",
        "munderover",
        "mtable",
        "mtr",
        "mtd",
        "mfenced",
        "mstyle",
        "mpadded",
        "mphantom",
        "menclose",
        "mmultiscripts",
        "mprescripts",
        "none",
    }
)
_SAFE_MATHML_ATTRS = frozenset(
    {
        "display",
        "mathvariant",
        "stretchy",
        "fence",
        "separator",
        "lspace",
        "rspace",
        "linethickness",
        "columnalign",
        "rowalign",
        "width",
        "height",
        "depth",
        "open",
        "close",
        "separators",
        "notation",
        "scriptlevel",
        "displaystyle",
        "accent",
        "accentunder",
        "movablelimits",
        "symmetric",
        "largeop",
        "form",
        "columnspacing",
        "rowspacing",
        "rowlines",
        "columnlines",
        "frame",
        "align",
        "numalign",
        "denomalign",
        "bevelled",
        "columnspan",
        "rowspan",
    }
)
_MATH_MARKER = re.compile(r"\\[()]")
_FIELDS = re.compile(r"(\{\{field:(?:pages|page_count)\}\})")
_MACRO = re.compile(r"\\(?:newcommand|newenvironment|def|DeclareMathOperator|input|include|href)\b")


@lru_cache(maxsize=32)
def latex_xml(expression: str) -> bytes:
    if len(expression) > 4096 or _MACRO.search(expression):
        raise ValueError("LaTeX expressions allow up to 4096 characters and no macro definitions or external commands")
    try:
        from latex2mathml.converter import convert as to_mathml
        from mathml2omml import convert as to_office
    except ImportError as error:
        raise ValueError("LaTeX formulas require latex2mathml and mathml2omml") from error

    try:
        mathml = to_mathml(expression)
        if "<!" in mathml or "<?" in mathml:
            raise ValueError("unexpected markup")
        omml = to_office(mathml)
        # The converter emits a fragment without a namespace declaration.
        xml = omml.replace("<m:oMath>", f'<m:oMath xmlns:m="{_MATH_NAMESPACE}">', 1)
        if "<!" in xml or "<?" in xml:
            raise ValueError("unexpected markup")
        root = ElementTree.fromstring(xml)
        if any(not element.tag.startswith("{" + _MATH_NAMESPACE + "}") for element in root.iter()):
            raise ValueError("unexpected XML namespace")
        if any(re.search(r"\\[a-zA-Z]+", value) for value in root.itertext()):
            raise ValueError("unsupported command")
    except Exception as error:
        # The two parsers use unrelated exception hierarchies for malformed input.
        raise ValueError(f"invalid or unsupported LaTeX expression: {error}") from error
    # OMML requires a degree slot even when displaying an ordinary square root.
    ns = "{" + _MATH_NAMESPACE + "}"
    for root_node in root.iter(ns + "rad"):
        if root_node.find(ns + "deg") is None:
            props = ElementTree.Element(ns + "radPr")
            ElementTree.SubElement(props, ns + "degHide").set(ns + "val", "1")
            root_node.insert(0, props)
            root_node.insert(1, ElementTree.Element(ns + "deg"))
    return ElementTree.tostring(root, encoding="utf-8")


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _sanitize_mathml_node(node: ElementTree.Element) -> ElementTree.Element | None:
    tag = _strip_ns(node.tag)
    if tag not in _SAFE_MATHML_TAGS:
        return None
    attrs = {
        key: value
        for key, value in node.attrib.items()
        if "}" not in key and key in _SAFE_MATHML_ATTRS
    }
    clean = ElementTree.Element(tag, attrs)
    clean.text = node.text
    for child in node:
        sanitized = _sanitize_mathml_node(child)
        if sanitized is not None:
            sanitized.tail = child.tail
            clean.append(sanitized)
    return clean


@lru_cache(maxsize=32)
def latex_mathml(expression: str) -> str:
    """Convert LaTeX to strictly allowlist-sanitized MathML safe for HTML embedding."""
    if len(expression) > 4096 or _MACRO.search(expression):
        raise ValueError("LaTeX expressions allow up to 4096 characters and no macro definitions or external commands")
    from latex2mathml.converter import convert as to_mathml

    raw = to_mathml(expression)
    if "<!" in raw or "<?" in raw:
        raise ValueError("unexpected markup")
    parsed = ElementTree.fromstring(raw)
    if _strip_ns(parsed.tag) != "math":
        raise ValueError("unexpected MathML root")
    clean = _sanitize_mathml_node(parsed)
    if clean is None:
        raise ValueError("empty MathML")
    clean.set("xmlns", _MATHML_NAMESPACE)
    return ElementTree.tostring(clean, encoding="unicode")


def _text_chunks(text: str):
    for part in _FIELDS.split(text):
        if part.startswith("{{field:") and _FIELDS.fullmatch(part):
            yield "field", part[8:-2]
        elif "{{field:" in part:
            raise ValueError("unknown or malformed field in paragraph")
        elif part:
            yield "text", part


def paragraph_chunks(text: str, math: MathFormat | None):
    """Split only explicit field tokens and opt-in inline equation markers."""
    if not math:
        yield from _text_chunks(text)
        return
    position = 0
    equation = False
    for marker in _MATH_MARKER.finditer(text):
        if marker[0] != (r"\)" if equation else r"\("):
            raise ValueError("unbalanced inline math markers")
        fragment = text[position:marker.start()]
        if equation:
            if not fragment.strip() or "{{ref:" in fragment or "{{cite:" in fragment or "{{pageref:" in fragment:
                raise ValueError("inline math requires a nonempty expression without references")
            yield "math", fragment
        else:
            yield from _text_chunks(fragment)
        equation = not equation
        position = marker.end()
    if equation:
        raise ValueError("unterminated inline math")
    yield from _text_chunks(text[position:])


def validate_inline_syntax(text: str, markup: str | None, math: MathFormat | None) -> None:
    """Validate optional inline Markdown, inline math, and field syntax before rendering."""
    if markup:
        from docgen.project.markdown import paragraph_inline_chunks

        for kind, value, _ in paragraph_inline_chunks(text, markup, math):
            if kind == "math" and "{{footnote:" in value:
                raise ValueError("footnotes must be outside inline math")
            if kind == "math" and math == "latex":
                latex_xml(value)
    elif math or "{{field:" in text:
        for kind, value in paragraph_chunks(text, math):
            if kind == "math" and "{{footnote:" in value:
                raise ValueError("footnotes must be outside inline math")
            if kind == "math" and math == "latex":
                latex_xml(value)
