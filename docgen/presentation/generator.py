"""Typed orchestration for generic PPTX presentations."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation
from pptx.oxml.xmlchemy import OxmlElement

from docgen.config.loader import LoadedProject
from docgen.config.presentation import PresentationConfig
from docgen.config.presentation_layout import section_titles
from docgen.io import atomic_save
from docgen.resources import ResourceRegistry

from .renderers import RenderContext
from .slides import SlideFactory


class PresentationGenerator:
    def __init__(self, loaded: LoadedProject):
        if not isinstance(loaded.config, PresentationConfig):
            raise TypeError("PresentationGenerator requires PresentationConfig")
        self.loaded = loaded

    def generate(self, output: Path | None = None) -> Path:
        config = self.loaded.config
        target = self.loaded.output_path(output)
        presentation = Presentation(BytesIO(config.base_template.read_bytes()) if config.base_template else None)
        factory = SlideFactory(presentation, config.style_profile, template=config.base_template is not None)

        with TemporaryDirectory(prefix="docgen-") as temporary:
            context = RenderContext(config, factory, ResourceRegistry(config.resources), Path(temporary))
            total = len(config.slides)
            sec_titles = section_titles(config.slides)
            for index, model in enumerate(config.slides, 1):
                slide = context.compose(model)
                factory.apply_chrome(slide, index, total, section_title=sec_titles[index - 1])
                if model.notes is not None:
                    frame = slide.notes_slide.notes_text_frame
                    if frame is None:
                        raise ValueError("slide notes require a notes body in the template")
                    frame.text = model.notes.replace("\r\n", "\n").replace("\r", "\n")
                if model.duration_seconds is not None:
                    transition = OxmlElement("p:transition")
                    transition.set("advTm", str(model.duration_seconds * 1000))
                    slide.element.insert_element_before(transition, "p:timing", "p:extLst")
            return atomic_save(presentation.save, target)
