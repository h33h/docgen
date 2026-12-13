"""Checked equation inputs. Conversion uses local parsers, never a TeX executable."""

from functools import lru_cache
import re
from typing import Literal
from xml.etree import ElementTree

MathFormat = Literal["unicode", "latex"]
_MATH_NAMESPACE = "http://schemas.openxmlformats.org/officeDocument/2006/math"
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
            if not fragment.strip() or "{{ref:" in fragment or "{{cite:" in fragment:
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
