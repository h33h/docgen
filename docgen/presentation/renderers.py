"""Typed slide handlers, registered at package import time."""

from dataclasses import dataclass
from functools import singledispatch
from pathlib import Path

from docgen.config import presentation as models
from docgen.config.presentation_layout import slide_regions
from docgen.config.resources import ImageFigure
from docgen.resources import ResourceRegistry

from .slides import SlideFactory


@dataclass
class RenderContext:
    config: models.PresentationConfig
    factory: SlideFactory
    resources: ResourceRegistry
    temporary: Path

    def image(self, ref: str, *, vector: bool = False) -> tuple[Path, bytes | None]:
        figure = self.resources.figure(ref)
        if isinstance(figure, ImageFigure):
            return figure.path, None
        from docgen.config.svg import validate_svg
        from docgen.diagrams import DiagramRegistry

        png_path = DiagramRegistry.render(figure, self.temporary)
        if vector or getattr(figure.options, "vector", False):
            svg_path = DiagramRegistry.render_svg(figure, self.temporary)
            return png_path, validate_svg(svg_path)
        return png_path, None

    def region(self, slide, region):
        if region.role == "figure":
            if region.native:
                shape = self.factory.chart(slide, self.resources.figure(region.value), region.box)
            else:
                img_path, svg_bytes = self.image(region.value, vector=region.vector)
                shape = self.factory.picture(slide, img_path, region.box, svg_bytes=svg_bytes)
        elif region.role == "table":
            shape = self.factory.table(
                slide,
                self.resources.table(region.value),
                region.box,
                options=region.table_options,
            )
        else:
            self.factory.label(slide, region)
            return
        if region.placeholder is not None:
            # Keep the placeholder's identity and use the explicit geometry calculated
            # above. insert_picture() would crop images to the layout's aspect ratio.
            slide.placeholders[region.placeholder]._replace_placeholder_with(shape.element)

    def compose(self, model):
        self.factory.template_layout = model.template_layout
        variant_name = getattr(model, "variant", None)
        variant = (
            self.config.style_profile.variants.get(variant_name) if variant_name is not None else None
        )
        self.factory.active_profile = self.config.style_profile.for_variant(variant_name)
        self.factory.explicit_background = bool(variant is not None and variant.background_color is not None)
        if model._bindings:
            return render_regions(model, self)
        return render_slide(model, self)


@singledispatch
def render_slide(model: models.Slide, context: RenderContext):
    from docgen.components import render

    slides = context.factory.prs.slides
    before = len(slides)
    result = render("slide", model, context)
    if len(slides) != before + 1 or (result is not None and result is not slides[-1]):
        raise ValueError(
            f"slide plugin {model.type}: renderer must append exactly one slide and return it or None"
        )
    return slides[-1]


@render_slide.register
def title(model: models.TitleSlide, ctx: RenderContext):
    return ctx.factory.add_title_slide(
        model.title or ctx.config.title,
        model.subtitle if model.subtitle is not None else ctx.config.subtitle,
        ctx.config.author,
        model.lines,
    )


@render_slide.register
def contents(model: models.ContentsSlide, ctx: RenderContext):
    return ctx.factory.add_contents_slide(model.title, model.items)


@render_slide.register
def text(model: models.TextSlide, ctx: RenderContext):
    return ctx.factory.add_text_slide(model.title, model.text, model.subtitle, markup=model.markup)


@render_slide.register
def bullets(model: models.BulletsSlide, ctx: RenderContext):
    return ctx.factory.add_bullets_slide(
        model.title, model.items, model.subtitle, markup=model.markup, list_style=model.list_style
    )


@render_slide.register
def columns(model: models.TwoColumnSlide, ctx: RenderContext):
    return ctx.factory.add_two_column_slide(
        model.title,
        model.left,
        model.right,
        model.left_title,
        model.right_title,
        markup=model.markup,
        list_style=model.list_style,
    )


@render_slide.register
def table(model: models.TableSlide, ctx: RenderContext):
    resource = ctx.resources.table(model.ref)
    return ctx.factory.add_table_slide(model.title or resource.caption or "", resource, options=model)


@render_slide.register(models.FigureSlide)
@render_slide.register(models.ChartSlide)
def figure(model: models.FigureSlide | models.ChartSlide, ctx: RenderContext):
    resource = ctx.resources.figure(model.ref)
    title = model.title or getattr(resource, "title", None) or ""
    caption = model.caption if model.caption is not None else resource.caption
    if isinstance(model, models.ChartSlide):
        return ctx.factory.add_chart_slide(title, resource, caption)
    img_path, svg_bytes = ctx.image(model.ref, vector=model.vector)
    return ctx.factory.add_figure_slide(title, img_path, caption, svg_bytes=svg_bytes)


@render_slide.register
def sources(model: models.SourcesSlide, ctx: RenderContext):
    return ctx.factory.add_sources_slide(model.title, model.items)


@render_slide.register
def thanks(model: models.ThanksSlide, ctx: RenderContext):
    return ctx.factory.add_thanks_slide(model.title, model.subtitle)


@render_slide.register(models.CompositionSlide)
@render_slide.register(models.GridSlide)
@render_slide.register(models.QuoteSlide)
@render_slide.register(models.SectionDividerSlide)
@render_slide.register(models.FormulaSlide)
@render_slide.register(models.CodeSlide)
def render_regions(model, ctx: RenderContext):
    slide = ctx.factory.add_composition_slide(None)
    for region in slide_regions(ctx.config, model, ctx.resources):
        ctx.region(slide, region)
    return slide
