"""Resolve a project to a complete, validated intermediate representation."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic import ValidationError

from docgen.components import validate_components
from docgen.project.files import inherit, read_json, read_text, validation_error
from docgen.project.inputs import prepare

from .citations import FOOTNOTE_PATTERN, iter_citation_ids, iter_citation_text
from .document import CodeBlock, ContentSection, DocumentConfig, section_blocks
from .document_style import DocumentStyleProfile
from .images import validate_image
from .numbering import plan_document
from .paths import (
    ConfigLoadError,
    resolve_project_output,
    resolve_project_path,
    track_inputs,
)
from .presentation import PresentationConfig
from .presentation_style import PresentationStyleProfile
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
    return config.model_copy(update={"resources": resources})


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
            if isinstance(block, CodeBlock) and block.content_file is not None:
                path = resolve_project_path(root, block.content_file)
                if not path.is_file():
                    raise ConfigLoadError(f"code file not found: {path}")
                try:
                    text = read_text(path)
                except UnicodeDecodeError as error:
                    raise ConfigLoadError(f"code file is not UTF-8: {path}") from error
                block = CodeBlock.model_validate(
                    {**block.model_dump(exclude={"content_file", "code"}), "code": text}
                )
                section_changed = True
            blocks.append(block)
        if section_changed:
            changed = True
            sections.append(section.model_copy(update={"content": blocks}))
        else:
            sections.append(section)
    return config.model_copy(update={"sections": sections}) if changed else config


def _validate_document(config: DocumentConfig, linked: bool, metrics: dict):
    known = {reference.id for reference in config.references}
    for text in iter_citation_text(config):
        for citation_id in iter_citation_ids(text):
            if citation_id not in known:
                raise ConfigLoadError(f"unknown citation: {citation_id}")
    plan_document(config)
    if config.base_template and not linked:
        from docgen.document.templates import validate_template

        validate_template(config, metrics)


def _document_resolver(document: DocumentConfig):
    from docgen.project.citations import CitationRegistry

    citations = CitationRegistry.from_document(document)
    numbers = plan_document(document)

    def resolve(value: str) -> str:
        value = value.replace("{{field:page_count}}", "…").replace("{{field:pages}}", "…")
        return numbers.resolve(citations.replace(FOOTNOTE_PATTERN.sub("", value)))

    return resolve


def _resolve_resource_captions(document: DocumentConfig) -> DocumentConfig:
    resolve = _document_resolver(document)
    used_tables = {
        block.ref
        for section in document.sections
        for block in section_blocks(section)
        if block.type == "table"
    }
    tables = []
    for table in document.resources.tables:
        updates = {}
        if table.caption:
            updates["caption"] = resolve(table.caption)
        if table.id in used_tables:
            if table.headers is not None:
                updates["headers"] = [resolve(cell) for cell in table.headers]
            updates["rows"] = [[resolve(cell) for cell in row] for row in table.rows]
        tables.append(table.model_copy(update=updates) if updates else table)
    figures = [
        figure.model_copy(update={"caption": resolve(figure.caption)}) if figure.caption else figure
        for figure in document.resources.figures
    ]
    resources = document.resources.model_copy(update={"tables": tables, "figures": figures})
    return document.model_copy(update={"resources": resources})


def _slide_sources(document: DocumentConfig):
    from docgen.project.markdown import visible_text

    resolve = _document_resolver(document)
    figure_captions = {f.id: f.caption for f in document.resources.figures}
    table_captions = {t.id: t.caption for t in document.resources.tables}
    result = []
    for section in document.sections:
        item = section.model_dump(mode="json", exclude_none=True)
        if "title" in item:
            item["title"] = resolve(item["title"])
        blocks = item.get("content", []) if section.type == "content" else []
        for block in blocks:
            if block["type"] in ("paragraph", "heading"):
                block["text"] = resolve(visible_text(block["text"], block.get("markup")))
            if block["type"] == "figure":
                caption = block.get("caption", figure_captions[block["ref"]])
                if caption:
                    block["caption"] = resolve(caption)
            if block["type"] == "figure_group" and block.get("caption"):
                block["caption"] = resolve(block["caption"])
            if block["type"] == "table":
                caption = block.get("caption", table_captions[block["ref"]])
                if caption:
                    block["caption"] = resolve(caption)
            if block["type"] in ("bullet_list", "numbered_list"):
                block["items"] = [resolve(visible_text(s, block.get("markup"))) for s in block["items"]]
        result.append(item)
        result.extend(blocks)
    return result


def _load(source: Path, *, linked=False, charts_only=False) -> LoadedProject:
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
        parent = None
        if kind == "presentation" and isinstance(raw.get("source_document"), str):
            parent = _load(
                resolve_project_path(root, Path(raw["source_document"])), linked=True, charts_only=charts_only
            )
            parent = replace(parent, config=_resolve_resource_captions(parent.config))
        origins = {}
        style_sources, units = {}, {}
        data, metrics = prepare(
            source, raw, style_type, parent, origins, style_sources=style_sources, units=units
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
        target = "presentation" if linked else kind
        config = _resolve_images(config, root, "charts" if charts_only else target)
        if isinstance(config, DocumentConfig):
            from docgen.project.statistics import expand_counts

            config = _resolve_code_blocks(config, root)
            config = expand_counts(config)
            _validate_document(config, linked or charts_only, metrics)
        else:
            from .presentation import resolve_slides

            config = resolve_slides(
                config, _slide_sources(parent.config) if parent else [], charts_only=charts_only
            )
        validate_components(config)
        return LoadedProject(
            config, source, root, metrics, origins, style_sources=style_sources, metric_units=units
        )
    except ValidationError as error:
        raise validation_error(source, error) from error
    except (ValueError, OSError) as error:
        raise ConfigLoadError(f"{source}: {error}") from error


def load_project(path: Path | str, *, charts_only=False) -> LoadedProject:
    source = Path(path).resolve(strict=False)
    with track_inputs(source) as inputs:
        return replace(_load(source, charts_only=charts_only), dependencies=frozenset(inputs))
