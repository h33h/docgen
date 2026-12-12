"""Orchestration and atomic persistence for generic DOCX documents."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from docgen.config.document import DocumentConfig
from docgen.config.loader import LoadedProject
from docgen.io import atomic_save

from .blocks import RenderContext
from .citations import CitationRegistry
from .formatter import DocumentFormatter
from .sections import SectionRendererRegistry
from .sections.toc import populate_contents
from .templates import prepare_template


class DocumentGenerator:
    def __init__(self, loaded: LoadedProject, *, text_only: bool = False, exclude_roles: frozenset[str] = frozenset()):
        if not isinstance(loaded.config, DocumentConfig):
            raise TypeError("DocumentGenerator requires DocumentConfig")
        self.loaded = loaded
        self.text_only = text_only
        self.exclude_roles = exclude_roles

    def generate(self, output: Path | None = None) -> Path:
        config = self.loaded.config
        target = self.loaded.output_path(output)
        doc, fragments = prepare_template(config, self.loaded.metrics)
        preserve = config.base_template is not None and "style_profile" not in config.model_fields_set
        selected = [(i, s) for i, s in enumerate(config.sections) if (s.role or s.type) not in self.exclude_roles]
        if not selected:
            raise ValueError("no sections selected for rendering")
        DocumentFormatter(config.style_profile).apply(doc, selected[0][1].page, preserve=preserve)
        for name, value in config.metadata.model_dump().items():
            if value is not None:
                setattr(doc.core_properties, name, value)

        with TemporaryDirectory(prefix="docgen-") as temporary:
            context = RenderContext(
                doc=doc,
                config=config,
                citations=CitationRegistry.from_document(config),
                project_root=self.loaded.root,
                temp_dir=Path(temporary),
                text_only=self.text_only,
                first_section=selected[0][1],
            )
            for index, section in selected:
                SectionRendererRegistry.render(section, context)
                if index in fragments:
                    fragments[index].append_to(doc)
            populate_contents(context)
            context.footnotes.finish()
            return atomic_save(doc.save, target)
