"""Profile-relative regions shared by slide rendering, previews and layout checks."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from docgen.resources import ResourceRegistry

from . import presentation as models
from .math import MathFormat
from .presentation_style import PresentationStyleProfile, SlideBox


@dataclass(frozen=True)
class Region:
    name: str
    box: SlideBox
    role: str
    content: str | tuple[str, ...]
    anchor: str = "top"
    native: bool = False
    placeholder: int | None = None
    markup: Literal["markdown"] | None = None
    bullet_prefix: str = ""
    math: MathFormat | None = None
    image_path: Path | None = None
    vector: bool = False
    language: str | None = None
    line_numbers: bool = False
    list_style: models.ListStyle | None = None
    list_levels: tuple[int, ...] = ()
    table_options: models.TableSlide | models.TableComponent | None = None

    def item_prefixes(self, bullet: str) -> tuple[str, ...]:
        if isinstance(self.content, str):
            return ()
        if self.list_levels:
            return models.list_item_prefixes(self.list_levels, self.list_style, bullet)
        if self.list_style == "numbered":
            return tuple(f"{i}. " for i in range(1, len(self.content) + 1))
        if self.bullet_prefix:
            return tuple(self.bullet_prefix for _ in self.content)
        return tuple("" for _ in self.content)

    @property
    def value(self) -> str:
        """Flatten list paragraphs for previews and text measurements."""
        if isinstance(self.content, str):
            return self.content
        bullet = self.bullet_prefix.strip() or "•"
        prefixes = self.item_prefixes(bullet)
        if self.list_levels:
            return "\n".join(
                f"{'  ' * lvl}{prefix}{item}"
                for item, lvl, prefix in zip(self.content, self.list_levels, prefixes)
            )
        if any(prefixes):
            return "\n".join(f"{prefix}{item}" for prefix, item in zip(prefixes, self.content))
        return "\n".join(self.content)


def bullet_paragraphs(profile, items) -> tuple[str, ...]:
    return tuple(f"{profile.bullet} {item}" for item in items)


def section_titles(slides: Sequence[models.PresentationSlide]) -> list[str | None]:
    """Return the active SectionDividerSlide title for each slide (None on dividers themselves)."""
    current: str | None = None
    result: list[str | None] = []
    for slide in slides:
        if isinstance(slide, models.SectionDividerSlide):
            current = slide.title
            result.append(None)
        else:
            result.append(current)
    return result


def _show_chrome(show_on_first: bool, show_on_last: bool, index: int, total: int) -> bool:
    if index == 1 and not show_on_first:
        return False
    if index == total and not show_on_last:
        return False
    return True


def chrome_regions(
    profile: PresentationStyleProfile,
    index: int,
    total: int,
    *,
    section_title: str | None = None,
):
    logo = profile.logo
    if logo.path is not None and _show_chrome(logo.show_on_first, logo.show_on_last, index, total):
        yield Region("logo", logo.box, "logo", str(logo.path), image_path=logo.path)
    sec = profile.section_header
    if sec.enabled and section_title and _show_chrome(sec.show_on_first, sec.show_on_last, index, total):
        yield Region("section_header", sec.box, "section_header", section_title, anchor="middle")
    footer = profile.footer
    if footer.text and _show_chrome(footer.show_on_first, footer.show_on_last, index, total):
        yield Region("footer", footer.box, "footer", footer.text, anchor="middle")
    num = profile.slide_number
    if num.enabled and _show_chrome(num.show_on_first, num.show_on_last, index, total):
        yield Region("slide_number", num.box, "slide_number", num.render(index, total), anchor="middle")
    pb = profile.progress_bar
    if pb.enabled and _show_chrome(pb.show_on_first, pb.show_on_last, index, total):
        y = 0.0 if pb.position == "top" else 1.0 - pb.height
        if pb.track_color is not None:
            yield Region(
                "progress_bar_track",
                SlideBox(x=0.0, y=y, width=1.0, height=pb.height),
                "progress_track",
                pb.track_color,
            )
        fraction = max(1e-6, min(1.0, index / max(1, total)))
        yield Region(
            "progress_bar",
            SlideBox(x=0.0, y=y, width=fraction, height=pb.height),
            "progress_bar",
            pb.color or profile.accent_color,
        )


def validate_regions(config, slide, index):
    profile = config.style_profile
    resources = ResourceRegistry(config.resources)
    for region in slide_regions(config, slide, resources):
        if region.role in {"figure", "rule", "logo", "card", "progress_bar", "progress_track"}:
            continue
        width = region.box.width * profile.slide_width_inches
        height = region.box.height * profile.slide_height_inches
        if min(width, height) <= 2 * profile.text_margin_inches:
            raise ValueError(f"slides.{index}.{region.name}: text margins leave no content area")


def panel_regions(item, cell: SlideBox, profile, prefix: str = "", ordinal: int = 0, *, card: bool = False):
    layout = profile.layout.presets
    if card and profile.has_cards:
        yield Region(prefix + "card", cell, "card", "")

    def area(name, role, text, anchor="top"):
        return Region(prefix + name, getattr(layout, role).inside(cell), role, text, anchor)

    if isinstance(item, models.Metric):
        yield area("value", "metric_value", str(item.value), "bottom")
        yield area("label", "metric_label", item.label)
        if item.detail:
            yield area("detail", "metric_detail", item.detail)
    elif isinstance(item, models.Step):
        label = item.label if isinstance(item, models.Milestone) else f"{ordinal:02d}"
        yield area("label", "step_label", label, "bottom")
        yield Region(prefix + "rule", layout.step_rule.inside(cell), "rule", profile.accent_color)
        yield area("title", "step_title", item.title)
        if item.detail:
            yield area("detail", "step_detail", item.detail)
    elif isinstance(item, models.Quote):
        yield Region(
            prefix + "text", layout.quote.inside(cell), "quote", item.text, "middle", markup=item.markup
        )
        if item.attribution:
            yield area("attribution", "attribution", item.attribution)


def _grid(slide, profile, resources):
    layout = profile.layout.presets
    if isinstance(slide, models.MetricsSlide):
        columns = layout.metrics_columns
    elif isinstance(slide, (models.TimelineSlide, models.StepsSlide)):
        columns = layout.steps_columns
    else:
        columns = layout.media_columns
    cells = layout.cells(profile.layout.content, len(slide.items), slide.columns or columns)
    for index, (cell, item) in enumerate(zip(cells, slide.items)):
        prefix = f"items.{index}."
        if not isinstance(item, models.Panel):
            yield from panel_regions(item, cell, profile, prefix, index + 1, card=True)
            continue
        figure = resources.figure(item.ref)
        caption = (
            item.caption if item.caption is not None else figure.caption or getattr(figure, "title", None)
        )
        height = layout.caption_height if caption else 0
        if height >= cell.height:
            raise ValueError("grid captions leave no space for media")
        media = SlideBox(x=cell.x, y=cell.y, width=cell.width, height=cell.height - height)
        native = isinstance(item, models.ChartPanel) and item.native
        yield Region(prefix + "ref", media, "figure", item.ref, native=native, vector=item.vector)
        if caption:
            box = SlideBox(x=cell.x, y=cell.y + media.height, width=cell.width, height=height)
            yield Region(prefix + "caption", box, "caption", caption, "middle")


def _list_region(
    name: str,
    box: SlideBox,
    items: Sequence[models.ListItemInput],
    style: PresentationStyleProfile,
    *,
    markup: Literal["markdown"] | None = None,
    list_style: models.ListStyle = "bullet",
) -> Region:
    flat = models.flatten_list_items(items)
    texts = tuple(text for text, _ in flat)
    levels = tuple(lvl for _, lvl in flat)
    return Region(
        name,
        box,
        "bullets",
        texts,
        markup=markup,
        bullet_prefix=f"{style.bullet} " if list_style == "bullet" else "",
        list_style=list_style,
        list_levels=levels,
    )


def slide_regions(
    config: models.PresentationConfig, slide: models.PresentationSlide, resources: ResourceRegistry
):
    for region in _profile_regions(config, slide, resources):
        if region.name in slide._bindings:
            index, box = slide._bindings[region.name]
            region = replace(region, box=box, placeholder=index)
        elif region.role == "card" and region.name.endswith(".card"):
            owner = region.name.removesuffix(".card")
            if owner in slide._bindings:
                _, box = slide._bindings[owner]
                region = replace(region, box=box)
        yield region


def _profile_regions(config, slide, resources):
    from docgen.components import preview_text

    style = config.style_profile.for_variant(getattr(slide, "variant", None))
    layout = style.layout
    custom = preview_text("slide", slide)
    if custom is not None:
        yield Region("custom", layout.content, "body", custom)
        return

    if isinstance(slide, models.TitleSlide):
        yield Region("title", layout.cover_title, "cover_title", slide.title or config.title)
        subtitle = slide.subtitle if slide.subtitle is not None else config.subtitle
        details = [value for value in (subtitle, config.author, *slide.lines) if value]
        if details:
            yield Region("lines", layout.cover_details, "cover_details", "\n".join(details))
        return
    if isinstance(slide, models.ThanksSlide):
        yield Region("title", layout.closing_title, "closing_title", slide.title)
        if slide.subtitle:
            yield Region("subtitle", layout.closing_subtitle, "closing_subtitle", slide.subtitle)
        return
    if isinstance(slide, models.SectionDividerSlide):
        if slide.number is not None:
            yield Region("number", layout.divider_number, "divider_number", str(slide.number), "bottom")
        yield Region("title", layout.divider_title, "divider_title", slide.title, "middle")
        if slide.subtitle:
            yield Region("subtitle", layout.divider_subtitle, "divider_subtitle", slide.subtitle, "top")
        return
    if isinstance(slide, models.FormulaSlide):
        if slide.title:
            yield Region("title", layout.title, "title", slide.title)
        if slide.explanations:
            gap = layout.presets.gap_y
            expr_h = (layout.content.height - gap) * 0.48
            expl_h = layout.content.height - gap - expr_h
            expr_box = SlideBox(
                x=layout.content.x, y=layout.content.y, width=layout.content.width, height=expr_h
            )
            expl_box = SlideBox(
                x=layout.content.x,
                y=layout.content.y + expr_h + gap,
                width=layout.content.width,
                height=expl_h,
            )
            yield Region("expression", expr_box, "formula", slide.expression, "middle", math=slide.format)
            yield Region(
                "explanations",
                expl_box,
                "bullets",
                tuple(slide.explanations),
                bullet_prefix=f"{style.bullet} ",
            )
        else:
            yield Region(
                "expression", layout.content, "formula", slide.expression, "middle", math=slide.format
            )
        if slide.caption:
            yield Region("caption", layout.caption, "caption", slide.caption)
        return
    if isinstance(slide, models.CodeSlide):
        if slide.title:
            yield Region("title", layout.title, "title", slide.title)
        yield Region(
            "code",
            layout.content,
            "code",
            slide.code or "",
            language=slide.language,
            line_numbers=slide.line_numbers,
        )
        if slide.caption:
            yield Region("caption", layout.caption, "caption", slide.caption)
        return
    if isinstance(slide, (models.FigureSlide, models.ChartSlide)):
        figure = resources.figure(slide.ref)
        title = slide.title or getattr(figure, "title", None)
        if title:
            yield Region("title", layout.title, "title", title)
        yield Region(
            "ref",
            layout.content,
            "figure",
            slide.ref,
            native=isinstance(slide, models.ChartSlide),
            vector=getattr(slide, "vector", False),
        )
        caption = slide.caption if slide.caption is not None else figure.caption
        if caption:
            yield Region("caption", layout.caption, "caption", caption)
        return
    if isinstance(slide, models.TableSlide):
        title = slide.title or resources.table(slide.ref).caption
        if title:
            yield Region("title", layout.title, "title", title)
        yield Region("ref", layout.content, "table", slide.ref, table_options=slide)
        return

    if slide.title:
        yield Region("title", layout.title, "title", slide.title)
    if isinstance(slide, models.GridSlide):
        yield from _grid(slide, style, resources)
    elif isinstance(slide, models.QuoteSlide):
        yield from panel_regions(slide, layout.content, style, card=True)
    elif isinstance(slide, models.CompositionSlide):
        slots = layout.slots(slide.layout)
        for index, component in enumerate(slide.components):
            key = f"components.{index}"
            box = slots[component.slot]
            if style.has_cards:
                yield Region(key + ".card", box, "card", "")
            if isinstance(component, models.TextComponent):
                yield Region(key, box, component.role, component.text, markup=component.markup)
            elif isinstance(component, models.BulletsComponent):
                yield _list_region(
                    key,
                    box,
                    component.items,
                    style,
                    markup=component.markup,
                    list_style=component.list_style,
                )
            elif isinstance(component, models.FormulaComponent):
                if component.caption:
                    cap_h = layout.presets.caption_height
                    if cap_h >= box.height:
                        raise ValueError("formula caption leaves no space for expression")
                    expr_box = SlideBox(x=box.x, y=box.y, width=box.width, height=box.height - cap_h)
                    cap_box = SlideBox(x=box.x, y=box.y + expr_box.height, width=box.width, height=cap_h)
                    yield Region(key, expr_box, "formula", component.expression, "middle", math=component.format)
                    yield Region(key + ".caption", cap_box, "caption", component.caption, "middle")
                else:
                    yield Region(key, box, "formula", component.expression, "middle", math=component.format)
            elif isinstance(component, models.CodeComponent):
                if component.caption:
                    cap_h = layout.presets.caption_height
                    if cap_h >= box.height:
                        raise ValueError("code caption leaves no space for code")
                    code_box = SlideBox(x=box.x, y=box.y, width=box.width, height=box.height - cap_h)
                    cap_box = SlideBox(x=box.x, y=box.y + code_box.height, width=box.width, height=cap_h)
                    yield Region(
                        key,
                        code_box,
                        "code",
                        component.code or "",
                        language=component.language,
                        line_numbers=component.line_numbers,
                    )
                    yield Region(key + ".caption", cap_box, "caption", component.caption, "middle")
                else:
                    yield Region(
                        key,
                        box,
                        "code",
                        component.code or "",
                        language=component.language,
                        line_numbers=component.line_numbers,
                    )
            elif isinstance(component, (models.Quote, models.Metric, models.Step)):
                yield from panel_regions(component, box, style, key + ".", card=False)
            elif isinstance(component, models.TableComponent):
                yield Region(key, box, "table", component.ref, table_options=component)
            else:
                yield Region(
                    key,
                    box,
                    "figure",
                    component.ref,
                    native=isinstance(component, models.ChartComponent),
                    vector=getattr(component, "vector", False),
                )
    elif isinstance(slide, models.TwoColumnSlide):
        columns = layout.columns(bool(slide.left_title or slide.right_title))
        for name, box in columns.items():
            heading = getattr(slide, f"{name}_title")
            if heading:
                header = SlideBox(
                    x=box.x, y=layout.content.y, width=box.width, height=layout.column_title_height
                )
                yield Region(f"{name}_title", header, "column_title", heading)
            yield _list_region(
                name,
                box,
                getattr(slide, name),
                style,
                markup=slide.markup,
                list_style=slide.list_style,
            )
    else:
        subtitle = getattr(slide, "subtitle", None)
        content = layout.content_with_subtitle if subtitle else layout.content
        if subtitle:
            yield Region("subtitle", layout.subtitle, "subtitle", subtitle)
        if isinstance(slide, models.TextSlide):
            yield Region("text", content, "body", slide.text, markup=slide.markup)
        elif isinstance(slide, models.BulletsSlide):
            yield _list_region(
                "items",
                content,
                slide.items or (),
                style,
                markup=slide.markup,
                list_style=slide.list_style,
            )
        else:
            yield Region(
                "items",
                content,
                "bullets",
                tuple(slide.items or ()),
                markup=getattr(slide, "markup", None),
                bullet_prefix=f"{style.bullet} ",
            )
