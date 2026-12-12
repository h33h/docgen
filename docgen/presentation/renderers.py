"""Typed slide and component handlers, registered at package import time."""

from dataclasses import dataclass
from functools import singledispatch
from pathlib import Path

from docgen.config import presentation as models
from docgen.config.presentation_layout import panel_regions, slide_regions
from docgen.config.resources import ImageFigure
from docgen.resources import ResourceRegistry

from .slides import SlideFactory


@dataclass
class RenderContext:
    config: models.PresentationConfig
    factory: SlideFactory
    resources: ResourceRegistry
    temporary: Path

    def image(self, ref: str) -> Path:
        figure = self.resources.figure(ref)
        if isinstance(figure, ImageFigure):
            return figure.path
        from docgen.diagrams import DiagramRegistry

        return DiagramRegistry.render(figure, self.temporary)

    def region(self, slide, region):
        if region.role == "figure":
            if region.native:
                shape = self.factory.chart(slide, self.resources.figure(region.value), region.box)
            else:
                shape = self.factory.picture(slide, self.image(region.value), region.box)
        elif region.role == "table":
            shape = self.factory.table(slide, self.resources.table(region.value), region.box)
        else:
            self.factory.label(slide, region)
            return
        if region.placeholder is not None:
            # Keep the placeholder's identity and use the explicit geometry calculated
            # above. insert_picture() would crop images to the layout's aspect ratio.
            slide.placeholders[region.placeholder]._replace_placeholder_with(shape.element)

    def compose(self, model):
        self.factory.template_layout = model.template_layout
        if model._bindings:
            return preset(model, self)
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
    return ctx.factory.add_text_slide(model.title, model.text, model.subtitle)


@render_slide.register
def bullets(model: models.BulletsSlide, ctx: RenderContext):
    return ctx.factory.add_bullets_slide(model.title, model.items, model.subtitle)


@render_slide.register
def columns(model: models.TwoColumnSlide, ctx: RenderContext):
    return ctx.factory.add_two_column_slide(
        model.title,
        model.left,
        model.right,
        model.left_title,
        model.right_title,
    )


@render_slide.register
def table(model: models.TableSlide, ctx: RenderContext):
    resource = ctx.resources.table(model.ref)
    return ctx.factory.add_table_slide(model.title or resource.caption or "", resource)


@render_slide.register(models.FigureSlide)
@render_slide.register(models.ChartSlide)
def figure(model: models.FigureSlide | models.ChartSlide, ctx: RenderContext):
    resource = ctx.resources.figure(model.ref)
    title = model.title or getattr(resource, "title", None) or ""
    caption = model.caption if model.caption is not None else resource.caption
    if isinstance(model, models.ChartSlide):
        return ctx.factory.add_chart_slide(title, resource, caption)
    return ctx.factory.add_figure_slide(title, ctx.image(model.ref), caption)


@render_slide.register
def sources(model: models.SourcesSlide, ctx: RenderContext):
    return ctx.factory.add_sources_slide(model.title, model.items)


@render_slide.register
def thanks(model: models.ThanksSlide, ctx: RenderContext):
    return ctx.factory.add_thanks_slide(model.title, model.subtitle)


@render_slide.register(models.GridSlide)
@render_slide.register(models.QuoteSlide)
def preset(model, ctx: RenderContext):
    slide = ctx.factory.add_composition_slide(None)
    for region in slide_regions(ctx.config, model, ctx.resources):
        ctx.region(slide, region)
    return slide


@render_slide.register
def composition(model: models.CompositionSlide, ctx: RenderContext):
    slide = ctx.factory.add_composition_slide(model.title)
    slots = ctx.factory.profile.layout.slots(model.layout)
    for component in model.components:
        render_component(component, ctx, slide, slots[component.slot])
    return slide


@singledispatch
def render_component(model: models.Component, ctx: RenderContext, slide, box):
    raise ValueError(f"unsupported component type: {model.type}")


@render_component.register
def component_text(model: models.TextComponent, ctx: RenderContext, slide, box):
    ctx.factory._textbox(slide, model.text, box, model.role, slot=True)


@render_component.register
def component_bullets(model: models.BulletsComponent, ctx: RenderContext, slide, box):
    ctx.factory._items(slide, model.items, box, slot=True)


@render_component.register
def component_table(model: models.TableComponent, ctx: RenderContext, slide, box):
    ctx.factory.table(slide, ctx.resources.table(model.ref), box)


@render_component.register
def component_figure(model: models.FigureComponent, ctx: RenderContext, slide, box):
    ctx.factory.picture(slide, ctx.image(model.ref), box)


@render_component.register
def component_chart(model: models.ChartComponent, ctx: RenderContext, slide, box):
    ctx.factory.chart(slide, ctx.resources.figure(model.ref), box)


@render_component.register(models.MetricComponent)
@render_component.register(models.StepComponent)
@render_component.register(models.QuoteComponent)
def component_panel(model, ctx: RenderContext, slide, box):
    for region in panel_regions(model, box, ctx.config.style_profile):
        ctx.region(slide, region)
