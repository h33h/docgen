"""Resolve a project to a complete, validated intermediate representation."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
import re

from pydantic import ValidationError

from docgen.components import validate_components
from docgen.project.files import inherit, merge, read_json, read_text, validation_error
from docgen.project.inputs import prepare

from .citations import FOOTNOTE_PATTERN, iter_citation_ids, iter_citation_text
from .document import (
    CalloutBlock,
    CodeBlock,
    ContentSection,
    DocumentConfig,
    FigureBlock,
    FigureGroupBlock,
    FormBlock,
    TableBlock,
    iter_blocks,
    section_blocks,
)
from .document_style import DocumentStyleProfile
from .images import validate_image
from .numbering import plan_document
from .paths import (
    ConfigLoadError,
    resolve_project_output,
    resolve_project_path,
    track_inputs,
)
from .presentation import (
    ChartComponent,
    ChartSlide,
    ChartsSlide,
    CodeComponent,
    CodeSlide,
    CompositionSlide,
    FigureComponent,
    FigureSlide,
    GallerySlide,
    Panel,
    PresentationConfig,
    TableComponent,
    TableSlide,
)
from .presentation_style import PresentationStyleProfile
from .project import BuildOptions, BuildProfile
from .resources import ImageFigure

ProjectConfig = DocumentConfig | PresentationConfig
_MODELS = {
    "document": (DocumentConfig, DocumentStyleProfile),
    "presentation": (PresentationConfig, PresentationStyleProfile),
}


@dataclass(frozen=True)
class LoadedProject:
    config: ProjectConfig
    source: Path
    root: Path
    metrics: dict = field(default_factory=dict)
    origins: dict[int, Path] = field(default_factory=dict)
    dependencies: frozenset[Path] = frozenset()
    exports: frozenset[str] = frozenset()
    style_sources: dict[str, str] = field(default_factory=dict)
    metric_units: dict[str, str] = field(default_factory=dict)
    name: str | None = None
    datasets: dict = field(default_factory=dict, repr=False)
    dataset_units: dict[str, str] = field(default_factory=dict, repr=False)
    inherited_tables: frozenset[str] = field(default_factory=frozenset, repr=False)
    inherited_figures: frozenset[str] = field(default_factory=frozenset, repr=False)
    inherited_references: frozenset[str] = field(default_factory=frozenset, repr=False)
    active_profile: str | None = None
    include_tags: tuple[str, ...] = ()
    exclude_tags: tuple[str, ...] = ()
    filtered_ids: frozenset[str] = field(default_factory=frozenset, repr=False)
    section_index_map: dict[int, int] = field(default_factory=dict, repr=False)
    block_index_map: dict[tuple[int, int], int] = field(default_factory=dict, repr=False)
    slide_index_map: dict[int, int] = field(default_factory=dict, repr=False)

    @property
    def target_name(self) -> str:
        return self.name or self.config.kind

    def output_path(self, output: Path | None = None) -> Path:
        """Only an explicit output can be outside the project directory."""
        if output is None:
            target = resolve_project_output(self.root, self.config.output)
        else:
            target = output.resolve()
        suffix = self.config.output.suffix.lower()
        if target.suffix.lower() != suffix:
            raise ValueError(f"{self.config.kind} output must use {suffix} extension")
        if target == self.config.base_template:
            raise ValueError("base_template cannot also be the output")
        return target


def _resolve_header_footer_logos(band, root: Path, target_kind: str, label: str):
    updates = {}
    if band.logo is not None:
        try:
            logo_path = resolve_project_path(root, band.logo.path)
            validate_image(logo_path, target_kind)
        except ValueError as error:
            raise ConfigLoadError(f"{label}.logo: {error}") from error
        updates["logo"] = band.logo.model_copy(update={"path": logo_path})
    if band.first is not None and band.first.logo is not None:
        try:
            first_logo_path = resolve_project_path(root, band.first.logo.path)
            validate_image(first_logo_path, target_kind)
        except ValueError as error:
            raise ConfigLoadError(f"{label}.first.logo: {error}") from error
        updates["first"] = band.first.model_copy(
            update={"logo": band.first.logo.model_copy(update={"path": first_logo_path})}
        )
    if band.even is not None and band.even.logo is not None:
        try:
            even_logo_path = resolve_project_path(root, band.even.logo.path)
            validate_image(even_logo_path, target_kind)
        except ValueError as error:
            raise ConfigLoadError(f"{label}.even.logo: {error}") from error
        updates["even"] = band.even.model_copy(
            update={"logo": band.even.logo.model_copy(update={"path": even_logo_path})}
        )
    return band.model_copy(update=updates) if updates else band


def _resolve_images(config: ProjectConfig, root: Path, target_kind: str) -> ProjectConfig:
    figures = []
    for figure in config.resources.figures:
        if isinstance(figure, ImageFigure):
            try:
                path = resolve_project_path(root, figure.path)
                validate_image(path, target_kind)
            except ValueError as error:
                raise ConfigLoadError(f"figure {figure.id!r}: {error}") from error
            figure = figure.model_copy(update={"path": path})
        figures.append(figure)
    resources = config.resources.model_copy(update={"figures": figures})
    updates: dict = {"resources": resources}
    if isinstance(config, PresentationConfig) and isinstance(config.style_profile, PresentationStyleProfile):
        logo = config.style_profile.logo
        if logo.path is not None:
            try:
                logo_path = resolve_project_path(root, logo.path)
                validate_image(logo_path, target_kind)
            except ValueError as error:
                raise ConfigLoadError(f"style_profile.logo: {error}") from error
            updates["style_profile"] = config.style_profile.model_copy(
                update={"logo": logo.model_copy(update={"path": logo_path})}
            )
    elif isinstance(config, DocumentConfig) and isinstance(config.style_profile, DocumentStyleProfile):
        sp = config.style_profile
        sp_updates = {}
        new_header = _resolve_header_footer_logos(sp.header, root, target_kind, "style_profile.header")
        if new_header is not sp.header:
            sp_updates["header"] = new_header
        new_footer = _resolve_header_footer_logos(sp.footer, root, target_kind, "style_profile.footer")
        if new_footer is not sp.footer:
            sp_updates["footer"] = new_footer
        if sp_updates:
            updates["style_profile"] = sp.model_copy(update=sp_updates)
        figure_ids = {f.id for f in resources.figures}
        sections = []
        sections_changed = False
        for idx, section in enumerate(config.sections):
            sec_updates = {}
            if section.page is not None and (section.page.header is not None or section.page.footer is not None):
                page_updates = {}
                if section.page.header is not None:
                    nh = _resolve_header_footer_logos(
                        section.page.header, root, target_kind, f"sections.{idx}.page.header"
                    )
                    if nh is not section.page.header:
                        page_updates["header"] = nh
                if section.page.footer is not None:
                    nf = _resolve_header_footer_logos(
                        section.page.footer, root, target_kind, f"sections.{idx}.page.footer"
                    )
                    if nf is not section.page.footer:
                        page_updates["footer"] = nf
                if page_updates:
                    sec_updates["page"] = section.page.model_copy(update=page_updates)
            if isinstance(section, ContentSection) and section.content:
                new_blocks = []
                blocks_changed = False
                for b_idx, block in enumerate(section.content):
                    if isinstance(block, FormBlock):
                        new_rows = []
                        form_changed = False
                        for r_idx, row in enumerate(block.rows):
                            new_row = []
                            for c_idx, cell in enumerate(row):
                                if cell.image is not None and cell.image not in figure_ids:
                                    try:
                                        img_path = resolve_project_path(root, Path(cell.image))
                                        if not img_path.is_file():
                                            raise ValueError(f"image not found: {cell.image}")
                                        validate_image(img_path, target_kind)
                                    except ValueError as error:
                                        raise ConfigLoadError(
                                            f"sections.{idx}.content.{b_idx}.rows.{r_idx}.{c_idx}.image: {error}"
                                        ) from error
                                    cell = cell.model_copy(update={"image": str(img_path)})
                                    form_changed = True
                                new_row.append(cell)
                            new_rows.append(new_row)
                        if form_changed:
                            block = block.model_copy(update={"rows": new_rows})
                            blocks_changed = True
                    new_blocks.append(block)
                if blocks_changed:
                    sec_updates["content"] = new_blocks
            if sec_updates:
                section = section.model_copy(update=sec_updates)
                sections_changed = True
            sections.append(section)
        if sections_changed:
            updates["sections"] = sections
    return config.model_copy(update=updates)


def _resolve_single_code_block(block, root: Path):
    if isinstance(block, CodeBlock) and block.content_file is not None:
        path = resolve_project_path(root, block.content_file)
        if not path.is_file():
            raise ConfigLoadError(f"code file not found: {path}")
        try:
            text = read_text(path)
        except UnicodeDecodeError as error:
            raise ConfigLoadError(f"code file is not UTF-8: {path}") from error
        return (
            CodeBlock.model_validate(
                {**block.model_dump(exclude={"content_file", "code"}), "code": text}
            ),
            True,
        )
    if isinstance(block, CalloutBlock) and block.content:
        children = []
        child_changed = False
        for child in block.content:
            updated, changed = _resolve_single_code_block(child, root)
            children.append(updated)
            child_changed = child_changed or changed
        if child_changed:
            return block.model_copy(update={"content": children}), True
    return block, False


def _resolve_code_blocks(config: DocumentConfig, root: Path) -> DocumentConfig:
    sections = []
    changed = False
    for section in config.sections:
        if not isinstance(section, ContentSection) or not section.content:
            sections.append(section)
            continue
        blocks = []
        section_changed = False
        for block in section.content:
            updated, block_changed = _resolve_single_code_block(block, root)
            blocks.append(updated)
            section_changed = section_changed or block_changed
        if section_changed:
            changed = True
            sections.append(section.model_copy(update={"content": blocks}))
        else:
            sections.append(section)
    return config.model_copy(update={"sections": sections}) if changed else config


def _load_code_file(content_file: Path, root: Path) -> str:
    path = resolve_project_path(root, content_file)
    if not path.is_file():
        raise ConfigLoadError(f"code file not found: {path}")
    try:
        return read_text(path)
    except UnicodeDecodeError as error:
        raise ConfigLoadError(f"code file is not UTF-8: {path}") from error


def _resolve_slide_code(config: PresentationConfig, root: Path) -> PresentationConfig:
    slides = []
    changed = False
    for slide in config.slides:
        if isinstance(slide, CodeSlide) and slide.content_file is not None:
            text = _load_code_file(slide.content_file, root)
            slide = CodeSlide.model_validate({**slide.model_dump(exclude={"content_file", "code"}), "code": text})
            changed = True
        elif isinstance(slide, CompositionSlide):
            components = []
            comp_changed = False
            for comp in slide.components:
                if isinstance(comp, CodeComponent) and comp.content_file is not None:
                    text = _load_code_file(comp.content_file, root)
                    comp = CodeComponent.model_validate(
                        {**comp.model_dump(exclude={"content_file", "code"}), "code": text}
                    )
                    comp_changed = True
                components.append(comp)
            if comp_changed:
                slide = slide.model_copy(update={"components": components})
                changed = True
        slides.append(slide)
    return config.model_copy(update={"slides": slides}) if changed else config


def _walk_slide_strings(value, out: list[str]) -> None:
    if isinstance(value, str):
        if "{{cite:" in value:
            out.append(value)
    elif isinstance(value, list):
        for item in value:
            _walk_slide_strings(item, out)
    elif isinstance(value, dict):
        is_code = value.get("type") == "code"
        for key, item in value.items():
            if is_code and key == "code":
                continue
            _walk_slide_strings(item, out)


def _replace_slide_strings(value, replacer):
    if isinstance(value, str):
        return replacer(value) if "{{cite:" in value else value
    if isinstance(value, list):
        return [_replace_slide_strings(item, replacer) for item in value]
    if isinstance(value, dict):
        is_code = value.get("type") == "code"
        return {
            key: (item if (is_code and key == "code") else _replace_slide_strings(item, replacer))
            for key, item in value.items()
        }
    return value


def _document_resource_refs(document: DocumentConfig) -> tuple[set[str], set[str]]:
    table_ids: set[str] = set()
    figure_ids: set[str] = set()
    for section in document.sections:
        for block in iter_blocks(section_blocks(section)):
            if isinstance(block, TableBlock):
                table_ids.add(block.ref)
            elif isinstance(block, FigureBlock):
                figure_ids.add(block.ref)
            elif isinstance(block, FigureGroupBlock):
                figure_ids.update(sub.ref for sub in block.subfigures)
    return table_ids, figure_ids


def _presentation_resource_refs(config: PresentationConfig) -> tuple[set[str], set[str]]:
    table_ids: set[str] = set()
    figure_ids: set[str] = set()
    for slide in config.slides:
        if isinstance(slide, CompositionSlide):
            elements = slide.components
        elif isinstance(slide, (GallerySlide, ChartsSlide)):
            elements = slide.items
        else:
            elements = [slide]
        for item in elements:
            if isinstance(item, (TableSlide, TableComponent)):
                table_ids.add(item.ref)
            elif isinstance(item, (FigureSlide, FigureComponent, ChartSlide, ChartComponent, Panel)):
                figure_ids.add(item.ref)
    return table_ids, figure_ids


def _resolve_presentation_citations(
    config: PresentationConfig, parent_doc: DocumentConfig | None
):
    if parent_doc is None:
        return config, None, None

    raw_slides = [slide.model_dump(mode="python", by_alias=True, exclude_unset=True) for slide in config.slides]
    raw_tables = [table.model_dump(mode="python", by_alias=True, exclude_unset=True) for table in config.resources.tables]
    raw_figures = [fig.model_dump(mode="python", by_alias=True, exclude_unset=True) for fig in config.resources.figures]
    slide_tables, slide_figures = _presentation_resource_refs(config)
    doc_tables, doc_figures = _document_resource_refs(parent_doc)
    active_tables = slide_tables | doc_tables
    active_figures = slide_figures | doc_figures

    found: list[str] = []
    _walk_slide_strings(raw_slides, found)
    for item in raw_tables:
        if item.get("id") in slide_tables:
            _walk_slide_strings(item, found)
    for item in raw_figures:
        if item.get("id") in slide_figures:
            _walk_slide_strings(item, found)

    from docgen.project.citations import CitationRegistry

    # Validate citation syntax and sync numbering with source_document.
    for text in found:
        list(iter_citation_ids(text))
    registry = CitationRegistry.from_document_and_texts(parent_doc, found)
    sources_list = [registry.format_entry(entry) for _, entry in registry.used_entries()]

    has_active_cites = bool(found)
    if not has_active_cites:
        probe: list[str] = []
        for item in raw_tables:
            if item.get("id") in active_tables:
                _walk_slide_strings(item, probe)
        for item in raw_figures:
            if item.get("id") in active_figures:
                _walk_slide_strings(item, probe)
        has_active_cites = bool(probe)
    if not has_active_cites:
        return config, registry, sources_list

    new_slides = _replace_slide_strings(raw_slides, registry.replace)
    new_tables = [
        _replace_slide_strings(item, registry.replace) if item.get("id") in active_tables else item
        for item in raw_tables
    ]
    new_figures = [
        _replace_slide_strings(item, registry.replace) if item.get("id") in active_figures else item
        for item in raw_figures
    ]
    updated_data = {
        **dict(config),
        "slides": new_slides,
        "resources": {"tables": new_tables, "figures": new_figures},
    }
    return PresentationConfig.model_validate(updated_data), registry, sources_list


_UNKNOWN_REF = re.compile(r"^unknown (?:or unnumbered |page )?reference: ([\w.-]+)$")
_UNKNOWN_DOC_SOURCE = re.compile(r"unknown document source: ([\w.-]+)$")


def _resolve_build_options(
    raw: dict,
    options: BuildOptions | None,
    workspace_profile: BuildProfile | None,
) -> tuple[str | None, tuple[str, ...], tuple[str, ...], dict]:
    if options is None:
        return None, (), (), {}
    prof_inc: list[str] = []
    prof_exc: list[str] = []
    prof_vars: dict = {}
    if options.profile is not None:
        raw_profiles = raw.get("profiles")
        target_profile = None
        if isinstance(raw_profiles, dict) and options.profile in raw_profiles:
            target_profile = BuildProfile.model_validate(raw_profiles[options.profile])
        if workspace_profile is None and target_profile is None:
            raise ConfigLoadError(f"unknown build profile: {options.profile!r}")
        if workspace_profile is not None:
            prof_inc.extend(workspace_profile.include_tags)
            prof_exc.extend(workspace_profile.exclude_tags)
            prof_vars = merge(prof_vars, workspace_profile.variables)
        if target_profile is not None:
            prof_inc.extend(target_profile.include_tags)
            prof_exc.extend(target_profile.exclude_tags)
            prof_vars = merge(prof_vars, target_profile.variables)
    include_tags = tuple(dict.fromkeys([*prof_inc, *options.include_tags]))
    exclude_tags = tuple(dict.fromkeys([*prof_exc, *options.exclude_tags]))
    overlap = sorted(set(include_tags) & set(exclude_tags))
    if overlap:
        raise ConfigLoadError(f"conflicting tags in include and exclude filters: {', '.join(overlap)}")
    variable_overrides = merge(prof_vars, options.variables) if options.variables else prof_vars
    return options.profile, include_tags, exclude_tags, variable_overrides


def _matches_tags(tags: list[str], include: frozenset[str], exclude: frozenset[str]) -> bool:
    if exclude and any(tag in exclude for tag in tags):
        return False
    if include and tags and not any(tag in include for tag in tags):
        return False
    return True


def _node_ref_ids(node) -> set[str]:
    ids: set[str] = set()
    if getattr(node, "id", None):
        ids.add(node.id)
    elif isinstance(node, (FigureBlock, TableBlock)):
        ids.add(node.ref)
    if isinstance(node, FigureGroupBlock):
        for sub in node.subfigures:
            ids.add(sub.id or sub.ref)
    return ids


def _filter_document(
    config: DocumentConfig,
    include_tags: tuple[str, ...],
    exclude_tags: tuple[str, ...],
    origins: dict[int, Path],
) -> tuple[DocumentConfig, frozenset[str], dict[int, int], dict[tuple[int, int], int]]:
    if not include_tags and not exclude_tags:
        return config, frozenset(), {}, {}
    inc = frozenset(include_tags)
    exc = frozenset(exclude_tags)
    kept_sections = []
    new_origins: dict[int, Path] = {}
    section_index_map: dict[int, int] = {}
    block_index_map: dict[tuple[int, int], int] = {}
    kept_ids: set[str] = set()
    dropped_ids: set[str] = set()

    for old_idx, section in enumerate(config.sections):
        if not _matches_tags(section.tags, inc, exc):
            dropped_ids.update(_node_ref_ids(section))
            for block in iter_blocks(section_blocks(section)):
                dropped_ids.update(_node_ref_ids(block))
            continue
        new_sec_idx = len(kept_sections)
        kept_ids.update(_node_ref_ids(section))
        if isinstance(section, ContentSection) and section.content is not None:
            kept_blocks = []
            for old_b_idx, block in enumerate(section.content):
                if not _matches_tags(block.tags, inc, exc):
                    for node in iter_blocks([block]):
                        dropped_ids.update(_node_ref_ids(node))
                    continue
                if isinstance(block, CalloutBlock) and block.content is not None:
                    kept_children = []
                    for child in block.content:
                        if _matches_tags(child.tags, inc, exc):
                            kept_children.append(child)
                            kept_ids.update(_node_ref_ids(child))
                        else:
                            dropped_ids.update(_node_ref_ids(child))
                    if not kept_children:
                        dropped_ids.update(_node_ref_ids(block))
                        continue
                    block = block.model_copy(update={"content": kept_children})
                kept_ids.update(_node_ref_ids(block))
                block_index_map[(new_sec_idx, len(kept_blocks))] = old_b_idx
                kept_blocks.append(block)
            section = section.model_copy(update={"content": kept_blocks})
        if old_idx in origins:
            new_origins[new_sec_idx] = origins[old_idx]
        section_index_map[new_sec_idx] = old_idx
        kept_sections.append(section)

    if not kept_sections:
        raise ConfigLoadError("all document sections were filtered out by tags")
    origins.clear()
    origins.update(new_origins)
    filtered_out = frozenset(dropped_ids - kept_ids)
    return config.model_copy(update={"sections": kept_sections}), filtered_out, section_index_map, block_index_map


def _filter_presentation(
    config: PresentationConfig,
    include_tags: tuple[str, ...],
    exclude_tags: tuple[str, ...],
) -> tuple[PresentationConfig, dict[int, int]]:
    if not include_tags and not exclude_tags:
        return config, {}
    inc = frozenset(include_tags)
    exc = frozenset(exclude_tags)
    kept_slides = []
    slide_index_map: dict[int, int] = {}
    for old_idx, slide in enumerate(config.slides):
        if _matches_tags(slide.tags, inc, exc):
            slide_index_map[len(kept_slides)] = old_idx
            kept_slides.append(slide)
    if not kept_slides:
        raise ConfigLoadError("all presentation slides were filtered out by tags")
    return config.model_copy(update={"slides": kept_slides}), slide_index_map


def _validate_document(
    config: DocumentConfig,
    linked: bool,
    metrics: dict,
    *,
    filtered_ids: frozenset[str] = frozenset(),
):
    known = {reference.id for reference in config.references}
    for text in iter_citation_text(config):
        for citation_id in iter_citation_ids(text):
            if citation_id not in known:
                raise ConfigLoadError(f"unknown citation: {citation_id}")
    try:
        plan_document(config)
    except ValueError as error:
        match = _UNKNOWN_REF.match(str(error))
        if match and match[1] in filtered_ids:
            raise ConfigLoadError(
                f"reference {match[1]!r} targets an element filtered out by tags"
            ) from error
        raise
    if config.base_template and not linked:
        try:
            from docgen.document.templates import validate_template
        except ModuleNotFoundError as error:
            raise ConfigLoadError(
                f"base_template requires the document engine (pip install 'docgen[document]'): {error}"
            ) from error

        validate_template(config, metrics)


def _document_resolver(document: DocumentConfig, citations=None):
    from docgen.project.citations import CitationRegistry

    if citations is None:
        citations = CitationRegistry.from_document(document)
    numbers = plan_document(document)

    def resolve(value: str) -> str:
        value = value.replace("{{field:page_count}}", "…").replace("{{field:pages}}", "…")
        value = numbers.strip_pagerefs(value)
        return numbers.resolve(citations.replace(FOOTNOTE_PATTERN.sub("", value)))

    return resolve


def _resolve_resource_captions(document: DocumentConfig) -> DocumentConfig:
    numbers = plan_document(document)

    def resolve_non_cite(value: str) -> str:
        value = value.replace("{{field:page_count}}", "…").replace("{{field:pages}}", "…")
        value = numbers.strip_pagerefs(value)
        return numbers.resolve(FOOTNOTE_PATTERN.sub("", value))

    def resolve_optional(value: str) -> str:
        text = FOOTNOTE_PATTERN.sub("", value).replace("{{field:page_count}}", "…").replace("{{field:pages}}", "…")
        if "{{pageref:" in text:
            try:
                text = numbers.strip_pagerefs(text)
            except ValueError:
                pass
        if "{{ref:" in text:
            try:
                text = numbers.resolve(text)
            except ValueError:
                pass
        return text

    used_tables, used_figures = _document_resource_refs(document)
    tables = []
    for table in document.resources.tables:
        updates = {}
        resolver = resolve_non_cite if table.id in used_tables else resolve_optional
        if table.caption:
            updates["caption"] = resolver(table.caption)
        if table.headers is not None:
            updates["headers"] = [resolver(cell) for cell in table.headers]
        updates["rows"] = [[resolver(cell) for cell in row] for row in table.rows]
        tables.append(table.model_copy(update=updates) if updates else table)
    figures = []
    for figure in document.resources.figures:
        if figure.caption:
            resolver = resolve_non_cite if figure.id in used_figures else resolve_optional
            figures.append(figure.model_copy(update={"caption": resolver(figure.caption)}))
        else:
            figures.append(figure)
    resources = document.resources.model_copy(update={"tables": tables, "figures": figures})
    return document.model_copy(update={"resources": resources})


def _document_contents(document: DocumentConfig, *, citations=None) -> list[str]:
    from docgen.project.markdown import visible_text

    resolve = _document_resolver(document, citations=citations)
    numbers = plan_document(document)
    items: list[str] = []
    for section in document.sections:
        if section.type == "toc":
            continue
        if section.title and getattr(section, "level", 1) == 1 and getattr(section, "include_in_toc", True):
            title = resolve(section.title)
            prefix = numbers.heading_prefix(section) if isinstance(section, ContentSection) else ""
            items.append(f"{prefix} {title}".strip() if prefix else title)
        for block in section_blocks(section):
            if block.type == "heading" and block.level == 1 and block.include_in_toc:
                title = resolve(visible_text(block.text, block.markup))
                prefix = numbers.heading_prefix(block)
                items.append(f"{prefix} {title}".strip() if prefix else title)
    return items


def _document_sources(document: DocumentConfig) -> list[str]:
    from docgen.project.citations import CitationRegistry

    citations = CitationRegistry.from_document(document)
    return [citations.format_entry(entry) for _, entry in citations.used_entries()]


def _slide_sources(document: DocumentConfig, *, citations=None):
    from docgen.project.markdown import visible_text

    resolve = _document_resolver(document, citations=citations)
    figure_captions = {f.id: f.caption for f in document.resources.figures}
    table_captions = {t.id: t.caption for t in document.resources.tables}

    def _resolve_block(block: dict, out: list[dict]) -> None:
        btype = block["type"]
        if btype in ("paragraph", "heading", "blockquote"):
            block["text"] = resolve(visible_text(block["text"], block.get("markup"), block.get("math")))
            if btype == "blockquote" and block.get("attribution"):
                block["attribution"] = resolve(
                    visible_text(block["attribution"], block.get("markup"), block.get("math"))
                )
        elif btype == "callout":
            if block.get("title"):
                block["title"] = resolve(visible_text(block["title"], block.get("markup")))
            if block.get("text"):
                block["text"] = resolve(visible_text(block["text"], block.get("markup"), block.get("math")))
            for child in block.get("content") or ():
                _resolve_block(child, out)
        elif btype == "figure":
            caption = block.get("caption", figure_captions[block["ref"]])
            if caption:
                block["caption"] = resolve(caption)
        elif btype == "figure_group":
            if block.get("caption"):
                block["caption"] = resolve(block["caption"])
            for sub in block.get("subfigures") or ():
                if sub.get("caption"):
                    sub["caption"] = resolve(sub["caption"])
        elif btype == "table":
            caption = block.get("caption", table_captions[block["ref"]])
            if caption:
                block["caption"] = resolve(caption)
        elif btype == "code":
            if block.get("caption"):
                block["caption"] = resolve(block["caption"])
        elif btype == "formula":
            if block.get("explanations"):
                block["explanations"] = [resolve(s) for s in block["explanations"]]
        elif btype in ("bullet_list", "numbered_list"):
            block["items"] = [resolve(visible_text(s, block.get("markup"))) for s in block["items"]]
        out.append(block)

    result = []
    for section in document.sections:
        item = section.model_dump(mode="json", exclude_none=True)
        if "title" in item:
            item["title"] = resolve(item["title"])
        blocks = item.get("content", []) if section.type == "content" else []
        resolved_blocks: list[dict] = []
        for block in blocks:
            _resolve_block(block, resolved_blocks)
        result.append(item)
        result.extend(resolved_blocks)
    return result


def _load(
    source: Path,
    *,
    linked: str | None = None,
    charts_only=False,
    source_chain: tuple[Path, ...] = (),
    options: BuildOptions | None = None,
    workspace_profile: BuildProfile | None = None,
) -> LoadedProject:
    if source in source_chain:
        cycle = " -> ".join(path.name for path in (*source_chain, source))
        raise ConfigLoadError(f"source_document cycle: {cycle}")
    raw = read_json(source)
    if not isinstance(raw, dict):
        raise ConfigLoadError(f"configuration root must be an object: {source}")
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in _MODELS:
        raise ConfigLoadError(f"unsupported project kind: {kind!r}")
    if linked and kind != "document":
        raise ConfigLoadError(f"source_document must be a document: {source}")
    model, style_type = _MODELS[kind]
    root = source.parent
    try:
        template_sources = {} if "template" in raw else None
        raw = inherit(root, raw, "template", (source,), origins=template_sources)
        active_profile, include_tags, exclude_tags, variable_overrides = _resolve_build_options(
            raw, options, workspace_profile
        )
        parent = None
        raw_parent = None
        if isinstance(raw.get("source_document"), str):
            parent_path = resolve_project_path(root, Path(raw["source_document"]))
            parent_profile = None
            if (
                options
                and options.profile is not None
                and parent_path not in (*source_chain, source)
            ):
                if workspace_profile is not None:
                    parent_profile = options.profile
                else:
                    raw_p = read_json(parent_path)
                    if isinstance(raw_p, dict):
                        raw_p = inherit(parent_path.parent, raw_p, "template", (parent_path,))
                        if isinstance(raw_p.get("profiles"), dict) and options.profile in raw_p["profiles"]:
                            parent_profile = options.profile
            parent_options = (
                BuildOptions(
                    profile=parent_profile,
                    include_tags=include_tags,
                    exclude_tags=exclude_tags,
                    variables=variable_overrides,
                    no_cache=options.no_cache if options else False,
                )
                if (parent_profile is not None or include_tags or exclude_tags or variable_overrides)
                else None
            )
            raw_parent = _load(
                parent_path,
                linked=linked or kind,
                charts_only=charts_only,
                source_chain=(*source_chain, source),
                options=parent_options,
                workspace_profile=workspace_profile if parent_profile is not None else None,
            )
            parent = (
                replace(raw_parent, config=_resolve_resource_captions(raw_parent.config))
                if kind == "presentation"
                else raw_parent
            )
        origins = {}
        style_sources, units, datasets_map, dataset_units_map = {}, {}, {}, {}
        inherited_ids: dict[str, set[str]] = {}
        data, metrics = prepare(
            source,
            raw,
            style_type,
            parent,
            origins,
            style_sources=style_sources,
            units=units,
            datasets_out=datasets_map,
            dataset_units_out=dataset_units_map,
            inherited_ids_out=inherited_ids,
            variable_overrides=variable_overrides or None,
        )
        if template_sources and isinstance(raw.get("style_profile"), dict):
            for name, origin in style_sources.items():
                # Inline profile fields may originate in a project template.
                # Preserve the attribution of fields inherited via profile.extends.
                if origin == source.name:
                    style_sources[name] = template_sources.get(f"style_profile.{name}", source.name)
        config = model.model_validate(data)
        output = resolve_project_output(root, config.output)
        if config.base_template is not None:
            base = resolve_project_path(root, config.base_template)
            if not base.is_file():
                raise ConfigLoadError(f"base_template must be a file: {base}")
            if base.suffix.lower() != config.output.suffix.lower():
                raise ConfigLoadError(f"base_template must use {config.output.suffix}: {base}")
            if output == base:
                raise ConfigLoadError("base_template cannot also be the output")
            config = config.model_copy(update={"base_template": base})
        target = linked or kind
        config = _resolve_images(config, root, "charts" if charts_only else target)
        filtered_ids: frozenset[str] = frozenset()
        section_index_map: dict[int, int] = {}
        block_index_map: dict[tuple[int, int], int] = {}
        slide_index_map: dict[int, int] = {}
        if isinstance(config, DocumentConfig):
            from docgen.project.statistics import expand_counts

            config = _resolve_code_blocks(config, root)
            config, filtered_ids, section_index_map, block_index_map = _filter_document(
                config, include_tags, exclude_tags, origins
            )
            config = expand_counts(config)
            _validate_document(config, bool(linked) or charts_only, metrics, filtered_ids=filtered_ids)
        else:
            from .presentation import resolve_slides

            config = _resolve_slide_code(config, root)
            config, slide_index_map = _filter_presentation(config, include_tags, exclude_tags)
            config, synced_registry, synced_sources = _resolve_presentation_citations(
                config, raw_parent.config if raw_parent else None
            )
            try:
                config = resolve_slides(
                    config,
                    _slide_sources(raw_parent.config, citations=synced_registry) if raw_parent else [],
                    charts_only=charts_only,
                    document_contents=(
                        _document_contents(raw_parent.config, citations=synced_registry)
                        if raw_parent
                        else None
                    ),
                    document_sources=synced_sources,
                )
            except ValueError as error:
                if raw_parent and raw_parent.filtered_ids:
                    match = _UNKNOWN_DOC_SOURCE.search(str(error))
                    if match:
                        key = match[1].removeprefix("document.")
                        if key in raw_parent.filtered_ids:
                            raise ConfigLoadError(
                                f"slide source {match[1]!r} targets a document element filtered out by tags"
                            ) from error
                raise
        validate_components(config)
        return LoadedProject(
            config,
            source,
            root,
            metrics,
            origins,
            style_sources=style_sources,
            metric_units=units,
            datasets=datasets_map,
            dataset_units=dataset_units_map,
            inherited_tables=frozenset(inherited_ids.get("tables", ())),
            inherited_figures=frozenset(inherited_ids.get("figures", ())),
            inherited_references=frozenset(inherited_ids.get("references", ())),
            active_profile=active_profile,
            include_tags=include_tags,
            exclude_tags=exclude_tags,
            filtered_ids=filtered_ids,
            section_index_map=section_index_map,
            block_index_map=block_index_map,
            slide_index_map=slide_index_map,
        )
    except ValidationError as error:
        raise validation_error(source, error) from error
    except (ValueError, OSError) as error:
        raise ConfigLoadError(f"{source}: {error}") from error


def load_project(
    path: Path | str,
    *,
    charts_only=False,
    options: BuildOptions | None = None,
    workspace_profile: BuildProfile | None = None,
) -> LoadedProject:
    source = Path(path).resolve(strict=False)
    with track_inputs(source) as inputs:
        return replace(
            _load(source, charts_only=charts_only, options=options, workspace_profile=workspace_profile),
            dependencies=frozenset(inputs),
        )
