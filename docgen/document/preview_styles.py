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
    line_spacing_pt = getattr(style, "line_spacing_pt", None)
    if line_spacing_pt is not None:
        rules.append(f"line-height:{line_spacing_pt:g}pt")
    elif getattr(style, "line_spacing", None) is not None:
        rules.append(f"line-height:{style.line_spacing:g}")
    for key, value, unit in (
        ("font-size", getattr(style, "font_size_pt", None), "pt"),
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
    code_box = profile.code
    code_extra = []
    if code_box.background_color:
        code_extra.append(f"background:{code_box.background_color}")
    if code_box.border_color:
        code_extra.append(f"border:{code_box.border_width_pt:g}pt solid {code_box.border_color}")
    if code_box.background_color or code_box.border_color:
        code_extra.append(f"padding:{code_box.padding_cm:g}cm")
    code_box_css = (";" + ";".join(code_extra)) if code_extra else ""
    bq = profile.blockquote
    co = profile.callout
    bq_bg = f"background:{bq.background_color};" if bq.background_color else ""
    tbl = profile.tables
    tbl_color = tbl.border_color or "currentColor"
    tbl_w = f"{tbl.border_width_pt:g}pt" if tbl.border_width_pt is not None else "1px"
    if tbl.borders == "grid":
        table_rules = f".docgen-doc .resource :is(th,td) {{border:{tbl_w} solid {tbl_color}}}"
    elif tbl.borders == "booktabs":
        outer_w = f"{tbl.border_width_pt:g}pt" if tbl.border_width_pt is not None else "1pt"
        mid_w = f"{tbl.border_width_pt * 0.5:g}pt" if tbl.border_width_pt is not None else "0.5pt"
        table_rules = (
            f".docgen-doc .resource {{border-top:{outer_w} solid {tbl_color};border-bottom:{outer_w} solid {tbl_color}}}\n"
            f".docgen-doc .resource :is(th,td) {{border:none}}\n"
            f".docgen-doc .resource tr.table-header-last :is(th,td) {{border-bottom:{mid_w} solid {tbl_color}}}"
        )
    else:
        table_rules = ".docgen-doc .resource :is(th,td) {border:none}"
    if tbl.zebra_fill_color:
        table_rules += f"\n.docgen-doc .resource tr.zebra td {{background:{tbl.zebra_fill_color}}}"
    if tbl.cell_padding_cm is not None:
        table_rules += f"\n.docgen-doc .resource :is(th,td) {{padding:{tbl.cell_padding_cm:g}cm}}"
    callout_css = "\n".join(
        f".docgen-doc .callout-{name} {{border-left:{co.border_width_pt:g}pt solid {variant.border_color};"
        f"background:{variant.background_color}}}\n"
        + (
            f".docgen-doc .callout-{name} .callout-title {{color:{variant.title_color}}}"
            if variant.title_color
            else ""
        )
        for name in ("note", "tip", "important", "warning", "caution")
        for variant in (co.for_variant(name),)
    )
    css = [
        f"""<style>
.docgen-doc {{margin:auto;box-sizing:border-box;max-width:{width:g}cm;padding:{padding};
  background:white;overflow-wrap:anywhere}}
.docgen-doc p {{white-space:pre-wrap}}
.docgen-doc figure {{text-align:{(profile.styles.figure.alignment or profile.figures.alignment).value};margin-inline:0}}
.docgen-doc .figure-group .subfigure-grid {{display:grid;gap:.75rem;align-items:end}}
.docgen-doc .figure-group .subfigure {{margin:0}}
.docgen-doc img {{max-width:100%;height:auto}}
.docgen-doc table {{width:100%;border-collapse:collapse}}
.docgen-doc :is(th,td) {{padding:.25rem .4rem;vertical-align:top}}
.docgen-doc .data td {{border:1px solid}}
{table_rules}
.docgen-doc .resource th {{background:{profile.tables.header_fill_color or "transparent"}}}
.docgen-doc a {{color:{inline.link_color};text-decoration:{"underline" if inline.link_underline else "none"}}}
.docgen-doc code {{font-family:{css_string(inline.code_font_name)},monospace}}
.docgen-doc pre.code-block {{white-space:pre-wrap;overflow-x:auto;margin-inline:0{code_box_css}}}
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
.docgen-doc .doc-blockquote {{margin:0.75rem 0 0.75rem {bq.indent_cm:g}cm;padding:{bq.padding_cm:g}cm;border-left:{bq.border_width_pt:g}pt solid {bq.border_color};{bq_bg}}}
.docgen-doc .doc-blockquote p {{margin:0}}
.docgen-doc .doc-blockquote footer {{margin-top:.35rem}}
.docgen-doc .callout {{margin:0.75rem 0 0.75rem {co.indent_cm:g}cm;padding:{co.padding_cm:g}cm}}
.docgen-doc .callout p {{margin:0.25rem 0}}
{callout_css}
.docgen-doc .doc-header, .docgen-doc .doc-footer {{display:grid;grid-template-columns:1fr auto 1fr;gap:.5rem;align-items:center}}
.docgen-doc .doc-header {{margin-bottom:1.25rem;padding-bottom:.35rem}}
.docgen-doc .doc-footer {{margin-top:1.5rem;padding-top:.35rem}}
.docgen-doc .doc-band-left {{text-align:left;display:flex;align-items:center;gap:.4rem}}
.docgen-doc .doc-band-center {{text-align:center;display:flex;align-items:center;justify-content:center;gap:.4rem}}
.docgen-doc .doc-band-right {{text-align:right;display:flex;align-items:center;justify-content:flex-end;gap:.4rem}}
.docgen-doc .doc-band-logo {{max-height:1.2cm;width:auto;vertical-align:middle}}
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
        ".doc-header": "header",
        ".doc-footer": "footer",
        ".doc-blockquote p": "blockquote",
        ".doc-blockquote footer": "blockquote_attribution",
        ".callout": "callout",
        ".callout-title": "callout_title",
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
