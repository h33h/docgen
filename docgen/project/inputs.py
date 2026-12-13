"""Read external data and content before validating the complete graph."""

from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from docgen.config.document import ContentBlock
from docgen.config.paths import ConfigLoadError, resolve_project_path
from docgen.config.rules import RuleSet

from .files import inherit, read_json, read_text, validation_error
from .variables import expand

_BLOCKS = TypeAdapter(list[ContentBlock])


def _read_blocks(path: Path, variables: dict, metrics: dict, *, tables, section):
    try:
        if path.suffix.lower() in {".md", ".markdown"}:
            from .markdown import markdown_blocks

            blocks = markdown_blocks(read_text(path), tables=tables, section=section)
            expanded = [
                block if block.get("type") == "code" else expand(block, variables, metrics)
                for block in blocks
            ]
        else:
            blocks = read_json(path)
            expanded = expand(blocks, variables, metrics)
        return _BLOCKS.validate_python(expanded)
    except ValidationError as error:
        raise validation_error(path, error) from error
    except ValueError as error:
        raise ConfigLoadError(f"{path}: {error}") from error


def profile(data, root, source, model, origins=None):
    if isinstance(data, str):
        source = resolve_project_path(root, Path(data))
        data = read_json(source)
    raw = inherit(root, data, "extends", (source,), origins=origins)
    try:
        return model.model_validate(raw)
    except ValidationError as error:
        raise validation_error(source, error) from error


def prepare(
    source: Path, raw: dict, style_type, inherited=None, origins=None, *, style_sources=None, units=None
):
    root = source.parent
    data = raw.copy()
    for key in (
        "variables",
        "resources",
        "datasets",
        "metrics",
        "units",
        "chart_style",
        "references",
        "slides",
        "footnotes",
        "bibliography_style",
    ):
        if isinstance(data.get(key), str):
            path = resolve_project_path(root, Path(data[key]))
            if key == "references":
                from .bibliography_import import is_external_bibliography_path, load_references_file

                if is_external_bibliography_path(path):
                    data[key] = load_references_file(path)
                    continue
            data[key] = read_json(path)

    if isinstance(data.get("rules"), list):
        rules = []
        for obj in data["rules"]:
            origin = source
            if isinstance(obj, str):
                origin = resolve_project_path(root, Path(obj))
                obj = read_json(origin)
            try:
                obj = inherit(root, obj, "extends", (origin,), typed=False)
                rule = RuleSet.model_validate(obj)
                rule.validate_for(data["kind"], style_type)
            except ValueError as error:
                raise ConfigLoadError(f"{origin}: rules: {error}") from error
            rules.append(rule)
        data["rules"] = rules

    variables = data.pop("variables", {})
    if not isinstance(variables, dict):
        raise ConfigLoadError("variables must be an object")
    inherited_resources = None
    if inherited:
        variables = inherited.config.variables | variables
        if "resources" not in data:
            inherited_resources = inherited.config.resources.model_dump(
                mode="json", by_alias=True, exclude_unset=True
            )
    metrics = dict(inherited.metrics) if inherited else {}
    if "style_profile" in data:
        data["style_profile"] = profile(data["style_profile"], root, source, style_type, style_sources)
    from docgen.config.data import DataConfig
    from docgen.data import expand_resources
    from docgen.data.calculations import calculate_metrics, load_datasets

    bindings = {key: data.pop(key) for key in DataConfig.model_fields if key in data}
    spec = DataConfig.model_validate(bindings)
    datasets = load_datasets(spec, root)
    from docgen.data.units import metric_units

    current = calculate_metrics(spec, datasets)
    resolved_units = metric_units(spec, datasets, current)
    if units is not None:
        if inherited:
            units.update({k: v for k, v in inherited.metric_units.items() if k not in current})
        units.update(resolved_units)
    metrics.update(current)
    data = expand(data, variables, metrics)
    if inherited_resources is not None:
        data["resources"] = inherited_resources
    if "resources" in data:
        data["resources"] = expand_resources(spec, data["resources"], datasets, root)
    data["variables"] = variables
    if isinstance(data.get("sections"), list):
        for i, section in enumerate(data["sections"]):
            if (
                isinstance(section, dict)
                and section.get("type") == "content"
                and isinstance(section.get("content_file"), str)
                and section.get("content") is None
            ):
                path = resolve_project_path(root, Path(section.pop("content_file")))
                if origins is not None:
                    origins[i] = path
                tables = []
                section["content"] = _read_blocks(path, variables, metrics, tables=tables, section=i + 1)
                if tables:
                    target = data.setdefault("resources", {}).setdefault("tables", [])
                    target.extend(expand(tables, variables, metrics))
            elif (
                isinstance(section, dict)
                and section.get("type") == "glossary"
                and isinstance(section.get("entries"), str)
            ):
                path = resolve_project_path(root, Path(section["entries"]))
                section["entries"] = expand(read_json(path), variables, metrics)
    return data, metrics
