"""Code / listing block renderer."""

from __future__ import annotations

from docgen.config.document import CodeBlock
from docgen.document.code import code_parts
from docgen.document.formatter import STYLE_NAMES

from .base import BlockRendererRegistry, RenderContext


@BlockRendererRegistry.register("code")
def render_code(block: CodeBlock, context: RenderContext) -> None:
    for part in code_parts(block, context.plan):
        has_caption = bool(part.caption)
        if has_caption:
            caption = context.doc.add_paragraph(
                context.resolve(part.caption), style=STYLE_NAMES["listing_caption"]
            )
            if part.continued:
                caption.paragraph_format.page_break_before = True
        paragraph = context.doc.add_paragraph(style=STYLE_NAMES["code"])
        if part.continued and not has_caption:
            paragraph.paragraph_format.page_break_before = True
        if part.lines:
            paragraph.add_run("\n".join(part.lines))
