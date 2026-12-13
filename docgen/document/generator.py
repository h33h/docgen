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
        selected_indices = {i for i, _ in selected}
        last_selected = selected[-1][0]
        # Advance staged template section layouts for skipped leading slots before applying first-section page rules.
        leading_ends = sorted(end for end in fragments if end < selected[0][0])
        for end in leading_ends:
            fragments[end].advance_section(doc)
        odd_even = (
            config.style_profile.header.different_odd_even
            or config.style_profile.footer.different_odd_even
            or any(
                s.page is not None
                and (
                    s.page.resolve_header(config.style_profile).different_odd_even
                    or s.page.resolve_footer(config.style_profile).different_odd_even
                )
                for _, s in selected
            )
        )
        DocumentFormatter(config.style_profile).apply(
            doc, selected[0][1].page, preserve=preserve, odd_even=odd_even
        )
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
            rendered_in_slot = False
            for index, section in enumerate(config.sections):
                if index in selected_indices:
                    SectionRendererRegistry.render(section, context)
                    rendered_in_slot = True
                if index in fragments and index >= selected[0][0]:
                    fragment = fragments[index]
                    if rendered_in_slot:
                        if index < last_selected or fragment.section_break is None:
                            fragment.append_to(doc)
                    elif index < last_selected:
                        fragment.advance_section(doc)
                    rendered_in_slot = False
            populate_contents(context)
            context.footnotes.finish()
            return atomic_save(doc.save, target)
