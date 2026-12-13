"""Resolve a layout by name across the masters of an optional base slide deck."""

from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from pptx.exc import PythonPptxError
from pptx.util import Inches

from docgen.config.presentation import CompositionSlide, PresentationConfig
from docgen.config.presentation_layout import Region, slide_regions, validate_regions
from docgen.config.presentation_style import PresentationStyleProfile, SlideBox
from docgen.resources import ResourceRegistry


def select_layout(prs, name: str | None = None):
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if name is None:
        if not layouts:
            raise ValueError("base_template does not contain any slide layouts")
        # Custom slide masters need not contain the default deck's layout #6.
        return min(layouts, key=lambda layout: len(list(layout.iter_cloneable_placeholders())))
    matches = [layout for layout in layouts if layout.name == name]
    if len(matches) != 1:
        raise ValueError(f"unknown or ambiguous template_layout: {name!r}")
    return matches[0]


_TITLES = (PH.TITLE, PH.CENTER_TITLE, PH.VERTICAL_TITLE)
_BODY = (PH.BODY, PH.OBJECT, PH.SUBTITLE, PH.VERTICAL_BODY, PH.VERTICAL_OBJECT)


def _compatible(region: Region, kind):
    if region.role == "figure":
        if region.native:
            return kind in (PH.OBJECT, PH.CHART)
        return kind in (PH.OBJECT, PH.PICTURE, PH.BITMAP)
    if region.role == "table":
        return kind in (PH.OBJECT, PH.TABLE)
    if region.role in {"formula", "code"}:
        return kind in _BODY
    return region.role not in {"rule", "logo", "card", "progress_bar", "progress_track"} and kind in _TITLES + _BODY


def _index(layout):
    shapes = list(layout.iter_cloneable_placeholders())
    placeholders = {s.placeholder_format.idx: s for s in shapes}
    if len(placeholders) != len(shapes):
        raise ValueError(f"{layout.name}: duplicate placeholder index")
    return placeholders


def _alias(slide, key, regions):
    if key in regions:
        return key
    if isinstance(slide, CompositionSlide):
        for index, component in enumerate(slide.components):
            if key == component.slot:
                return f"components.{index}"
    return key


def _bind(config, slide, layout, resources):
    """Match explicit regions first, then the default title and body if still available."""
    from docgen.components import names

    if slide.type in names("slide"):
        if slide.template_bindings:
            raise ValueError("template_bindings require a built-in slide")
        return
    placeholders = _index(layout)
    regions = {r.name: r for r in slide_regions(config, slide, resources)}
    profile = config.style_profile
    width, height = Inches(profile.slide_width_inches), Inches(profile.slide_height_inches)
    assigned = set()

    def assign(key, shape):
        index = shape.placeholder_format.idx
        if key in slide._bindings or index in assigned:
            raise ValueError(f"{key}: placeholder {index} or region already bound")
        if not _compatible(regions[key], shape.placeholder_format.type):
            raise ValueError(f"{key}: incompatible placeholder {shape.name}")
        if None in (shape.left, shape.top, shape.width, shape.height):
            raise ValueError(f"{key}: placeholder {shape.name} has no geometry")
        # Resizing a deck can leave placeholders extending past the new edge.
        # Keep their visible area. Reject a fully hidden placeholder.
        left, top = max(0, shape.left), max(0, shape.top)
        right, bottom = min(width, shape.left + shape.width), min(height, shape.top + shape.height)
        box = SlideBox(
            x=left / width, y=top / height, width=(right - left) / width, height=(bottom - top) / height
        )
        slide._bindings[key] = (index, box)
        assigned.add(index)

    for name, reference in slide.template_bindings.items():
        key = _alias(slide, name, regions)
        if key not in regions:
            raise ValueError(f"unknown region: {name}")
        matches = [
            shape for index, shape in placeholders.items() if reference == index or reference == shape.name
        ]
        if len(matches) != 1:
            raise ValueError(f"unknown or ambiguous placeholder: {reference!r}")
        assign(key, matches[0])

    for key in ("title", "lines", "text", "items", "subtitle"):
        if key not in regions or key in slide._bindings:
            continue
        if key == "title":
            kinds = _TITLES
        elif key == "subtitle" and slide.type == "section_divider":
            kinds = (PH.SUBTITLE, PH.BODY, PH.OBJECT)
        elif key == "subtitle" and slide.type != "thanks":
            kinds = (PH.SUBTITLE,)
        else:
            kinds = _BODY
        for index, shape in placeholders.items():
            if index not in assigned and shape.placeholder_format.type in kinds:
                assign(key, shape)
                break


