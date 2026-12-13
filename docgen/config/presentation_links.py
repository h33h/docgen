"""Project document elements onto self-contained slides before rendering."""

from .presentation import (
    BulletsSlide,
    CodeSlide,
    ContentsSlide,
    FigureSlide,
    FormulaSlide,
    GallerySlide,
    LinkedSlide,
    OutlineSlide,
    Panel,
    PresentationSlide,
    SourcesSlide,
    TableSlide,
    TextSlide,
    TitleSlide,
)


def _project(block: dict, origin: LinkedSlide | OutlineSlide | TextSlide | BulletsSlide):
    title = getattr(origin, "title", None) or block.get("title")
    common = dict(
        notes=origin.notes,
        duration_seconds=origin.duration_seconds,
        variant=origin.variant,
        template_layout=origin.template_layout,
        template_bindings=origin.template_bindings,
    )
    kind = block["type"]
    if kind == "table":
        return TableSlide(type="table", ref=block["ref"], title=title or block.get("caption"), **common)
    if kind == "figure":
        return FigureSlide(
            type="figure", ref=block["ref"], title=title, caption=block.get("caption"), **common
        )
    if kind == "figure_group":
        return GallerySlide(
            type="gallery",
            title=title or block.get("caption"),
            columns=block.get("columns"),
            items=[
                Panel(ref=sub["ref"], caption=sub.get("caption"))
                for sub in block.get("subfigures", [])
            ],
            **common,
        )
    if kind == "formula":
        return FormulaSlide(
            type="formula",
            title=title,
            format=block.get("format", "unicode"),
            expression=block["expression"],
            explanations=block.get("explanations", []),
            **common,
        )
    if kind == "code":
        explicit_title = getattr(origin, "title", None)
        block_caption = block.get("caption")
        return CodeSlide(
            type="code",
            title=explicit_title or block_caption,
            code=block["code"],
            language=block.get("language"),
            caption=block_caption if explicit_title else None,
            line_numbers=block.get("line_numbers", False),
            **common,
        )
    title = title or block.get("role") or block.get("id") or ""
    if kind == "heading":
        return TitleSlide(type="title", title=getattr(origin, "title", None) or block["text"], **common)
    subtitle = getattr(origin, "subtitle", None)
    markup = getattr(origin, "markup", None)
    if kind == "paragraph":
        return TextSlide(
            type="text", title=title, text=block["text"], subtitle=subtitle, markup=markup, **common
        )
    if kind == "content":
        items = []
        for child in block.get("content") or []:
            if child["type"] in {"heading", "paragraph"}:
                items.append(child["text"])
            elif child["type"] in {"numbered_list", "bullet_list"}:
                items.extend(child["items"])
        if not items:
            return TitleSlide(type="title", title=title, **common)
    elif kind in {"numbered_list", "bullet_list"}:
        items = block["items"]
    else:
        raise ValueError(f"unsupported document source type {kind!r}")
    list_style = (
        getattr(origin, "list_style", None)
        or ("numbered" if kind == "numbered_list" else "bullet")
    )
    return BulletsSlide(
        type="bullets",
        title=title,
        items=items,
        subtitle=subtitle,
        markup=markup,
        list_style=list_style,
        **common,
    )


def project_slides(
    slides: list[PresentationSlide],
    blocks: list[dict],
    *,
    has_document: bool = False,
    document_contents: list[str] | None = None,
    document_sources: list[str] | None = None,
) -> list[PresentationSlide]:
    by_id = {}
    for block in blocks:
        if key := block.get("id"):
            if key in by_id:
                raise ValueError(f"duplicate document source id: {key}")
            by_id[key] = block

    resolved = []
    for index, slide in enumerate(slides):
        if isinstance(slide, ContentsSlide) and slide.from_document:
            if not has_document:
                raise ValueError(f"slides.{index}: from_document requires source_document")
            if not document_contents:
                raise ValueError(f"slides.{index}: source_document has no level-1 headings for contents slide")
            resolved.append(
                ContentsSlide(
                    type="contents",
                    title=slide.title,
                    items=list(document_contents),
                    notes=slide.notes,
                    duration_seconds=slide.duration_seconds,
                    variant=slide.variant,
                    template_layout=slide.template_layout,
                    template_bindings=slide.template_bindings,
                )
            )
        elif isinstance(slide, SourcesSlide) and slide.from_document:
            if not has_document:
                raise ValueError(f"slides.{index}: from_document requires source_document")
            if not document_sources:
                raise ValueError(f"slides.{index}: source_document has no cited sources for sources slide")
            resolved.append(
                SourcesSlide(
                    type="sources",
                    title=slide.title,
                    items=list(document_sources),
                    notes=slide.notes,
                    duration_seconds=slide.duration_seconds,
                    variant=slide.variant,
                    template_layout=slide.template_layout,
                    template_bindings=slide.template_bindings,
                )
            )
        elif isinstance(slide, OutlineSlide):
            selected = [
                block
                for block in blocks
                if block["type"]
                in {
                    "content",
                    "heading",
                    "paragraph",
                    "numbered_list",
                    "bullet_list",
                    "table",
                    "figure",
                    "figure_group",
                    "formula",
                    "code",
                }
                and (
                    block.get("role") in slide.roles if slide.roles else block.get("role") or block.get("id")
                )
            ]
            if not selected:
                raise ValueError(f"slides.{index}: outline has no matching document content")
            resolved.extend(_project(block, slide) for block in selected)
        elif isinstance(slide, (LinkedSlide, TextSlide, BulletsSlide)) and slide.source is not None:
            key = slide.source.removeprefix("document.")
            if key not in by_id:
                raise ValueError(f"slides.{index}: unknown document source: {slide.source}")
            projection = _project(by_id[key], slide)
            if not isinstance(slide, LinkedSlide) and projection.type != slide.type:
                raise ValueError(f"slides.{index}: source {key} cannot supply a {slide.type} slide")
            resolved.append(projection)
        else:
            resolved.append(slide)
    return resolved
