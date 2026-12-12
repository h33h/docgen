"""Project document elements onto self-contained slides before rendering."""

from .presentation import (
    BulletsSlide,
    FigureSlide,
    LinkedSlide,
    OutlineSlide,
    PresentationSlide,
    TableSlide,
    TextSlide,
    TitleSlide,
)


def _project(block: dict, origin: LinkedSlide | OutlineSlide | TextSlide | BulletsSlide):
    title = getattr(origin, "title", None) or block.get("title")
    common = dict(
        notes=origin.notes,
        duration_seconds=origin.duration_seconds,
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
    title = title or block.get("role") or block.get("id") or ""
    if kind == "heading":
        return TitleSlide(type="title", title=getattr(origin, "title", None) or block["text"], **common)
    subtitle = getattr(origin, "subtitle", None)
    if kind == "paragraph":
        return TextSlide(type="text", title=title, text=block["text"], subtitle=subtitle, **common)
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
    return BulletsSlide(type="bullets", title=title, items=items, subtitle=subtitle, **common)


def project_slides(slides: list[PresentationSlide], blocks: list[dict]) -> list[PresentationSlide]:
    by_id = {}
    for block in blocks:
        if key := block.get("id"):
            if key in by_id:
                raise ValueError(f"duplicate document source id: {key}")
            by_id[key] = block

    resolved = []
    for index, slide in enumerate(slides):
        if isinstance(slide, OutlineSlide):
            selected = [
                block
                for block in blocks
                if block["type"]
                in {"content", "heading", "paragraph", "numbered_list", "bullet_list", "table", "figure"}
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