def validate_template(config: PresentationConfig) -> PresentationConfig:
    path = config.base_template
    try:
        # Passing bytes avoids python-pptx treating a directory as an unpacked OPC package.
        prs = Presentation(BytesIO(path.read_bytes()) if path else None)
        select_layout(prs)
        profile = config.style_profile
        if path:
            # The base deck's dimensions apply to all slides, including existing ones.
            profile = PresentationStyleProfile.model_validate(
                {
                    **dict(profile),
                    "slide_width_inches": prs.slide_width.inches,
                    "slide_height_inches": prs.slide_height.inches,
                }
            )
        slides = [s.model_copy() for s in config.slides]
        result = config.model_copy(update={"style_profile": profile, "slides": slides})
        resources = ResourceRegistry(config.resources)
        for index, slide in enumerate(slides):
            slide._bindings = {}
            if slide.template_layout:
                layout = select_layout(prs, slide.template_layout)
                try:
                    _bind(result, slide, layout, resources)
                except ValueError as error:
                    raise ValueError(f"slides.{index}: {error}") from error
            validate_regions(result, slide, index)
        return result
    except (
        PythonPptxError,
        BadZipFile,
        KeyError,
        ValueError,
        OSError,
        SyntaxError,
        TypeError,
        AttributeError,
    ) as error:
        raise ValueError(f"invalid base_template {path}: {error}") from error


def inspect_template(path: Path) -> dict:
    """List slide layouts and placeholder boxes ready for template_bindings."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise ValueError(f"template file not found: {path}")
    try:
        prs = Presentation(BytesIO(resolved.read_bytes()))
        width = prs.slide_width
        height = prs.slide_height
        layouts = []
        index = 0
        for master_index, master in enumerate(prs.slide_masters):
            for layout in master.slide_layouts:
                placeholders = []
                for shape in layout.iter_cloneable_placeholders():
                    ph_type = shape.placeholder_format.type
                    type_name = getattr(ph_type, "name", str(ph_type))
                    box = None
                    if None not in (shape.left, shape.top, shape.width, shape.height) and width and height:
                        left = max(0, shape.left)
                        top = max(0, shape.top)
                        right = min(width, shape.left + shape.width)
                        bottom = min(height, shape.top + shape.height)
                        if right > left and bottom > top:
                            x = min(1.0, max(0.0, round(left / width, 4)))
                            y = min(1.0, max(0.0, round(top / height, 4)))
                            w = min(round((right - left) / width, 4), round(1.0 - x, 4))
                            h = min(round((bottom - top) / height, 4), round(1.0 - y, 4))
                            if w > 0 and h > 0:
                                box = {"x": x, "y": y, "width": w, "height": h}
                    placeholders.append(
                        {
                            "idx": shape.placeholder_format.idx,
                            "name": shape.name,
                            "type": type_name,
                            "box": box,
                        }
                    )
                layouts.append(
                    {
                        "index": index,
                        "master_index": master_index,
                        "name": layout.name,
                        "placeholders": placeholders,
                    }
                )
                index += 1
        return {
            "kind": "pptx",
            "path": str(resolved),
            "slide_width_inches": round(width.inches, 4),
            "slide_height_inches": round(height.inches, 4),
            "layouts": layouts,
        }
    except (
        PythonPptxError,
        BadZipFile,
        KeyError,
        ValueError,
        OSError,
        SyntaxError,
        TypeError,
        AttributeError,
    ) as error:
        raise ValueError(f"invalid PPTX template {path}: {error}") from error
