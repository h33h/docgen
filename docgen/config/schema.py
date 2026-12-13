"""Generate raw-input schemas from the live Pydantic contracts."""

from pathlib import Path
from typing import Annotated, Union, get_args

from pydantic import TypeAdapter, create_model

from .common import StrictModel
from .data import DataConfig
from .document import DocumentConfig
from .document_style import DocumentStyleProfile
from .presentation import PresentationConfig
from .presentation_style import PresentationStyleProfile
from .project import Workspace
from .resources import AutoBinding, FigureResource, MermaidFigure, ResourceInputs
from .rules import RuleSet


def _chart_contract():
    union, *metadata = get_args(FigureResource)
    extended = Union[(*get_args(union), MermaidFigure, AutoBinding)]
    return Annotated[(extended, *metadata)]


def _input_model(model, style):
    # External sources and inheritance are resolved before the render model is validated.
    fields = {k: (v.annotation, v) for k, v in model.model_fields.items()}
    for key, field in DataConfig.model_fields.items():
        fields[key] = (field.annotation | Path, field)
    for name in ("references", "slides", "variables", "footnotes", "bibliography_style"):
        if name in fields:
            fields[name] = (fields[name][0] | Path, fields[name][1])
    style_input = create_model(style.__name__ + "Input", __base__=style, extends=(Path | None, None))
    rule_input = create_model("RuleInput", __base__=RuleSet, extends=(Path | None, None))
    fields.update(
        template=(Path, None),
        rules=(list[rule_input | Path], model.model_fields["rules"]),
        resources=(ResourceInputs | Path, model.model_fields["resources"]),
        style_profile=(style_input | Path, model.model_fields["style_profile"]),
    )
    complete = create_model(model.__name__ + "Input", __base__=StrictModel, **fields)
    return complete


def schema(kind: str) -> dict:
    if kind == "charts":
        from .charts import ChartsConfig

        return ChartsConfig.model_json_schema()
    if kind == "chart":
        return TypeAdapter(_chart_contract()).json_schema()
    if kind == "project":
        return Workspace.model_json_schema()
    if kind == "document_style":
        return create_model(
            "DocumentStyleProfileInput", __base__=DocumentStyleProfile, extends=(Path | None, None)
        ).model_json_schema()
    if kind == "presentation_style":
        return create_model(
            "PresentationStyleProfileInput", __base__=PresentationStyleProfile, extends=(Path | None, None)
        ).model_json_schema()
    if kind == "rules":
        return create_model("RuleInput", __base__=RuleSet, extends=(Path | None, None)).model_json_schema()
    if kind not in {"document", "presentation"}:
        raise ValueError(f"unknown schema kind: {kind}")
    model, style = (
        (DocumentConfig, DocumentStyleProfile)
        if kind == "document"
        else (PresentationConfig, PresentationStyleProfile)
    )
    result = _input_model(model, style).model_json_schema()
    # Keep the discriminators from the input fields, relax only template-supplied keys.
    required = result.pop("required")
    result["required"] = ["kind"]
    result["anyOf"] = [{"required": required}, {"required": ["template"]}]
    return result


def _prune_defs(node, definitions: dict) -> dict:
    used: dict = {}

    def walk(value):
        if isinstance(value, dict):
            ref = value.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                key = ref.split("/")[-1]
                if key in definitions and key not in used:
                    used[key] = definitions[key]
                    walk(definitions[key])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(node)
    return used


def describe(category: str, name: str) -> dict:
    """Extract one discriminated member, including only the definitions it references."""
    from .document import ContentBlock, DocumentSection
    from .presentation import PresentationSlide, SlideComponent

    contracts = {
        "block": ContentBlock,
        "section": DocumentSection,
        "slide": PresentationSlide,
        "component": SlideComponent,
        "chart": _chart_contract(),
    }
    if category not in contracts:
        raise ValueError(f"unknown category: {category}")
    union = TypeAdapter(contracts[category]).json_schema()
    path = union["discriminator"]["mapping"].get(name)
    if path is None:
        raise ValueError(f"unknown {category}: {name}")
    definitions = union["$defs"]
    member = definitions[path.split("/")[-1]]
    used = _prune_defs(member, definitions)
    return {**member, "$defs": used} if used else dict(member)
