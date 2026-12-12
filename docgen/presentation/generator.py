"""Typed orchestration for generic PPTX presentations."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation
from pptx.oxml.xmlchemy import OxmlElement

from docgen.config.loader import LoadedProject, resolve_project_output
from docgen.config.presentation import PresentationConfig
from docgen.io import atomic_save
from docgen.resources import ResourceRegistry

from .renderers import RenderContext
from .slides import SlideFactory


def resolve_output_path(loaded: LoadedProject, output: Path | None) -> Path:
    if output is None:
        target = resolve_project_output(loaded.root, loaded.config.output)
    else:
        target = output.resolve(strict=False)
    if target.suffix.lower() != ".pptx":
        raise ValueError("presentation output must use .pptx extension")
    return target


class PresentationGenerator:
    def __init__(self, loaded: LoadedProject):
        if not isinstance(loaded.config, PresentationConfig):
            raise TypeError("PresentationGenerator requires PresentationConfig")
        self.loaded = loaded

    def generate(self, output: Path | None = None) -> Path:
        config = self.loaded.config
        target = resolve_output_path(self.loaded, output)
        if target == config.base_template:
            raise ValueError("presentation output would overwrite base_template")
        presentation = Presentation(str(config.base_template) if config.base_template else None)
        factory = SlideFactory(presentation, config.style_profile, template=config.base_template is not None)

        with TemporaryDirectory(prefix="docgen-") as temporary:
            context = RenderContext(config, factory, ResourceRegistry(config.resources), Path(temporary))
            for model in config.slides:
                slide = context.compose(model)
                if model.notes is not None:
                    frame = slide.notes_slide.notes_text_frame
                    if frame is None:
                        raise ValueError("slide notes require a notes body in the template")
                    frame.text = model.notes
                if model.duration_seconds is not None:
                    transition = OxmlElement("p:transition")
                    transition.set("advTm", str(model.duration_seconds * 1000))
                    slide.element.insert_element_before(transition, "p:timing", "p:extLst")
            return atomic_save(presentation.save, target)
