"""Image, rendered diagram, vector SVG, and editable Office chart blocks."""

from pathlib import Path
from tempfile import TemporaryDirectory

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.part import Part
from docx.oxml.ns import qn
from docx.shared import Cm, Inches
from lxml import etree

from docgen.config.document import FigureBlock
from docgen.config.resources import ImageFigure
from docgen.config.svg import ASVG_NS, ASVG_URI, SVG_CONTENT_TYPE, rasterize_svg_to_png, validate_svg
from docgen.document.formatter import paragraph_alignment

from .base import BlockRendererRegistry, RenderContext


def attach_svg_blip(run, svg_bytes: bytes) -> None:
    """Attach a native Office <asvg:svgBlip> extension to the picture blip in `run`."""
    blip = run._r.find(f".//{qn('a:blip')}")
    if blip is None:
        return
    part = run.part
    package = part.package
    svg_part = Part(package.next_partname("/word/media/svg%d.svg"), SVG_CONTENT_TYPE, svg_bytes, package)
    r_id = part.relate_to(svg_part, RT.IMAGE)
    ext_lst = blip.find(qn("a:extLst"))
    if ext_lst is None:
        ext_lst = etree.SubElement(blip, qn("a:extLst"))
    ext = etree.SubElement(ext_lst, qn("a:ext"), uri=ASVG_URI)
    svg_blip = etree.SubElement(ext, f"{{{ASVG_NS}}}svgBlip", nsmap={"asvg": ASVG_NS})
    svg_blip.set(qn("r:embed"), r_id)


def add_picture_maybe_svg(
    paragraph,
    image_path: Path | str,
    *,
    svg_bytes: bytes | None = None,
    temp_dir: Path | None = None,
    **size_kwargs,
) -> None:
    """Insert a picture into `paragraph`, adding <asvg:svgBlip> for SVG files or explicit SVG bytes."""
    path = Path(image_path)
    if svg_bytes is not None:
        run = paragraph.add_run()
        run.add_picture(str(path), **size_kwargs)
        attach_svg_blip(run, svg_bytes)
        return
    if path.suffix.lower() == ".svg":
        clean_svg = validate_svg(path)
        if temp_dir is not None:
            png_path = rasterize_svg_to_png(clean_svg, temp_dir / f"svg-fallback-{id(clean_svg)}.png")
            run = paragraph.add_run()
            run.add_picture(str(png_path), **size_kwargs)
            attach_svg_blip(run, clean_svg)
        else:
            with TemporaryDirectory(prefix="docgen-svg-") as tmp:
                png_path = rasterize_svg_to_png(clean_svg, Path(tmp) / "fallback.png")
                run = paragraph.add_run()
                run.add_picture(str(png_path), **size_kwargs)
                attach_svg_blip(run, clean_svg)
        return
    paragraph.add_run().add_picture(str(path), **size_kwargs)


def add_figure_media(
    paragraph,
    resource,
    width,
    *,
    native: bool,
    vector: bool = False,
    context: RenderContext,
) -> None:
    if native:
        from docgen.document.charts import add_chart

        add_chart(paragraph, resource, width)
        return
    if isinstance(resource, ImageFigure):
        add_picture_maybe_svg(paragraph, resource.path, temp_dir=context.temp_dir, width=width)
        return
    if context.temp_dir is None:
        raise RuntimeError("diagram rendering requires a temporary directory")
    from docgen.diagrams import DiagramRegistry

    use_vector = bool(vector or getattr(resource.options, "vector", False))
    png_path = DiagramRegistry.render(resource, context.temp_dir)
    if use_vector:
        svg_path = DiagramRegistry.render_svg(resource, context.temp_dir)
        svg_bytes = validate_svg(svg_path)
        add_picture_maybe_svg(paragraph, png_path, svg_bytes=svg_bytes, width=width)
    else:
        paragraph.add_run().add_picture(str(png_path), width=width)


@BlockRendererRegistry.register("figure")
def render_figure(block: FigureBlock, context: RenderContext) -> None:
    resource = context.resources.figure(block.ref)
    paragraph = context.doc.add_paragraph(style=context.style_name("figure"))
    fig_style = context.config.style_profile.styles.figure
    if fig_style.first_line_indent_cm is None or fig_style.first_line_indent_cm == 0:
        paragraph.paragraph_format.first_line_indent = Cm(0)
    profile = context.config.style_profile.figures
    if fig_style.alignment is None:
        paragraph.alignment = paragraph_alignment(profile.alignment)
    width = Inches(block.width_inches or resource.width_inches or profile.width_inches)
    add_figure_media(paragraph, resource, width, native=block.native, vector=block.vector, context=context)
    caption = context.plan.caption(block, resource.caption)
    anchor = paragraph
    if caption:
        paragraph.paragraph_format.keep_with_next = True
        anchor = context.doc.add_paragraph(style=context.style_name("figure_caption"))
        context.inline(anchor, caption)
        list_label = context.resolve(context.plan.strip_pagerefs(caption))
        context.record_list_entry("figures", anchor, list_label)
    context.register_node(block, anchor, implicit_ref=block.ref)
    if block.note:
        anchor.paragraph_format.keep_with_next = True
        note = context.doc.add_paragraph(style=context.style_name("note"))
        context.inline(note, block.note)
