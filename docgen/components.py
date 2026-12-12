"""Compose installed models into the same discriminated union used by the built-ins."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Union, get_args, get_origin

from .plugins import _entries
from .sdk import API_VERSION, Component

_registry: dict[str, dict[str, Component]] = {}


def _tags(model):
    discriminator = model.model_fields.get("type")
    if discriminator and get_origin(discriminator.annotation) is Literal:
        return get_args(discriminator.annotation)
    return ()


def extend(category, base, contract):
    """Freeze plugin discovery with the model definition, before creating adapters."""
    union, *metadata = get_args(contract)
    reserved = {tag for model in get_args(union) for tag in _tags(model)}
    if category == "chart":
        reserved.update(("auto", "mermaid"))
    additions = {}
    for dist, entry in _entries(f"docgen.{category}s"):
        name = entry.name
        origin = f"{category} plugin {dist.metadata['Name'] or ''}:{name}"
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
            raise ValueError(f"{origin}: invalid type name")
        if name in reserved or name in additions:
            raise ValueError(f"{origin}: duplicate {category} type")
        try:
            item = entry.load()(base)
            if not isinstance(item, Component) or type(item.api_version) is not int or item.api_version != API_VERSION:
                raise ValueError(f"expected a Component with API version {API_VERSION}")
            if not issubclass(item.model, base) or item.model.model_config.get("extra") != "forbid":
                raise ValueError(f"model must extend {base.__name__} and forbid unknown fields")
            if _tags(item.model) != (name,):
                raise ValueError(f"type must be Literal[{name!r}]")
            if category == "chart" and "dataset" in item.model.model_fields:
                raise ValueError("dataset is reserved for data bindings")
            if not callable(item.render) or any(
                callback is not None and not callable(callback) for callback in (item.preview, item.validate)
            ):
                raise ValueError("invalid component callbacks")
            item.model.model_json_schema()
        except Exception as error:
            raise ValueError(f"{origin}: {error}") from error
        additions[name] = item
    _registry[category] = additions
    if not additions:
        return contract
    extended = Union[(*get_args(union), *(item.model for item in additions.values()))]
    return Annotated[(extended, *metadata)]


def names(category: str) -> tuple[str, ...]:
    return tuple(_registry.get(category, {}))


def _invoke(category, node, callback, *args):
    try:
        return callback(node, *args)
    except Exception as error:
        raise ValueError(f"{category} plugin {node.type}: {error}") from error


def render(category, node, context):
    component = _registry.get(category, {}).get(node.type)
    if component is None:
        raise ValueError(f"unsupported {category} type: {node.type}")
    return _invoke(category, node, component.render, context)


def preview_text(category, node):
    component = _registry.get(category, {}).get(node.type)
    if component is None:
        return None
    if component.preview is None:
        return f"[{node.type}]"
    value = _invoke(category, node, component.preview)
    if not isinstance(value, str):
        raise ValueError(f"{category} plugin {node.type}: preview must return text")
    return value


def validate_components(config):
    """Run cross-object checks against the final graph before opening output files."""

    def check(category, node):
        component = _registry.get(category, {}).get(node.type)
        if component and component.validate:
            _invoke(category, node, component.validate, config)

    for section in getattr(config, "sections", ()):
        check("section", section)
        if section.type == "content":
            for block in section.content or ():
                check("block", block)
    for slide in getattr(config, "slides", ()):
        check("slide", slide)
    for chart in config.resources.figures:
        check("chart", chart)
