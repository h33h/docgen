"""Read external data and content before validating the complete graph."""

from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from docgen.config.document import ContentBlock
from docgen.config.paths import ConfigLoadError, resolve_project_path
from docgen.config.rules import RuleSet

from .files import inherit, merge, read_json, read_text, validation_error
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
    source: Path,
    raw: dict,
    style_type,
    inherited=None,
    origins=None,
    *,
    style_sources=None,
    units=None,
    datasets_out=None,
    dataset_units_out=None,
    inherited_ids_out=None,
    variable_overrides=None,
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

    profiles = data.pop("profiles", None)
    variables = data.pop("variables", {})
    if not isinstance(variables, dict):
        raise ConfigLoadError("variables must be an object")
    if inherited:
        variables = merge(inherited.config.variables, variables)
    if variable_overrides:
        variables = merge(variables, variable_overrides)
    metrics = dict(inherited.metrics) if inherited else {}
    if "style_profile" in data:
        data["style_profile"] = profile(data["style_profile"], root, source, style_type, style_sources)
    from docgen.config.data import DataConfig
    from docgen.data import expand_resources
    from docgen.data.calculations import calculate_metrics, load_datasets

    bindings = {key: data.pop(key) for key in DataConfig.model_fields if key in data}
    spec = DataConfig.model_validate(bindings)
    datasets = load_datasets(spec, root, base=inherited.datasets if inherited else None)
    if datasets_out is not None:
        datasets_out.update(datasets)
    from docgen.data.units import metric_units

    current = calculate_metrics(spec, datasets, base=inherited.metrics if inherited else None)
    resolved_units = metric_units(
        spec,
        datasets,
        current,
        base_units=inherited.metric_units if inherited else None,
        base_dataset_units=inherited.dataset_units if inherited else None,
        dataset_units_out=dataset_units_out,
    )
    if units is not None:
        if inherited:
            units.update({k: v for k, v in inherited.metric_units.items() if k not in current})
        units.update(resolved_units)
    metrics.update(current)
    if "style_profile" in data:
        from docgen.config.document_style import DocumentStyleProfile

        style_obj = data["style_profile"]
        if isinstance(style_obj, DocumentStyleProfile):
            updates = {}
            for band_name in ("header", "footer"):
                band = getattr(style_obj, band_name)
                if band.is_active:
                    expanded_band = expand(band.model_dump(mode="python"), variables, metrics)
                    updates[band_name] = type(band).model_validate(expanded_band)
            if updates:
                data["style_profile"] = style_obj.model_copy(update=updates)
    data = expand(data, variables, metrics)
    if "resources" in data:
        data["resources"] = expand_resources(spec, data["resources"], datasets, root)
        if inherited and isinstance(data["resources"], dict):
            parent_res = inherited.config.resources.model_dump(
                mode="json", by_alias=True, exclude_unset=True
            )
            for bucket in ("tables", "figures"):
                child_items = data["resources"].get(bucket, [])
                if not isinstance(child_items, list):
                    continue
                child_ids = {item["id"] for item in child_items if isinstance(item, dict) and "id" in item}
                extra = [
                    item
                    for item in parent_res.get(bucket, [])
                    if isinstance(item, dict) and item.get("id") not in child_ids
                ]
                if extra:
                    data["resources"][bucket] = [*extra, *child_items]
                    if inherited_ids_out is not None:
                        inherited_ids_out.setdefault(bucket, set()).update(
                            item["id"] for item in extra if "id" in item
                        )
    elif inherited:
        data["resources"] = inherited.config.resources.model_dump(
            mode="json", by_alias=True, exclude_unset=True
        )
        if inherited_ids_out is not None:
            for bucket in ("tables", "figures"):
                inherited_ids_out.setdefault(bucket, set()).update(
                    item["id"] for item in data["resources"].get(bucket, []) if isinstance(item, dict) and "id" in item
                )
    if inherited and data.get("kind") == "document" and "references" not in data and inherited.config.references:
        data["references"] = [
            ref.model_dump(mode="json", by_alias=True, exclude_unset=True)
            for ref in inherited.config.references
        ]
        if inherited_ids_out is not None:
            inherited_ids_out.setdefault("references", set()).update(
                ref.id for ref in inherited.config.references
            )
    data["variables"] = variables
    if profiles is not None:
        data["profiles"] = profiles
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
