"""Translate the DOCX profile to CSS for the HTML preview."""

from docgen.config.document import FormCell, ParagraphBlock
from docgen.config.document_style import DocumentStyleProfile, DocumentTextStyle
from docgen.export import css_string


def text_css(style: DocumentTextStyle | FormCell | ParagraphBlock) -> str:
    rules = []
    if isinstance(style, DocumentTextStyle):
        if style.font_name:
            rules.append(f"font-family:{css_string(style.font_name)},sans-serif")
        if style.color:
            rules.append(f"color:{style.color}")
        if style.all_caps is not None:
            rules.append("text-transform:uppercase" if style.all_caps else "text-transform:none")
    if style.alignment:
        rules.append(f"text-align:{style.alignment.value}")
    if style.bold is not None:
        rules.append("font-weight:bold" if style.bold else "font-weight:normal")
    if style.italic is not None:
        rules.append("font-style:italic" if style.italic else "font-style:normal")
    for key, value, unit in (
        ("font-size", getattr(style, "font_size_pt", None), "pt"),
        ("line-height", getattr(style, "line_spacing", None), ""),
        ("text-indent", getattr(style, "first_line_indent_cm", None), "cm"),
        ("margin-top", style.space_before_pt, "pt"),
        ("margin-bottom", style.space_after_pt, "pt"),
    ):
        if value is not None:
            rules.append(f"{key}:{value:g}{unit}")
    return ";".join(rules)


def stylesheet(profile: DocumentStyleProfile) -> str:
    margins = profile.page.margins
    width, _ = profile.page.dimensions_cm
    padding = " ".join(
        f"min({value:g}cm, 8%)"
        for value in (margins.top_cm, margins.right_cm, margins.bottom_cm, margins.left_cm)
    )
    inline = profile.inline
    lists = profile.lists
    border = "1px solid" if profile.tables.borders == "grid" else "none"
    css = [
        f"""<style>
.docgen-doc {{margin:auto;box-sizing:border-box;max-width:{width:g}cm;padding:{padding};
  background:white;overflow-wrap:anywhere}}
.docgen-doc p {{white-space:pre-wrap}}
.docgen-doc figure {{text-align:{profile.figures.alignment.value};margin-inline:0}}
.docgen-doc .figure-group .subfigure-grid {{display:grid;gap:.75rem;align-items:end}}
.docgen-doc .figure-group .subfigure {{margin:0}}
.docgen-doc img {{max-width:100%;height:auto}}
.docgen-doc table {{width:100%;border-collapse:collapse}}
.docgen-doc :is(th,td) {{padding:.25rem .4rem;vertical-align:top}}
.docgen-doc .data td {{border:1px solid}}
.docgen-doc .resource :is(th,td) {{border:{border}}}
.docgen-doc .resource th {{background:{profile.tables.header_fill_color or "transparent"}}}
.docgen-doc a {{color:{inline.link_color};text-decoration:{"underline" if inline.link_underline else "none"}}}
.docgen-doc code {{font-family:{css_string(inline.code_font_name)},monospace}}
.docgen-doc pre.code-block {{white-space:pre-wrap;overflow-x:auto;margin-inline:0}}
.docgen-doc pre.code-block code {{font-family:inherit}}
.docgen-doc nav a {{display:block}}
.docgen-doc :is(ul,ol) {{padding-left:{lists.indent_cm:g}cm}}
.docgen-doc ul li::marker {{content:{css_string(lists.bullet + " ")}}}
.docgen-doc ol:not(.footnotes):not(.letter-list) li::marker {{content:counter(list-item) {css_string(lists.number_suffix + " ")}}}
.docgen-doc .formula span {{float:right}}
.docgen-doc .formula-explanations {{display:grid;grid-template-columns:max-content 1fr;column-gap:.4em;align-items:baseline}}
.docgen-doc .formula-explanations p {{margin-block:0}}
.docgen-doc dl.glossary {{display:grid;grid-template-columns:max-content 1fr;gap:.25rem .75rem}}
.docgen-doc dl.glossary dt {{font-weight:bold}}
.docgen-doc dl.glossary dd {{margin:0}}
.docgen-doc hr {{border:none;border-top:1px dashed;margin-block:2rem}}
"""
    ]
    roles = {
        "> p": "body",
        **{f"h{n}": f"heading_{n}" for n in range(1, 7)},
        "li": "list",
        ".footnotes li": "footnote",
        "caption": "table_caption",
        ".resource th": "table_header",
        ".resource td": "table_cell",
        "> table:not(.resource) td": "form",
        "figcaption": "figure_caption",
        ".listing-caption": "listing_caption",
        "pre.code-block": "code",
        ".appendix-label": "appendix_label",
        ".formula": "formula",
        ".formula-explanation, .formula-prefix": "formula_explanation",
        ".bibliography": "bibliography",
        "dl.glossary": "glossary",
        ".block-note": "note",
        "nav a": "toc_entry",
    }
    for selector, role in roles.items():
        style = profile.styles.resolved(role)
        if role == "list" and profile.styles.list.first_line_indent_cm is None:
            style = style.model_copy(update={"first_line_indent_cm": 0})
        scoped = ", ".join(f".docgen-doc {part.strip()}" for part in selector.split(","))
        css.append(f"{scoped} {{{text_css(style)}}}\n")
    for level, override in sorted(lists.levels.items()):
        if override.bullet is not None:
            css.append(f'.docgen-doc ul[data-level="{level}"] li::marker {{content:{css_string(override.bullet + " ")}}}\n')
        if override.number_suffix is not None:
            css.append(
                f'.docgen-doc ol[data-level="{level}"]:not(.footnotes):not(.letter-list) li::marker '
                f'{{content:counter(list-item) {css_string(override.number_suffix + " ")}}}\n'
            )
    css.append("</style>")
    return "".join(css)
